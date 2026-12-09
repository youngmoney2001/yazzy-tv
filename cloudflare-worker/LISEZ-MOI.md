# 🌩️ Proxy Yazzy TV sur Cloudflare Workers (gratuit, 5 minutes, sans terminal)

Sans proxy, le navigateur **refuse** la plupart des flux TV (CORS) : c'est pour ça
qu'aucune chaîne ne démarrait. Ce Worker joue le même rôle que `server.py`, mais
il est hébergé en **https** chez Cloudflare — donc utilisable depuis ton site
Firebase.

## Installation

1. Va sur **https://dash.cloudflare.com** et crée un compte gratuit (e-mail + mot de passe, pas de carte).
2. Menu de gauche → **Workers & Pages** → bouton **Create** → **Worker**.
3. Donne-lui un nom, par exemple `yazzy-proxy`, puis **Deploy**.
4. Clique sur **Edit code** et **remplace tout** le contenu par le fichier
   [`worker.min.js`](./worker.min.js) (copie tout, colle tout).
5. **Deploy** (en haut à droite).
6. Copie l'adresse affichée, du type `https://yazzy-proxy.TON-COMPTE.workers.dev`.
7. Ouvre le site Yazzy TV → panneau **« Lecture directe »** en haut → colle cette
   adresse → **Enregistrer**. La pastille doit passer au 🟢.
8. Ouvre une chaîne : ça doit démarrer.

## Vérifier que ça marche

Ouvre dans ton navigateur :

```
https://TON-WORKER.workers.dev/stream/__health
```

Tu dois voir exactement :

```
yazzy-proxy: ok
```

## Bon à savoir

- **Gratuit** : 100 000 requêtes/jour. Un direct consomme ~1 requête par segment
  (≈ 1 toutes les 4 s par téléspectateur). Pour un usage personnel : largement assez.
- Si tu regardes beaucoup, tu peux créer **plusieurs Workers** et coller les
  adresses **une par ligne** dans le panneau du site : il teste toutes les adresses
  et utilise la première qui répond.
- Le Worker ne stocke rien, ne journalise rien, ne retransmet rien : il relaie la
  requête avec les bons en-têtes et ajoute CORS.
- `worker.js` est la version commentée (pour comprendre / modifier),
  `worker.min.js` la version compacte (à coller).
