# 🌩️ Proxy Yazzy TV sur Cloudflare Workers (gratuit, sans terminal)

Sans proxy, le navigateur **refuse** la plupart des flux TV (CORS) : c'est pour ça
qu'aucune chaîne ne démarrait. Ce Worker joue le même rôle que `server.py`, mais
il est hébergé en **https** chez Cloudflare — donc utilisable depuis ton site
Firebase.

> ⚠️ Ce dossier `cloudflare-worker/` est un projet **séparé**. Il ne faut **pas**
> l'utiliser comme racine du dépôt : la racine, c'est le site Yazzy TV lui-même.

---

## Option A — Par GitHub (écran « Create an application », recommandé)

C'est ce que Cloudflare te propose : il déploie depuis un dépôt GitHub.

### A.1 — Rendre le Worker déployable depuis la racine du dépôt

Dans le dépôt `youngmoney2001/yazzy-tv`, crée à la racine un fichier
**`wrangler.toml`** contenant exactement :

```toml
name = "yazzy-proxy"
main = "cloudflare-worker/worker.js"
compatibility_date = "2026-12-01"
```

Puis commit sur `main` (bouton *Add file → Create new file* sur GitHub suffit).

> Pourquoi à la racine ? Cloudflare déploie la **racine** du dépôt. Ce fichier lui
> dit simplement où se trouve le code du proxy.

### A.2 — Dans Cloudflare

1. **Workers & Pages** → **Create application**
2. Choisis **GitHub** (ou *Import a repository* / *Connect to Git*)
3. Autorise Cloudflare à voir le dépôt `yazzy-tv` (GitHub → Settings →
   Applications → Cloudflare → Configure → *Only select repositories*)
4. Sélectionne `youngmoney2001/yazzy-tv`
5. Réglages de build : **laisse tout par défaut** (le `wrangler.toml` fait le travail)
   - si un champ « Deploy command » est demandé : `npx wrangler deploy`
   - si un champ « Root directory » est demandé : laisse **vide**
6. **Deploy** → attends ~1 min
7. Copie l'URL affichée : `https://yazzy-proxy.<ton-compte>.workers.dev`

---

## Option B — Sans GitHub (éditeur du dashboard)

1. **Workers & Pages** → **Create application** → tout en bas, choisis
   **Create Worker** (ou *Start with Hello World*) — selon l'interface :
   *Hello World* / *Worker only* / *Template: Hello World*
2. Donne-lui un nom : `yazzy-proxy` → **Deploy**
3. **Edit code** → **efface tout** → colle le contenu de
   [`worker.min.js`](./worker.min.js) → **Deploy**
4. Copie l'URL `https://yazzy-proxy.<ton-compte>.workers.dev`

---

## Vérifier que ça marche

Ouvre dans ton navigateur :

```
https://yazzy-proxy.TON-COMPTE.workers.dev/stream/__health
```

Tu dois voir exactement **`yazzy-proxy: ok`**.

## Brancher le site

1. Ouvre le site Yazzy TV → panneau **« Lecture directe »** en haut
2. Colle l'URL du Worker → **Enregistrer**
3. La pastille passe au 🟢 → ouvre une chaîne : ça démarre

## Bon à savoir

- **Gratuit** : 100 000 requêtes/jour. Un direct ≈ 1 requête toutes les 4 s et par
  téléspectateur → très large pour un usage personnel.
- Si tu manques de volume, crée un 2ᵉ Worker et colle les adresses **une par
  ligne** dans le panneau : le site teste toutes et prend la première qui répond.
- Le Worker ne stocke rien, ne journalise rien : il relaie la requête avec les
  bons en-têtes et ajoute CORS.
- `worker.js` = version commentée (modifiable) · `worker.min.js` = version compacte
  (à coller) · `wrangler.toml` du dossier = pour un déploiement en projet séparé.
