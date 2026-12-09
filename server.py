#!/usr/bin/env python3
"""
Yazzy TV — Serveur local : fichiers statiques + proxy de flux TV.

- /            → fichiers du dossier (index.html, data.json, hls.min.js, fa/...)
- /stream/<URL> → proxy : récupère un flux distant avec un User-Agent navigateur,
  ajoute les en-têtes CORS. Pour les playlists M3U8, REÉCRITE les URLs (segments,
  sous-playlists, clés, maps) pour qu'elles passent toutes par le proxy — sinon
  HLS.js/Safari les récupère en direct et le CORS échoue.

Lancer :  python3 server.py [port]
"""
import gzip
import io
import os
import sys
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, unquote, quote, urljoin

BASE = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")

# Beaucoup de CDN refusent (403) une requête qui n'a pas l'air d'un navigateur :
# UA + Accept + Accept-Language + Referer/Origin de la source. C'est LA cause des
# chaînes qui ne démarrent jamais alors que le lien existe.
BROWSER_HEADERS = {
    "User-Agent": UA,
    "Accept": "*/*",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Accept-Encoding": "identity",  # pas de gzip : nécessaire pour relire/réécrire les playlists
    "Connection": "keep-alive",
}


def source_headers(url: str) -> dict:
    """En-têtes « navigateur venu de la source elle-même » (Referer + Origin)."""
    h = dict(BROWSER_HEADERS)
    try:
        p = urlparse(url)
        if p.scheme in ("http", "https") and p.netloc:
            origin = f"{p.scheme}://{p.netloc}"
            h["Referer"] = origin + "/"
            h["Origin"] = origin
    except Exception:
        pass
    return h


def rewrite_playlist(text: str, base_url: str) -> str:
    """Rewrite toutes les URLs d'une playlist M3U8 pour passer par le proxy.

    - URI="..." (dans #EXT-X-MEDIA, #EXT-X-KEY, #EXT-X-MAP, #EXT-X-I-FRAME-STREAM-INF)
    - Lignes de URI seules (variantes #EXT-X-STREAM-INF, segments, etc.)
    Les URLs absolues et relatives sont normalisées puis encodées.

    Les URLs produites sont RELATIVES (pas de "/stream/" en dur) : les playlists
    fonctionnent donc aussi bien quand le proxy est servi à la racine du site que
    lorsqu'il est appelé depuis une autre origine (proxy externe, Cloud Run…).
    """
    out_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        # URI="url" dans les tags
        if 'URI="' in stripped:
            def repl_uri(m):
                raw = m.group(1)
                resolved = urljoin(base_url, raw)
                return 'URI="' + quote(resolved, safe="") + '"'
            new_line = re.sub(r'URI="([^"]+)"', repl_uri, line)
            out_lines.append(new_line)
            continue
        # Ligne de URI seule (segment / variante / playlist)
        if stripped and not stripped.startswith("#"):
            resolved = urljoin(base_url, stripped)
            out_lines.append(quote(resolved, safe=""))
            continue
        out_lines.append(line)
    return "\n".join(out_lines)


import re  # noqa: E402


class YazzyHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE, **kwargs)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def serve_static_gzip(self):
        """Sert les fichiers statiques textuels en gzip si le client l'accepte.
        Réduit drastiquement data.json / epg.json / content.json pour le navigateur."""
        if "gzip" not in self.headers.get("Accept-Encoding", "").lower():
            return False
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return False
        ext = path.lower().rsplit(".", 1)[-1] if "." in path else ""
        ctype = {
            "json": "application/json",
            "js": "application/javascript",
            "mjs": "application/javascript",
            "css": "text/css",
            "html": "text/html",
            "htm": "text/html",
            "svg": "image/svg+xml",
            "xml": "application/xml",
            "woff": "font/woff",
            "woff2": "font/woff2",
            "ttf": "font/ttf",
        }.get(ext, "application/octet-stream")
        if ctype == "application/octet-stream":
            return False
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            return False
        comp = gzip.compress(raw, compresslevel=6)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Accept-Encoding")
        if len(comp) < len(raw):
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(comp)))
        else:
            self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if len(comp) < len(raw):
            self.wfile.write(comp)
        else:
            self.wfile.write(raw)
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/stream/"):
            self.proxy(parsed.path[len("/stream/"):])
            return
        # Service statique (avec gzip si accepté)
        if self.serve_static_gzip():
            return
        super().do_GET()

    def proxy(self, encoded_url):
        """Proxy de flux : /stream/<URL encodée> → contenu distant avec CORS."""
        url = unquote(encoded_url)
        # Sonde de disponibilité : le client vérifie que /stream/ est bien un proxy
        # et non la page d'accueil d'un hébergeur statique (marqueur « yazzy-proxy »).
        if url in ("__health", "/__health", ""):
            body = b"yazzy-proxy: ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if not url.startswith("http"):
            self.send_error(400, "URL invalide")
            return
        try:
            req = urllib.request.Request(url, headers=source_headers(url))
            with urllib.request.urlopen(req, timeout=20) as resp:
                # URL finale après redirections : les URLs relatives d'une playlist
                # doivent être résolues par rapport à ELLE, pas à l'URL demandée.
                final_url = resp.geturl() or url
                data = resp.read()
                enc = resp.headers.get("Content-Encoding", "").lower()
                if "gzip" in enc:
                    data = gzip.decompress(data)
                    enc = ""
                ctype = resp.headers.get("Content-Type", "application/octet-stream")
                self.send_response(200)
                if enc:
                    self.send_header("Content-Encoding", enc)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                # Reécriture des playlists M3U8
                if ("mpegurl" in ctype.lower() or ctype.endswith("m3u8")
                        or data.lstrip()[:7] == b"#EXTM3U"):
                    try:
                        text = data.decode("utf-8", errors="ignore")
                        self.wfile.write(rewrite_playlist(text, final_url).encode("utf-8"))
                    except Exception:
                        self.wfile.write(data)
                else:
                    self.wfile.write(data)
                self.wfile.flush()
        except urllib.error.HTTPError as e:
            # 4xx/5xx de la source : signalé tel quel, le client tente le flux suivant
            self.send_error(e.code, f"Source HTTP {e.code}")
        except Exception as e:
            self.send_error(504, f"Flux injoignable : {e}")

    def log_message(self, fmt, *args):
        print(f"[{self.address_string()}] {fmt % args}", flush=True)


if __name__ == "__main__":
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), YazzyHandler)
    print(f"Yazzy TV — http://0.0.0.0:{PORT}  (statique + proxy réécrivant /stream/)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur Yazzy TV")
