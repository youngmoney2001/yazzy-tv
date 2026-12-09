#!/usr/bin/env python3
"""
Yazzy TV — Nettoyage : ne garder que le contenu réellement jouable.

Le portail ne doit afficher que ce qui peut se lancer dans le navigateur.
Ce script retire des fichiers de données tout ce qui n'a pas de flux :

- content.json
    * films / series / podcasts / musique : conservés seulement s'ils ont une
      URL de lecture (`playable` + `url`)
    * plateformes : conservées comme liens vers leurs catalogues officiels,
      sans extraction de flux tiers
    * anime / manga : SUPPRIMÉS — AniList/Jikan/Kitsu ne fournissent que des
      métadonnées (aucun épisode, aucune planche lisible) : fiches mortes
    * matchs_sportsdb : SUPPRIMÉ — TheSportsDB ne donne que les affiches
- matchs.json
    * ne garde que les matchs dont au moins une chaîne diffuseuse est une chaîne
      du catalogue (donc jouable gratuitement) — les matchs « payant » (Canal+,
      beIN… non présentes dans data.json) ne peuvent pas être regardés
- hot.json
    * ne garde que les programmes dont la chaîne existe dans data.json
- movies.json
    * retire les entrées sans `videoUrl`

Utilisation : python3 clean_unplayable.py [--dry-run]
"""
import json
import sys
import time

DRY = "--dry-run" in sys.argv
REPORT = []


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    if DRY:
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def has_stream(m):
    """Un contenu est jouable s'il a une URL et n'est pas marqué non jouable."""
    return bool(m.get("url")) and m.get("playable") is not False


def clean_content():
    c = load("content.json")
    for key in ("films", "series", "podcasts", "musique"):
        before = len(c.get(key) or [])
        c[key] = [m for m in (c.get(key) or []) if has_stream(m)]
        REPORT.append(f"content.json · {key:9} {before:4} → {len(c[key]):4}")

    for key in ("anime", "manga"):
        before = len(c.get(key) or [])
        c.pop(key, None)
        REPORT.append(f"content.json · {key:9} {before:4} →    0 (supprimé)")

    before = len(c.get("matchs_sportsdb") or [])
    c.pop("matchs_sportsdb", None)
    REPORT.append(f"content.json · matchs    {before:4} →    0 (supprimé)")

    total = sum(len(c.get(k) or []) for k in ("films", "series", "podcasts", "musique"))
    platforms = [p for p in (c.get("plateformes") or [])
                 if p.get("external") is True and str(p.get("url") or "").startswith("https://")]
    c["plateformes"] = platforms
    partner_titles = [m for m in (c.get("partenaires") or [])
                      if m.get("external") is True
                      and m.get("kind") in ("film", "series")
                      and str(m.get("url") or "").startswith("https://")]
    c["partenaires"] = partner_titles
    gen = c.get("generated") or {}
    gen.update({
        "updated": time.strftime("%Y-%m-%d %H:%M"),
        "sources": ["Internet Archive", "Wikimedia Commons", "PeerTube",
                    "iTunes Search API", "Catalogues officiels partenaires"],
        "total_items": total,
        "platform_count": len(platforms),
        "partner_title_count": len(partner_titles),
        "note": "Les films, séries, podcasts et musiques publiés disposent d'une lecture documentée. Les plateformes partenaires ouvrent leurs catalogues officiels ; leurs droits et leur disponibilité dépendent des diffuseurs.",
    })
    c["generated"] = gen
    save("content.json", c)
    REPORT.append(f"content.json · TOTAL     {total:4} contenus jouables")


def clean_matchs():
    m = load("matchs.json")
    channels = {ch["id"] for ch in load("data.json")["channels"]}
    before = len(m.get("events") or [])
    kept = []
    for e in m.get("events") or []:
        chs = [c for c in (e.get("channels") or [])
               if c.get("playable") and c.get("ch") in channels]
        if not e.get("playable") or not chs:
            continue
        e["channels"] = chs
        e["playable"] = True
        kept.append(e)
    m["events"] = kept
    m["updated"] = int(time.time())
    save("matchs.json", m)
    REPORT.append(f"matchs.json               {before:4} → {len(kept):4} (diffusés sur une chaîne gratuite)")


def clean_hot():
    h = load("hot.json")
    channels = {ch["id"] for ch in load("data.json")["channels"]}
    before = len(h.get("programs") or [])
    h["programs"] = [p for p in (h.get("programs") or []) if p.get("cid") in channels]
    h["matches"] = [p for p in (h.get("matches") or []) if p.get("cid") in channels]
    h["updated"] = int(time.time())
    save("hot.json", h)
    REPORT.append(f"hot.json                  {before:4} → {len(h['programs']):4} (chaînes du catalogue)")


def clean_movies_json():
    mv = load("movies.json")
    before = len(mv.get("movies") or [])
    mv["movies"] = [m for m in (mv.get("movies") or []) if m.get("videoUrl")]
    save("movies.json", mv)
    REPORT.append(f"movies.json               {before:4} → {len(mv['movies']):4} (avec vidéo)")


if __name__ == "__main__":
    clean_content()
    clean_matchs()
    clean_hot()
    clean_movies_json()
    print(("=== DRY RUN (aucune écriture) ===" if DRY else "=== Nettoyage effectué ==="))
    for line in REPORT:
        print("  " + line)
