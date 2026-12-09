#!/usr/bin/env python3
"""
Yazzy TV — Enrichissement MASSIFT du catalogue (toutes catégories).

Règle : aucun contenu bloqué — tout ce qui est récupéré est ajouté (dédup par titre),
présenté par catégorie. Sources 100 % gratuites : Internet Archive, PeerTube,
iTunes Podcasts, AniList.

Étend : series, films, anime, podcasts, musique. Préserve les titres existants.
"""
import json, re, sys, urllib.request, urllib.parse, time

UA = "YazzyTV/1.0"
ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
ARCHIVE_META = "https://archive.org/metadata/"
ITUNES = "https://itunes.apple.com/search"
PEERTUBE = "https://peertube.fr/api/v1/search/videos"
ANILIST = "https://graphql.anilist.co"


def fetch_json(url, accept="application/json", retries=2, delay=1.2):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.load(r)
        except Exception:
            if attempt == retries - 1:
                return None
            time.sleep(delay)
    return None


def clean_desc(value):
    if not value:
        return ""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    value = re.sub(r"<[^>]+>", " ", str(value))
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def archive_search(q, rows=100):
    url = (f"{ARCHIVE_SEARCH}?q={urllib.parse.quote(q)}&fl[]=identifier&fl[]=title"
           f"&fl[]=year&fl[]=description&fl[]=mediatype&rows={rows}&output=json")
    d = fetch_json(url)
    return d.get("response", {}).get("docs", []) if d else []


def archive_item(identifier):
    d = fetch_json(f"{ARCHIVE_META}{identifier}")
    if not d:
        return None
    meta = d.get("metadata", {})
    files = d.get("files", [])
    video = None
    for f in files:
        fn = f.get("name", "")
        if f.get("format") in ("MPEG4", "h.264", "512Kb MPEG4", "VBR MPEG4") and \
           (fn.endswith(".mp4") or fn.endswith(".ogv")):
            video = f.get("name")
            break
    if not video:
        for f in files:
            fn = f.get("name", "")
            if fn.endswith(".mp4"):
                video = fn
                break
    if not video:
        return None
    return {
        "title": meta.get("title") or identifier,
        "description": clean_desc(meta.get("description")),
        "year": int(meta.get("year") or 0),
        "duration": meta.get("duration") or "",
        "poster": f"https://archive.org/services/img/{identifier}",
        "url": f"https://archive.org/download/{identifier}/{video}",
        "source": "Internet Archive (domaine public)",
        "playable": True,
    }


def add_unique(items, new_items, seen):
    added = 0
    for m in new_items:
        if not m or not m.get("title"):
            continue
        key = norm(m["title"])
        if key in seen:
            continue
        seen.add(key)
        items.append(m)
        added += 1
    return added


# ---------------- SÉRIES ----------------
def enrich_series(existing, seen):
    items = list(existing)
    queries = [
        'collection:opensource_movies AND subject:television',
        'subject:television AND mediatype:movies',
        'subject:"tv series"',
        'collection:classic_tv',
        'subject:television AND collection:movies',
    ]
    ids = []
    for q in queries:
        docs = archive_search(q, 80)
        for d in docs:
            iid = d.get("identifier")
            if iid and iid not in ids:
                ids.append(iid)
        time.sleep(0.8)
    new = 0
    for iid in ids:
        entry = archive_item(iid)
        if entry:
            entry["source"] = "Internet Archive (domaine public)"
            new += add_unique(items, [entry], seen)
        time.sleep(0.3)
    print(f"  séries: +{new} (recherchés {len(ids)})")
    return items


# ---------------- FILMS ----------------
def enrich_films(existing, seen):
    items = list(existing)
    collections = [
        "opensource_movies", "feature_films", "silent_films", "movies",
        "animation", "sci_fi", "horror", "westerns", "classic_films",
        "scifi", "documentary",
    ]
    genres = ["sci-fi", "western", "noir", "horror", "comedy", "documentary",
              "romance", "war", "mystery", "adventure", "fantasy", "animation",
              "drama", "thriller", "mystery", "comedy"]
    ids = []
    for c in collections:
        for d in archive_search(f"collection:{c}", 60):
            iid = d.get("identifier")
            if iid and iid not in ids:
                ids.append(iid)
        time.sleep(0.6)
    for g in genres[:8]:
        for d in archive_search(f"subject:{g}", 40):
            iid = d.get("identifier")
            if iid and iid not in ids:
                ids.append(iid)
        time.sleep(0.6)
    new = 0
    for iid in ids:
        entry = archive_item(iid)
        if entry and entry.get("year"):
            entry["source"] = "Internet Archive (domaine public)"
            new += add_unique(items, [entry], seen)
        time.sleep(0.25)
    # PeerTube (films/docs)
    for term in ["film", "movie", "documentary", "animation", "short film"]:
        d = fetch_json(f"{PEERTUBE}?search={urllib.parse.quote(term)}&count=40&sort=createdAt")
        if not d:
            continue
        for v in d.get("data", []):
            files = v.get("files", [])
            if not files:
                continue
            mp4 = next((f.get("fileUrl") for f in files
                        if f.get("fileType") == "video/mp4"), None)
            if not mp4:
                continue
            entry = {
                "title": v.get("name"),
                "description": clean_desc(v.get("description")),
                "year": (v.get("publishedAt") or "")[:4],
                "duration": str(v.get("duration") or ""),
                "poster": v.get("thumbnailPath") or "",
                "url": mp4,
                "source": "PeerTube (dépôt libre)",
                "playable": True,
            }
            new += add_unique(items, [entry], seen)
        time.sleep(0.6)
    print(f"  films: +{new} (recherchés {len(ids)} archive)")
    return items


