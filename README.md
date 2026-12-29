# 📺 Yazzy TV — Portail TV gratuit

Un portail web style « Netflix gratuit » qui réunit **9 500 chaînes de télévision publiques du
monde entier** en direct dans le navigateur — dont environ **82 % techniquement lisibles**
(chiffre mesuré par `python3 stats.py`, pas une promesse : le reste est géobloqué par son
diffuseur ou publié sur un port que le proxy ne peut pas joindre). Aucune inscription, aucun
abonnement. **Chaîne à la une**, **guide des programmes** et **mode TV plein écran** inclus.

Les données (chaînes, logos, flux, guide TV) proviennent du projet open source
[iptv-org](https://github.com/iptv-org/iptv) (licence CC0).

## 🚀 Lancer le portail

### En local

```bash
cd tvlibre
python3 server.py
```

Puis ouvrir http://localhost:8000 dans le navigateur.

### Via Docker (recommandé)

```bash
docker build -t yazzy-tv .
docker run -d -p 8000:8000 --name yazzy-tv yazzy-tv
```

Ou avec Docker Compose :

```bash
docker compose up -d --build
```

Puis ouvrir http://localhost:8000. Le container sert les fichiers statiques et le proxy
de flux sur `0.0.0.0:8000`, accessible de l'extérieur.

> **Proxy recommandé** (`server.py`) : il sert les fichiers statiques **et agit comme proxy
> de flux** (`/stream/<URL>`). Les chaînes TV étant hébergées sur des serveurs externes
> qui bloquent souvent les requêtes navigateur (CORS / User-Agent), le proxy récupère les
> flux avec un UA navigateur et les renvoie en même origine : c'est le mode le plus fiable.
> Sans proxy (site 100 % statique), la lecture reste possible en direct mais certaines
> chaînes sont bloquées par CORS/géoblocage.

## 📡 Proxy de flux

- `/stream/<URL encodée>` → récupère la source distante et sert le contenu avec
  `Access-Control-Allow-Origin: *` ; les playlists M3U8 sont réécrites (segments, clés,
  sous-playlists) en URLs **relatives** pour continuer à passer par le proxy
- `/stream/__health` → réponse `yazzy-proxy: ok` : le site **sonde** le proxy au chargement
  pour savoir s'il doit l'utiliser (sinon il lit la source directement, sans erreur bruyante)
- Un badge dans le lecteur indique le mode réel : **Flux via proxy**, **Flux direct**, ou
  **Lecture directe (proxy hors ligne)**
- Si un flux échoue, le lecteur tente automatiquement le flux suivant (3 par chaîne)

### Proxy externe depuis un site statique (Firebase Hosting, GitHub Pages…)

Le site est hébergé sur Firebase Hosting (gratuit) : aucune fonction serveur n'y tourne.
Lancez le proxy sur la machine de votre choix et indiquez son adresse dans le panneau
**« Lecture directe »** en haut du site (mémorisée dans `localStorage`) :

```bash
python3 server.py 8000          # ou : docker compose up -d --build
# puis dans le site : http://<ip-de-la-machine>:8000
```

Les flux passent alors par `http://<machine>:8000/stream/…` (CORS ouvert, UA navigateur,
réécriture des playlists) — comme en local.

## ✨ Fonctionnalités

- **Recherche** instantanée par nom de chaîne
- **Filtres** par catégorie (News, Sport, Musique, Films, Enfants…) et par pays (181 pays)
- **Favoris** sauvegardés dans le navigateur (localStorage)
- **Chaîne surprise** et **chaîne à la une** (Yazzy TV)
- **À la une — Programmes chauds** : matchs de football (Champions League, Ligue 1,
  Premier League…), films, programmes kids et infos, classés par catégorie avec des
  onglets (Tout / Sport / Films / Kids / Infos), visibles dès l'entrée du site
- **Matchs à la une — Affiches** : affiches « TeamA vs TeamB » avec logos, compétition
  et badge En direct/À …, uniquement pour les matchs **réellement diffusés sur une
  chaîne gratuite** du catalogue (les affiches réservées au payant ne sont pas affichées)
- **Bibliothèque « tout 100 % gratuit »** : films, séries, **podcasts** et **musique**,
  avec **onglets** et **moteur de recherche unifié** sur toute la bibliothèque.
  **Chaque entrée est jouable** : aucune fiche sans flux. Sources **100 % gratuites** :
  - **Internet Archive** → films, séries, musique (domaine public, **jouables**)
  - **Wikimedia Commons** → films, courts-métrages (domaine public, **jouables**)
  - **PeerTube** → vidéos libres (**jouables**)
  - **Library of Congress** → films domaine public, MP4 directs (**jouables**)
  - **Europeana** → ~12 000 vidéos européennes `reusability=open` (**jouables**)
  - **iTunes Search API** → podcasts (RSS gratuits, **jouables**)
- **Session de streaming Firebase** : créez une session de visionnage, partagez le code,
  regardez un film/un podcast en même temps avec présence en temps réel (Firebase
  Firestore). Sans Firebase, mode local (navigateur uniquement)
- **Matchs 100 % gratuits** : affiches de matchs issues de **AGENCE-BUZZLE**, filtrées
  pour ne garder que celles qu'une chaîne gratuite du catalogue diffuse (les matchs
  uniquement sur Canal+/beIN/RMC — donc non regardables — sont retirés)
