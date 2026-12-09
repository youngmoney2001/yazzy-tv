# Proxy vidéo Yazzy TV sur Cloudflare Workers

Le Worker relaie les URL vidéo publiques HTTP(S) fournies par Yazzy-TV, sans liste de domaines CDN à maintenir. Il prend en charge les playlists HLS, leurs URI de variantes/segments/clés, les médias segmentés et MP4, les requêtes Range et les redirections HTTP(S).

## Déploiement

Le point d'entrée Cloudflare est `cloudflare-worker/worker.js`. Le fichier `worker.min.js` est conservé synchronisé pour les déploiements qui utilisent cette copie.

Dans Cloudflare Workers & Pages, déployer la dernière version depuis la branche principale après fusion de la PR.

Aucune variable `ALLOWED_STREAM_HOSTS` n'est nécessaire. L'ancienne variable peut être supprimée des paramètres du Worker.

## URL de lecture

Encoder l'URL source complète dans le chemin :

```text
https://<worker>.workers.dev/stream/<URL_SOURCE_ENCODÉE>
```

Exemple PowerShell pour encoder une URL :

```powershell
$source = "https://example.com/live/index.m3u8"
$encoded = [uri]::EscapeDataString($source)
"https://<worker>.workers.dev/stream/$encoded"
```

Le lecteur doit utiliser l'URL proxy retournée pour la playlist. Les URI des playlists HLS sont réécrites afin que les playlists enfants, segments, cartes et URI de clés repassent par le Worker.

## Fonctionnalités

- HLS `.m3u8`, avec réécriture des URI relatives et absolues.
- Segments `.ts` et `.m4s`, et réponses média binaires streamées.
- Requêtes `Range` et réponses partielles `206`.
- Redirections HTTP et HTTPS, suivies manuellement et revalidées à chaque étape.
- Méthodes GET, HEAD et OPTIONS.
- Playlists limitées à 1 Mio ; les médias ne sont pas chargés entièrement en mémoire.

## Protections et exploitation

Ce Worker n'est pas un proxy généraliste pour parcourir le Web. Il accepte uniquement HTTP(S), les ports standards 80/443 et refuse les identifiants intégrés dans l'URL, les destinations locales/privées détectables et les redirections vers ces destinations. Les IP littérales IPv6 sont refusées. Ces contrôles réduisent les risques SSRF, mais ne remplacent pas les règles de sécurité et de limitation de débit Cloudflare.

Comme le relais est sans authentification applicative, toute personne connaissant son URL peut tenter de l'utiliser. Avant une diffusion publique, configure des règles Cloudflare de limitation de débit, surveille les volumes et protège l'endpoint contre les usages abusifs. N'utilise le relais que pour des contenus que Yazzy-TV est autorisé à distribuer ; le proxy ne contourne pas les DRM, les connexions, ni les restrictions territoriales.

## Vérification

`https://<worker>.workers.dev/stream/__health` renvoie un JSON avec `proxy_enabled: true` lorsque cette version est déployée. Ce contrôle confirme le fonctionnement du Worker, pas la disponibilité ni les droits d'un flux particulier.
