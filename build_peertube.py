#!/usr/bin/env python3
"""
Yazzy TV — Films/documentaires 100 % GRATUITS depuis PeerTube (3e dépôt).

PeerTube est un dépôt vidéo décentralisé et libre (sans abonnement API payant).
Instance utilisée : peertube.fr (API publique, URLs directes .mp4 streamables).

- Recherche via /api/v1/search/videos
- Détails + fichier direct via /api/v1/videos/{id} (files[].fileUrl, .mp4)
- Filtre : vidéos avec fichiers mp4, thumb constructible
- Génère peertube.json

Lancer :  python3 build_peertube.py
"""
import json
import re
import html
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
INSTANCE = "https://peertube.fr"
TIMEOUT = 30


def fetch_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json",
        "Referer": "https://yazzy.tv/"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def clean(value):
    if not value:
        return ""
    value = re.sub(r"<[^>]+>", "", str(value))
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def pick_file(v):
    """Prend la meilleure résolution mp4/webm parmi les fichiers."""
    candidates = []
    for f in v.get("files", []):
        url = f.get("fileUrl", "")
        if not url:
            continue
        # mp4/webm directs (static)
        if url.lower().endswith((".mp4", ".webm", ".m4v")):
            # préférer le 720p/480p (ni trop petit, ni trop gros)
            m = re.search(r"-(\d{3,4})\.(?:mp4|webm)", url)
            res = int(m.group(1)) if m else 0
            size = f.get("fileSize") or 0
            try:
                size = int(size)
            except (TypeError, ValueError):
                size = 0
            candidates.append((res, size, url))
    if not candidates:
        return None
    # Préférer 720p, sinon la plus haute résolution
    candidates.sort(key=lambda c: (abs(c[0] - 720), -c[0]), reverse=False)
    candidates.sort(key=lambda c: abs(c[0] - 720))
    return candidates[0][2]


def thumb_url(v):
    path = v.get("thumbnailPath")
    if path:
        if path.startswith("http"):
            return path
        return INSTANCE + path
    return None


def search(term, count=20):
    url = (f"{INSTANCE}/api/v1/search/videos?search={urllib.parse.quote(term)}"
           f"&count={count}&sort=createdAt")
    return fetch_json(url).get("data", [])


def main():
    print("Recherche de films 100 % gratuits sur PeerTube…")
    terms = [
        "documentary", "classic film", "movie", "animation",
        "short film", "historical", "educational film", "cinema",
    ]
    seen = set()
    out = []
    for term in terms:
        try:
            vids = search(term, 20)
        except Exception as e:
            print(f"  ! recherche {term} échouée ({e})")
            continue
        for v in vids:
            vid_id = v.get("id")
            if vid_id in seen:
                continue
            seen.add(vid_id)
            try:
                detail = fetch_json(f"{INSTANCE}/api/v1/videos/{vid_id}")
            except Exception:
                continue
            file_url = pick_file(detail)
            if not file_url:
                continue
            # PeerTube: 1 BY, 2 BY-SA, 3 BY-ND, 7 domaine public.
            # Les licences NC (4, 5, 6) ne sont pas retenues.
            licence = detail.get("licence")
            if isinstance(licence, dict):
                licence = licence.get("id")
            try:
                licence = int(licence)
            except (TypeError, ValueError):
                continue
            if licence not in (1, 2, 3, 7):
                continue
            title = clean(detail.get("name", v.get("name", "")).strip())
            if len(title) < 6:
                continue
            out.append({
                "id": f"pt-{vid_id}",
                "title": title,
                "year": None,
                "duration": detail.get("duration"),
                "description": clean(detail.get("description", ""))[:200],
                "poster": thumb_url(detail),
                "url": file_url,
                "playable": True,
                "license": {1: "CC BY", 2: "CC BY-SA", 3: "CC BY-ND", 7: "Domaine public"}[licence],
                "source": "PeerTube (licence ouverte vérifiée)",
            })
            print(f"  ✓ {title[:50]}")
        time.sleep(0.6)

    data = {
        "generated": "peertube.fr",
        "note": "Films et documentaires libres depuis un dépôt PeerTube, 100 % gratuits",
        "movies": out,
        "updated": int(datetime.now(timezone.utc).timestamp()),
    }
    with open("peertube.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"\n✅ {len(out)} films/documentaires → peertube.json")


if __name__ == "__main__":
    main()