- **Guide des programmes (EPG)** : guides multiples (broadcastatlas + epg.kanya.io +
  AGENCE-BUZZLE) couvrant 750+ chaînes, affichage du programme en cours sur chaque carte
  et panneau complet dans le lecteur
- **Mode TV** : lecteur en **plein écran** avec HUD de zapping
- **Zapping** entre les chaînes depuis le lecteur
- **Flux de secours** : si un lien ne répond pas, le lecteur essaie automatiquement le suivant
  (sans délai artificiel, et en écartant les flux que la page ne peut pas lire)
- Interface **responsive** (mobile, tablette, TV)

## 🎨 Charte graphique

**Yazzy TV** — bleu (`#2563eb`), blanc, noir.
Toutes les icones sont fournies par **Font Awesome 6** (vendor local dans `fa/`,
pas de dépendance externe pour les icones).

## 🔄 Rafraîchir les données

Les chaînes, les liens, les guides et les films évoluent chaque jour. Pour mettre à jour :

```bash
python3 build_data.py      # chaînes + guides + matchs (data.json, epg.json, hot.json, matchs.json)
python3 build_movies.py    # films 100 % gratuits (movies.json)
python3 build_commons.py   # films/courts 100 % gratuits (commons.json, Wikimedia Commons)
python3 build_content.py   # bibliothèque jouable : films, séries, podcasts, musique (content.json)
python3 build_loc.py         # films domaine public Library of Congress (loc.json)
python3 build_europeana.py   # vidéos européennes open (europeana.json, clé gratuite)
python3 build_tmdb.py         # métadonnées TMDB : affiches, synopsis, genres, notes (clé gratuite)
python3 clean_unplayable.py  # filet de sécurité : purge tout contenu sans flux de lecture
```

