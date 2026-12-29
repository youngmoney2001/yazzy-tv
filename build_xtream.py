#!/usr/bin/env python3
"""
Yazzy TV — Import d'un fournisseur TV par API Xtream Codes ou playlist M3U.

Ce script ne contient AUCUNE source : il lit une configuration locale que
l'exploitant du portail renseigne lui-même, et refuse d'importer un fournisseur
qui n'a pas déclaré ses droits de diffusion.

Pourquoi un garde-fou ? Yazzy TV ne publie que des flux libres et légaux
(cf. clean_unplayable.py, sports_sources.json). Brancher un panneau IPTV payant
qui rediffuse des chaînes sans autorisation revient à republier des œuvres sans
droit — et à exposer publiquement vos identifiants. Le script applique donc la
même règle que le répertoire sport : un flux ne passe que si une autorisation
est explicitement déclarée, avec titulaire des droits et date.

Configuration : `iptv.local.json` (ignoré par Git, voir iptv.local.example.json)

    {
      "providers": [{
        "key": "mon-fournisseur",
        "label": "Mon fournisseur",
        "kind": "xtream",
        "host": "https://panel.exemple.tld:8080",
        "username": "…",
        "password": "…",
        "country": "CM",
        "authorization": {
          "rights_holder": "Nom de la société titulaire",
          "basis": "licensed-distribution",
          "documented_at": "2026-12-29",
          "evidence": "contrat n°… / lien"
        }
      }]
    }

Bases acceptées pour `authorization.basis` :
    own-service            vous êtes l'éditeur du service et des droits
    licensed-distribution  vous détenez un contrat de redistribution
    public-domain          œuvres du domaine public
    free-public-operator   opérateur public qui autorise la reprise

Sortie : `xtream.json` (ignoré par Git par défaut). Ce fichier contient les URL
de flux, donc vos identifiants : il n'est JAMAIS publié. `build_data.py` le
fusionne automatiquement s'il existe en local.

Utilisation :
    python3 build_xtream.py --list                  # valide la config, n'importe rien
    python3 build_xtream.py                         # import complet (direct + VOD)
    python3 build_xtream.py --include-series        # ajoute les séries (1 appel/série)
    python3 build_xtream.py --verify 20 --drop-dead # sonde 20 flux, retire les morts
    python3 build_xtream.py --kind m3u --out ma.m3u.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "iptv.local.json"
OUTPUT_FILE = ROOT / "xtream.json"
UA = "YazzyTV/1.0 (+https://github.com/youngmoney2001/yazzy-tv)"
TIMEOUT = 25
MAX_STREAMS_PER_CHANNEL = 3

AUTHORIZATION_BASES = {
    "own-service": "service édité par le titulaire lui-même",
    "licensed-distribution": "contrat de redistribution signé",
    "public-domain": "œuvres du domaine public",
    "free-public-operator": "reprise autorisée par un opérateur public",
}

# Texte de catégorie du panneau → catégorie du catalogue Yazzy TV.
CATEGORY_RULES = (
    (("sport", "foot", "soccer", "nba", "nfl", "mlb", "nhl", "ufc", "wwe", "boxe",
      "boxing", "fight", "ppv", "formule 1", "formula", "moto", "rugby", "tennis",
      "cricket", "ligue", "champions"), "sports"),
    (("film", "movie", "cinema", "ciné", "vod", "box office", "prime"), "movies"),
    (("serie", "série", "series", "drama", "novela", "telenovela", "soap"), "series"),
    (("kid", "child", "jeunesse", "enfant", "cartoon", "animation", "anime", "manga",
      "baby", "junior"), "kids"),
    (("news", "info", "actualit", "noticias", "journal", "presse", "24h"), "news"),
    (("doc", "nature", "science", "histor", "discovery", "animal", "wildlife",
      "planete", "planète"), "documentary"),
    (("music", "musique", "radio", "clip", "mtv", "hits"), "music"),
    (("relig", "god", "church", "islam", "quran", "coran", "gospel", "eglise",
      "église", "faith"), "religious"),
    (("shop", "teleshop", "télé-achat"), "shop"),
    (("educat", "learning", "school", "ecole", "école", "university"), "education"),
    (("cook", "cuisine", "food", "gourmet"), "cooking"),
    (("travel", "voyage", "tourism"), "travel"),
    (("weather", "meteo", "météo"), "weather"),
    (("comedy", "comedie", "comédie", "humour", "funny"), "comedy"),
    (("lifestyle", "fashion", "beauty", "mode"), "lifestyle"),
    (("family", "famille"), "family"),
    (("culture", "theatre", "théâtre", "art"), "culture"),
    (("auto", "moteur", "motor"), "auto"),
    (("general", "général", "divers", "mix", "entertainment", "divertissement"), "general"),
)
ADULT_TOKENS = ("adult", "adulte", "xxx", "porn", "eroti", "18+", "sexy", "hustler")
QUALITY_TOKENS = re.compile(r"\b(4K|UHD|FHD|FULL ?HD|HD|SD|H\.?265|HEVC|AVC)\b", re.I)
BRACKET_GROUP = re.compile(r"[\[\(\{][^\]\)\}]{0,24}[\]\)\}]")
COUNTRY_PREFIX = re.compile(r"^\s*(?:[A-Z]{2})\s*[|:\-]\s*")
SEPARATORS = re.compile(r"[|]+")


# --------------------------------------------------------------------------- #
# Petites fonctions pures (testables sans réseau)
# --------------------------------------------------------------------------- #
def mask_secret(value: str, keep: int = 2) -> str:
    """Masque un identifiant pour les journaux."""
    text = str(value or "")
    if len(text) <= keep:
        return "***"
    return text[:keep] + "***"


def redact_url(url: str, *secrets: str) -> str:
    """URL de flux affichable : identifiants remplacés par « *** »."""
    out = str(url or "")
    for secret in secrets:
        if secret:
            out = out.replace(str(secret), "***")
    return out


def clean_name(raw: str) -> str:
    """Nom lisible : sans balises qualité, sans séparateurs parasites."""
    name = unicodedata.normalize("NFKC", str(raw or ""))
    name = BRACKET_GROUP.sub(" ", name)
    name = COUNTRY_PREFIX.sub("", name)
    name = SEPARATORS.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip(" -–—:.,")
    name = QUALITY_TOKENS.sub("", name)
    name = re.sub(r"\s+", " ", name).strip(" -–—:.,")
    return name or str(raw or "").strip()


def is_adult(text: str) -> bool:
    low = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return any(token in low for token in ADULT_TOKENS)


def map_category(*labels: str) -> list[str]:
    """Catégories du catalogue déduites des libellés du panneau."""
    found: list[str] = []
    for label in labels:
        low = unicodedata.normalize("NFKD", str(label or "")).encode("ascii", "ignore").decode().lower()
        for tokens, category in CATEGORY_RULES:
            if category in found:
                continue
            if any(token in low for token in tokens):
                found.append(category)
    return found or ["general"]


def normalize_host(host: str) -> str:
    """« panel.exemple.tld:8080 » → « http://panel.exemple.tld:8080 »."""
    value = str(host or "").strip().rstrip("/")
    if not value:
        return ""
    if not re.match(r"^https?://", value, re.I):
        value = "http://" + value
    parsed = urllib.parse.urlparse(value)
    if not parsed.hostname:
        return ""
    if parsed.username or parsed.password:
        return ""          # identifiants dans l'URL : refusé
    return value


