#!/usr/bin/env python3
"""
Yazzy TV — Générateur de la bibliothèque 100 % GRATUITE.

Sources (toutes sans abonnement API payant) :
  - Internet Archive  → films, séries, musique (domaine public, jouables)
  - AniList (GraphQL) → animés, mangas (clé GRATUITE, CORS *)
  - Jikan (API proxy AniList) → animés, mangas (fallback AniList, même base)
  - Kitsu (API)       → animés, mangas (recroûtement 3e source)
  - iTunes Search API → podcasts (RSS gratuits)
  - TheSportsDB       → matchs toutes ligues (clé publique GRATUITE 123)

Sortie : content.json (films, series, anime, manga, podcasts, musique, matchs_sportsdb)
"""
import json
import re
import time
import html
import urllib.request
import urllib.parse

UA = "YazzyTV/1.0"
OUT = "content.json"
TIMEOUT = 30


def fetch_json(url, accept="application/json", retries=2, delay=1.5):
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": accept,
                    "Referer": "https://yazzy.tv/",
                },
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            if i < retries:
                time.sleep(delay)
            else:
                print(f"  ! échec {url[:70]}... ({e})")
                return None


def clean_desc(value):
    if not value:
        return ""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    value = re.sub(r"<[^>]+>", "", str(value))
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


# Licence explicite exigée : un dépôt public n'est pas automatiquement du domaine public.
OPEN_LICENSE_MARKERS = (
    "creativecommons.org/publicdomain/zero/1.0",
    "creativecommons.org/publicdomain/mark/1.0",
    "creativecommons.org/licenses/by/",
    "creativecommons.org/licenses/by-sa/",
    "creativecommons.org/licenses/by-nd/",
)


def archive_license(md):
    """Retourne la licence déclarée par Internet Archive, sinon None."""
    url = str(md.get("licenseurl") or "").strip().lower()
    rights = str(md.get("rights") or "").strip().lower()
    if any(marker in url for marker in OPEN_LICENSE_MARKERS):
        return md.get("licenseurl")
    if any(term in rights for term in ("public domain", "domaine public")):
        return md.get("rights")
    return None


def archive_video_file(files):
    """Choisit un fichier vidéo navigateur sans confondre octets et durée."""
    candidates = []
    for f in files or []:
        name = str(f.get("name") or "")
        low = name.lower()
        fmt = str(f.get("format") or "").lower()
        if not low.endswith((".mp4", ".m4v", ".webm")):
            continue
        if any(x in low for x in ("thumb", "sample", "preview", "_512kb")):
            continue
        if low.endswith((".mp4", ".m4v")):
            rank = 0 if any(x in fmt for x in ("h.264", "mpeg4", "mpeg-4", "mp4")) else 2
        else:
            rank = 1 if any(x in fmt for x in ("vp9", "webm", "vp8")) else 3
        try:
            size = int(f.get("size") or f.get("length") or 0)
        except (TypeError, ValueError):
            size = 0
        candidates.append((rank, -size, name))
    return min(candidates)[2] if candidates else None


def archive_runtime_seconds(md):
    """Lit une durée déclarée, sans jamais interpréter la taille en octets."""
    raw = md.get("runtime")
    if raw is None:
        return None
    try:
        if isinstance(raw, (int, float)):
            return float(raw)
        parts = [float(x) for x in str(raw).strip().split(":")]
        total = 0.0
        for part in parts:
            total = total * 60 + part
        return total
    except (TypeError, ValueError):
        return None


