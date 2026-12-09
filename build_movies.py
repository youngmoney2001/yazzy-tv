#!/usr/bin/env python3
"""
Yazzy TV — Catalogue de films 100 % gratuits (domaine public) depuis Internet Archive.

- Recherche des longs-métrages sur archive.org (public domain, libres de droits)
- Filtre : durée > 45 min, flux mp4 jouable, désamorçage des doublons
- Génère movies.json : id, titre, année, durée, description, poster, videoUrl, source

Lancer :  python3 build_movies.py
"""
import json
import re
import urllib.request
import urllib.parse
from datetime import datetime, timezone

UA = "YazzyTV/1.0"
ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
ARCHIVE_META = "https://archive.org/metadata/"


def clean_desc(value):
    if not value:
        return ""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    value = re.sub(r"<[^>]+>", " ", str(value))
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.load(r)


def search_movies(rows=45):
    """Recherche exhaustive : collections + genres + décennies (dépôts gratuits)."""
    ids = []
    seen = set()
    # Collections Internet Archive (dépôts gratuits de films)
    collections = [
        "opensource_movies", "feature_films", "silent_films", "movies",
    ]
    # Genres (sujets) pour élargir le catalogue
    genres = [
        "sci-fi", "science fiction", "western", "noir", "horror", "comedy",
        "documentary", "romance", "war", "mystery", "adventure", "fantasy",
        "animation", "drama", "thriller",
    ]
    # Décennies
    decades = [
        "[1920 TO 1935]", "[1936 TO 1950]", "[1951 TO 1965]",
        "[1966 TO 1980]", "[1981 TO 2000]",
    ]

    def add_docs(d):
        for x in d.get("response", {}).get("docs", []):
            iid = x.get("identifier")
            if iid and iid not in seen:
                seen.add(iid)
                ids.append(iid)

    # 1) Collections
    for coll in collections:
        q = f"mediatype:movies AND collection:{coll}"
        url = (f"{ARCHIVE_SEARCH}?q={urllib.parse.quote(q)}&fl%5B%5D=identifier"
               f"&fl%5B%5D=title&fl%5B%5D=year&sort%5B%5D=downloads+desc&rows={rows}&output=json")
        try:
            add_docs(fetch_json(url))
        except Exception as e:
            print(f"  ! collection {coll} échouée ({e})")

    # 2) Genres (avec contrainte téléchargements pour garder les populaires)
    for g in genres:
        q = f"mediatype:movies AND subject:{g} AND year:[1920 TO 2000] AND downloads:[50 TO *]"
        url = (f"{ARCHIVE_SEARCH}?q={urllib.parse.quote(q)}&fl%5B%5D=identifier"
               f"&fl%5B%5D=title&fl%5B%5D=year&sort%5B%5D=downloads+desc&rows={rows}&output=json")
        try:
            add_docs(fetch_json(url))
        except Exception as e:
            print(f"  ! genre {g} échoué ({e})")

    # 3) Décennies (thématique générale)
    for dc in decades:
        q = f"mediatype:movies AND year:{dc} AND downloads:[200 TO *]"
        url = (f"{ARCHIVE_SEARCH}?q={urllib.parse.quote(q)}&fl%5B%5D=identifier"
               f"&fl%5B%5D=title&fl%5B%5D=year&sort%5B%5D=downloads+desc&rows={rows}&output=json")
        try:
            add_docs(fetch_json(url))
        except Exception as e:
            print(f"  ! décennie {dc} échouée ({e})")

    print(f"  {len(ids)} candidats uniques récoltés")
    return ids


def get_movie(iid):
    """Récupère les métadonnées + flux vidéo d'un item archive.org."""
    try:
        d = fetch_json(ARCHIVE_META + iid)
    except Exception:
        return None
    md = d.get("metadata", {})
    title = (md.get("title") or iid).strip()
    year = md.get("year")
    desc = clean_desc(md.get("description", ""))[:180]

    # Trouver un flux vidéo mp4/h264
    video = None
    for f in d.get("files", []):
        fmt = (f.get("format") or "").lower()
        name = f.get("name", "")
        if name.lower().endswith((".mp4", ".m4v")) and fmt in ("h.264", "mp4", "mpeg4"):
            video = f.get("name")
            break
    if not video:
        return None

    # Durée (secondes)
    length = None
    for f in d.get("files", []):
        if f.get("name") == video:
            try:
                length = float(f.get("length"))
            except (TypeError, ValueError):
                length = None
            break
    if length is None or length < 45 * 60:  # long-métrage > 45 min
        return None

    poster = f"https://archive.org/services/img/{iid}"
    video_url = f"https://archive.org/download/{iid}/{video}"
    return {
        "id": iid,
        "title": title,
        "year": year or "",
        "duration": round(length / 60),  # minutes
        "description": desc,
        "poster": poster,
        "videoUrl": video_url,
        "source": "archive.org (public domain)",
    }


def main():
    print("Recherche de films 100 % gratuits sur Internet Archive...")
    ids = search_movies()
    print(f"  {len(ids)} candidats")

    movies = []
    seen_titles = set()
    for iid in ids:
        m = get_movie(iid)
        if not m:
            continue
        if m["title"].lower() in seen_titles:
            continue
        seen_titles.add(m["title"].lower())
        movies.append(m)
        if len(movies) >= 120:
            break
        if len(movies) % 15 == 0:
            print(f"  ... {len(movies)} films collectés")

    data = {
        "generated": "archive.org",
        "note": "Films du domaine public, 100 % gratuits et libres de droits",
        "movies": movies,
        "updated": int(datetime.now(timezone.utc).timestamp()),
    }
    with open("movies.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"\n✅ {len(movies)} longs-métrages gratuits → movies.json")


if __name__ == "__main__":
    main()