def _base(host: str) -> str:
    return normalize_host(host) or str(host or "").strip().rstrip("/")


def live_url(host: str, username: str, password: str, stream_id, ext: str = "m3u8") -> str:
    user = urllib.parse.quote(str(username), safe="")
    pwd = urllib.parse.quote(str(password), safe="")
    return f"{_base(host)}/live/{user}/{pwd}/{int(stream_id)}.{ext or 'm3u8'}"


def vod_url(host: str, username: str, password: str, stream_id, ext: str = "mp4") -> str:
    user = urllib.parse.quote(str(username), safe="")
    pwd = urllib.parse.quote(str(password), safe="")
    return f"{_base(host)}/movie/{user}/{pwd}/{int(stream_id)}.{ext or 'mp4'}"


def series_url(host: str, username: str, password: str, episode_id, ext: str = "mp4") -> str:
    user = urllib.parse.quote(str(username), safe="")
    pwd = urllib.parse.quote(str(password), safe="")
    return f"{_base(host)}/series/{user}/{pwd}/{int(episode_id)}.{ext or 'mp4'}"


def stable_id(value: str, length: int = 10) -> str:
    """Identifiant court et reproductible (indépendant de PYTHONHASHSEED)."""
    return hashlib.sha1(str(value).encode("utf-8")).hexdigest()[:length]


