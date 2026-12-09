#!/usr/bin/env python3
"""
Yazzy TV — Chaînes FAST (gratuites et légales) : sport, cinéma, divertissement.

Source : le dépôt communautaire BuddyChewChew/app-m3u-generator, qui exporte
chaque jour les grilles publiques de Pluto TV, Samsung TV Plus et Roku Channel
(services gratuits financés par la publicité, diffusés par leurs propriétaires).

  - Pluto TV       : https://pluto.tv        (Paramount)
  - Samsung TV Plus: https://samsungtvplus.com
  - Roku Channel   : https://therokuchannel.roku.com

Format d'entrée : les playlists « all » (tous pays) du dépôt, en M3U.
Format de sortie : fast.json (même forme que data.json), fusionné ensuite par
build_data.py — les identifiants sont préfixés « fast: » pour ne jamais écraser
une chaîne existante.

Utilisation :
    python3 build_fast.py            # écrit fast.json
    python3 build_fast.py --check    # affiche seulement les compteurs

Sans réseau (ou si le dépôt change), le script ne casse rien : les playlists
déjà présentes dans .fast_cache/ servent de repli, sinon fast.json est laissé
tel quel.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

RAW = "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/"
CACHE = ".fast_cache"

# Les playlists « all » couvrent tous les pays ; les versions *_fr apportent les
# thèmes en français (group-title = thème) qu'on veut aussi.
SOURCES = [
    ("pluto", "plutotv_all.m3u"),
    ("samsung", "samsungtvplus_all.m3u"),
    ("roku", "roku_all.m3u"),
    ("pluto", "plutotv_fr.m3u"),
    ("samsung", "samsungtvplus_fr.m3u"),
]

# Le sport, le cinéma et le divertissement — la demande de l'utilisateur.
WANTED = ("sport", "movie", "entertainment")
WANTED_LABELS = {"sport": "Sport", "movie": "Cinéma", "entertainment": "Divertissement"}

# Mots-clés thématiques : utilisés quand le groupe est un pays (playlists « all »)
# et comme complément quand le groupe est déjà un thème (playlists FR).
KEYWORDS = {
    # ancré sur des mots entiers : « Final Conflict » n'est pas du sport…
    "sport": re.compile(
        r"\b(sports?|football|foot|soccer|nba|nfl|nhl|mlb|ufc|formula|f1|moto(gp|r)?|golf|"
        r"tennis|rugby|boxing|boxe|fight|wrestling|cricket|cycling|ski(ing)?|surf(ing)?|"
        r"fishing|poker|racing|olympics?|red bull|dazn|flo(hockey|racing|sports|football|"
        r"basketball|baseball|combat|auto)?|monster jam|bassmaster|powernation|hunting|"
        r"esports?|[Bb][Ee][Ii][Nn])\b", re.I),
    "movie": re.compile(
        r"cin[eé]ma|cinema|movie|film|thriller|western|horreur|horror|action|com[eé]die|"
        r"drama|drame|science[- ]fiction|sci[- ]fi|documentaire|documentary|"
        r"court[- ]m[eé]trage|blockbuster|classic|romance", re.I),
    "entertainment": re.compile(
        r"divertissement|entertainment|comedy|com[eé]die|humour|s[ée]rie|series|sitcom|"
        r"r[eé]alit|reality|talk[- ]?show|game[- ]?show|jeu|t[eé]l[eé]r[eé]alit|"
        r"variety|musique|music|concert|karaok|anime|animation|kids|jeunesse|culture", re.I),
}

# Drapeaux régionaux présents en fin de nom dans les playlists Pluto/Samsung
# (« beIN SPORTS XTRA ñ »). Voyelles accentuées autorisées, pas les symboles.
FLAG_SUFFIX = re.compile(r"[\s\-–]*[\u00c0-\u017f\u2013\u2014]+$")

COUNTRIES = {
    "United States": "US", "Canada": "CA", "United Kingdom": "GB", "Germany": "DE",
    "France": "FR", "Spain": "ES", "Italy": "IT", "Mexico": "MX", "Brazil": "BR",
    "Argentina": "AR", "Chile": "CL", "Colombia": "CO", "Peru": "PE", "Denmark": "DK",
    "Sweden": "SE", "Norway": "NO", "Finland": "FI", "Netherlands": "NL", "Belgium": "BE",
    "Switzerland": "CH", "Austria": "AT", "Portugal": "PT", "Ireland": "IE",
    "Poland": "PL", "Czech Republic": "CZ", "Romania": "RO", "Hungary": "HU",
    "Greece": "GR", "Turkey": "TR", "India": "IN", "Australia": "AU", "Japan": "JP",
    "South Korea": "KR", "Bolivia": "BO", "Paraguay": "PY", "Uruguay": "UY",
    "Ecuador": "EC", "Venezuela": "VE", "Guatemala": "GT", "Costa Rica": "CR",
    "Panama": "PA", "Dominican Republic": "DO", "Puerto Rico": "PR", "Israel": "IL",
    "South Africa": "ZA", "Nigeria": "NG", "Kenya": "KE", "Egypt": "EG",
    "Saudi Arabia": "SA", "United Arab Emirates": "AE", "New Zealand": "NZ",
}


def fetch(name: str) -> str:
    """Télécharge une playlist, avec cache local en repli."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    try:
        req = urllib.request.Request(RAW + name, headers={"User-Agent": "YazzyTV/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode("utf-8", errors="ignore")
        if "#EXTM3U" not in text:
            raise ValueError("playlist inattendue")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"  ↓ {name:26} {len(text)//1024} Ko (réseau)", flush=True)
        return text
    except Exception as e:
        if os.path.exists(path):
            print(f"  ⚠ {name}: {e} → cache local utilisé", flush=True)
            with open(path, encoding="utf-8", errors="ignore") as f:
                return f.read()
        print(f"  ⚠ {name}: {e} → ignoré", flush=True)
        return ""


def parse_m3u(text: str):
    """Renvoie [(attributs dict, nom, url)] d'une playlist M3U."""
    out = []
    attrs, name = {}, ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
            name = line.rsplit(",", 1)[-1].strip()
        elif line.startswith("http"):
            out.append((attrs, name, line))
            attrs, name = {}, ""
    return out


def clean_name(name: str) -> str:
    """« beIN SPORTS XTRA ñ » → « beIN SPORTS XTRA » (drapeau régional retiré)."""
    name = FLAG_SUFFIX.sub("", name).strip()
    return re.sub(r"\s{2,}", " ", name)


def themes(group: str, name: str):
    """Catégories retenues pour une chaîne (sport / cinéma / divertissement)."""
    hits = []
    g = (group or "").lower()
    # 1) le groupe est déjà un thème (playlists françaises)
    if "sport" in g or "auto" in g:
        hits.append("sport")
    if "cin" in g or "movie" in g or "film" in g or "document" in g or "crime" in g:
        hits.append("movie")
    if any(k in g for k in ("divertissement", "entertainment", "comedy", "série",
                            "serie", "série", "réalité", "animation", "kids", "jeunesse",
                            "musique", "emissions", "binge")):
        hits.append("entertainment")
    # 2) mots-clés du nom de la chaîne (complète ce qui précède)
    for cat, rx in KEYWORDS.items():
        if cat not in hits and rx.search(name or ""):
            hits.append(cat)
    return [h for h in WANTED if h in hits]


def slug(text: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return text or "chaine"


def main():
    check = "--check" in sys.argv
    channels = []
    seen = set()
    stats = {c: 0 for c in WANTED}
    for provider, filename in SOURCES:
        text = fetch(filename)
        if not text:
            continue
        # la locale FR apporte les thèmes en français
        is_fr = filename.endswith("_fr.m3u")
        kept = 0
        for attrs, name, url in parse_m3u(text):
            clean = clean_name(name)
            group = attrs.get("group-title", "")
            cats = themes(group, clean)
            if not cats:
                continue
            # Le groupe est un pays (playlists « all ») ou un thème (FR, Roku).
            # Roku Channel est diffusé aux États-Unis : pays par défaut.
            country = "FR" if is_fr else COUNTRIES.get(group, "")
            if not country:
                country = "US" if (group or "").strip() not in COUNTRIES else ""
            if not country:
                continue  # groupe thématique sans pays identifiable
            # identifiant stable : fournisseur + identifiant de la plateforme
            pid = attrs.get("tvg-id") or attrs.get("channel-id") or slug(clean)
            cid = f"fast:{provider}-{slug(pid)}"
            if cid in seen:
                continue
            seen.add(cid)
            channels.append({
                "id": cid,
                "name": clean,
                "logo": attrs.get("tvg-logo", ""),
                "country": country,
                "cats": cats,
                "streams": [url],
            })
            kept += 1
            for c in cats:
                stats[c] += 1
        print(f"  = {filename:26} {kept} chaînes retenues", flush=True)

    if check:
        print(f"\n{len(channels)} chaînes · sport {stats['sport']} · "
              f"cinéma {stats['movie']} · divertissement {stats['entertainment']}")
        return

    if not channels:
        print("\n⚠ aucune chaîne récupérée : fast.json laissé en l'état")
        return

    data = {
        "generated": "fast-providers",
        "updated": __import__("time").strftime("%Y-%m-%d %H:%M"),
        "channels": channels,
    }
    with open("fast.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"\n✅ {len(channels)} chaînes FAST (sport {stats['sport']} · "
          f"cinéma {stats['movie']} · divertissement {stats['entertainment']}) → fast.json")


if __name__ == "__main__":
    main()
