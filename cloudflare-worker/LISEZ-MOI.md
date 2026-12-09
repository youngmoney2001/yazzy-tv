# Proxy Yazzy TV sur Cloudflare Workers

Le Worker est un relais technique pour les flux dont Yazzy TV a le droit explicite de relayer. Il ne découvre pas de chaînes, ne contourne pas les comptes, les DRM ou les restrictions territoriales et n'est pas un proxy HTTP ouvert.

## Déploiement depuis GitHub

Le fichier `wrangler.toml` à la racine du dépôt indique à Cloudflare le point d'entrée `cloudflare-worker/worker.js`.

Dans Cloudflare Workers & Pages :
1. Créer une application Worker connectée au dépôt `youngmoney2001/yazzy-tv`.
2. Laisser le répertoire racine vide.
3. Utiliser `npx wrangler deploy` comme commande de déploiement si l'interface le demande.
4. Déployer.

## Autoriser des hôtes de flux

Par défaut, le proxy refuse tous les flux. Dans les paramètres du Worker, ajouter une variable d'environnement `ALLOWED_STREAM_HOSTS` contenant les noms d'hôtes exacts séparés par des virgules, par exemple uniquement les domaines CDN documentés par un fournisseur qui autorise explicitement le relais.

Ne pas ajouter un domaine simplement parce qu'il sert une vidéo : l'autorisation de retransmission doit être établie indépendamment. Les sous-domaines ne sont pas automatiquement autorisés. Les redirections et chaque URL de playlist HLS sont contrôlées à nouveau contre cette liste.

## Vérification et lecture

- `https://<worker>.workers.dev/stream/__health` renvoie un JSON indiquant si le Worker est déployé et si l'allowlist est configurée. Il renvoie HTTP 503 tant que `ALLOWED_STREAM_HOSTS` est vide ; un simple déploiement ne sera donc plus confondu avec un proxy prêt à lire.
- Les flux utilisent `/stream/<URL HTTPS encodée>`.
- Les requêtes Range sont transmises pour les segments et les médias MP4.
- Les playlists HLS sont réécrites pour que variantes, segments, clés et URI de balises repassent par le même contrôle d'hôte.
- Les playlists sont limitées à 1 Mio ; les réponses média restent streamées sans être entièrement mises en mémoire.

Le statut health ne signifie pas qu'un flux est autorisé ou disponible. Tant qu'aucun hôte autorisé n'est configuré, la lecture proxy est volontairement désactivée.