def parse_m3u(text: str) -> list[dict]:
    """Playlist M3U → entrées normalisées (nom, url, logo, groupe, tvg-id)."""
    entries: list[dict] = []
    pending: dict | None = None
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            info = {"name": "", "logo": "", "group": "", "tvg_id": ""}
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
            info["tvg_id"] = attrs.get("tvg-id", "")
            info["logo"] = attrs.get("tvg-logo", "")
            info["group"] = attrs.get("group-title", "")
            tail = line.split(",", 1)[1] if "," in line else ""
            info["name"] = clean_name(tail)
            pending = info
            continue
        if line.startswith("#"):
            continue
        if pending is not None and re.match(r"^https?://", line, re.I):
            pending["url"] = line
            entries.append(pending)
        pending = None
    return entries


# --------------------------------------------------------------------------- #
# Garde-fou « droits de diffusion »
# --------------------------------------------------------------------------- #
def check_authorization(provider: dict) -> tuple[list[str], list[str]]:
    """Renvoie (erreurs bloquantes, avertissements) sur la déclaration de droits."""
    errors: list[str] = []
    warnings: list[str] = []
    auth = provider.get("authorization")
    if not isinstance(auth, dict):
        return (["aucune `authorization` déclarée : import refusé "
                 "(titulaire des droits, base légale et date sont obligatoires)"], warnings)
    holder = str(auth.get("rights_holder") or "").strip()
    if len(holder) < 3:
        errors.append("`authorization.rights_holder` manquant ou trop court")
    basis = str(auth.get("basis") or "").strip()
    if basis not in AUTHORIZATION_BASES:
        errors.append(f"`authorization.basis` invalide ({basis!r}) — valeurs acceptées : "
                      + ", ".join(sorted(AUTHORIZATION_BASES)))
    documented = str(auth.get("documented_at") or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", documented):
        errors.append("`authorization.documented_at` doit être une date AAAA-MM-JJ")
    else:
        try:
            when = datetime.strptime(documented, "%Y-%m-%d").date()
            if when > date.today():
                errors.append("`authorization.documented_at` est dans le futur")
        except ValueError:
            errors.append("`authorization.documented_at` n'est pas une date valide")
    if not str(auth.get("evidence") or "").strip():
        warnings.append("`authorization.evidence` (contrat, lien) conseillé pour l'audit")
    return errors, warnings


def validate_provider(provider: dict, seen_keys: set[str]) -> tuple[dict | None, list[str], list[str]]:
    """Contrôle un fournisseur et renvoie une version normalisée (ou None)."""
    errors, warnings = check_authorization(provider)
    key = re.sub(r"[^a-z0-9-]+", "-", str(provider.get("key") or "").lower()).strip("-")
    if not key:
        errors.append("`key` manquant (sert de préfixe d'identifiants)")
    elif key in seen_keys:
        errors.append(f"`key` en double : {key}")
    kind = str(provider.get("kind") or "xtream").lower()
    if kind not in ("xtream", "m3u"):
        errors.append(f"`kind` invalide ({kind!r}) — « xtream » ou « m3u »")

    normalized = {
        "key": key,
        "label": str(provider.get("label") or key).strip(),
        "kind": kind,
        "country": str(provider.get("country") or "").upper()[:2],
        "authorization": {
            "rights_holder": str((provider.get("authorization") or {}).get("rights_holder") or "").strip(),
            "basis": str((provider.get("authorization") or {}).get("basis") or "").strip(),
            "documented_at": str((provider.get("authorization") or {}).get("documented_at") or "").strip(),
            "evidence": str((provider.get("authorization") or {}).get("evidence") or "").strip(),
        },
    }

    if kind == "xtream":
        host = normalize_host(provider.get("host"))
        if not host:
            errors.append("`host` invalide (URL http(s), sans identifiants intégrés)")
        username = str(provider.get("username") or "").strip()
        password = str(provider.get("password") or "")
        if not username or not password:
            errors.append("`username` / `password` manquants")
        normalized.update({
            "host": host,
            "username": username,
            "password": password,
            "live_ext": str(provider.get("live_ext") or "m3u8").lstrip("."),
            "vod_ext": str(provider.get("vod_ext") or "mp4").lstrip("."),
        })
    else:
        playlist = str(provider.get("playlist_url") or "").strip()
        if not re.match(r"^https?://", playlist, re.I):
            errors.append("`playlist_url` doit être une URL http(s)")
        normalized.update({
            "playlist_url": playlist,
            "headers": {str(k): str(v) for k, v in (provider.get("headers") or {}).items()},
        })

    if errors:
        return None, errors, warnings
    seen_keys.add(key)
    return normalized, errors, warnings


def load_config(path: Path = CONFIG_FILE, env=None) -> dict:
    """Configuration depuis le fichier local, sinon depuis l'environnement."""
    env = os.environ if env is None else env
    try:
        with open(path, encoding="utf-8") as f:
            conf = json.load(f)
        if isinstance(conf, dict) and isinstance(conf.get("providers"), list):
            return conf
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        print(f"⚠ {path} illisible ({e})")
    host, user, pwd = (env.get("XTREAM_HOST"), env.get("XTREAM_USER"), env.get("XTREAM_PASSWORD"))
    if host and user and pwd:
        auth = {}
        try:
            auth = json.loads(env.get("XTREAM_AUTHORIZATION") or "{}")
        except ValueError:
            print("⚠ XTREAM_AUTHORIZATION n'est pas du JSON : import refusé")
        return {"providers": [{
            "key": env.get("XTREAM_KEY") or "env-provider",
            "label": env.get("XTREAM_LABEL") or "Fournisseur (variables d'environnement)",
            "kind": "xtream", "host": host, "username": user, "password": pwd,
            "country": env.get("XTREAM_COUNTRY") or "",
            "authorization": auth,
        }]}
    return {"providers": []}


# --------------------------------------------------------------------------- #
# Clients réseau
# --------------------------------------------------------------------------- #
class ProviderError(RuntimeError):
    pass


def http_get(url: str, headers: dict | None = None, timeout: int = TIMEOUT) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code} sur {urllib.parse.urlparse(url).netloc}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ProviderError(f"injoignable ({e})") from e


