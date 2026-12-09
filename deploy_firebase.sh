#!/usr/bin/env bash
# Déploiement Yazzy TV sur Firebase Hosting (+ Cloud Functions si plan Blaze).
#
# Utilisation :
#   ./deploy_firebase.sh login   # connexion au compte Firebase (interactive)
#   ./deploy_firebase.sh         # déploiement Hosting SEUL — gratuit (plan Spark)
#   ./deploy_firebase.sh full    # Hosting + Functions (nécessite le plan Blaze)
#
# Pourquoi deux modes ?
#   Firebase Hosting est gratuit, mais les Cloud Functions (le proxy /stream/)
#   exigent le plan Blaze (carte bancaire, quota gratuit). Sur le plan Spark,
#   « firebase deploy » échoue en cherchant à activer cloudfunctions / cloudbuild /
#   artifactregistry. Le site reste 100 % fonctionnel sans proxy : il lit alors
#   les flux en direct, ou via un proxy externe (server.py / Docker) configurable
#   dans l'interface.
set -euo pipefail
cd "$(dirname "$0")"

# La CLI configstore échoue si ~/.config est un fichier : on redirige XDG
export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-/home/user/.fbconfig}"
mkdir -p "$XDG_CONFIG_HOME/configstore"

FIREBASE="./node_modules/.bin/firebase"
if [ ! -x "$FIREBASE" ]; then
  echo "Installation de firebase-tools…"
  npm install firebase-tools >/dev/null
fi

ACTION="${1:-hosting}"
case "$ACTION" in
  login)
    "$FIREBASE" login
    ;;
  hosting|deploy)
    echo "Déploiement Hosting sur le projet 'yazzy-tv' (gratuit, sans Blaze)…"
    "$FIREBASE" deploy --only hosting
    echo "✓ Site déployé : https://yazzy-tv.web.app"
    echo "  Les flux sont lus en direct ; pour activer le proxy /stream/ :"
    echo "    - soit passer au plan Blaze puis ./deploy_firebase.sh full"
    echo "    - soit lancer « python3 server.py 8000 » (ou docker compose up) et"
    echo "      coller son adresse dans le panneau « Lecture directe » du site."
    ;;
  full)
    echo "Déploiement Hosting + Functions sur le projet 'yazzy-tv' (nécessite le plan Blaze)…"
    "$FIREBASE" deploy --only hosting,functions
    echo "✓ Plateforme déployée sur Firebase : https://yazzy-tv.web.app"
    ;;
  *)
    echo "Usage : $0 [login|hosting|full]"
    exit 1
    ;;
esac
