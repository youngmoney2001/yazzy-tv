#!/usr/bin/env python3
"""
Yazzy TV — Quelles chaînes répondent VRAIMENT depuis le Cameroun ?

Beaucoup de flux répondent depuis l'Europe (et depuis les serveurs GitHub) mais
sont géobloqués en Afrique centrale : le site les affiche alors que le lecteur
n'obtient rien. Ce script teste les flux **avec une sortie réseau camerounaise**
(proxy public, pays passé en paramètre) et écrit `geo.json` :

    {"cm": {"ok": ["url1", ...], "checked": 1234, "date": "..."}}

Le workflow du projet l'appelle avec un proxy du Cameroun quand il en trouve un
(voir .github/workflows/geo-check.yml). Sans proxy joignable, le fichier n'est
pas modifié : le site continue de fonctionner comme avant.

Utilisation :
    python3 geo_check.py                     # pays par défaut : CM
    GEOPROXY=http://ip:port python3 geo_check.py --country CM
    python3 geo_check.py --limit 300         # test rapide
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

COUNTRY = "CM"
LIMIT = 0
TIMEOUT = 8

# Sources publiques de proxys gratuits (listes ouvertes, mises à jour en continu).
GEO_SOURCES = [
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
]
# Vérification du pays de sortie : renvoie le code pays de l'IP publique.
GEO_IP_API = "http://ip-api.com/json/?fields=countryCode,query"

PROXY_PORTS = {80, 8080, 8880, 2052, 2082, 2086, 2095, 443, 8443, 2053, 2083, 2087, 2096}


def head_alive(url: str, opener=None, timeout=TIMEOUT) -> bool:
    """Le flux répond-il, avec un contenu qui ressemble à du direct ?"""
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept": "*/*",
    })
    try:
        with (opener or urllib.request).urlopen(req, timeout=timeout) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            head = r.read(64)
        if ctype.startswith(("image/", "text/html")):
            return False
        return bool(head) or "video" in ctype
    except urllib.error.HTTPError as e:
        return e.code in (401, 403)   # filtre anti-bot, pas forcément géobloqué
    except Exception:
        return False


def build_opener(proxy: str):
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    return urllib.request.build_opener(handler)


def proxy_country(proxy: str, timeout=6):
    """Code pays de sortie du proxy (« CM »…), ou None."""
    try:
        opener = build_opener(proxy)
        with opener.open(GEO_IP_API, timeout=timeout) as r:
            return (json.load(r) or {}).get("countryCode")
    except Exception:
        return None


def find_geo_proxy(country: str, want=6):
    """Cherche des proxys de sortie camerounaise dans les listes publiques."""
    import random

    candidates = []
    for src in GEO_SOURCES:
        if len(candidates) >= 400:
            break
        try:
            req = urllib.request.Request(src, headers={"User-Agent": "YazzyTV/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                lines = r.read().decode("utf-8", errors="ignore").splitlines()
        except Exception as e:
            print(f"  ⚠ liste {src.split('/')[2]} : {e}")
            continue
        for line in lines:
            line = line.strip()
            if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}:\d{2,5}", line):
                candidates.append("http://" + line)
    random.shuffle(candidates)
    print(f"  {len(candidates)} proxys candidats → vérification du pays")
    found = []

    def check(p):
        if proxy_country(p) == country:
            return p
        return None

    with ThreadPoolExecutor(max_workers=40) as ex:
        for res in ex.map(check, candidates[:400]):
            if res:
                found.append(res)
                print(f"  ✓ proxy {country} : {res}")
                if len(found) >= want:
                    break
    return found


def load_channels():
    with open("data.json", encoding="utf-8") as f:
        return json.load(f)["channels"]


def main():
    global COUNTRY, LIMIT
    for i, a in enumerate(sys.argv):
        if a == "--country" and i + 1 < len(sys.argv):
            COUNTRY = sys.argv[i + 1].upper()
        if a == "--limit" and i + 1 < len(sys.argv):
            LIMIT = int(sys.argv[i + 1])

    channels = load_channels()
    urls = []
    for c in channels:
        for u in c["streams"]:
            p = urlparse(u)
            if p.scheme in ("http", "https") and p.port in PROXY_PORTS and u not in urls:
                urls.append(u)
    if LIMIT:
        # échantillon aléatoire : un préfixe alphabétique biaiserait le résultat
        import random
        random.seed(42)
        urls = random.sample(urls, min(LIMIT, len(urls)))
    print(f"{len(urls)} flux (ports atteignables) à tester en sortie {COUNTRY}")

    # 1) référence : combien répondent depuis la machine actuelle (sans proxy)
    print("\n  Référence (sans proxy)…")
    with ThreadPoolExecutor(max_workers=32) as ex:
        baseline = sum(ex.map(head_alive, urls))
    print(f"  {baseline}/{len(urls)} répondent sans proxy")

    # 2) proxys du pays visé
    proxy_env = os.environ.get("GEOPROXY", "").strip()
    proxies = [proxy_env] if proxy_env else find_geo_proxy(COUNTRY)
    if not proxies:
        print(f"\n⚠ aucun proxy {COUNTRY} joignable : geo.json inchangé "
              f"(rien n'est publié de faux)")
        return

    # 3) le même test, en sortie camerounaise
    ok = []
    for proxy in proxies[:3]:
        opener = build_opener(proxy)
        with ThreadPoolExecutor(max_workers=12) as ex:
            results = list(ex.map(lambda u: head_alive(u, opener), urls))
        got = [u for u, good in zip(urls, results) if good]
        ok = sorted(set(ok) | set(got))
        print(f"  via {proxy} : {len(got)} flux répondent")
        if len(ok) > len(urls) * 0.5:
            break

    data = {"checked": len(urls), "baseline": baseline, "date": time.strftime("%Y-%m-%d %H:%M")}
    if os.path.exists("geo.json"):
        try:
            data.update({k: v for k, v in json.load(open("geo.json", encoding="utf-8")).items()
                         if k not in data})
        except Exception:
            pass
    data[COUNTRY.lower()] = sorted(ok)
    with open("geo.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"\n✅ {len(ok)}/{len(urls)} flux répondent depuis {COUNTRY} → geo.json")


if __name__ == "__main__":
    main()