class XtreamClient:
    """API Xtream Codes : player_api.php + playlists de lecture."""

    def __init__(self, provider: dict, fetch=http_get):
        self.host = provider["host"]
        self.username = provider["username"]
        self.password = provider["password"]
        self.label = provider.get("label") or provider.get("key")
        self._fetch = fetch
        self.requests = 0
        self.user_info: dict = {}

    def api(self, action: str = "", **params) -> object:
        query = {"username": self.username, "password": self.password}
        if action:
            query["action"] = action
        query.update({k: v for k, v in params.items() if v not in (None, "")})
        url = f"{self.host}/player_api.php?{urllib.parse.urlencode(query)}"
        self.requests += 1
        payload = self._fetch(url, {"Accept": "application/json"})
        try:
            data = json.loads(payload.decode("utf-8", "replace"))
        except ValueError as e:
            raise ProviderError(f"{self.label} : réponse non JSON (panneau saturé ou "
                                f"identifiants refusés)") from e
        if isinstance(data, dict) and data.get("user_info"):
            self.user_info = data["user_info"]
        return data

    def authenticate(self) -> dict:
        data = self.api()
        info = (data or {}).get("user_info") or {}
        if str(info.get("auth", "0")) not in ("1", "True", "true"):
            status = info.get("status") or "inconnu"
            raise ProviderError(
                f"{self.label} : connexion refusée (statut « {status} ») — identifiants "
                f"expirés, abonnement inactif ou panneau fermé")
        self.user_info = info
        return info

    def live_categories(self) -> dict:
        data = self.api("get_live_categories")
        return {str(c.get("category_id")): str(c.get("category_name") or "") for c in data or []}

    def live_streams(self) -> list:
        return list(self.api("get_live_streams") or [])

    def vod_categories(self) -> dict:
        data = self.api("get_vod_categories")
        return {str(c.get("category_id")): str(c.get("category_name") or "") for c in data or []}

    def vod_streams(self) -> list:
        return list(self.api("get_vod_streams") or [])

    def series_categories(self) -> dict:
        data = self.api("get_series_categories")
        return {str(c.get("category_id")): str(c.get("category_name") or "") for c in data or []}

    def series(self) -> list:
        return list(self.api("get_series") or [])

    def series_info(self, series_id) -> dict:
        return self.api("get_series_info", series_id=series_id) or {}


