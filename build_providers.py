#!/usr/bin/env python3
"""
Yazzy TV — Fournisseurs de sport demandés nommément : FIFA+, DAZN, SportyTV.

Ces trois-là ont leurs propres applications/chaînes gratuites. On les cherche
dans les flux publics (iptv-org, service communautaire de liens libres) pour
avoir TOUJOURS une entrée, même si les grilles Pluto/Samsung ne les listent pas
ce jour-là. Résultat : providers.json, fusionné par build_data.py comme fast.json.

- FIFA+        : plateforme gratuite de la FIFA (matchs, documentaires)
- DAZN        : chaînes FAST gratuites (Ringside, Rise, Combat, Darts…)
- SportyTV    : sport gratuit (Sporty Group), Afrique + chaîne tchèque publique
                « Sporty TV » (antik.sk) relayée par iptv-org

Utilisation : python3 build_providers.py
"""
import json
import os
import re
import urllib.request

# Playlists de pays d'iptv-org (flux libres, vérifiés par la sonde ensuite)
COUNTRIES = ["us", "gb", "fr", "de", "it", "es", "cz", "sk", "ng", "ke", "za", "gh", "cm", "ca", "br"]
BASE = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/{}.m3u"
CACHE = ".providers_cache"

# nom recherché → (clé fournisseur, nom affiché, pays par défaut)
PATTERNS = [
    (re.compile(r"fifa\+?\s*(plus)?", re.I), "fifa", "FIFA+", "US"),
    (re.compile(r"\bdazn\b", re.I), "dazn", None, ""),          # on garde le nom exact
    (re.compile(r"sporty\s*tv", re.I), "sporty", "SportyTV", "CZ"),
]


def fetch(code):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{code}.m3u")
    try:
        req = urllib.request.Request(BASE.format(code), headers={"User-Agent": "YazzyTV/1.0"})
        with urllib.request.urlopen(req, timeout=45) as r:
            text = r.read().decode("utf-8", errors="ignore")
        if "#EXTM3U" not in text:
            raise ValueError("playlist inattendue")
        open(path, "w", encoding="utf-8").write(text)
        return text
    except Exception as e:
        if os.path.exists(path):
            print(f"  ⚠ {code}: {e} → cache utilisé")
            return open(path, encoding="utf-8", errors="ignore").read()
        print(f"  ⚠ {code}: {e} → ignoré")
        return ""


def parse(text):
    out, attrs, name = [], {}, ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
            name = line.rsplit(",", 1)[-1].strip()
        elif line.startswith("http"):
            out.append((attrs, name, line))
            attrs, name = {}, ""
    return out


def slug(x):
    return re.sub(r"[^a-z0-9]+", "-", (x or "").lower()).strip("-") or "chaine"


def main():
    found = {}
    for code in COUNTRIES:
        text = fetch(code)
        if not text:
            continue
        kept = 0
        for attrs, name, url in parse(text):
            for rx, key, label, default_country in PATTERNS:
                if not rx.search(name):
                    continue
                clean = re.sub(r"\s*\(.*?\)\s*", " ", name).strip()   # « FIFA+ (1080p) »
                cid = f"prov:{key}-{slug(attrs.get('tvg-id') or clean)}"
                if cid in found:
                    break
                # « Sporty TV » tchèque uniquement si l'identifiant le confirme
                if key == "sporty" and "sportytv.cz" not in (attrs.get("tvg-id", "").lower()) \
                        and code not in ("ng", "ke", "za", "gh", "cm"):
                    break
                found[cid] = {
                    "id": cid,
                    "name": label or clean,
                    "logo": attrs.get("tvg-logo", ""),
                    "country": code.upper() or default_country,
                    "cats": ["sport"],
                    "streams": [url],
                    "provider": key,
                }
                kept += 1
                break
        if kept:
            print(f"  = {code}: {kept} flux")

    if not found:
        print("\n⚠ aucun flux trouvé : providers.json laissé en l'état")
        return
    data = {"generated": "providers", "channels": list(found.values())}
    json.dump(data, open("providers.json", "w", encoding="utf-8"), ensure_ascii=False,
              separators=(",", ":"))
    by = {}
    for c in data["channels"]:
        by[c["provider"]] = by.get(c["provider"], 0) + 1
    print(f"\n✅ {len(data['channels'])} flux : " + " · ".join(f"{k} {v}" for k, v in by.items())
          + " → providers.json")


if __name__ == "__main__":
    main()