# ============================================================ FILMS (2 dépôts)
def load_films():
    out = []
    seen = set()
    # Dépôt 1 : Internet Archive (movies.json)
    try:
        with open("movies.json", encoding="utf-8") as f:
            data = json.load(f)
        for m in data.get("movies", []):
            if not m.get("videoUrl") or not m.get("license"):
                continue  # flux + licence explicite exigés
            out.append({
                "id": m["id"],
                "title": m["title"],
                "year": m.get("year"),
                "duration": m.get("duration"),
                "description": clean_desc(m.get("description", "")),
                "poster": m.get("poster"),
                "url": m["videoUrl"],
                "playable": True,
                "license": m.get("license"),
                "source": "Internet Archive (licence ouverte vérifiée)",
            })
            seen.add(m["title"].lower())
    except Exception as e:
        print(f"  ! films archive : {e}")
    # Dépôt 2 : Wikimedia Commons (commons.json)
    try:
        with open("commons.json", encoding="utf-8") as f:
            data = json.load(f)
        for m in data.get("movies", []):
            if not m.get("license") or m["title"].lower() in seen:
                continue
            seen.add(m["title"].lower())
            out.append({
                "id": m["id"],
                "title": m["title"],
                "year": None,
                "duration": None,
                "description": clean_desc(m.get("description", "")),
                "poster": m.get("poster"),
                "url": m["url"],
                "playable": True,
                "license": m.get("license"),
                "source": "Wikimedia Commons (licence vérifiée)",
            })
    except Exception as e:
        print(f"  ! films commons : {e}")
    # Dépôt 3 : PeerTube (peertube.json)
    try:
        with open("peertube.json", encoding="utf-8") as f:
            data = json.load(f)
        for m in data.get("movies", []):
            if not m.get("license") or m["title"].lower() in seen:
                continue
            seen.add(m["title"].lower())
            out.append({
                "id": m["id"],
                "title": m["title"],
                "year": m.get("year"),
                "duration": (m.get("duration", 0) // 60) if m.get("duration") else None,
                "description": clean_desc(m.get("description", "")),
                "poster": m.get("poster"),
                "url": m["url"],
                "playable": True,
                "license": m.get("license"),
                "source": "PeerTube (licence ouverte vérifiée)",
            })
    except Exception as e:
        print(f"  ! films peertube : {e}")
    # Dépôts 4 et 5 : Library of Congress (loc.json) et Europeana (europeana.json).
    # Ces fichiers sont produits par build_loc.py / build_europeana.py ; s'ils sont
    # absents, on continue sans erreur (aucune régression du catalogue existant).
    for path, src_label in (("loc.json", "Library of Congress (domaine public)"),
                            ("europeana.json", "Europeana (archives européennes, droits ouverts)")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            continue
        except Exception as e:
            print(f"  ! {path} illisible : {e}")
            continue
        added = 0
        for m in data.get("movies", []):
            if not m.get("url") or not m.get("license"):
                continue  # flux + licence explicite exigés
            if m["title"].lower() in seen:
                continue
            seen.add(m["title"].lower())
            out.append({
                "id": m.get("id") or f"ext-{len(out)}",
                "title": m["title"],
                "year": m.get("year"),
                "duration": m.get("duration"),
                "description": clean_desc(m.get("description", "")),
                "poster": m.get("poster"),
                # https obligatoire : sinon le navigateur bloque le flux (contenu mixte)
                "url": str(m["url"]).replace("http://", "https://", 1),
                "playable": True,
                "license": m.get("license"),
                "source": src_label,
            })
            added += 1
        print(f"  + {added} depuis {path}")

    print(f"  Films : {len(out)} (Internet Archive + Wikimedia + PeerTube + LOC + Europeana)")
    return out


# ============================================================ SÉRIES (Internet Archive)
def search_archive_series():
    """Recherche les séries/collections TV jouables sur Internet Archive."""
    queries = [
        'mediatype:movies AND subject:television AND downloads:[100 TO *] AND licenseurl:*',
        'mediatype:movies AND collection:classic_tv AND licenseurl:*',
        'mediatype:movies AND collection:television AND licenseurl:*',
        'mediatype:movies AND (subject:"TV series" OR subject:"television series") AND licenseurl:*',
        'mediatype:movies AND subject:television AND year:[1950 TO 1985] AND licenseurl:*',
        'mediatype:movies AND collection:opensource_movies AND subject:television AND licenseurl:*',
        'mediatype:movies AND subject:"educational film" AND year:[1950 TO 1980] AND licenseurl:*',
    ]
    out = []
    seen = set()
    for q in queries:
        url = ("https://archive.org/advancedsearch.php?q=" + urllib.parse.quote(q)
               + "&fl[]=identifier&fl[]=title&fl[]=year&fl[]=description"
               + "&fl[]=downloads&fl[]=licenseurl&rows=40&output=json&sort[]=downloads+desc&sort[]=year+desc")
        d = fetch_json(url)
        if not d or not d.get("response", {}).get("docs"):
            continue
        for doc in d["response"]["docs"]:
            iid = doc.get("identifier")
            if iid and iid not in seen:
                seen.add(iid)
                out.append({
                    "id": iid,
                    "title": doc.get("title", iid),
                    "year": doc.get("year"),
                })
    return out


def archive_item(identifier):
    d = fetch_json(f"https://archive.org/metadata/{identifier}")
    if not d or not d.get("metadata"):
        return None
    md = d.get("metadata", {})
    license_value = archive_license(md)
    if not license_value:
        return None
    vfile = archive_video_file(d.get("files", []))
    if not vfile:
        return None
    runtime = archive_runtime_seconds(md)
    if runtime is not None and runtime < 45 * 60:
        return None
    return {
        "id": identifier,
        "title": md.get("title", identifier),
        "year": md.get("year"),
        "duration": round(runtime / 60) if runtime is not None else None,
        "description": clean_desc(md.get("description", "")),
        "poster": f"https://archive.org/services/img/{identifier}",
        "url": f"https://archive.org/download/{identifier}/{urllib.parse.quote(vfile)}",
        "playable": True,
        "license": license_value,
        "source": "Internet Archive (licence ouverte vérifiée)",
    }


def build_series():
    print("[Séries] Internet Archive…")
    out = []
    seen_titles = set()
    for cand in search_archive_series()[:40]:
        item = archive_item(cand["id"])
        if item and len(item.get("title", "")) > 8:
            t = item["title"].lower()
            if t in seen_titles:
                continue
            seen_titles.add(t)
            out.append(item)
            time.sleep(0.6)
    print(f"  Séries : {len(out)}")
    return out


# ============================================================ ANILIST
def anilist(query, per_page, kind):
    """kind = ANIME ou MANGA. Requêtes validées (GraphQL équilibré)."""
    if kind == "ANIME":
        body = (
            '{Page(page:1,perPage:' + str(per_page) + '){media(type:ANIME,search:"'
            + query + '",sort:SCORE_DESC){id idMal title{romaji} coverImage{large} '
            "episodes format startDate{year} status studios{nodes{name}} averageScore description}}}"
        )
    else:
        body = (
            '{Page(page:1,perPage:' + str(per_page) + '){media(type:MANGA,search:"'
            + query + '",sort:SCORE_DESC){id idMal title{romaji} coverImage{large} '
            "format startDate{year} status averageScore description}}}"
        )
    payload = json.dumps({"query": body}).encode("utf-8")
    req = urllib.request.Request(
        "https://graphql.anilist.co",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": UA,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return data.get("data", {}).get("Page", {}).get("media", [])
    except Exception as e:
        print(f"  ! AniList {kind} : {e}")
        return []


# ============================================================ JIKAN (proxy AniList)
def jikan(query, kind, limit=25):
    """Jikan v4 = proxy AniList. Si le réseau bloque, retourne [] (fallback AniList).
    Timeout court (8 s) pour ne pas bloquer le build."""
    if kind == "anime":
        url = f"https://api.jikan.moe/v4/anime?q={urllib.parse.quote(query)}&limit={limit}&order_by=score&sort=desc"
    else:
        url = f"https://api.jikan.moe/v4/manga?q={urllib.parse.quote(query)}&limit={limit}&order_by=score&sort=desc"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": "application/json", "Referer": "https://yazzy.tv/"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as r:  # fail fast
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return []  # réseau bloqué → AniList est la même base
    out = []
    for m in d.get("data", []):
        st = m.get("studios") or []
        out.append({
            "title": m.get("title", ""),
            "episodes": m.get("episodes") if kind == "anime" else None,
            "year": (m.get("aired") or {}).get("from", "")[:4] or None,
            "studio": ", ".join(s.get("name") for s in st[:1]) or None,
            "cover": ((m.get("images") or {}).get("webp") or {}).get("large")
                     or ((m.get("images") or {}).get("jpg") or {}).get("large"),
        })
    return out


# ============================================================ KITSU (3e source recoupement)
def kitsu(kind, limit=25, page=1):
    sort = "popularityRank"
    url = (f"https://kitsu.io/api/edge/{kind}?page%5Blimit%5D={limit}&page%5Bnumber%5D={page}"
           f"&sort={sort}")
    d = fetch_json(url, accept="application/vnd.api+json")
    if not d:
        return []
    out = []
    for m in d.get("data", []):
        att = m.get("attributes", {})
        titles = att.get("titles", {})
        out.append({
            "title": titles.get("en") or titles.get("fr") or att.get("slug"),
            "episodes": att.get("episodeCount"),
            "year": att.get("startDate", "")[:4] or None,
            "cover": (att.get("coverImage") or {}).get("original"),
        })
    return out


def normalize_title(t):
    t = (t or "").lower().strip()
    t = re.sub(r"[^a-z0-9]+", "", t)
    return t


def merge_anime(items):
    """Recoupement 3 sources (AniList + Jikan + Kitsu) : déduper par titre,
    garder le plus d'infos."""
    merged = {}
    for src, items_src in items.items():
        for it in items_src:
            key = normalize_title(it.get("title"))
            if not key:
                continue
            if key not in merged:
                merged[key] = {
                    "title": it.get("title"),
                    "episodes": it.get("episodes"),
                    "year": it.get("year"),
                    "studio": it.get("studio"),
                    "cover": it.get("cover"),
                    "description": it.get("description") or "",
                    "score": it.get("score"),
                    "status": it.get("status"),
                    "format": it.get("format"),
                    "_sources": [src],
                }
            else:
                cur = merged[key]
                if src not in cur["_sources"]:
                    cur["_sources"].append(src)
                for field in ("episodes", "year", "studio", "cover",
                              "description", "score", "status", "format"):
                    if (cur.get(field) in (None, "", 0)) and it.get(field):
                        cur[field] = it[field]
    return list(merged.values())


def build_anime_manga():
    print("[Animés/Mangas] 3 sources : AniList + Jikan + Kitsu…")
    # --- ANIMES : AniList (principal) ---
    queries = ["action", "adventure", "drama", "fantasy", "sci fi", "comedy",
               "mystery", "romance", "thriller", "horror", "slice of life",
               "supernatural", "sports", "music", "mecha", "isekai",
               "detective", "school", "psychological", "ecchi"]
    ani_items = []
    for q in queries:
        for m in anilist(q, 6, "ANIME"):
            ani_items.append({
                "title": m.get("title", {}).get("romaji") or m.get("title"),
                "episodes": m.get("episodes"),
                "year": (m.get("startDate") or {}).get("year"),
                "studio": ", ".join(s["name"] for s in (m.get("studios") or {}).get("nodes", [])[:1]) or None,
                "cover": (m.get("coverImage") or {}).get("large"),
                "description": m.get("description") or "",
                "score": m.get("averageScore"),
                "status": m.get("status"),
                "format": m.get("format"),
            })
        time.sleep(0.8)
    # Page 2 pour élargir encore
    for q in ["action", "drama", "fantasy", "adventure", "romance"]:
        body = ('{Page(page:2,perPage:6){media(type:ANIME,search:"' + q +
                '",sort:SCORE_DESC){id idMal title{romaji} coverImage{large} '
                "episodes format startDate{year} status studios{nodes{name}} averageScore description}}}}")
        payload = json.dumps({"query": body}).encode("utf-8")
        req = urllib.request.Request("https://graphql.anilist.co", data=payload,
                                     headers={"Content-Type": "application/json",
                                              "User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
            for m in data.get("data", {}).get("Page", {}).get("media", []):
                ani_items.append({
                    "title": m.get("title", {}).get("romaji") or m.get("title"),
                    "episodes": m.get("episodes"),
                    "year": (m.get("startDate") or {}).get("year"),
                    "studio": ", ".join(s["name"] for s in (m.get("studios") or {}).get("nodes", [])[:1]) or None,
                    "cover": (m.get("coverImage") or {}).get("large"),
                })
        except Exception as e:
            print(f"  ! AniList page2 {q} : {e}")
        time.sleep(0.8)
    # --- JIKAN (fallback / recoupement) ---
    jk_items = []
    for q in ["action", "drama", "fantasy", "adventure", "comedy"]:
        for m in jikan(q, "anime", limit=10):
            jk_items.append(m)
        time.sleep(0.5)
    # --- KITSU (recroûtement) ---
    kt_items = []
    for p in range(1, 4):
        kt_items.extend(kitsu("anime", limit=25, page=p))
        time.sleep(0.5)

    merged_anime = merge_anime({
        "AniList": ani_items,
        "Jikan": jk_items,
        "Kitsu": kt_items,
    })
    # trier : priorité aux animés en cours/populaires, limiter
    merged_anime.sort(key=lambda a: (a.get("episodes") or 0), reverse=True)
    anime = []
    for m in merged_anime[:80]:
        anime.append({
            "id": f"anime-{abs(hash(m['title'])) % 100000}",
            "title": m["title"],
            "episodes": m.get("episodes"),
            "year": m.get("year"),
            "studio": m.get("studio"),
            "format": m.get("format"),
            "status": m.get("status"),
            "score": m.get("score"),
            "description": clean_desc(m.get("description", "")),
            "poster": m.get("cover"),
            "url": None,
            "playable": False,
            "source": " / ".join(m.get("_sources", ["AniList"])),
        })
    print(f"  Animés : {len(anime)}")

    # --- MANGA : AniList + Jikan + Kitsu ---
    mq = ["action", "drama", "fantasy", "adventure", "romance", "comedy",
          "mystery", "horror", "supernatural", "slice of life", "sports"]
    ma_items = []
    for q in mq:
        for m in anilist(q, 4, "MANGA"):
            ma_items.append({
                "title": m.get("title", {}).get("romaji") or m.get("title"),
                "year": (m.get("startDate") or {}).get("year"),
                "cover": (m.get("coverImage") or {}).get("large"),
                "format": m.get("format"),
                "description": m.get("description") or "",
                "score": m.get("averageScore"),
                "status": m.get("status"),
            })
        time.sleep(0.9)
    mk_items = []
    for q in ["action", "drama", "fantasy", "romance", "adventure"]:
        for m in jikan(q, "manga", limit=10):
            mk_items.append(m)
        time.sleep(0.5)
    mkt_items = []
    for p in range(1, 4):
        mkt_items.extend(kitsu("manga", limit=25, page=p))
        time.sleep(0.5)

    merged_manga = merge_anime({
        "AniList": ma_items,
        "Jikan": mk_items,
        "Kitsu": mkt_items,
    })
    manga = []
    for m in merged_manga[:70]:
        manga.append({
            "id": f"manga-{abs(hash(m['title'])) % 100000}",
            "title": m["title"],
            "year": m.get("year"),
            "format": m.get("format"),
            "status": m.get("status"),
            "score": m.get("score"),
            "description": clean_desc(m.get("description", "")),
            "poster": m.get("cover"),
            "url": None,
            "playable": False,
            "source": " / ".join(m.get("_sources", ["AniList"])),
        })
    print(f"  Mangas : {len(manga)}")
    return anime, manga


# ============================================================ PODCASTS (iTunes)
def build_podcasts():
    print("[Podcasts] iTunes Search API…")
    out = []
    seen = set()
    # iTunes exige un terme de recherche (media=podcast seul ne retourne rien)
    terms = ["news", "technology", "society", "comedy", "true crime", "history",
             "sports", "culture", "science", "politics", "interviews", "music"]
    for term in terms:
        if len(out) >= 40:
            break
        url = ("https://itunes.apple.com/search?media=podcast&limit=40"
               f"&term={urllib.parse.quote(term)}")
        d = fetch_json(url)
        if not d or not d.get("results"):
            continue
        for item in d["results"]:
            name = item.get("trackName", "")
            if not name or name in seen or not item.get("feedUrl"):
                continue
            seen.add(name)
            out.append({
                "id": f"pod-{abs(hash(item['feedUrl'])) % 100000}",
                "title": name,
                "author": item.get("artistName"),
                "description": clean_desc(item.get("description", ""))[:180],
                "poster": item.get("artworkUrl600") or item.get("artworkUrl100"),
                "url": item["feedUrl"],
                "playable": True,
                "rights": "Flux RSS public fourni par l'éditeur ; lecture en streaming uniquement, pas de réhébergement.",
                "source": "Podcast (RSS public de l'éditeur)",
            })
    print(f"  Podcasts : {len(out)}")
    return out[:40]


# ============================================================ MUSIQUE (Internet Archive)
def archive_audio():
    q = 'mediatype:audio AND (collection:"live_music" OR collection:"audio_music" OR subject:"music")'
    url = ("https://archive.org/advancedsearch.php?q=" + urllib.parse.quote(q)
           + "&fl%5B%5D=identifier&fl%5B%5D=title&fl%5B%5D=creator&fl%5B%5D=year"
           + "&fl%5B%5D=downloads&rows=60&output=json&sort%5B%5D=downloads+desc")
    d = fetch_json(url)
    if not d or not d.get("response", {}).get("docs"):
        return []
    return d["response"]["docs"]


def build_music():
    print("[Musique] Internet Archive audio…")
    out = []
    for doc in archive_audio()[:35]:
        ident = doc["identifier"]
        md = fetch_json(f"https://archive.org/metadata/{ident}")
        if not md or not md.get("metadata"):
            continue
        meta = md["metadata"]
        license_value = archive_license(meta)
        if not license_value:
            continue
        mp3 = None
        for f in md.get("files", []):
            fmt = (f.get("format") or "").upper()
            if fmt in ("MP3", "VBR MP3") and f.get("name", "").lower().endswith(".mp3"):
                mp3 = f["name"]
                break
        if not mp3:
            continue
        out.append({
            "id": ident,
            "title": meta.get("title", ident),
            "year": meta.get("year"),
            "author": meta.get("creator") if isinstance(meta.get("creator"), str) else None,
            "description": clean_desc(meta.get("description", ""))[:180],
            "poster": f"https://archive.org/services/img/{ident}",
            "url": f"https://archive.org/download/{ident}/{urllib.parse.quote(mp3)}",
            "playable": True,
            "license": license_value,
            "source": "Internet Archive (licence ouverte vérifiée)",
        })
        time.sleep(0.7)
    print(f"  Musique : {len(out)}")
    return out[:30]


# ============================================================ SPORTS (TheSportsDB)
def build_matches_sportsdb():
    print("[Matchs] TheSportsDB (gratuit)…")
    leagues = {
        "4328": "Premier League", "4346": "Ligue 1", "4341": "Ligue des Champions",
        "4380": "La Liga", "4351": "Serie A", "4356": "Bundesliga",
        "4426": "Ligue des Nations", "4391": "Europa League",
    }
    out = []
    for lid, name in leagues.items():
        d = fetch_json(f"https://www.thesportsdb.com/api/v1/json/123/eventsnextleague.php?id={lid}")
        if not d or not d.get("events"):
            continue
        for e in d["events"]:
            if not e.get("strHomeTeam") or not e.get("strAwayTeam"):
                continue
            out.append({
                "id": f"ts-{e.get('idEvent', '')}",
                "home": e.get("strHomeTeam"),
                "away": e.get("strAwayTeam"),
                "competition": name,
                "homeLogo": e.get("strHomeBadge"),
                "awayLogo": e.get("strAwayBadge"),
                "venue": e.get("strVenue"),
                "date": e.get("dateEvent"),
                "time": e.get("strTime"),
                "playable": False,
                "source": "TheSportsDB (gratuit)",
            })
        time.sleep(1.2)
    print(f"  Matchs TheSportsDB : {len(out)}")
    return out


# ============================================================ PLATEFORMES VOD GRATUITES (catalogues officiels)
def build_free_platforms():
    """Référencer des catalogues officiels ; ne jamais extraire leurs flux protégés."""
    return [
        {
            "id": "platform-tf1plus",
            "title": "TF1+",
            "description": "Films, séries, téléfilms et divertissements gratuits avec publicité. Service annoncé officiellement disponible au Cameroun ; catalogue selon les droits locaux.",
            "poster": "https://www.tf1.fr/favicon.ico",
            "url": "https://www.tf1.fr/",
            "external": True,
            "playable": True,
            "source": "TF1 — plateforme officielle",
            "region": "Cameroun confirmé par TF1",
            "access": "Gratuit avec publicité ; offre Premium facultative",
            "updated": "Catalogue en ligne, nouveautés chez le diffuseur",
        },
        {
            "id": "platform-afrimambo",
            "title": "AfriMambo",
            "description": "Films et séries africains gratuits, avec nouveautés, catégories par pays et contenus du Cameroun. La lecture reste chez le diffuseur ou le détenteur de la vidéo.",
            "poster": "https://afrimambo.com/favicon.ico",
            "url": "https://afrimambo.com/",
            "external": True,
            "playable": True,
            "source": "AfriMambo — catalogue officiel",
            "region": "Catalogue Afrique ; titres camerounais référencés",
            "access": "Gratuit ; compte facultatif",
            "updated": "Rubrique Just added",
        },
        {
            "id": "platform-avo",
            "title": "AVO TV",
            "description": "Plateforme gratuite panafricaine avec chaînes, films locaux et contenus à la demande. L'inscription gratuite est demandée pour accéder aux films.",
            "poster": "https://www.avo.tv/favicon.ico",
            "url": "https://player.avo.tv/",
            "external": True,
            "playable": True,
            "source": "AVO TV — lecteur officiel",
            "region": "Afrique subsaharienne annoncée",
            "access": "Gratuit ; inscription requise pour les films",
            "updated": "Catalogue du diffuseur",
        },
        {
            "id": "platform-abiplay",
            "title": "AbiPlay",
            "description": "Films et séries gratuits financés par la publicité. Disponibilité et titres consultables sur le service officiel.",
            "poster": "https://www.abiplay.com/favicon.ico",
            "url": "https://www.abiplay.com/",
            "external": True,
            "playable": True,
            "source": "AbiPlay — plateforme officielle",
            "region": "À confirmer depuis le Cameroun",
            "access": "Gratuit avec publicité",
            "updated": "Catalogue du diffuseur",
        },
        {
            "id": "platform-tv5mondeplus",
            "title": "TV5MONDE+",
            "description": "Films, séries, documentaires et animation francophones gratuits. Certains programmes sont financés par la publicité ; disponibilité selon les territoires.",
            "poster": "https://www.tv5mondeplus.com/favicon.ico",
            "url": "https://www.tv5mondeplus.com/",
            "external": True,
            "playable": True,
            "source": "TV5MONDE+ — plateforme officielle",
            "region": "Catalogue selon droits territoriaux",
            "access": "Gratuit ; publicité selon programme",
            "updated": "Catalogue du diffuseur",
        },
        {
            "id": "platform-cafrica",
            "title": "cAfrica",
            "description": "Films africains, séries et divertissement gratuits avec publicité ; une offre Plus facultative existe.",
            "poster": "https://cafrica.tv/favicon.ico",
            "url": "https://cafrica.tv/",
            "external": True,
            "playable": True,
            "source": "cAfrica — plateforme officielle",
            "region": "Disponibilité au Cameroun à vérifier",
            "access": "Offre gratuite avec publicité ; option Plus",
            "updated": "Nouveautés annoncées chaque mois",
        },
    ]


# ============================================================ TITRES PARTENAIRES (fiches externes autorisées)
def load_partner_titles():
    """Charge un lot éditorial vérifié ; aucun crawl ni flux vidéo tiers."""
    try:
        with open("partner_titles.json", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except Exception as e:
        print(f"  ! partner_titles.json illisible : {e}")
        return []

    out = []
    seen = set()
    for item in data.get("titles", []):
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        kind = item.get("kind")
        if not title or kind not in ("film", "series"):
            continue
        if not url.startswith("https://") or not item.get("external"):
            continue
        key = (kind, normalize_title(title))
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "id": str(item.get("id") or f"partner-{len(out)+1}"),
            "title": title,
            "kind": kind,
            "year": item.get("year"),
            "duration": item.get("duration"),
            "country": item.get("country"),
            "language": item.get("language"),
            "description": clean_desc(item.get("description", ""))[:240],
            "poster": None,
            "url": url,
            "external": True,
            "playable": True,
            "source": str(item.get("source") or "Catalogue partenaire officiel"),
        })
    print(f"  Titres partenaires externes : {len(out)}")
    return out


# ============================================================ MAIN
def main():
    content = {}
    content["films"] = load_films()
    content["series"] = build_series()
    content["podcasts"] = build_podcasts()
    content["musique"] = build_music()
    content["plateformes"] = build_free_platforms()
    content["partenaires"] = load_partner_titles()
    # Animés / mangas (AniList/Jikan/Kitsu) et matchs TheSportsDB sont RETIRÉS :
    # ces sources ne fournissent aucune URL de lecture (métadonnées seules),
    # donc des fiches mortes. Tout ce qui est publié doit être jouable.
    build_anime_manga = None  # noqa: F841 (conservé pour référence, plus utilisé)
    build_matches_sportsdb = None  # noqa: F841

    # Filet de sécurité : aucune entrée sans URL de lecture
    for key in ("films", "series", "podcasts", "musique"):
        if key == "podcasts":
            content[key] = [m for m in content[key] if m.get("url") and m.get("rights")]
        else:
            content[key] = [m for m in content[key] if m.get("url") and m.get("license")]

    total = sum(len(content[k]) for k in
                ["films", "series", "podcasts", "musique"])
    content["generated"] = {
        "updated": time.strftime("%Y-%m-%d %H:%M"),
        "sources": ["Internet Archive (licences ouvertes)", "Wikimedia Commons (licences ouvertes)",
                    "PeerTube (licences ouvertes)", "iTunes Search API (écoute gratuite via RSS)",
                    "Catalogues partenaires officiels (fiches sélectionnées, ouverture externe)"],
        "total_items": total,
        "partner_title_count": len(content["partenaires"]),
        "note": "Films, séries, podcasts et musique publiés ici disposent d'une URL de lecture et des droits documentés. Les plateformes partenaires ouvrent leurs catalogues officiels ; leurs contenus restent soumis aux droits et à la disponibilité territoriale.",
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(content, f, ensure_ascii=False, indent=2)
    print("\n=== Bibliotheque 100 % gratuite ===")
    for k in ["films", "series", "podcasts", "musique"]:
        print(f"  {k} : {len(content[k])}")
    print(f"  TOTAL contenus : {total}")
    print(f"  Ecrit dans {OUT}")


if __name__ == "__main__":
    main()
