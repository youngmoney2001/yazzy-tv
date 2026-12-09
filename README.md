# 📺 Yazzy TV — Portail TV gratuit

Un portail web style « Netflix gratuit » qui donne accès à **plus de 10 000 chaînes de télévision
publiques du monde entier** en direct, directement dans le navigateur. Aucune inscription,
aucun abonnement. **Chaîne à la une**, **guide des programmes** et **mode TV plein écran** inclus.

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

> **Serveur obligatoire** (`server.py`) : il sert les fichiers statiques **et agit comme proxy
> de flux** (`/stream/<URL>`). Les chaînes TV étant hébergées sur des serveurs externes
> qui bloquent souvent les requêtes navigateur (CORS / User-Agent), le proxy récupère les
> flux avec un UA navigateur et les renvoie en même origine. Sans ce proxy, **aucune chaîne
> ne se lance**.

## 📡 Proxy de flux

- `/stream/<URL encodée>` → récupère la source distante et sert le contenu avec
  `Access-Control-Allow-Origin: *`
- Tous les flux passent par ce proxy dans l'interface (même pour Safari et les flux directs)
- Si un flux échoue, le lecteur tente automatiquement le flux suivant (3 par chaîne)

## ✨ Fonctionnalités

- **Recherche** instantanée par nom de chaîne
- **Filtres** par catégorie (News, Sport, Musique, Films, Enfants…) et par pays (181 pays)
- **Favoris** sauvegardés dans le navigateur (localStorage)
- **Chaîne surprise** et **chaîne à la une** (Yazzy TV)
- **À la une — Programmes chauds** : matchs de football (Champions League, Ligue 1,
  Premier League…), films, programmes kids et infos, classés par catégorie avec des
  onglets (Tout / Sport / Films / Kids / Infos), visibles dès l'entrée du site
- **Matchs à la une — Affiches** : affiches « TeamA vs TeamB » avec logos, compétition
  et badge En direct/À …, issues du guide AGENCE-BUZZLE (713 matchs, incl. Ligue des
  Champions et PSG vs Aston Villa sur Canal+)
- **Bibliothèque « tout 100 % gratuit »** : films, séries, **animés**, **mangas**,
  **podcasts** et **musique**, avec **onglets** et **moteur de recherche unifié** sur
  toute la bibliothèque. Sources **100 % gratuites** (pas d'abonnement API payant) :
  - **Internet Archive** → films, séries, musique (domaine public, **jouables**)
  - **Wikimedia Commons** → films, courts-métrages (domaine public, **jouables**)
  - **AniList + Jikan + Kitsu** → animés & mangas (**3 bases gratuites**, recoupées
    et dédupliquées par titre, données libres sans clé)
  - **iTunes Search API** → podcasts (RSS gratuits, **jouables**)
- **Session de streaming Firebase** : créez une session de visionnage, partagez le code,
  regardez un film/un podcast en même temps avec présence en temps réel (Firebase
  Firestore). Sans Firebase, mode local (navigateur uniquement)
- **Matchs 100 % gratuits** : affiches de matchs issues de **AGENCE-BUZZLE** (713 matchs,
  Ligue des Champions, PSG vs Aston Villa sur Canal+) et **TheSportsDB** (toutes ligues,
  scores, logos — API gratuite)
- **Guide des programmes (EPG)** : guides multiples (broadcastatlas + epg.kanya.io +
  AGENCE-BUZZLE) couvrant 750+ chaînes, affichage du programme en cours sur chaque carte
  et panneau complet dans le lecteur
- **Mode TV** : lecteur en **plein écran** avec HUD de zapping
- **Zapping** entre les chaînes depuis le lecteur
- **Flux de secours** : si un lien ne répond pas, le lecteur essaie automatiquement le suivant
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
python3 build_content.py   # bibliothèque complète : films, séries, animés, mangas, podcasts, musique + matchs (content.json)
```

- `build_data.py` régénère `data.json`, `epg.json`, `hot.json` et `matchs.json`.
- `build_movies.py` récupère les longs-métrages **domaine public** d'Internet Archive
  (collections + genres + décennies).
- `build_commons.py` récupère les films/courts-métrages **domaine public** de **Wikimedia Commons** (2e dépôt).
- `build_content.py` assemble la bibliothèque complète **100 % gratuite** :
  - **Internet Archive** → films, séries, musique (jouables)
  - **Wikimedia Commons** → films, courts-métrages (jouables)
  - **AniList + Jikan + Kitsu** → animés, mangas (3 bases gratuites, recoupées)
  - **iTunes Search API** → podcasts (RSS gratuits, jouables)
  - **TheSportsDB** → matchs toutes ligues (API gratuite, clé publique)

## 🌐 Publier le portail gratuitement

Le site est 100 % statique (`index.html`, `data.json`, `epg.json`, `hot.json`, dossier `fa/`) :
il peut être hébergé gratuitement sur :

- **GitHub Pages** : pousser le dossier dans un dépôt, activer Pages dans les réglages
- **Netlify** : glisser-déposer le dossier sur [app.netlify.com/drop](https://app.netlify.com/drop)
- **Vercel** : `npx vercel` dans le dossier

## ⚠️ Remarques

- Aucun fichier vidéo n'est hébergé : les flux sont lus directement depuis leurs sources publiques.
- Certains flux peuvent être indisponibles, lents ou bloqués selon la région (géoblocage).
- La lecture utilise [HLS.js](https://github.com/video-dev/hls.js) **vendu localement**
  (`hls.min.js`, pas de dépendance CDN) avec repli
  automatique sur le lecteur natif (Safari).
- **Firebase** est vendu localement (`firebase-app-compat.js` + `firebase-firestore-compat.js`) :
  le SDK est toujours disponible, il se connecte dès qu'une configuration est fournie dans
  le modal « Firebase » (sauvegardée dans `localStorage`). Sans configuration, mode local.