# ---------------- ANIME (catalogue, enrichi) ----------------
def enrich_anime(existing, seen):
    items = list(existing)
    QUERY = """
    query ($page: Int, $perPage: Int) {
      Page(page: $page, perPage: $perPage) {
        media(type: ANIME, sort: POPULARITY_DESC) {
          id idMal
          title { romaji english native }
          coverImage { large }
          averageScore
          description
          format status
          episodes
          startDate { year }
          studios { nodes { name } }
        }
      }
    }
    """
    HEADERS = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA}
    fetched = []
    for page in (1, 2, 3):
        body = json.dumps({"query": QUERY, "variables": {"page": page, "perPage": 50}}).encode()
        req = urllib.request.Request(ANILIST, data=body, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode())
        except Exception:
            continue
        medias = data.get("data", {}).get("Page", {}).get("media", [])
        fetched.extend(medias)
        time.sleep(0.8)
    new = 0
    for m in fetched:
        t = m.get("title") or {}
        entry = {
            "title": t.get("romaji") or t.get("english") or t.get("native") or "Animé",
            "poster": (m.get("coverImage") or {}).get("large") or "",
            "description": clean_desc(m.get("description")),
            "year": (m.get("startDate") or {}).get("year") or 0,
            "format": m.get("format") or "",
            "status": m.get("status") or "",
            "episodes": m.get("episodes") or 0,
            "score": m.get("averageScore") or 0,
            "studio": ((m.get("studios") or {}).get("nodes") or [{}])[0].get("name", "") if m.get("studios") else "",
            "source": "AniList",
            "playable": False,
        }
        new += add_unique(items, [entry], seen)
    print(f"  animés: +{new} (recherchés {len(fetched)})")
    return items


# ---------------- PODCASTS ----------------
def enrich_podcasts(existing, seen):
    items = list(existing)
    terms = ["news", "comedy", "technology", "education", "truecrime",
             "history", "science", "business", "arts", "society",
             "music", "fiction", "sports", "health", "politics"]
    new = 0
    for term in terms:
        url = f"{ITUNES}?media=podcast&term={urllib.parse.quote(term)}&limit=50&country=fr"
        d = fetch_json(url)
        if not d:
            continue
        for r in d.get("results", []):
            if not r.get("trackName"):
                continue
            entry = {
                "title": r.get("trackName"),
                "description": clean_desc(r.get("description")),
                "author": r.get("artistName") or "",
                "year": "",
                "poster": r.get("artworkUrl100") or "",
                "url": r.get("trackViewUrl") or r.get("feedUrl") or "",
                "source": "Podcast (RSS gratuit)",
                "playable": True,
            }
            new += add_unique(items, [entry], seen)
        time.sleep(0.5)
    print(f"  podcasts: +{new}")
    return items


# ---------------- MUSIQUE ----------------
def enrich_music(existing, seen):
    items = list(existing)
    queries = [
        'collection:opensource_audio AND mediatype:audio',
        'mediatype:audio AND subject:music',
        'collection:etree AND mediatype:audio',
        'mediatype:audio AND subject:classical',
    ]
    ids = []
    for q in queries:
        for d in archive_search(q, 80):
            iid = d.get("identifier")
            if iid and iid not in ids:
                ids.append(idd := iid)
        time.sleep(0.8)
    new = 0
    for iid in ids:
        md = fetch_json(f"{ARCHIVE_META}{iid}")
        if not md:
            continue
        meta = md.get("metadata", {})
        mp3 = None
        for f in md.get("files", []):
            fn = f.get("name", "")
            if fn.endswith(".mp3") or f.get("format") == "VBR MP3":
                mp3 = fn
                break
        if not mp3:
            continue
        entry = {
            "title": meta.get("title") or iid,
            "description": clean_desc(meta.get("description")),
            "author": meta.get("creator") or meta.get("uploader") or "",
            "year": int(meta.get("year") or 0),
            "poster": f"https://archive.org/services/img/{iid}",
            "url": f"https://archive.org/download/{iid}/{mp3}",
            "source": "Internet Archive (musique libre)",
            "playable": True,
        }
        new += add_unique(items, [entry], seen)
        time.sleep(0.2)
    print(f"  musique: +{new} (recherchés {len(ids)})")
    return items


def main():
    content = json.load(open("content.json", encoding="utf-8"))
    total_before = sum(len(content.get(k, [])) for k in
                       ["films", "series", "anime", "manga", "podcasts", "musique"])
    print(f"Avant : {total_before} contenus")

    # Déduplication par titre global (cas per-catégorie + cross)
    def seen_for(cat):
        return {norm(m.get("title")) for m in content.get(cat, [])}

    content["series"] = enrich_series(content.get("series", []), seen_for("series"))
    content["films"] = enrich_films(content.get("films", []), seen_for("films"))
    content["anime"] = enrich_anime(content.get("anime", []), seen_for("anime"))
    content["podcasts"] = enrich_podcasts(content.get("podcasts", []), seen_for("podcasts"))
    content["musique"] = enrich_music(content.get("musique", []), seen_for("musique"))

    total_after = sum(len(content.get(k, [])) for k in
                      ["films", "series", "anime", "manga", "podcasts", "musique"])
    print(f"\nAprès : {total_after} contenus")
    for cat in ["films", "series", "anime", "manga", "podcasts", "musique"]:
        print(f"  {cat:10}: {len(content.get(cat, []))}")

    json.dump(content, open("content.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("\ncontent.json sauvegardé.")


if __name__ == "__main__":
    main()
