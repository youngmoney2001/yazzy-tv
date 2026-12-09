#!/usr/bin/env python3
"""
Yazzy TV — Dépôt 5 : Europeana (cinéma & archives audiovisuelles européennes).

Europeana agrège des milliers d'archives (EUscreen, Open Beelden, cinémathèques…).
Métadonnées CC0, médias soumis au droit de chaque item : on ne garde que
reusability=open + media=true + TYPE:VIDEO (donc jouable et réutilisable).

Clé API : gratuite, compte Europeana → « Manage API keys » → Personal API key
(instantanée). Fournir la clé par variable d'environnement :

    export EUROPEANA_API_KEY=xxxxx
    python3 build_europeana.py

Sans clé, le script s'arrête proprement et n'écrit rien (aucune régression).
Génère europeana.json (même format que loc.json / commons.json).

Documentation :
- https://europeana.atlassian.net/wiki/spaces/EF/pages/2385739812/Search+API+Documentation
- https://europeana.atlassian.net/wiki/spaces/EF/pages/2462351393/Accessing+the+APIs
"""
import json
import os
import re
import html
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

UA = "YazzyTV/1.0 (portail culturel ; contact : admin@yazzy.tv)"
API = "https://api.europeana.eu/record/v2/search.json"
TIMEOUT = 45
KEY = os.environ.get("EUROPEANA_API_KEY", "").strip()

# Requêtes thématiques : cinéma européen, actualités filmées, animation, documentaire
QUERIES = [
    "cinema", "silent film", "newsreel", "documentary film",
    "animation film", "travelogue", "actualités", "film muet",
    "Wochenschau", "cinegiornale", "noticiario",
]


def fetch_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json", "X-Api-Key": KEY})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def clean(value):
    if not value:
        return ""
    if isinstance(value, list):
        value = value[0] if value else ""
    value = re.sub(r"<[^>]+>", " ", str(value))
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def first(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def build():
    if not KEY:
        print("EUROPEANA_API_KEY absente : rien à faire (voir l'en-tête du script).")
        return []
    print("Europeana — vidéos open + playable (API Search v2)…")
    seen = set()
    out = []
    for q in QUERIES:
        params = {
            "query": q,
            "qf": ["TYPE:VIDEO", "MIME_TYPE:video/mp4"],
            "reusability": "open",
            "media": "true",
            "rows": "60",
            "profile": "standard",
        }
        url = API + "?" + urllib.parse.urlencode(params, doseq=True)
        try:
            data = fetch_json(url)
        except Exception as e:
            print(f"  ! requête « {q} » échouée : {e}")
            continue
        items = data.get("items") or []
        print(f"  « {q} » : {len(items)} résultats")
        for it in items:
            eid = it.get("id")
            if not eid or eid in seen:
                continue
            seen.add(eid)
            media = first(it.get("edmIsShownBy")) or first(it.get("edmHasView"))
            if not isinstance(media, str) or not media.startswith("http"):
                continue
            media = media.replace("http://", "https://", 1)
            if not media.lower().split("?")[0].endswith((".mp4", ".webm", ".m3u8")):
                continue
            title = clean(first(it.get("title")))[:120]
            if not title:
                continue
            out.append({
                "id": "eu-" + re.sub(r"[^a-zA-Z0-9]+", "-", eid)[-60:],
                "title": title,
                "year": None,
                "description": clean(first(it.get("dcDescription")))[:200],
                "poster": first(it.get("edmPreview")) if isinstance(first(it.get("edmPreview")), str) else None,
                "url": media,
                "playable": True,
                "license": clean(first(it.get("rights"))) or "open (Europeana)",
                "source": "Europeana (archives européennes, droits ouverts)",
            })
            print(f"  ✓ {title[:55]}")
        time.sleep(0.4)

    data = {
        "generated": "europeana",
        "note": "Vidéos européennes réutilisables (reusability=open) et jouables",
        "movies": out,
        "updated": int(datetime.now(timezone.utc).timestamp()),
    }
    with open("europeana.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"\n✅ {len(out)} vidéos Europeana → europeana.json")
    return out


if __name__ == "__main__":
    build()