# --------------------------------------------------------------------------- #
# Normalisation du catalogue
# --------------------------------------------------------------------------- #
def make_channel(provider: dict, raw: dict, categories: dict) -> dict | None:
    """Une ligne `get_live_streams` → chaîne du catalogue (ou None si écartée)."""
    stream_id = raw.get("stream_id")
    if stream_id in (None, ""):
        return None
    label = str(raw.get("name") or "").strip()
    cat_label = categories.get(str(raw.get("category_id") or ""), "")
    if is_adult(label) or is_adult(cat_label):
        return None
    name = clean_name(label)
    if len(name) < 2:
        return None
    cats = map_category(cat_label, name)
    url = live_url(provider["host"], provider["username"], provider["password"],
                   stream_id, provider.get("live_ext") or "m3u8")
    channel = {
        "id": f"xt:{provider['key']}:{stream_id}",
        "name": name,
        "logo": str(raw.get("stream_icon") or "").strip(),
        "country": str(provider.get("country") or "").upper()[:2],
        "cats": cats,
        "streams": [url],
        "provider": provider["key"],
    }
    epg_id = str(raw.get("epg_channel_id") or "").strip()
    if epg_id:
        channel["epg_id"] = epg_id
    return channel


def make_vod(provider: dict, raw: dict, categories: dict) -> dict | None:
    """Une ligne `get_vod_streams` → fiche film (schéma de movies.json)."""
    stream_id = raw.get("stream_id")
    title = clean_name(raw.get("name") or "")
    cat_label = categories.get(str(raw.get("category_id") or ""), "")
    if stream_id in (None, "") or len(title) < 2:
        return None
    if is_adult(title) or is_adult(cat_label):
        return None
    year = raw.get("year") or ""
    year = str(year)[:4] if str(year)[:4].isdigit() else ""
    duration = raw.get("duration") or ""
    minutes = None
    if isinstance(duration, (int, float)):
        minutes = int(duration)
    elif isinstance(duration, str) and re.match(r"^\d+$", duration.strip()):
        minutes = int(duration.strip())
    item = {
        "id": f"xt:{provider['key']}:vod:{stream_id}",
        "title": title,
        "year": year,
        "duration": minutes,
        "description": str(raw.get("plot") or "").strip(),
        "poster": str(raw.get("stream_icon") or "").strip(),
        "videoUrl": vod_url(provider["host"], provider["username"], provider["password"],
                            stream_id, raw.get("container_extension") or provider.get("vod_ext") or "mp4"),
        "provider": provider["key"],
        "playable": True,
        "source": f"Fournisseur déclaré : {provider['label']}",
    }
    genres = str(raw.get("genre") or "").strip()
    if genres:
        item["genres"] = [g.strip() for g in genres.replace("/", ",").split(",") if g.strip()][:4]
    rating = str(raw.get("rating") or "").strip()
    try:
        if rating and float(rating) > 0:
            item["rating"] = round(float(rating), 1)
    except ValueError:
        pass
    return item


def merge_channels(channels: list[dict], max_streams: int = MAX_STREAMS_PER_CHANNEL) -> list[dict]:
    """Regroupe les doublons (même nom normalisé + même pays) en un seul canal."""
    merged: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for channel in channels:
        key = (re.sub(r"[^a-z0-9]+", "", clean_name(channel["name"]).lower()), channel.get("country", ""))
        existing = merged.get(key)
        if existing is None:
            merged[key] = dict(channel)
            order.append(key)
            continue
        for url in channel.get("streams", []):
            if url not in existing["streams"] and len(existing["streams"]) < max_streams:
                existing["streams"].append(url)
        for cat in channel.get("cats", []):
            if cat not in existing["cats"]:
                existing["cats"].append(cat)
        if not existing.get("logo") and channel.get("logo"):
            existing["logo"] = channel["logo"]
        existing["providers"] = sorted({*existing.get("providers", [existing.get("provider")]),
                                        *channel.get("providers", [channel.get("provider")])} - {None})
    return [merged[key] for key in order]


