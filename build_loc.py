#!/usr/bin/env python3
"""
Yazzy TV — Dépôt 4 : Library of Congress (National Screening Room + films/vidéos).

La LOC expose une API JSON publique (fo=json) sans clé. On ne garde que les
notices qui déclarent un film **domaine public / sans restrictions connues** ET
qui exposent un **MP4 direct** jouable dans le navigateur.

- https://www.loc.gov/film-and-videos/?q=...&fo=json
- droits acceptés : « public domain », « no known restrictions », CC0, PD Mark
- droits refusés  : « all rights reserved », « in copyright », droits indéterminés

Génère loc.json : {generated, note, movies:[{id,title,year,description,poster,url,playable,license,source}]}

Lancer :  python3 build_loc.py
"""
import json
import re
import html
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

UA = "YazzyTV/1.0 (portail culturel ; contact : admin@yazzy.tv)"
API = "https://www.loc.gov/film-and-videos/"
TIMEOUT = 45
ROWS = 50

# Requêtes variées : chaque appel renvoie des notices, on déduplique par id.
QUERIES = [
    "public domain", "silent film", "no known restrictions",
    "newsreel", "documentary", "animation", "comedy", "western",
    "National Screening Room", "early cinema", "travelogue",
]

OPEN_RIGHTS = (
    "public domain", "no known restrictions", "pd mark", "public domain mark",
    "cc0", "creative commons zero", "not copyrighted",
)
CLOSED_RIGHTS = (
    "all rights reserved", "in copyright", "rights reserved",
    "may be restricted", "copyright undetermined", "unknown", "permission",
)


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def clean(value):
    if not value:
        return ""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    value = re.sub(r"<[^>]+>", " ", str(value))
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def flat(obj):
    """Toutes les valeurs texte d'une notice, pour chercher les droits partout."""
    out = []
    if isinstance(obj, dict):
        for v in obj.values():
            out.extend(flat(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(flat(v))
    elif isinstance(obj, str):
        out.append(obj.lower())
    return out


def rights_ok(item):
    """Vrai si la notice déclare un droit ouvert ET aucun droit fermé."""
    text = " | ".join(flat(item))
    has_open = any(k in text for k in OPEN_RIGHTS)
    has_closed = any(k in text for k in CLOSED_RIGHTS)
    return has_open and not has_closed


def find_mp4(item):
    """Cherche une URL MP4 directe (ressources de l'item puis de la notice)."""
    cands = []
    for key in ("resources", "item", "image_url", "media"):
        val = item.get(key)
        for v in flat_urls(val):
            cands.append(v)
    # resources[].files[][] contient souvent {url, mimetype}
    for res in item.get("resources") or []:
        if not isinstance(res, dict):
            continue
        for group in res.get("files") or []:
            if isinstance(group, dict):
                group = [group]
            for f in group:
                if not isinstance(f, dict):
                    continue
                u = f.get("url") or f.get("file")
                mt = (f.get("mimetype") or f.get("type") or "").lower()
                if u and ("mp4" in mt or str(u).lower().endswith(".mp4")):
                    cands.append(u)
    for u in cands:
        u = str(u)
        if u.startswith("http") and ".mp4" in u.lower():
            # la LOC sert parfois en http:// : on force https pour éviter le contenu mixte
            return u.replace("http://", "https://", 1)
    return None


def flat_urls(obj):
    out = []
    if isinstance(obj, str):
        if obj.startswith("http"):
            out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(flat_urls(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(flat_urls(v))
    return out


def poster_of(item):
    for key in ("image_url", "thumbnail"):
        val = item.get(key)
        urls = flat_urls(val)
        if urls:
            u = urls[0]
            if not u.lower().split("?")[0].endswith((".mp4", ".mpg", ".mov")):
                return u.replace("http://", "https://", 1)
    return None


def year_of(item):
    for key in ("date", "dates", "created_published"):
        val = item.get(key)
        if isinstance(val, list):
            val = val[0] if val else None
        m = re.search(r"(1[89]\d\d|20[0-2]\d)", str(val or ""))
        if m:
            return int(m.group(1))
    return None


def build():
    print("Library of Congress — films domaine public (API fo=json)…")
    seen = set()
    out = []
    failures = 0
    for q in QUERIES:
        # Pas de filtre « online-format » : trop restrictif, il ne renvoyait presque
        # rien. Le tri se fait ensuite sur les droits + la présence d'un MP4.
        url = f"{API}?q={urllib.parse.quote(q)}&fo=json&c={ROWS}"
        try:
            data = fetch_json(url)
        except Exception as e:
            failures += 1
            print(f"  ! requête « {q} » échouée : {e}")
            continue
        results = data.get("results") or []
        print(f"  « {q} » : {len(results)} notices")
        for item in results:
            try:
                iid = item.get("id") or item.get("url") or item.get("title")
                if not iid or iid in seen:
                    continue
                seen.add(iid)
                if not rights_ok(item):
                    continue
                mp4 = find_mp4(item)
                if not mp4:
                    continue
                title = clean(item.get("title"))[:120] or "Film sans titre"
            except Exception as e:
                print(f"  ! notice ignorée ({e})")
                continue
            out.append({
                "id": "loc-" + re.sub(r"[^a-zA-Z0-9]+", "-", str(iid))[:60],
                "title": title,
                "year": year_of(item),
                "description": clean(item.get("description"))[:200],
                "poster": poster_of(item),
                "url": mp4,
                "playable": True,
                "license": "domaine public / sans restrictions connues (LOC)",
                "source": "Library of Congress (domaine public)",
            })
            print(f"  ✓ {title[:50]} ({out[-1]['year'] or '?'})")
        time.sleep(0.5)

    # Toutes les requêtes ont échoué (réseau bloqué, API en panne) : on n'écrit rien
    # plutôt que de publier un loc.json vide qui appauvrirait le catalogue.
    if failures == len(QUERIES) and not out:
        print("\n⚠️ API LOC injoignable : loc.json inchangé (aucune écriture).")
        return None

    data = {
        "generated": "library_of_congress",
        "note": "Films domaine public de la Library of Congress, MP4 directs, jouables",
        "movies": out,
        "updated": int(datetime.now(timezone.utc).timestamp()),
    }
    with open("loc.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"\n✅ {len(out)} films Library of Congress → loc.json")
    return out


if __name__ == "__main__":
    build()
