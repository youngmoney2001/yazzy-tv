# Yazzy TV — Porteur web « Netflix gratuit »
# Serveur statique + proxy de flux + bibliothèque 100 % gratuite.

FROM python:3.12-slim

WORKDIR /app

# Fichiers du projet (statique, proxy, données, SDK vendorés)
COPY . .

EXPOSE 8000

# Le serveur sert les fichiers statiques et proxie les flux TV
# (bind 0.0.0.0 pour être accessible depuis l'extérieur du container).
CMD ["python3", "server.py", "8000"]
