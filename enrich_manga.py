#!/usr/bin/env python3
"""Enrichit le catalogue manga avec les titres les plus populaires (AniList).
Récupère les mangas populaires (tri POPULARITY_DESC) et les fusionne au catalogue existant."""
import json, re, sys, urllib.request, urllib.error

ANILIST = "https://graphql.anilist.co"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json",
           "User-Agent": "YazzyTV/1.0"}

QUERY = """
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(type: MANGA, sort: POPULARITY_DESC, format_not: NOVEL) {
      id idMal
      title { romaji english native }
      coverImage { large }
      averageScore
      description
      format status
      startDate { year }
      chapters volumes
    }
  }
}
"""

def fetch_page(page, per=50):
    body = json.dumps({"query": QUERY, "variables": {"page": page, "perPage": per}}).encode()
    req = urllib.request.Request(ANILIST, data=body, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

def clean_desc(d):
    if not d:
        return ""
    d = re.sub(r"<[^>]+>", "", d)
    if len(d) > 1500:
        d = d[:1500]
    return d.strip()

def norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())

def build_entry(m):
    t = m.get("title") or {}
    title = t.get("romaji") or t.get("english") or t.get("native") or "Manga"
    year = (m.get("startDate") or {}).get("year") or 0
    return {
        "title": title,
        "poster": (m.get("coverImage") or {}).get("large") or "",
        "description": clean_desc(m.get("description")),
        "year": year,
        "format": m.get("format") or "",
        "status": m.get("status") or "",
        "score": m.get("averageScore") or 0,
        "source": "AniList",
        "playable": False,
        "chapters": m.get("chapters") or 0,
        "volumes": m.get("volumes") or 0,
    }

def main():
    fetched = []
    for page in (1, 2):
        try:
            data = fetch_page(page)
        except Exception as e:
            print(f"page {page} échec: {e}")
            continue
        medias = data.get("data", {}).get("Page", {}).get("media", [])
        fetched.extend(medias)
    print(f"fetched: {len(fetched)} mangas populaires (AniList)")

    content = json.load(open("content.json", encoding="utf-8"))
    existing = content.get("manga", [])
    seen = {norm(m.get("title")) for m in existing}
    new = []
    for m in fetched:
        entry = build_entry(m)
        key = norm(entry["title"])
        if key in seen:
            continue
        seen.add(key)
        new.append(entry)
    print(f"existants: {len(existing)}, nouveaux: {len(new)}")
    content["manga"] = existing + new
    # Trier par score décroissant (les plus populaires/notés en tête)
    content["manga"].sort(key=lambda x: -(x.get("score") or 0))
    json.dump(content, open("content.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"mangas total: {len(content['manga'])}")

if __name__ == "__main__":
    main()
