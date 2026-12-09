#!/usr/bin/env python3
"""Chiffres mesurés du catalogue publié — source unique de vérité.

    python3 stats.py            # tableau lisible
    python3 stats.py --json     # même chose en JSON (pour un script)

Pourquoi ce script : les chiffres écrits à la main dans un README vieillissent
mal (le catalogue change à chaque rafraîchissement : 9 533 chaînes un jour,
9 514 le lendemain). Ici tout est recalculé depuis data.json avec les règles
réelles du site (PROXY_PORTS / proxy_reachable), donc rien ne peut être
« arrondi en notre faveur ».

Rappel de ce que ces chiffres disent, et ne disent pas :
  - « lisible » = https + port que le proxy sait joindre. C'est un plafond
    TECHNIQUE, pas une garantie de lecture : le diffuseur peut géobloquer.
  - la seule mesure de lecture réelle est le bouton « Vérifier » du site,
    qui teste depuis la connexion de l'utilisateur.
"""
import json
import sys

from build_data import proxy_reachable

# Hébergeurs / relais connus pour servir des chaînes FAST sans filtrage par pays.
CDN_HINTS = (
    "wurl.com", "pluto.tv", "samsung", "jmp2.uk", "amagi", "akamaized",
    "cloudfront", "fastly", "rpnation", "streamready", "dai.google",
    "googleusercontent", "jwplayer", "mux.com", "bitmovin",
)

# Ports que le proxy ne joint pas, comptés séparément (les autres sont dans
# PROXY_PORTS et ne dépendent que du proxy). Utilisé seulement pour un détail.
DEAD_PORTS = (8000, 8081, 1935, 1936, 1929, 5443)


def load(path="data.json"):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["channels"]


def port_of(url):
    try:
        from urllib.parse import urlparse

        u = urlparse(url)
        return u.port or (443 if u.scheme == "https" else 80)
    except Exception:
        return None


def measure(channels):
    total = len(channels)
    reachable = [c for c in channels if any(proxy_reachable(u) for u in c["streams"])]
    playable = [
        c for c in channels
        if any(u.startswith("https://") and proxy_reachable(u) for u in c["streams"])
    ]
    via_cdn = [
        c for c in playable
        if any(any(h in u.lower() for h in CDN_HINTS) for u in c["streams"])
    ]
    streams = [u for c in channels for u in c["streams"]]
    return {
        "channels": total,
        "port_reachable": len(reachable),
        "playable": len(playable),
        "playable_pct": round(100 * len(playable) / total, 1) if total else 0.0,
        "via_cdn": len(via_cdn),
        "direct": len(playable) - len(via_cdn),
        "blocked_http_or_port": total - len(playable),
        "streams": len(streams),
        # Seuls les ports comptent ici : un flux http:// sur le port 80 est
        # joignable par le proxy (il n'est donc pas dans ce total).
        "streams_on_dead_port": sum(1 for u in streams if port_of(u) in DEAD_PORTS),
    }


def main():
    channels = load()
    m = measure(channels)
    if "--json" in sys.argv:
        print(json.dumps(m, ensure_ascii=False, indent=2))
        return

    def num(n):
        return f"{n:,}".replace(",", " ")          # 9 514, à la française

    def line(label, value, pct=False):
        extra = f"  ({m['playable_pct']} %)" if pct else ""
        print(f"  {label:<44} {num(value):>7}{extra}")

    print("\nYazzy TV — chiffres mesurés sur data.json\n")
    line("Chaînes publiées", m["channels"])
    line("Joignables via le Worker (port autorisé)", m["port_reachable"])
    line("Techniquement lisibles (https + port)", m["playable"], pct=True)
    line("  … via un CDN / relais", m["via_cdn"])
    line("  … source directe (géoblocage possible)", m["direct"])
    line("Injouables d'office (http seul, port refusé)", m["blocked_http_or_port"])
    print(f"\n  Flux au total : {num(m['streams'])}")
    print(f"  Flux sur un port que le proxy ne joint pas : {num(m['streams_on_dead_port'])}")
    print("\n  « Lisible » = plafond technique, PAS une garantie : le diffuseur peut")
    print("  géobloquer. La seule mesure réelle reste le bouton « Vérifier » du site.\n")


if __name__ == "__main__":
    main()
