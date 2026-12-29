#!/usr/bin/env python3
"""
Yazzy FM — Récupère les données iptv-org (chaînes + flux + logos + guides TV)
et génère data.json, epg.json et hot.json (programmes chauds à la une).

Lancer :  python3 build_data.py
Relancer régulièrement pour rafraîchir les chaînes, les logos, les flux et les guides.
"""
import gzip
import io
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

API = "https://iptv-org.github.io/api/"
PLAYLIST = "https://iptv-org.github.io/iptv/index.m3u"
# Guides TV : plusieurs sources communautaires (format iptv-org).
# Les .gz sont décompressés automatiquement.
EPG_SOURCES = [
    "https://broadcastatlas.com/guide.xml",
    "https://epg.kanya.io/us/guide.xml.gz",
]
# Guide français ouvert AGENCE-BUZZLE (chaînes payantes Canal+/RMC/beIN + événements sport)
AG_BASE = "https://agence-buzzle.github.io/epg/"
UA = "YazzyTV/1.0"

# ---------- Détection des « programmes chauds » ----------
CAT_KEYWORDS = {
    "sport": ("champions league", "ligue des champions", "ligue 1", "premier league",
              "serie a", "la liga", "bundesliga", "football", "soccer", "match", "ucl",
              "championnat", "coupe du monde", "world cup", "olympique", "olympics",
              "basket", "rugby", "tennis", "nba", "tournoi", "derby", "playoff",
              "play-off", "europa league", "conference league", "ligue des nations",
              "fa cup", "super coupe", "champions", "mondial", "mls", "dfb", "fifa"),
    "film": ("film", "movie", "ciné", "cinema", "cinéma", "en prime time"),
    "info": ("journal de", "journal", "news", "actualités", "actualite"),
    "kids": ("dessin animé", "dessin anime", "cartoon", "kids", "enfant"),
}
CAT_LABEL = {"sport": "Sport", "film": "Film", "info": "Info", "kids": "Kids"}

# Compétitions sportives → label + priorité d'affichage (Champions League en tête)
COMP_MAP = [
    (("champions league", "ligue des champions", "ucl", "ucl "), "Ligue des Champions", 0),
    (("europa league", "ligue europa"), "Ligue Europa", 1),
    (("conference league",), "Ligue Europa 2", 2),
    (("premier league",), "Premier League", 3),
    (("ligue 1",), "Ligue 1", 4),
    (("serie a",), "Serie A", 5),
    (("la liga",), "La Liga", 6),
    (("bundesliga",), "Bundesliga", 7),
    (("world cup", "coupe du monde", "mondial"), "Coupe du Monde", 8),
    (("fifa",), "FIFA", 9),
]


# Regex : "TeamA - TeamB" / "TeamA vs TeamB" / "TeamA v TeamB" / "TeamA: TeamB"
MATCH_RE = re.compile(r'([A-Za-zÀ-ÿ\.\' ]{2,30}?)\s+(?:-|vs|v|:)\s+([A-Za-zÀ-ÿ\.\' ]{2,30})')


def parse_match(title: str):
    """Détecte un match 'TeamA - TeamB' et renvoie (teamA, teamB, compétition, priorité)."""
    low = title.lower()
    comp = None
    prio = 99
    for keys, label, p in COMP_MAP:
        if any(k in low for k in keys):
            comp = label
            prio = p
            break
    comp_words = [w for keys, _, _ in COMP_MAP for w in keys]
    for m in MATCH_RE.finditer(title):
        a = m.group(1).strip(" .:-–—|")
        b = m.group(2).strip(" .:-–—|")
        if len(a) < 2 or len(b) < 2:
            continue
        # Ignorer si une équipe contient un mot-clé de compétition (ex : "La Liga")
        if any(w in (a + " " + b).lower() for w in comp_words):
            continue
        return a, b, comp, prio
    return None


