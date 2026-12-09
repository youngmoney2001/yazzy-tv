#!/usr/bin/env python3
"""
Yazzy TV — Films/courts-métrages 100 % GRATUITS depuis Wikimedia Commons (2e dépôt).

Wikimedia Commons héberge des œuvres du domaine public / libres de droits avec
URLs directes streamables (upload.wikimedia.org, mime video/*).

- Recherche de fichiers vidéo via l'API Commons (action=query&list=search, namespace 6)
- Récupération de l'URL directe + métadonnées (imageinfo)
- Filtre : fichiers vidéo (webm/ogg/mp4), domaine public
- Génère commons.json

Lancer :  python3 build_commons.py
"""
import json
import re
import html
import urllib.request
import urllib.parse
from datetime import datetime, timezone

UA = "YazzyTV/1.0 (portail éducatif ; contact : admin@yazzy.tv)"
API = "https://commons.wikimedia.org/w/api.php"
TIMEOUT = 30


def fetch_json(url, accept="application/json"):
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def clean(value):
    if not value:
        return ""
    value = re.sub(r"<[^>]+>", "", str(value))
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def search_files(term, limit=15):
    """Recherche des pages Fichier (namespace 6) contenant des vidéos."""
    url = (f"{API}?action=query&list=search&srsearch={urllib.parse.quote(term)}"
           f"&srnamespace=6&srlimit={limit}&format=json")
    d = fetch_json(url)
    return [r["title"] for r in d.get("query", {}).get("search", [])]


def file_info(title):
    """Récupère l'URL directe + métadonnées d'un fichier Commons."""
    url = (f"{API}?action=query&titles={urllib.parse.quote(title)}"
           f"&prop=imageinfo&iiprop=url|mime|metadata|extmetadata&format=json")
    d = fetch_json(url)
    for p in d.get("query", {}).get("pages", {}).values():
        ii = p.get("imageinfo", [{}])[0]
        mime = ii.get("mime", "")
        if not mime.startswith("video/"):
            return None
        direct = ii.get("url", "")
        if not direct or "upload.wikimedia.org" not in direct:
            return None
        em = ii.get("extmetadata", {})
        desc = clean(em.get("ImageDescription", {}).get("value", ""))
        lic = clean(em.get("LicenseShortName", {}).get("value", ""))
        license_url = clean(em.get("LicenseUrl", {}).get("value", "")).lower()
        allowed = ("creativecommons.org/publicdomain/zero/1.0",
                   "creativecommons.org/publicdomain/mark/1.0",
                   "creativecommons.org/licenses/by/",
                   "creativecommons.org/licenses/by-sa/",
                   "creativecommons.org/licenses/by-nd/")
        if not any(marker in license_url for marker in allowed):
            return None
        title_clean = clean(re.sub(r"^File:", "", title)).rsplit(".", 1)[0]
        return {
            "id": title.replace(" ", "_"),
            "title": title_clean,
            "description": desc[:200],
            "license": lic,\n            "licenseUrl": license_url,
            "poster": None,
            "url": direct,
            "playable": True,
            "source": "Wikimedia Commons (licence ouverte vérifiée)",
        }
    return None


def main():
    print("Recherche de films 100 % gratuits sur Wikimedia Commons…")
    terms = [
        "public domain film", "silent film", "public domain movie",
        "short film animation", "public domain animation",
        "classic film", "documentary film public domain",
    ]
    seen = set()
    out = []
    for term in terms:
        for title in search_files(term, 15):
            if title in seen:
                continue
            seen.add(title)
            try:
                item = file_info(title)
            except Exception as e:
                print(f"  ! {title} : {e}")
                continue
            if item:
                out.append(item)
                print(f"  ✓ {item['title'][:45]} [{item['license']}]")
        time.sleep(0.6)

    data = {
        "generated": "wikimedia_commons",
        "note": "Films et courts-métrages du domaine public, 100 % gratuits",
        "movies": out,
        "updated": int(datetime.now(timezone.utc).timestamp()),
    }
    with open("commons.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"\n✅ {len(out)} films/courts-métrages → commons.json")


import time  # noqa: E402

if __name__ == "__main__":
    main()
