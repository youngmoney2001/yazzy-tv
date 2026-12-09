#!/usr/bin/env python3
"""Mesure de disponibilité géographique via un point de sortie contrôlé.

Aucun proxy public tiers n'est téléchargé ou utilisé : un proxy public inconnu
peut observer le trafic et ses réponses ne constituent pas une preuve de droits
de diffusion. Sans GEOPROXY, le statut reste explicitement « unknown ».
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

TIMEOUT = 8
PROXY_PORTS = {80, 8080, 8880, 2052, 2082, 2086, 2095, 443, 8443, 2053, 2083, 2087, 2096}


def head_alive(url: str, opener=None, timeout=TIMEOUT) -> bool:
    """Un 2xx/206 avec contenu média ou playlist est un signal de réponse."""
    req = urllib.request.Request(url, headers={
        "User-Agent": "YazzyTV/1.0",
        "Accept": "application/vnd.apple.mpegurl,application/x-mpegURL,video/*,audio/*,*/*;q=0.5",
        "Range": "bytes=0-1023",
    })
    try:
        with (opener or urllib.request).urlopen(req, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            ctype = (response.headers.get("Content-Type") or "").lower()
            body = response.read(1024)
        if status not in (200, 206) or not body:
            return False
        if ctype.startswith(("image/", "text/html")):
            return False
        signatures = (
            body.startswith(b"#EXTM3U"), body.startswith(b"ID3"),
            body.startswith(b"OggS"), body.startswith(b"RIFF"),
            body.startswith(b"\x1aE\xdf\xa3"), b"ftyp" in body[:16],
        )
        return ("mpegurl" in ctype or "video/" in ctype or "audio/" in ctype
                or any(signatures))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def build_opener(proxy: str):
    parsed = urlparse(proxy)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("GEOPROXY doit être une URL HTTP(S) valide")
    return urllib.request.build_opener(urllib.request.ProxyHandler({
        "http": proxy, "https": proxy
    }))


def proxy_country(opener, timeout=8):
    """Vérifie que le point de sortie configuré est réellement dans le pays demandé."""
    req = urllib.request.Request(
        "https://ipwho.is/",
        headers={"User-Agent": "YazzyTV/1.0", "Accept": "application/json"},
    )
    with opener.open(req, timeout=timeout) as response:
        payload = json.load(response)
    if not payload.get("success", False):
        return None
    return str(payload.get("country_code") or "").upper()


def load_channels():
    with open("data.json", encoding="utf-8") as f:
        return json.load(f)["channels"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--country", default="CM")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    country = args.country.upper()
    proxy = os.environ.get("GEOPROXY", "").strip()
    output = "geo.json"

    if not proxy:
        print("GEOPROXY absent : aucune sonde géographique contrôlée. Statut unknown.")
        data = {}
        if os.path.exists(output):
            try:
                with open(output, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                pass
        data.update({"status": "unknown", "reason": "no_controlled_probe",
                     "country": country, "date": time.strftime("%Y-%m-%d %H:%M")})
        with open(output, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        return

    opener = build_opener(proxy)
    actual_country = proxy_country(opener)
    if actual_country != country:
        raise SystemExit(
            f"GEOPROXY sort dans {actual_country or 'un pays inconnu'}, pas {country} ; geo.json inchangé."
        )
    channels = load_channels()
    urls = list(dict.fromkeys(
        url for channel in channels for url in channel.get("streams", [])
        if urlparse(url).scheme in ("http", "https")
        and (urlparse(url).port is None or urlparse(url).port in PROXY_PORTS)
    ))
    if args.limit:
        urls = urls[:max(0, args.limit)]
    print(f"{len(urls)} flux à tester via le point de sortie contrôlé ({country})")
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda url: head_alive(url, opener), urls))
    reachable = sorted(url for url, ok in zip(urls, results) if ok)

    data = {}
    if os.path.exists(output):
        try:
            with open(output, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            pass
    data[country.lower()] = reachable
    data.update({"status": "measured", "country": country,
                 "checked": len(urls), "reachable": len(reachable),
                 "date": time.strftime("%Y-%m-%d %H:%M")})
    with open(output, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(reachable)}/{len(urls)} flux répondent via la sonde contrôlée.")


if __name__ == "__main__":
    main()