def fetch_json(name: str):
    print(f"  ↓ {name} ...", end=" ", flush=True)
    req = urllib.request.Request(API + name, headers={"User-Agent": "YazzyTV/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    print(f"{len(data)} entrées")
    return data


def fetch_logos():
    """Les logos sont dans la playlist M3U (attribut tvg-logo, clé tvg-id sans le suffixe @qualité)."""
    print("  ↓ index.m3u (logos) ...", end=" ", flush=True)
    req = urllib.request.Request(PLAYLIST, headers={"User-Agent": "YazzyTV/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        text = r.read().decode("utf-8", errors="ignore")
    logos = {}
    for line in text.splitlines():
        if not line.startswith("#EXTINF"):
            continue
        id_m = re.search(r'tvg-id="([^"]+)"', line)
        logo_m = re.search(r'tvg-logo="([^"]+)"', line)
        if id_m and logo_m:
            cid = id_m.group(1).split("@")[0]
            if cid and cid not in logos:
                logos[cid] = logo_m.group(1)
    print(f"{len(logos)} logos")
    return logos


def parse_xmltv_time(s: str) -> datetime:
    """XMLTV : '20261208190000 +0100' (décalage optionnel)."""
    dt = datetime.strptime(s[:14], "%Y%m%d%H%M%S")
    if len(s) >= 20 and s[15] in "+-":
        sign = 1 if s[15] == "+" else -1
        offset = timezone(sign * timedelta(hours=int(s[16:18]), minutes=int(s[19:21])))
        return dt.replace(tzinfo=offset)
    return dt.replace(tzinfo=timezone.utc)


def fetch_epg(our_ids: set):
    """Guide des programmes : on ne garde que les chaînes du portail.
    De -2 h à +24 h, et on détecte les programmes chauds."""
    now = datetime.now(timezone.utc)
    start_min = now - timedelta(hours=2)
    end_max = now + timedelta(hours=24)
    epg = defaultdict(dict)  # cid -> {key: [start, stop, title]}
    hot = []               # programmes chauds (sport, films, infos…)

    for url in EPG_SOURCES:
        print(f"  ↓ EPG {url} ...", end=" ", flush=True)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "YazzyTV/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
        except Exception as e:
            print(f"échec ({e})")
            continue
        count = 0
        for _, elem in ET.iterparse(io.BytesIO(raw), events=("end",)):
            if elem.tag == "programme":
                cid = elem.get("channel", "").split("@")[0]
                if cid in our_ids:
                    try:
                        s = parse_xmltv_time(elem.get("start", ""))
                        e = parse_xmltv_time(elem.get("stop", ""))
                    except Exception:
                        elem.clear()
                        continue
                    if e >= start_min and s <= end_max:
                        title_el = elem.find("title")
                        title = (title_el.text or "").strip() if title_el is not None else ""
                        if title:
                            key = (int(s.timestamp()), title)
                            epg[cid][key] = [int(s.timestamp()), int(e.timestamp()), title[:90]]
                            count += 1
                            # Programme chaud ?
                            low = title.lower()
                            cat = None
                            for c, words in CAT_KEYWORDS.items():
                                if any(w in low for w in words):
                                    cat = c
                                    break
                            if cat is None:
                                continue
                            m = parse_match(title) if cat == "sport" else None
                            hot.append({
                                "cid": cid,
                                "title": title[:110],
                                "start": int(s.timestamp()),
                                "stop": int(e.timestamp()),
                                "cat": cat,
                                "match": bool(m),
                                "teamA": m[0] if m else None,
                                "teamB": m[1] if m else None,
                                "comp": m[2] if m else None,
                                "compPrio": m[3] if m else None,
                            })
                elem.clear()
        print(f"{count} programmes")

    return {cid: sorted(v.values()) for cid, v in epg.items()}, hot


def fetch_ag_events(playable_ids):
    """Récupère les événements sportifs d'AGENCE-BUZZLE (713 matchs, incl. Ligue des
    Champions et les chaînes payantes Canal+/RMC/beIN) et croise les diffuseurs
    avec les chaînes diffusables gratuitement."""
    print(f"  ↓ sport/events.json (AGENCE-BUZZLE) ...", end=" ", flush=True)
    req = urllib.request.Request(AG_BASE + "sport/events.json", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    events = []
    for e in data.get("events", []):
        home = e.get("home") or {}
        away = e.get("away") or {}
        channels = []
        for t in e.get("tv", []):
            ch = t.get("ch")
            channels.append({
                "name": t.get("name") or ch,
                "ch": ch,
                "playable": ch in playable_ids,
            })
        events.append({
            "home": home.get("name") or "",
            "away": away.get("name") or "",
            "homeShort": home.get("short") or home.get("name") or "",
            "awayShort": away.get("short") or away.get("name") or "",
            "homeLogo": home.get("logo") or "",
            "awayLogo": away.get("logo") or "",
            "competition": e.get("competition") or "Match",
            "sport": e.get("sport") or "sport",
            "start": e.get("start"),
            "status": e.get("status") or "pre",
            "venue": e.get("venue") or "",
            "channels": channels,
            "playable": any(c["playable"] for c in channels),
        })
    return events


# --------------------------------------------------------------------------
# Contrôle des flux : une URL peut très bien répondre 200 et ne rien contenir de
# lisible (page d'accueil .php, image, HTML « chaîne hors ligne »…). Ces flux
# produisent exactement le symptôme « cette chaîne n'a aucun flux pour la
# lecture ». On les écarte pour que chaque chaîne affichée démarre vraiment.
# --------------------------------------------------------------------------
DEAD_EXT = re.compile(r"\.(php|html?|jpe?g|png|gif|svg|txt|xml|css|js)(\?|$)", re.I)
EXCLUDE_HOSTS = ("youtube.com", "youtu.be", "twitch.tv", "dailymotion.com", "facebook.com", "vk.com")


# Cloudflare Workers (le proxy du projet) ne peut contacter que ces ports :
# https://developers.cloudflare.com/workers/runtime-apis/fetch/
# Un flux sur :1929 (CRTV…) ou :8000 ne peut donc PAS passer par le proxy, et le
# navigateur ne peut pas non plus (CORS) : la chaîne ne démarrera jamais.
PROXY_PORTS = {None, 80, 8080, 8880, 2052, 2082, 2086, 2095,
               443, 8443, 2053, 2083, 2087, 2096}


def proxy_reachable(url: str) -> bool:
    """Le flux est-il joignable via le Worker (port standard) ?"""
    if not url.lower().startswith(("http://", "https://")):
        return False
    try:
        return urlparse(url).port in PROXY_PORTS
    except ValueError:
        return False


def looks_like_stream(url: str) -> bool:
    """Filtre statique (gratuit) : écarte ce qui n'est visiblement pas un flux."""
    u = url.lower()
    if DEAD_EXT.search(u):
        # …/playlist.php?src=….m3u8 : une page qui sert bien un flux, on la garde
        # (=https://… ou =https%3A%2F%2F… : le flux cible est dans le paramètre)
        if re.search(r"\.(m3u8|mpd)(\?|$)", u):
            return True
        return bool(re.search(r"=https?(://|%3a%2f%2f)", u))
    if any(h in u for h in EXCLUDE_HOSTS):
        return False
    return True


def probe_streams(urls, timeout=6):
    """Vérifie en parallèle que chaque flux répond et ressemble à du direct.

    Tolérant : on ne supprime que ce qui est manifestement mort (connexion
    refusée, 404/410/5xx, page HTML/image en 200). Un `403` est courant quand la
    source exige un Referer : le proxy s'en occupe, on garde le flux.
    """
    from concurrent.futures import ThreadPoolExecutor

    def one(url):
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            "Accept": "*/*",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ctype = (r.headers.get("Content-Type") or "").lower()
                length = r.headers.get("Content-Length")
                head = r.read(160)
            # 200 mais page/image/JSON : ce n'est pas un flux
            if ctype.startswith(("image/", "text/html")):
                return False
            if length is not None and length.isdigit() and int(length) == 0:
                return False
            if not head:
                return False
            # Flux binaire (ts/mp4) : premier octet reconnaissable
            if head.startswith((b"\x00", b"\x47")) or head[4:8] == b"ftyp":
                return True
            # Playlist / manifeste : doit vraiment en être un
            text = head.lstrip()[:8]
            if text.startswith((b"#EXTM3U", b"<?xml", b"<MPD", b"<mpd")):
                return True
            # Autre chose (JSON, HTML sans type, texte) : on ne garde que si la
            # source annonce explicitement un média.
            return ctype.startswith(("video/", "audio/", "application/vnd.apple.mpegurl",
                                     "application/x-mpegurl", "application/dash+xml"))
        except urllib.error.HTTPError as e:
            return e.code in (401, 403, 405)   # 403 = attend un Referer → proxy
        except Exception:
            return False

    with ThreadPoolExecutor(max_workers=24) as ex:
        results = list(ex.map(one, urls))
    return [u for u, ok in zip(urls, results) if ok]


def main():
    print("Récupération des données iptv-org :")
    channels = fetch_json("channels.json")
    streams = fetch_json("streams.json")
    countries = {c["code"]: c["name"] for c in fetch_json("countries.json")}
    categories = {c["id"]: c["name"] for c in fetch_json("categories.json")}
    logos = fetch_logos()

    chan_map = {c["id"]: c for c in channels if c.get("id")}

    # Regrouper les flux par chaîne. Les flux sans referrer/user-agent
    # passent en premier : ce sont ceux qui fonctionnent dans un navigateur.
    streams_by_chan = defaultdict(list)
    for s in streams:
        cid = s.get("channel")
        url = (s.get("url") or "").strip()
        if not cid or cid not in chan_map or not url.startswith("http"):
            continue
        if chan_map[cid].get("is_nsfw"):
            continue
        needs_headers = bool(s.get("http_referrer") or s.get("user_agent"))
        streams_by_chan[cid].append((0 if needs_headers else 1, url))

    out = []
    used_countries, used_cats = set(), set()
    for cid, slist in streams_by_chan.items():
        ch = chan_map[cid]
        slist.sort(reverse=True)  # flux "sans en-têtes" en premier
        # On place d'abord les flux joignables via le proxy (port standard) : ce
        # sont eux qui seront conservés, donc les chaînes gardent un flux qui
        # marche vraiment au lieu d'un flux sur port insolite.
        slist.sort(key=lambda t: (0 if proxy_reachable(t[1]) else 1, t[0]), reverse=False)
        urls = []
        for _, u in slist:
            if u not in urls and looks_like_stream(u):
                urls.append(u)
            if len(urls) >= 3:
                break
        cats = [c for c in (ch.get("categories") or []) if c]
        country = ch.get("country") or ""
        out.append({
            "id": cid,
            "name": ch.get("name") or cid,
            "logo": logos.get(cid, ""),
            "country": country,
            "cats": cats,
            "streams": urls,
        })
        if country:
            used_countries.add(country)
        used_cats.update(cats)

    # ---- Chaînes FAST (Pluto TV, Samsung TV Plus, Roku) : sport, cinéma,
    # divertissement. Fichier produit par build_fast.py, mis à jour avec le reste.
    # On écarte les doublons (même flux, ou même nom dans le même pays) pour ne
    # pas afficher deux fois la même chaîne.
    import unicodedata

    def norm_name(x):
        x = unicodedata.normalize("NFKD", x or "").encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "", x.lower())

    # `xtream.json` est produit localement par build_xtream.py (fournisseur
    # déclaré, avec autorisation de diffusion) et n'est jamais versionné : il
    # n'est fusionné que s'il existe sur cette machine.
    fast = []
    local_sources = []
    for extra in ("fast.json", "providers.json", "xtream.json"):
        if not os.path.exists(extra):
            continue
        try:
            with open(extra, encoding="utf-8") as f:
                payload = json.load(f)
            fast += payload.get("channels") or []
            if extra == "xtream.json":
                local_sources = [p.get("label") or p.get("key") or "?" for
                                 p in (payload.get("providers") or [])]
        except Exception as e:
            print(f"  ⚠ {extra} illisible ({e}) : ignoré")
        urls_known = {u for c in out for u in c["streams"]}
        names_known = {(norm_name(c["name"]), c["country"]) for c in out}
        added = 0
        # Même chaîne servie par un autre tuyau (Pluto vs Samsung vs app officielle) :
        # c'est une source de plus, on l'ajoute à la chaîne existante au lieu de la
        # masquer — sinon FIFA+, beIN XTRA, CBS Sports… n'ont qu'un seul lien.
        by_name = {(norm_name(c["name"]), c["country"]): c for c in out}
        links_added = 0
        for c in fast:
            if not c.get("streams") or c["streams"][0] in urls_known:
                continue
            key = (norm_name(c.get("name")), c.get("country", ""))
            twin = by_name.get(key)
            if twin is not None:
                if len(twin["streams"]) < 3 and c["streams"][0] not in twin["streams"]:
                    twin["streams"].append(c["streams"][0])
                    urls_known.add(c["streams"][0])
                    links_added += 1
                continue
            # Même règle que pour les chaînes iptv-org : on ordonne les flux et on
            # garde un flux sur port joignable en tête (sinon FIFA+ etc. héritent
            # d'une adresse que le proxy ne peut pas ouvrir).
            links = sorted(c["streams"][:3], key=lambda u: 0 if proxy_reachable(u) else 1)
            out.append({
                "id": c["id"], "name": c["name"], "logo": c.get("logo", ""),
                "country": c.get("country", ""), "cats": c.get("cats") or ["general"],
                "streams": links,
            })
            urls_known.update(c["streams"])
            by_name[key] = out[-1]
            added += 1
        print(f"✅ {added} chaînes FAST ajoutées, {links_added} sources supplémentaires "
              f"pour des chaînes déjà présentes (sport / cinéma / divertissement)")

    # Contrôle réseau : on ne publie que des flux qui répondent vraiment.
    print("\n\n  Contrôle des flux (une requête par flux) :", flush=True)
    all_urls = [u for c in out for u in c["streams"]]
    alive = set(probe_streams(all_urls))
    before = len(out)
    for c in out:
        c["streams"] = [u for u in c["streams"] if u in alive]
    out = [c for c in out if c["streams"]]
    print(f"✅ {len(alive)}/{len(all_urls)} flux répondent · "
          f"{before - len(out)} chaînes sans flux vivant retirées")

    # Dernier passage : même les flux ajoutés après coup (FAST, fournisseurs)
    # sont réordonnés — la promesse « le flux qui marche en premier » doit tenir
    # pour tous, pas seulement pour les chaînes iptv-org.
    for c in out:
        c["streams"].sort(key=lambda u: 0 if proxy_reachable(u) else 1)

    out.sort(key=lambda c: c["name"].lower())

    data = {
        "generated": "iptv-org",
        "channels": out,
        "countries": {k: countries.get(k, k) for k in sorted(used_countries)},
        "categories": {k: categories.get(k, k) for k in sorted(used_cats)},
    }
    # Trace explicite : les flux d'un fournisseur local portent ses identifiants.
    # Ce data.json-là reste sur la machine et ne doit pas être publié.
    if local_sources:
        data["local_sources"] = local_sources
        data["contains_credentials"] = True

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    with_logo = sum(1 for c in out if c["logo"])
    print(f"\n✅ {len(out)} chaînes avec flux vidéo ({with_logo} avec logo) → data.json")
    if local_sources:
        print(f"  ⚠ Source locale fusionnée ({', '.join(local_sources)}) : data.json contient "
              f"des identifiants de connexion.\n    Ne le commitez pas et ne le déployez pas "
              f"publiquement (le catalogue du dépôt reste celui des chaînes libres).")

    # ---- Guide des programmes + programmes chauds ----
    print("\nRécupération des guides TV (EPG) :")
    epg, hot = fetch_epg({c["id"] for c in out})
    with open("epg.json", "w", encoding="utf-8") as f:
        json.dump(epg, f, ensure_ascii=False, separators=(",", ":"))
    print(f"✅ Guide TV : {len(epg)} chaînes → epg.json")

    # ---- Programmes chauds à la une ----
    ch_map = {c["id"]: c for c in out}
    seen = set()
    hot_list = []
    for p in sorted(hot, key=lambda p: p["start"]):
        if p["cid"] in seen:
            continue  # une seule entrée chaude par chaîne pour la une
        ch = ch_map.get(p["cid"])
        if not ch:
            continue
        seen.add(p["cid"])
        hot_list.append({
            "cid": p["cid"],
            "name": ch["name"],
            "logo": ch["logo"],
            "country": ch["country"],
            "title": p["title"],
            "start": p["start"],
            "stop": p["stop"],
            "cat": p["cat"],
            "catLabel": CAT_LABEL[p["cat"]],
            "match": p.get("match", False),
            "teamA": p.get("teamA"),
            "teamB": p.get("teamB"),
            "comp": p.get("comp"),
            "compPrio": p.get("compPrio", 99),
        })
    # Priorité d'affichage : matchs de Ligue des Champions en tête, puis sport, film, kids, info
    cat_prio = {"sport": 1, "film": 2, "kids": 3, "info": 4}
    hot_list.sort(key=lambda p: (
        0 if (p["match"] and p["compPrio"] == 0) else 1,
        p["compPrio"] if p["match"] else 0,
        cat_prio.get(p["cat"], 9),
        p["start"],
    ))
    # Limite les infos pour garder la une centrée sur les vrais programmes chauds
    hot_list = [p for p in hot_list if p["cat"] != "info"] + \
               [p for p in hot_list if p["cat"] == "info"][:10]
    matches = [p for p in hot_list if p["match"]]
    with open("hot.json", "w", encoding="utf-8") as f:
        json.dump({"programs": hot_list, "matches": matches,
                   "updated": int(datetime.now(timezone.utc).timestamp())},
                  f, ensure_ascii=False, separators=(",", ":"))
    by_cat = defaultdict(int)
    for p in hot_list:
        by_cat[p["cat"]] += 1
    print(f"✅ Programmes chauds : {len(hot_list)} ({dict(by_cat)}) — "
          f"matchs : {len(matches)} → hot.json")
    if matches:
        print("   ↑ Matchs à la une :")
        for m in matches[:10]:
            print(f"     - {m['comp'] or 'Match'} : {m['teamA']} vs {m['teamB']} ({m['name']})")

    # ---- Événements sportifs AGENCE-BUZZLE (Ligue des Champions + chaînes payantes) ----
    print("\nRécupération des événements sportifs AGENCE-BUZZLE :")
    playable_ids = {c["id"] for c in out}
    ag_events = fetch_ag_events(playable_ids)
    # Tri : Ligue des Champions d'abord, puis par date, football en priorité
    def ev_prio(e):
        comp = (e["competition"] or "").lower()
        ucl = 0 if "champions" in comp else 1
        return (ucl, 0 if e["sport"] == "football" else 1, e["start"] or 0)
    ag_events.sort(key=ev_prio)
    # On ne publie que les matchs réellement regardables gratuitement : au moins
    # une chaîne du catalogue les diffuse. Les affiches « payant » (Canal+, beIN…
    # absentes de data.json) ne sont plus affichées.
    ag_events = [e for e in ag_events
                 if e["playable"] and any(c["playable"] for c in e["channels"])]
    with open("matchs.json", "w", encoding="utf-8") as f:
        json.dump({"events": ag_events,
                   "updated": int(datetime.now(timezone.utc).timestamp())},
                  f, ensure_ascii=False, separators=(",", ":"))
    foot = [e for e in ag_events if e["sport"] == "football"]
    ucl = [e for e in ag_events if "champions" in (e["competition"] or "").lower()]
    jouable = [e for e in ag_events if e["playable"]]
    print(f"✅ {len(ag_events)} événements ({len(foot)} foot, {len(ucl)} Ligue des Champions, "
          f"{len(jouable)} diffusables en direct) → matchs.json")
    psg = [e for e in ag_events if "psg" in (e["home"] + e["away"]).lower()]
    for e in psg:
        chs = ", ".join(c["name"] for c in e["channels"][:3])
        print(f"   ↑ {e['competition']} : {e['homeShort']} vs {e['awayShort']} "
              f"({chs}) — jouable: {e['playable']}")


if __name__ == "__main__":
    main()