def m3u_channels(provider: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Playlist M3U → (chaînes, vod, avertissements)."""
    payload = http_get(provider["playlist_url"], provider.get("headers") or {})
    entries = parse_m3u(payload.decode("utf-8", "replace"))
    channels, vod, warnings = [], [], []
    for entry in entries:
        if is_adult(entry.get("group")) or is_adult(entry.get("name")):
            continue
        name = clean_name(entry.get("name") or "")
        if len(name) < 2:
            continue
        item = {
            "id": f"xt:{provider['key']}:m3u:{stable_id(entry['url'])}",
            "name": name,
            "logo": entry.get("logo") or "",
            "country": str(provider.get("country") or "").upper()[:2],
            "cats": map_category(entry.get("group"), name),
            "streams": [entry["url"]],
            "provider": provider["key"],
        }
        if entry.get("tvg_id"):
            item["epg_id"] = entry["tvg_id"]
        if re.search(r"/(movie|series|vod)/", entry["url"], re.I):
            vod.append({
                "id": f"xt:{provider['key']}:vod:{stable_id(entry['url'])}",
                "title": name, "year": "", "duration": None,
                "description": "", "poster": entry.get("logo") or "",
                "videoUrl": entry["url"], "provider": provider["key"],
                "playable": True,
                "source": f"Fournisseur déclaré : {provider['label']}",
            })
        else:
            channels.append(item)
    if not entries:
        warnings.append("playlist vide ou illisible")
    return channels, vod, warnings


# --------------------------------------------------------------------------- #
# Vérification des flux (réutilise la sonde de build_data.py)
# --------------------------------------------------------------------------- #
def probe(urls: list[str]) -> list[bool]:
    try:
        from build_data import probe_streams
    except Exception:
        print("⚠ sonde indisponible (build_data.py absent) : vérification ignorée")
        return [True] * len(urls)
    ok = set(probe_streams(urls, timeout=8))
    return [u in ok for u in urls]


def verify_channels(channels: list[dict], sample: int) -> dict:
    """Sonde `sample` chaînes réparties sur le catalogue (une seule passe)."""
    if sample <= 0 or not channels:
        return {"sampled": 0, "playable": 0, "dead_ids": []}
    step = max(1, len(channels) // sample)
    picks = [channels[i] for i in range(0, len(channels), step)][:sample]
    results = probe([ch["streams"][0] for ch in picks])
    dead = [ch["id"] for ch, ok in zip(picks, results) if not ok]
    return {"sampled": len(picks), "playable": len(picks) - len(dead), "dead_ids": dead}


# --------------------------------------------------------------------------- #
# Écriture sécurisée
# --------------------------------------------------------------------------- #
def git_ignored(path: Path, root: Path = ROOT) -> bool | None:
    """Le fichier est-il ignoré par Git ? None si Git n'est pas utilisable ici."""
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", "--", str(path)],
            cwd=str(root), capture_output=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    return None          # 128 = pas un dépôt Git, binaire absent…


def write_output(path: Path, payload: dict, allow_tracked: bool = False,
                 ignored_check=git_ignored) -> bool:
    ignored = ignored_check(path)
    if ignored is False and not allow_tracked:
        print(f"✗ {path.name} n'est pas ignoré par Git : il contient vos identifiants.\n"
              f"  Ajoutez-le au .gitignore (déjà prévu) ou relancez avec "
              f"--allow-tracked-output en connaissance de cause.")
        return False
    if ignored is None:
        print(f"⚠ Git indisponible : vérifiez vous-même que {path.name} n'est pas versionné.")
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    tmp.replace(path)
    return True


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def import_provider(provider: dict, args, log=print) -> dict:
    result = {"provider": provider["key"], "label": provider["label"], "kind": provider["kind"],
              "country": provider.get("country", ""), "authorization": provider["authorization"],
              "channels": [], "vod": [], "warnings": [], "requests": 0}
    if provider["kind"] == "m3u":
        channels, vod, warnings = m3u_channels(provider)
        result["channels"], result["vod"], result["warnings"] = channels, vod, warnings
        log(f"  {provider['label']} (M3U) : {len(channels)} chaînes, {len(vod)} fiches VOD")
        return result

    client = XtreamClient(provider)
    info = client.authenticate()
    log(f"  {provider['label']} : connecté (statut « {info.get('status')} », "
        f"échéance {info.get('exp_date') or 'inconnue'})")
    cats = client.live_categories()
    channels = [c for c in (make_channel(provider, raw, cats) for raw in client.live_streams()) if c]
    channels = merge_channels(channels)
    result["channels"] = channels
    log(f"    direct : {len(channels)} chaînes normalisées "
        f"({client.requests} requête(s) API)")

    if args.include_vod:
        vod_cats = client.vod_categories()
        vod = [v for v in (make_vod(provider, raw, vod_cats) for raw in client.vod_streams()) if v]
        result["vod"] = vod
        log(f"    VOD : {len(vod)} films")

    if args.include_series:
        series_cats = client.series_categories()
        entries = client.series()
        added = 0
        for raw in entries[: args.series_limit or None]:
            title = clean_name(raw.get("name") or "")
            cat_label = series_cats.get(str(raw.get("category_id") or ""), "")
            if len(title) < 2 or is_adult(title) or is_adult(cat_label):
                continue
            try:
                detail = client.series_info(raw.get("series_id"))
            except ProviderError as e:
                result["warnings"].append(f"série « {title} » illisible : {e}")
                continue
            seasons = []
            for season, episodes in (detail.get("episodes") or {}).items():
                for episode in episodes or []:
                    episode_id = (episode.get("id") or (episode.get("info") or {}).get("id"))
                    if not episode_id:
                        continue
                    seasons.append({
                        "season": int(season) if str(season).isdigit() else season,
                        "episode": int(episode.get("episode_num") or 0),
                        "title": clean_name(episode.get("title") or ""),
                        "videoUrl": series_url(provider["host"], provider["username"],
                                               provider["password"], episode_id,
                                               episode.get("container_extension") or "mp4"),
                    })
            if not seasons:
                continue
            info_block = detail.get("info") or {}
            result["vod"].append({
                "id": f"xt:{provider['key']}:series:{raw.get('series_id')}",
                "title": title,
                "kind": "series",
                "year": str(info_block.get("releaseDate") or "")[:4],
                "duration": None,
                "description": str(info_block.get("plot") or "").strip(),
                "poster": str(info_block.get("cover") or raw.get("cover") or "").strip(),
                "genres": [g.strip() for g in str(info_block.get("genre") or "").split(",") if g.strip()][:4],
                "episodes": seasons,
                "playable": True,
                "provider": provider["key"],
                "source": f"Fournisseur déclaré : {provider['label']}",
            })
            added += 1
        log(f"    séries : {added} avec épisodes, {client.requests} requête(s) API au total")
    result["requests"] = client.requests
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Importe un fournisseur Xtream Codes / M3U déclaré (droits requis).")
    parser.add_argument("--config", type=Path, default=CONFIG_FILE)
    parser.add_argument("--out", type=Path, default=OUTPUT_FILE)
    parser.add_argument("--list", action="store_true", help="valide la configuration puis sort")
    parser.add_argument("--kind", choices=["all", "xtream", "m3u"], default="all")
    parser.add_argument("--no-vod", dest="include_vod", action="store_false", help="ignore les films VOD")
    parser.add_argument("--include-series", action="store_true",
                        help="importe les séries avec leurs épisodes (1 appel par série)")
    parser.add_argument("--series-limit", type=int, default=200)
    parser.add_argument("--verify", type=int, default=0, metavar="N",
                        help="sonde N flux au hasard pour mesurer la lisibilité")
    parser.add_argument("--drop-dead", action="store_true",
                        help="retire les chaînes dont le flux sondé ne répond pas")
    parser.add_argument("--allow-tracked-output", action="store_true",
                        help="autorise l'écriture d'un fichier non ignoré par Git (déconseillé)")
    args = parser.parse_args(argv)

    conf = load_config(args.config)
    providers = conf.get("providers") or []
    if not providers:
        print(f"Aucun fournisseur configuré.\n"
              f"  1. cp iptv.local.example.json iptv.local.json\n"
              f"  2. renseignez host / username / password / authorization\n"
              f"     (ou exportez XTREAM_HOST, XTREAM_USER, XTREAM_PASSWORD,\n"
              f"      XTREAM_AUTHORIZATION='{{\"rights_holder\":\"…\",\"basis\":\"licensed-distribution\","
              f"\"documented_at\":\"AAAA-MM-JJ\"}}')\n"
              f"  3. python3 build_xtream.py\n"
              f"\nAucun fichier n'a été modifié.")
        return 2

    valid, seen, rejected = [], set(), 0
    for provider in providers:
        if args.kind != "all" and str(provider.get("kind") or "xtream").lower() != args.kind:
            continue
        normalized, errors, warnings = validate_provider(provider, seen)
        label = provider.get("label") or provider.get("key") or "?"
        if normalized is None:
            rejected += 1
            print(f"✗ {label} : import refusé")
            for error in errors:
                print(f"    · {error}")
            continue
        for warning in warnings:
            print(f"  ⚠ {label} : {warning}")
        valid.append(normalized)

    if args.list:
        if not valid:
            print("\nAucun fournisseur valide.")
            return 3
        print(f"\n{len(valid)} fournisseur(s) valide(s) :")
        for provider in valid:
            target = provider.get("host") or provider.get("playlist_url")
            target = redact_url(target or "", provider.get("password", ""))
            print(f"  · {provider['label']} [{provider['kind']}] {target} — "
                  f"droits : {provider['authorization']['rights_holder']} "
                  f"({provider['authorization']['basis']})")
        print("\nAucun import effectué (--list).")
        return 0 if not rejected else 3

    if not valid:
        print("\nAucune source importable : rien n'a été écrit.")
        return 3

    print(f"Import de {len(valid)} fournisseur(s) :")
    results, failures = [], 0
    for provider in valid:
        try:
            results.append(import_provider(provider, args))
        except ProviderError as e:
            failures += 1
            print(f"  ✗ {provider['label']} : {e}")
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            failures += 1
            print(f"  ✗ {provider['label']} : erreur inattendue ({e})")

    if not results:
        print("\nAucune donnée récupérée : rien n'a été écrit.")
        return 3

    channels = merge_channels([c for r in results for c in r["channels"]])
    vod = [v for r in results for v in r["vod"]]

    if args.verify:
        stats = verify_channels(channels, args.verify)
        print(f"  Sonde : {stats['playable']}/{stats['sampled']} flux lisibles")
        if args.drop_dead and stats["dead_ids"]:
            dead = set(stats["dead_ids"])
            channels = [c for c in channels if c["id"] not in dead]
            print(f"  {len(dead)} chaîne(s) sans flux lisible retirée(s)")

    payload = {
        "generated": "xtream",
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": ("Fournisseurs déclarés par l'exploitant du portail. Les URL de flux "
                 "contiennent des identifiants : fichier local, jamais publié."),
        "contains_credentials": True,
        "providers": [{
            "key": r["provider"], "label": r["label"], "kind": r["kind"],
            "country": r.get("country", ""),
            "authorization": r["authorization"],
            "counts": {"channels": len(r["channels"]), "vod": len(r["vod"])},
            "requests": r.get("requests", 0),
            "warnings": r.get("warnings", []),
        } for r in results],
        "channels": channels,
        "vod": vod,
    }

    if not write_output(args.out, payload, args.allow_tracked_output):
        return 4

    print(f"\n{len(channels)} chaînes, {len(vod)} fiches VOD → {args.out.name} "
          f"(ignoré par Git : {git_ignored(args.out) is not False})")
    print("build_data.py fusionnera ce fichier automatiquement s'il est présent.")
    return 0 if not failures and not rejected else 3


if __name__ == "__main__":
    sys.exit(main())
