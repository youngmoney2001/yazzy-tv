#!/usr/bin/env python3
"""Contrôle prudent du répertoire football Yazzy TV.

Les pages officielles sont sondées séparément des flux vidéo. Un flux ne peut
être testé/relayé que s'il est explicitement déclaré avec une autorisation de
retransmission et un hôte autorisé dans sports_sources.json.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "sports_sources.json"
OUTPUT = ROOT / "sports_health.json"
TIMEOUT = 12
UA = "YazzyTV-SportsHealth/1.0 (+https://github.com/youngmoney2001/yazzy-tv)"


def valid_https(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password
    except (TypeError, ValueError):
        return False


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse les redirections de flux vers un hôte non approuvé."""
    def __init__(self, allowed_hosts: set[str]):
        super().__init__()
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not valid_https(newurl):
            raise urllib.error.URLError("redirect_scheme_rejected")
        host = (urlparse(newurl).hostname or "").lower()
        if host not in self.allowed_hosts:
            raise urllib.error.URLError("redirect_host_not_allowlisted")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def probe(url: str, expect_stream: bool = False, allowed_hosts: set[str] | None = None) -> dict:
    """Sonde légère ; ne télécharge jamais un média complet."""
    headers = {"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "identity"}
    if expect_stream:
        headers["Range"] = "bytes=0-2047"
    request = urllib.request.Request(url, headers=headers, method="GET")
    started = time.monotonic()
    try:
        if expect_stream:
            allowed_hosts = allowed_hosts or set()
            initial_host = (urlparse(url).hostname or "").lower()
            if initial_host not in allowed_hosts:
                return {"status": "blocked_by_policy"}
            opener = urllib.request.build_opener(_AllowlistedRedirectHandler(allowed_hosts))
            response_context = opener.open(request, timeout=TIMEOUT)
        else:
            response_context = urllib.request.urlopen(request, timeout=TIMEOUT)
        with response_context as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
            sample = response.read(2048 if expect_stream else 512)
            final_host = (urlparse(response.geturl()).hostname or "").lower()
            elapsed = round((time.monotonic() - started) * 1000)
            if not expect_stream:
                return {"status": "reachable" if 200 <= status < 400 else "unavailable",
                        "http_status": status, "latency_ms": elapsed}
            is_hls = (b"#EXTM3U" in sample[:256] or "mpegurl" in content_type
                      )
            is_mp4 = ("video/mp4" in content_type or
                      (len(sample) >= 8 and sample[4:8] == b"ftyp"))
            playable = status in (200, 206) and (is_hls or is_mp4)
            return {"status": "playable_candidate" if playable else "not_verified",
                    "http_status": status, "content_type": content_type,
                    "format": "hls" if is_hls else ("mp4" if is_mp4 else "unknown"),
                    "final_host": final_host, "latency_ms": elapsed}
    except urllib.error.HTTPError as exc:
        return {"status": "unavailable", "http_status": exc.code}
    except Exception as exc:  # réseau, DNS, TLS, timeout
        return {"status": "unavailable", "error": type(exc).__name__}


def main() -> int:
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    allowed_hosts = {str(h).lower() for h in data.get("allowed_stream_hosts", [])}
    results = []
    for source in data.get("free", []):
        name, url = source.get("name", ""), source.get("url", "")
        if not name or not valid_https(url):
            print(f"Entrée ignorée (nom/URL HTTPS invalide): {name!r}", file=sys.stderr)
            continue
        entry = {"id": source.get("id", name.lower().replace(" ", "-")),
                 "name": name, "site": probe(url), "playback": "not_configured",
                 "checked_at": datetime.now(timezone.utc).isoformat()}
        playback_url = source.get("playback_url")
        if playback_url:
            host = (urlparse(playback_url).hostname or "").lower() if valid_https(playback_url) else ""
            explicitly_authorized = (source.get("rights_status") == "authorized"
                                     and source.get("relay_allowed") is True)
            if not explicitly_authorized or not host or host not in allowed_hosts:
                entry["playback"] = "blocked_by_policy"
            else:
                stream_result = probe(playback_url, expect_stream=True, allowed_hosts=allowed_hosts)
                if stream_result.get("final_host", "") not in allowed_hosts:
                    entry["playback"] = "blocked_by_policy"
                else:
                    entry["playback"] = stream_result
        results.append(entry)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "meaning": {
            "reachable": "Le site officiel répond ; cela ne prouve pas qu'un direct est disponible.",
            "playable_candidate": "Réponse compatible HLS/MP4 ; tester encore dans le lecteur et depuis le pays cible.",
            "not_configured": "Aucune URL de flux autorisée n'a été configurée pour cette source.",
            "blocked_by_policy": "Flux refusé : autorisation ou hôte/redirection non approuvé."
        },
        "sources": results
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(results)} sites officiels contrôlés → {OUTPUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