> **Automatisation** : `.github/workflows/refresh-data.yml` régénère tout le
> catalogue **chaque lundi** (et sur demande dans l'onglet *Actions*), puis committe
> les JSON. Pour Europeana, ajoutez `EUROPEANA_API_KEY` dans
> *Settings → Secrets and variables → Actions* (sans la clé, l'étape est ignorée).

- `build_data.py` régénère `data.json`, `epg.json`, `hot.json` et `matchs.json`.
- `build_movies.py` récupère les longs-métrages **domaine public** d'Internet Archive
  (collections + genres + décennies).
- `build_commons.py` récupère les films/courts-métrages **domaine public** de **Wikimedia Commons** (2e dépôt).
- `build_content.py` assemble la bibliothèque **100 % jouable** :
  - **Internet Archive** → films, séries, musique (jouables)
  - **Wikimedia Commons** → films, courts-métrages (jouables)
  - **PeerTube** → vidéos libres (jouables)
  - **iTunes Search API** → podcasts (RSS gratuits, jouables)
- `clean_unplayable.py` supprime des JSON publiés tout ce qui n'a pas de flux :
  animés/mangas (métadonnées AniList sans épisode), matchs sans diffuseur gratuit,
  entrées sans `url`. Le site n'affiche donc **que du contenu qui se lance**.

> **Règle du projet** : rien n'est publié s'il ne peut pas être lu. Animés et mangas
> ont été retirés : AniList/Jikan/Kitsu ne fournissent aucune URL de lecture, ces
> onglets ne menaient qu'à des fiches mortes.

## 🎬 Métadonnées TMDB (affiches, synopsis, genres, notes)

[TMDB](https://www.themoviedb.org/) fournit **des métadonnées, jamais des flux** :
`build_tmdb.py` complète les fiches déjà jouables de `movies.json` et
`content.json` sans toucher aux URL de lecture ni aux licences.

```bash
export TMDB_API_KEY=xxxxxxxx            # clé v3 — https://www.themoviedb.org/settings/api
# ou : export TMDB_READ_ACCESS_TOKEN=eyJ…   (jeton v4)
python3 build_tmdb.py                   # movies.json + content.json
python3 build_tmdb.py --only movies --dry-run
python3 build_tmdb.py --refresh --limit 20 --report tmdb_report.json
```

Sans clé, le script s'arrête proprement et **n'écrit rien** (code retour 2).
La clé peut aussi vivre dans `tmdb.local.json` (`{"api_key": "…"}`), fichier
ignoré par Git.

Ce qui est ajouté à chaque fiche appariée :

| champ | contenu |
| --- | --- |
| `tmdb_id`, `tmdb_type`, `tmdb_url` | identité TMDB (film ou série) |
| `tmdb_poster`, `tmdb_backdrop` | affiche `w500` et fond `w780` |
| `tmdb_overview` | synopsis dans la langue demandée (`fr-FR` par défaut) |
| `genres`, `rating`, `votes`, `runtime` | genres localisés, note (si ≥ 10 votes), durée |
| `tmdb_match_score`, `tmdb_synced_at` | confiance de l'appariement, date de synchro |

Garde-fous :

- **appariement strict** — titre normalisé (accents, articles, année entre
  parenthèses) + année à ±1 ; en dessous de 0,72 de score ou 0,85 de similarité,
  on n'écrit **rien** plutôt que d'attribuer la mauvaise affiche ;
- **rien n'est écrasé** : l'affiche et le synopsis d'origine sont conservés,
  TMDB ne comble que les trous (`--overwrite-poster` pour forcer) ;
- **cache disque** `.tmdb_cache/` (30 jours) et **resynchronisation à 150 jours**,
  conformément à la limite de conservation de 6 mois imposée par TMDB ;
- **débit limité** (10 req/s), reprise sur `429`/`5xx`, erreur 401 explicite ;
- **attribution** enregistrée dans les JSON (`tmdb_attribution`) et affichée en
  pied de page : « ce produit utilise l'API TMDB, mais n'est ni approuvé ni
  certifié par TMDB ».

Le rapport `--report` liste les titres **sans correspondance fiable** : c'est la
liste à corriger à la main (titre exact, année), pas un echec silencieux.

## 📡 Fournisseur Xtream / M3U — apportez votre source

`build_xtream.py` importe un fournisseur déclaré **par vous** via l'API
Xtream Codes (`player_api.php`) ou une playlist M3U : chaînes, catégories,
logos et VOD, normalisés au schéma de `data.json` (noms lisibles, catégories
du catalogue, doublons fusionnés, contenu adulte écarté).

```bash
cp iptv.local.example.json iptv.local.json    # fichier ignoré par Git
# … renseignez host / username / password / authorization …
python3 build_xtream.py --list                # valide la config, n'importe rien
python3 build_xtream.py                       # direct + VOD → xtream.json
python3 build_xtream.py --include-series --verify 20 --drop-dead
```

`python3 build_data.py` fusionne ensuite `xtream.json` **s'il existe en local**
(les chaînes apparaissent comme les chaînes FAST).

> ### ⚠️ Droits de diffusion : le garde-fou n'est pas décoratif
>
> Le projet ne publie que des flux libres et légaux. `build_xtream.py` refuse
> donc tout fournisseur dont la déclaration `authorization` est absente ou
> incomplète : **titulaire des droits**, **base légale** (`own-service`,
> `licensed-distribution`, `public-domain`, `free-public-operator`) et **date**.
> Un panneau IPTV payant grand public qui rediffuse des chaînes hertziennes ou
> sportives sans contrat ne peut pas être validé — la déclaration est votre
> responsabilité, et la publier exposerait le dépôt. Si vous êtes vous-même
> l'éditeur du service, ou si vous détenez un contrat de redistribution, le même
> script fonctionne sans modification.
>
> `xtream.json` et `data.json` généré avec une source locale contiennent vos
> **identifiants dans les URL** : ils restent locaux (`contains_credentials:
> true` est écrit explicitement). Ne les committez pas, ne les déployez pas :
> `write_output()` refuse d'écrire dans un fichier non ignoré par Git.

## 🌐 Publier le portail gratuitement

Le site est 100 % statique (`index.html`, `data.json`, `epg.json`, `hot.json`, dossier `fa/`) :
il peut être hébergé gratuitement sur :

- **GitHub Pages** : pousser le dossier dans un dépôt, activer Pages dans les réglages
- **Netlify** : glisser-déposer le dossier sur [app.netlify.com/drop](https://app.netlify.com/drop)
- **Vercel** : `npx vercel` dans le dossier
- **Firebase Hosting** : `./deploy_firebase.sh` (Hosting seul, **gratuit**, sans plan Blaze)

### Pourquoi `firebase deploy` échoue sur le plan gratuit ?

`firebase deploy` déploie **aussi les Cloud Functions** (le proxy `streamProxy`) : Firebase
exige alors le plan **Blaze** pour activer `cloudfunctions`, `cloudbuild` et
`artifactregistry`, d'où l'erreur :

```
Error: Your project yazzy-tv must be on the Blaze (pay-as-you-go) plan…
```

Deux solutions, aucune n'est payante :

1. **Déployer le site seul** (recommandé) : `./deploy_firebase.sh` ou
   `firebase deploy --only hosting`. Le site fonctionne, les flux sont lus en direct
   (ou via un proxy externe configuré dans l'interface).
2. **Activer le plan Blaze** (carte requise, quota gratuit généreux) puis
   `./deploy_firebase.sh full` : la fonction `streamProxy` est déployée et le proxy
   `/stream/` est alors intégré au domaine Firebase.

Pour éviter l'erreur à chaque fois, vérifiez que `firebase.json` n'a pas de `rewrite`
vers `streamProxy` (c'est le cas par défaut ici) : Hosting est alors seul ciblé.

## 🚑 « Aucun flux ne démarre » — la vraie cause (décembre 2026)

Symptôme : sur le site déployé (`yazzy-tv.web.app`), **aucune** chaîne ne démarre.

Cause unique et structurelle :

1. Les flux TV viennent de serveurs tiers qui **n'envoient pas d'en-tête CORS**.
   Sans proxy, un navigateur **ne peut pas** les lire → 0 chaîne.
2. Firebase Hosting en plan gratuit **ne peut pas exécuter de proxy** (Cloud
   Functions = plan Blaze). La page lit donc les flux en direct : **échec garanti**
   pour les sources sans CORS.
3. Pire, le repli précédent abandonnait le proxy **pour toute la session** dès un
   seul flux raté : toutes les chaînes suivantes tombaient en lecture directe.

Corrections apportées :
- **plusieurs adresses de proxy** (une par ligne, testées en parallèle, la
  première joignable est utilisée) — aucune ne couvre 10 000 chaînes, mais
  plusieurs se complètent ;
- **jamais d'abandon du proxy** sur un échec isolé : on retente, puis on passe au
  flux suivant ;
- **proxy prioritaire** quand la page est en https et le flux en http
  (contenu mixte) ;
- diagnostic affiché : pastilles 🟢/🔴 par proxy, badge « Flux indisponible »
  au lieu d'un lecteur muet.

> Sans aucun proxy, la lecture directe ne peut fonctionner que pour les sources
> qui autorisent le CORS — c'est une limite du navigateur, pas du code.

### ✅ Solution gratuite : proxy Cloudflare Workers (5 min, sans carte)

Le dossier [`cloudflare-worker/`](./cloudflare-worker) contient un Worker qui fait
exactement le travail de `server.py` (CORS, User-Agent navigateur, réécriture des
playlists HLS). Deux façons de le déployer :

- **Par GitHub** (écran *Create an application*) : le fichier `wrangler.toml` à la
  racine indique déjà `main = "cloudflare-worker/worker.js"`, il n'y a donc rien à
  configurer côté Cloudflare (build par défaut, *root directory* vide) ;
- **Sans GitHub** : coller [`worker.min.js`](./cloudflare-worker/worker.min.js)
  dans l'éditeur du dashboard.

Procédure détaillée : [`cloudflare-worker/LISEZ-MOI.md`](./cloudflare-worker/LISEZ-MOI.md).


## ⏱️ Pourquoi une chaîne met du temps à démarrer (et ce qui a été corrigé)

Diagnostic des causes réelles, dans l'ordre d'impact :

1. **Contenu mixte (1 483 chaînes, 15 % du catalogue)** : sur une page `https://`,
   le navigateur **refuse** un flux `http://`. Le lecteur tournait dans le vide puis
   affichait « aucun flux disponible ». → Les flux `http` sont maintenant triés en
   dernier, signalés à l'ouverture, et lisibles via le proxy (qui, lui, peut les
   récupérer) ou via le proxy externe.
2. **Délai artificiel entre les essais (0,6 s × jusqu'à 3 flux)**, + un repli proxy
   supplémentaire de 0,4 s : jusqu'à ≈2 s d'attente *avant* même de contacter le
   bon flux. → Passage immédiat au flux suivant.
3. **Buffer trop gros** : HLS.js était réglé sur `maxBufferLength: 30` (30 s de vidéo
   avant de démarrer). → 20 s, au bord du direct (`liveSyncDurationCount: 3`),
   timeouts courts, premier niveau disponible (`startLevel: -1`).
4. **Démarrage avec son bloqué** (`NotAllowedError`) : le `play()` échouait
   silencieusement, l'écran restait sur le gros bouton play. → Relance automatique
   en muet + message clair.
5. **Attente infinie** quand la source ne répond pas : → watchdog de 12 s qui passe
   au flux suivant, et une seule reprise réseau sur erreur passagère HLS.
6. **Côté proxy** : en-têtes incomplets (beaucoup de CDN renvoient 403 sans
   `Origin`/`Accept-Language`), timeout de 45 s, et URLs relatives d'une playlist
   résolues sur la mauvaise base après redirection. → En-têtes navigateur complets,
   timeout 20 s, réécriture basée sur l'URL finale.

## 📺 Les chaînes en DASH (`.mpd`) : 116 chaînes, dont 48 qui ne démarraient JAMAIS

`hls.min.js` ne décode que le HLS (`.m3u8`). **164 flux du catalogue sont en DASH**
(`manifest.mpd`), et **48 chaînes n'ont QUE du DASH** (BBC Alba, BBC Parliament,
BBC Red Button 1/10/11, 2TV…) : quel que soit le proxy, elles restaient sur un
écran noir.

Correction, entièrement côté navigateur (rien à redéployer, même proxy) :

1. **[dash.js 4.7.4](https://github.com/Dash-Industry-Forum/dash.js) est fourni
   localement** (`dash.all.min.js`, 776 Ko, licence BSD) comme hls.js : pas de CDN.
2. **Le DASH est essayé en dernier**, après tous les flux HLS d'une chaîne : une
   chaîne qui a les deux démarre en HLS (plus rapide), une chaîne 100 % DASH
   démarre quand même.
3. **Le manifeste est téléchargé via le proxy, réécrit, puis donné à dash.js** :
   les `SegmentTemplate` hérités sont recopiés sur chaque `Representation` avec
   `$RepresentationID$` / `$Bandwidth$` résolus, et toutes les URLs de média sont
   rendues absolues. dash.js ne reçoit donc aucune URL relative à deviner.
4. **Chaque requête de segment passe par le proxy** (RequestModifier de dash.js) —
   sinon les segments partiraient en direct, sans CORS, et le flux échouerait.
5. Le Worker transmet désormais les **requêtes `Range`** (indispensables à certains
   flux DASH et aux vidéos à plages d'octets).

Si une chaîne DASH échoue, le lecteur passe simplement au flux suivant : aucun
changement pour les chaînes HLS.

## 📺 Chaînes gratuites et légales (FAST) : sport, cinéma, divertissement

En plus du catalogue iptv-org, le site agrège les chaînes **FAST** (Free
Ad-Supported TV) de trois services gratuits, diffusés par leurs propriétaires et
financés par la publicité :

| Service | Propriétaire | Site |
|---|---|---|
| Pluto TV | Paramount | pluto.tv |
| Samsung TV Plus | Samsung | samsungtvplus.com |
| Roku Channel | Roku | therokuchannel.roku.com |

`build_fast.py` télécharge chaque jour les grilles publiques de ces services
(dépôt communautaire `BuddyChewChew/app-m3u-generator`), ne garde que le **sport,
le cinéma et le divertissement**, et écrit `fast.json`. `build_data.py` fusionne
ensuite ces chaînes dans `data.json` — avec le même contrôle des flux morts que
le reste du catalogue, et sans doublons (même flux, ou même nom dans le même
pays). Identifiants préfixés `fast:` : aucune collision possible.

Exemples : **beIN SPORTS XTRA**, DAZN, CBS Sports HQ, FOX Sports, NBC Sports NOW,
FloHockey, Monster Jam, NFL Channel, les **Ciné Action / Horreur / Western /
Sci-Fi de Pluto TV France**, Samsung « 100 % Cinema » et « 100 % Comedy ».

### Fournisseurs nommés : FIFA+, DAZN, SportyTV

`build_providers.py` garantit une entrée dédiée pour chacun, même quand les
grilles Pluto/Samsung ne les listent pas ce jour-là (recherche dans les flux
publics iptv-org, puis sonde habituelle) :

| Fournisseur | Contenu | Statut |
|---|---|---|
| **FIFA+** | matchs et documentaires FIFA, gratuit | présent (US, FR…), chaînes Pluto FR + Samsung FR |
| **DAZN** | chaînes gratuites : Ringside, Rise, Combat, Darts, TV | 11 chaînes (UK, US, DE, AT, CA, FR) |
| **SportyTV** | sport gratuit (Sporty Group, Afrique) + « Sporty TV » tchèque | `providers.json` → chaîne CZ (antik.sk) ; l'appli SportyTV est géoverrouillée aux régions africaines, son flux n'est pas public |

Quand une chaîne existe déjà mais qu'un autre service la propose aussi, la
seconde adresse est **ajoutée comme source de secours** (3 maximum par chaîne) :
si un tuyau tombe, le lecteur essaie le suivant — c'est ce qui manquait à FIFA+,
beIN XTRA ou CBS Sports.

> Ces flux sont légaux **parce que les plateformes les diffusent gratuitement**.
> Ils passent par le relais communautaire `jmp2.uk` (déjà utilisé par une partie
> du catalogue) et peuvent être limités à certains pays.

## 🌍 Chaînes géobloquées : ce qui est corrigeable, et ce qui ne l'est pas

Le catalogue est mondial (1 766 chaînes US, 780 indiennes…) : la plupart des
diffuseurs filtrent **par pays**, côté serveur. Le proxy du projet ne peut pas
lever ce filtre (et le faire serait un contournement de droits : ce n'est pas
le but du site).

**En revanche, deux défauts bien réels ont été corrigés :**

1. **Ports inatteignables — la cause du « CRTV ne démarre pas ».** Cloudflare
   Workers ne peut contacter qu'une liste de ports (80, 443, 8080, 8443, 2052…).
   **1 525 flux (12 %) étaient sur un port interdit** — CRTV sur `:1929`, d'autres
   sur `:8000`, `:1936`, `:5443` — donc **impossibles à lire, même non géobloqués**.
   → `build_data.py` place désormais les flux joignables **en premier** : une
   chaîne garde son adresse sur port standard quand elle en a une (CRTV a aussi
   un flux sur port 443).
2. **Chaînes « là mais mortes ici ».** Un flux peut répondre depuis l'Europe et
   être bloqué au Cameroun. `geo_check.py` teste les flux **avec une sortie
   réseau camerounaise** (proxy public dont le pays est vérifié) et écrit
   `geo.json`. Le site affiche alors un bouton **« Accessible ici (N) »** qui ne
   montre que les chaînes vérifiées depuis chez vous. Sans résultat fiable, le
   bouton reste masqué : rien n'est inventé.

Workflow dédié `.github/workflows/geo-check.yml` (manuel, hebdomadaire, ou en
poussant `.geo-run`) : il ne bloque jamais le rafraîchissement du catalogue.

3. **Chiffres honnêtes, recalculés à la demande.** Ils changent à chaque
   rafraîchissement, donc ils ne sont pas écrits en dur ici :

   ```bash
   python3 stats.py          # tableau lisible
   python3 stats.py --json   # pour un script
   ```

   Ordre de grandeur mesuré : **~9 500 chaînes publiées, dont ~7 900 (82 %)
   techniquement lisibles** (https + port autorisé). Le reste est bloqué
   d'office (http sur page sécurisée, port exotique). Parmi les lisibles, un tiers
   environ passe par un CDN/relais (Wurl, Pluto, Samsung, Amagi…) qui ne filtre
   généralement pas par pays ; les autres sont servies en direct et dépendent du
   géoblocage de leur diffuseur. Le proxy ne peut rien contre ce dernier point :
   **un catalogue de 9 500 chaînes n'est pas une promesse de 9 500 chaînes
   regardables.**
4. **Bouton « Vérifier »** : teste les chaînes **depuis votre propre connexion**
   (3 Ko via le proxy, 6 en parallèle, 400 chaînes par clic, en commençant par
   celles jamais testées, résultat mémorisé dans le navigateur). C'est la seule
   mesure qui ne peut pas mentir, puisqu'elle part de votre réseau. Le bouton
   affiche ensuite `Vérifier · X/N OK`.
5. **Ce que le site affiche, et ce qu'il ne cache pas.** Chaque vignette porte
   une pastille :
   - 🟢 **vérifiée** — testée depuis votre appareil, elle a répondu ;
   - 🟢 **lecture probable** — flux https sur un port que le proxy sait joindre ;
   - 🟡 **incertaine** — http seulement, ou port que le proxy ne peut pas joindre ;
   - 🔴 **ne répond pas** — testée depuis votre appareil, aucun flux vivant.
   Les 🔴 sont **rangées en bas puis masquées** (jamais supprimées) ; la case
   **« Afficher aussi les chaînes sans lecture fiable »** les fait réapparaître,
   et l'entête indique combien sont hors vue (« N sans lecture fiable »).
   Autrement dit : le site range et annonce, il ne fait pas semblant.

> Pour les autres chaînes (US, IN, RU…), seule une connexion sortant du pays
> concerné fonctionnerait — c'est-à-dire un VPN installé **sur l'appareil**, pas
> dans l'application.

## 🧪 Tests

```bash
npm test          # 27 vérifications du lecteur, aucune dépendance (Node 18+)
npm run test:py   # 99 tests Python (licences, TMDB, import Xtream), hors réseau
npm run stats     # chiffres mesurés sur data.json (chaînes, lisibles, CDN)
```

Les tests TMDB et Xtream remplacent le client HTTP par un faux : **aucune requête
réseau, aucun identifiant** n'est nécessaire pour les lancer.

`tests/play-rank.test.mjs` extrait les fonctions directement depuis `index.html`
(la page reste un fichier unique) et vérifie la règle « dire ce qui marche » :
`strictPlayable`, `playRank` (9 cas), `playBadge`, `localStats`, et surtout que
les chaînes écartées ne sont **jamais** supprimées de `state.channels` et que le
rangement survit aux tris nom / pays / guide / aléatoire.

## 🔌 Le proxy est actif par défaut (rien à configurer)

Le Worker Cloudflare du projet est **intégré au site** :
`https://yazzy-proxy.e69992235.workers.dev`. Il est utilisé automatiquement,
même sans rien saisir dans le panneau « Lecture directe » :

- l'interface ne demande donc **rien** : le champ de saisie est replié derrière un
  bouton discret « Configurer » (il ne sert qu'aux utilisateurs avancés qui
  veulent brancher leur propre Worker ou `server.py`) ;
- un proxy saisi dans ce réglage le **remplace** ;
- s'il ne répond pas, le lecteur bascule seul en lecture directe, sans blocage ;
- le bouton « Effacer » **rétablit le proxy du projet** (il ne coupe plus tout).

## 🩺 « Cette chaîne n'a aucun flux pour la lecture » — corrigé à la source

Le message ne venait pas du lecteur mais des **données** : une URL peut répondre
`200` et ne contenir aucune vidéo (page `.php` d'accueil, image, HTML « chaîne
hors ligne »). 54 chaînes n'avaient que ce genre d'URL, et ~41 autres avaient un
mélange dont tous les flux pouvaient être morts.

`build_data.py` contrôle désormais chaque flux avant publication :

1. **filtre statique** (gratuit) : `.php`, `.html`, `.jpg`, `.xml`… et les liens
   YouTube/Twitch/Dailymotion/Facebook sont écartés — sauf les `…/playlist.php?src=…m3u8`,
   qui servent bien un flux ;
2. **sonde réseau** (24 requêtes en parallèle, 6 s max) : le flux doit répondre un
   contenu qui ressemble à du direct (`#EXTM3U`, `MPD`, octets TS/MP4). Sont
   écartés : 404/410/5xx, page HTML, image, réponse vide, hôte injoignable.
   Un **403 est conservé** (source qui exige un Referer : le proxy s'en charge) ;
3. une chaîne perd ses flux morts ; s'il ne lui en reste aucun, **elle n'est plus
   publiée** — le site n'affiche donc plus de chaîne muette.

Garde-fou : le workflow tolère cette baisse volontaire de `data.json` mais refuse
un effondrement (< 6 000 chaînes → restauration depuis git) et signale toute
chaîne publiée sans flux.

## 🔻 Les chaînes uniquement en `http://` (1 491) sont en bas de la liste

1 491 chaînes n'ont **que** des flux `http://` : sur un site en `https`, le
navigateur bloque ce mélange, et le proxy ne les sauve qu'en partie. Elles ne sont
pas supprimées (elles restent lisibles via le proxy, et le catalogue doit rester
complet) mais elles sont **toujours triées en dernier**, quel que soit le tri
choisi (nom, pays, guide, aléatoire). Le tri reste alphabétique *à l'intérieur*
de chaque groupe. Les 637 chaînes qui ont au moins un flux `https` restent, elles,
dans le groupe du haut.

> ⚠️ Le proxy déjà déployé fonctionne tel quel pour le DASH. La transmission des
> `Range` ne sert qu'aux sources qui l'exigent : elle prend effet en recopiant
> `cloudflare-worker/worker.min.js` dans l'éditeur Cloudflare (facultatif).

## ⚠️ Remarques

- Aucun fichier vidéo n'est hébergé : les flux sont lus directement depuis leurs sources publiques.
- Certains flux peuvent être indisponibles, lents ou bloqués selon la région (géoblocage).
- La lecture utilise [HLS.js](https://github.com/video-dev/hls.js) et
  [dash.js](https://github.com/Dash-Industry-Forum/dash.js) **vendus localement**
  (`hls.min.js`, `dash.all.min.js`, aucune dépendance CDN) avec repli automatique
  sur le lecteur natif (Safari).
- **Firebase Hosting seul (Spark)** : le proxy `/stream/` n'existe pas ; le site le détecte
  et bascule en lecture directe, ou utilise le proxy externe configuré dans l'interface.
- **Firebase** est vendu localement (`firebase-app-compat.js` + `firebase-firestore-compat.js`) :
  le SDK est toujours disponible, il se connecte dès qu'une configuration est fournie dans
  le modal « Firebase » (sauvegardée dans `localStorage`). Sans configuration, mode local.
