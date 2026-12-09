#!/usr/bin/env bash
# Déploiement Yazzy TV sur Firebase Hosting + Cloud Functions.
# Utilisation :
#   ./deploy_firebase.sh login   # connexion au compte Firebase (interactive)
#   ./deploy_firebase.sh deploy  # déploiement (Hosting + fonctions)
#   ./deploy_firebase.sh        # équivaut à deploy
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

ACTION="${1:-deploy}"
case "$ACTION" in
  login)
    "$FIREBASE" login
    ;;
  deploy)
    echo "Déploiement sur le projet 'yazzy-tv'…"
    "$FIREBASE" deploy --only hosting,functions
    echo "✓ Plateforme déployée sur Firebase : https://yazzy-tv.web.app"
    ;;
  *)
    echo "Usage : $0 [login|deploy]"
    exit 1
    ;;
esac
