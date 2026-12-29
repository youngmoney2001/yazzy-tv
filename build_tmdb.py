#!/usr/bin/env python3
"""
Yazzy TV — Enrichissement des fiches avec TMDB (The Movie Database).

TMDB ne fournit QUE des métadonnées (titre original, année, synopsis, genres,
note, affiche, fond). Aucun flux vidéo n'en sort : ce script ne fait donc que
compléter les fiches déjà jouables de `movies.json` (Internet Archive) et
`content.json` (films / séries), sans jamais toucher aux URL de lecture ni aux
licences.

Règles respectées :
- clé API lue dans l'environnement ou `tmdb.local.json` (jamais commitée) ;
- réponses mises en cache sur disque (`.tmdb_cache/`) et rafraîchies au bout de
  30 jours — TMDB interdit de conserver ses données plus de 6 mois ;
- débit limité, 429/5xx gérés avec temporisation, repli silencieux si le réseau
  ou la clé manque : le catalogue existant reste intact ;
- appariement strict (titre normalisé + année) : en cas de doute on n'écrit
  rien plutôt que d'attribuer la mauvaise affiche ;
- attribution « Ce produit utilise l'API TMDB… » ajoutée dans les fichiers et
  affichée en pied de page du site.

Clé gratuite : https://www.themoviedb.org/settings/api

Utilisation :
    export TMDB_API_KEY=xxxxxxxx            # clé v3
    # ou  export TMDB_READ_ACCESS_TOKEN=eyJ…  (jeton v4)
    python3 build_tmdb.py                   # movies.json + content.json
    python3 build_tmdb.py --only movies --dry-run
    python3 build_tmdb.py --refresh --limit 20

Fichier local accepté (ignoré par Git) : tmdb.local.json
    {"api_key": "xxxxxxxx"}  ou  {"read_access_token": "eyJ…"}
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "https://api.themoviedb.org/3"
IMAGE_BASE = "https://image.tmdb.org/t/p"
WEB_BASE = "https://www.themoviedb.org"
UA = "YazzyTV/1.0 (+https://github.com/youngmoney2001/yazzy-tv)"
ATTRIBUTION = ("Ce produit utilise l'API TMDB, mais n'est ni approuvé ni certifié par TMDB. "
               "Métadonnées : The Movie Database (TMDB).")

CACHE_DIR = ROOT / ".tmdb_cache"
CACHE_TTL_DAYS = int(os.environ.get("TMDB_CACHE_TTL_DAYS", "30"))
RESYNC_AFTER_DAYS = int(os.environ.get("TMDB_RESYNC_DAYS", "150"))
DEFAULT_LANG = os.environ.get("TMDB_LANG", "fr-FR")
RATE_LIMIT = 10.0            # requêtes/seconde maximum (TMDB tolère ~50)
MIN_SCORE = 0.72             # seuil global d'acceptation d'un appariement
MIN_TITLE_RATIO = 0.85       # seuil de similarité de titre
WEAK_DESCRIPTION = 40        # en dessous, le synopsis TMDB remplace le texte
MAX_GENRES = 4

FILES = (
    ("movies.json", "movies", "movie"),
    ("content.json", "films", "movie"),
    ("content.json", "series", "tv"),
)


class TmdbError(RuntimeError):
    """Erreur TMDB (authentification, quota, réponse invalide)."""


# --------------------------------------------------------------------------- #
# Normalisation / appariement (fonctions pures → testables hors réseau)
# --------------------------------------------------------------------------- #
ARTICLES = ("the ", "a ", "an ", "le ", "la ", "les ", "un ", "une ", "des ",
            "der ", "die ", "das ", "el ", "los ", "las ", "il ", "lo ", "l ")
YEAR_IN_TITLE = re.compile(r"\((?:19|20)\d{2}\)")
YEAR_ANY = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")


def normalize_title(title: str) -> str:
    """Titre comparable : sans accents, sans article initial, sans ponctuation."""
    s = unicodedata.normalize("NFKD", title or "")
    s = s.encode("ascii", "ignore").decode().lower()
    s = YEAR_IN_TITLE.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    for art in ARTICLES:
        if s.startswith(art):
            s = s[len(art):]
            break
    return re.sub(r"\s+", " ", s).strip()


def extract_year(value) -> int | None:
    """Année plausible depuis « 2008 », 2008, « 2008-05-01 » ou « 2008 (France) »."""
    if value is None:
        return None
    m = YEAR_ANY.search(str(value))
    return int(m.group(1)) if m else None


def title_ratio(a: str, b: str) -> float:
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def candidate_title(cand: dict) -> str:
    return (cand.get("title") or cand.get("name")
            or cand.get("original_title") or cand.get("original_name") or "")


def candidate_year(cand: dict) -> int | None:
    return extract_year(cand.get("release_date") or cand.get("first_air_date"))


def score_candidate(item_title: str, item_year: int | None, cand: dict) -> tuple[float, float]:
    """Renvoie (score 0-1, similarité de titre 0-1) pour un résultat de recherche."""
    alt = cand.get("original_title") or cand.get("original_name") or ""
    ratio = title_ratio(item_title, candidate_title(cand))
    if alt:
        ratio = max(ratio, title_ratio(item_title, alt))
    cand_year = candidate_year(cand)
    if item_year and cand_year:
        gap = abs(item_year - cand_year)
        year_score = 1.0 if gap == 0 else 0.7 if gap == 1 else 0.0
    else:
        # Année manquante d'un côté ou de l'autre : on ne peut ni confirmer
        # ni exclure, donc crédit partiel (le titre doit alors être quasi exact).
        year_score = 0.5
    popularity = min(1.0, (cand.get("popularity") or 0.0) / 100.0)
    return round(0.70 * ratio + 0.25 * year_score + 0.05 * popularity, 4), round(ratio, 4)


def years_conflict(item_year: int | None, cand: dict) -> bool:
    """Deux années connues et distantes de plus d'un an : ce n'est pas le même film."""
    cand_year = candidate_year(cand)
    return bool(item_year and cand_year and abs(item_year - cand_year) > 1)


def pick_best(candidates, title: str, year: int | None,
              min_score: float = MIN_SCORE,
              min_ratio: float = MIN_TITLE_RATIO):
    """Meilleur candidat fiable, sinon None. Ne devine jamais au hasard."""
    best, best_score = None, 0.0
    for cand in candidates or []:
        if years_conflict(year, cand):
            continue
        score, ratio = score_candidate(title, year, cand)
        if score <= best_score:
            continue
        if ratio < min_ratio:
            continue
        best, best_score = cand, score
    if best is None or best_score < min_score:
        return None
    return best


# --------------------------------------------------------------------------- #
# Client TMDB (cache disque + débit limité + reprise sur 429)
# --------------------------------------------------------------------------- #
def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def load_credentials(env=None, local_file: Path | None = None) -> dict | None:
    """{"token": v4} ou {"api_key": v3} ; None si rien n'est configuré."""
    env = os.environ if env is None else env
    token = (env.get("TMDB_READ_ACCESS_TOKEN") or "").strip()
    if token:
        return {"token": token}
    key = (env.get("TMDB_API_KEY") or "").strip()
    if key:
        return {"api_key": key}
    path = Path(local_file) if local_file else ROOT / "tmdb.local.json"
    try:
        with open(path, encoding="utf-8") as f:
            conf = json.load(f)
    except (OSError, ValueError):
        return None
    token = str(conf.get("read_access_token") or "").strip()
    if token:
        return {"token": token}
    key = str(conf.get("api_key") or "").strip()
    return {"api_key": key} if key else None


class TmdbClient:
    """Accès HTTP minimal, testable : on surcharge `_request` dans les tests."""

    def __init__(self, credentials: dict, lang: str = DEFAULT_LANG,
                 cache_dir: Path | None = CACHE_DIR, ttl_days: int = CACHE_TTL_DAYS,
                 use_cache: bool = True, min_interval: float = 1.0 / RATE_LIMIT,
                 sleep=time.sleep):
        if not credentials or not (credentials.get("token") or credentials.get("api_key")):
            raise TmdbError("identifiants TMDB absents")
        self.credentials = credentials
        self.lang = lang
        self.cache_dir = Path(cache_dir) if cache_dir and use_cache else None
        self.ttl = ttl_days * 86400
        self.min_interval = min_interval
        self._last_call = 0.0
        self._sleep = sleep
        self.calls = 0          # requêtes réseau réellement émises
        self.cache_hits = 0

    # -- cache ------------------------------------------------------------- #
    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha1(url.encode()).hexdigest()
        return self.cache_dir / "http" / f"{digest}.json"

    def _cache_read(self, url: str):
        if not self.cache_dir:
            return None
        path = self._cache_path(url)
        try:
            with open(path, encoding="utf-8") as f:
                entry = json.load(f)
            if time.time() - float(entry.get("fetched", 0)) > self.ttl:
                return None
            return entry.get("data")
        except (OSError, ValueError, TypeError):
            return None

    def _cache_write(self, url: str, data) -> None:
        if not self.cache_dir:
            return
        path = self._cache_path(url)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"fetched": time.time(), "data": data}, f, ensure_ascii=False)
            tmp.replace(path)
        except OSError:
            pass  # un cache indisponible ne doit pas casser l'enrichissement

    # -- HTTP -------------------------------------------------------------- #
    def _url(self, path: str, params: dict) -> str:
        query = dict(params)
        if self.credentials.get("api_key"):
            query["api_key"] = self.credentials["api_key"]
        query.setdefault("language", self.lang)
        return f"{API}{path}?{urllib.parse.urlencode(sorted(query.items()))}"

    def _cache_key(self, path: str, params: dict) -> str:
        clean = dict(params)
        clean.setdefault("language", self.lang)
        return f"{API}{path}?{urllib.parse.urlencode(sorted(clean.items()))}"

    def _request(self, url: str) -> dict:
        headers = {"Accept": "application/json", "User-Agent": UA}
        if self.credentials.get("token"):
            headers["Authorization"] = f"Bearer {self.credentials['token']}"
        last_error = ""
        for attempt in range(3):
            wait = self.min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                self._sleep(wait)
            self._last_call = time.monotonic()
            self.calls += 1
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                last_error = f"HTTP {e.code}"
                if e.code == 401:
                    raise TmdbError(
                        "TMDB refuse la clé (401). Vérifie TMDB_API_KEY / "
                        "TMDB_READ_ACCESS_TOKEN (le jeton v4 commence par « eyJ »)."
                    ) from e
                if e.code == 404:
                    return {}
                if e.code == 429:
                    retry = e.headers.get("Retry-After") if e.headers else None
                    self._sleep(min(10.0, float(retry) if retry and retry.isdigit() else 2.0 ** attempt))
                    continue
                if 500 <= e.code < 600:
                    self._sleep(2.0 ** attempt)
                    continue
                raise TmdbError(f"TMDB {last_error} sur {url.split('?')[0]}") from e
            except (urllib.error.URLError, TimeoutError, ValueError) as e:
                last_error = str(e)
                self._sleep(2.0 ** attempt)
        raise TmdbError(f"TMDB injoignable ({last_error})")

    def get(self, path: str, params: dict | None = None) -> dict:
        params = dict(params or {})
        key = self._cache_key(path, params)
        cached = self._cache_read(key)
        if cached is not None:
            self.cache_hits += 1
            return cached
        data = self._request(self._url(path, params))
        if isinstance(data, dict) and data:
            self._cache_write(key, data)
        return data

    # -- endpoints --------------------------------------------------------- #
    def search(self, media_type: str, title: str, year: int | None) -> list:
        path = "/search/movie" if media_type == "movie" else "/search/tv"
        year_key = "year" if media_type == "movie" else "first_air_date_year"
        params = {"query": title, "include_adult": "false"}
        if year:
            params[year_key] = year
        results = (self.get(path, params) or {}).get("results") or []
        if not results and year:
            params.pop(year_key, None)       # année trop stricte : on élargit
            results = (self.get(path, params) or {}).get("results") or []
        return results

    def detail(self, media_type: str, tmdb_id: int) -> dict:
        path = f"/movie/{int(tmdb_id)}" if media_type == "movie" else f"/tv/{int(tmdb_id)}"
        return self.get(path, {}) or {}


# --------------------------------------------------------------------------- #
# Construction du correctif appliqué à une fiche
# --------------------------------------------------------------------------- #
def image_url(path: str | None, size: str) -> str | None:
    if not path:
        return None
    return f"{IMAGE_BASE}/{size}{path}"


def build_patch(detail: dict, media_type: str, score: float) -> dict:
    """Champs normalisés extraits d'une fiche TMDB détaillée."""
    tmdb_id = detail.get("id")
    if not tmdb_id:
        return {}
    patch = {
        "tmdb_id": int(tmdb_id),
        "tmdb_type": media_type,
        "tmdb_url": f"{WEB_BASE}/{media_type}/{int(tmdb_id)}",
        "tmdb_match_score": round(float(score), 3),
        "tmdb_synced_at": today(),
    }
    overview = (detail.get("overview") or "").strip()
    if overview:
        patch["tmdb_overview"] = overview
    genres = [g.get("name") for g in (detail.get("genres") or []) if g.get("name")]
    if genres:
        patch["genres"] = genres[:MAX_GENRES]
    poster = image_url(detail.get("poster_path"), "w500")
    if poster:
        patch["tmdb_poster"] = poster
    backdrop = image_url(detail.get("backdrop_path"), "w780")
    if backdrop:
        patch["tmdb_backdrop"] = backdrop
    votes = int(detail.get("vote_count") or 0)
    if votes >= 10 and detail.get("vote_average"):
        patch["rating"] = round(float(detail["vote_average"]), 1)
        patch["votes"] = votes
    runtime = detail.get("runtime")
    if media_type == "tv":
        runtimes = detail.get("episode_run_time") or []
        runtime = runtime or (runtimes[0] if runtimes else None)
    if runtime:
        patch["runtime"] = int(runtime)
    year = extract_year(detail.get("release_date") or detail.get("first_air_date"))
    if year:
        patch["tmdb_year"] = year
    original = detail.get("original_title") or detail.get("original_name")
    if original and normalize_title(original) != normalize_title(candidate_title(detail)):
        patch["original_title"] = original
    return patch


def apply_patch(item: dict, patch: dict, overwrite_poster: bool = False) -> dict:
    """Fusionne le correctif sans dégrader ce qui existe déjà.

    - l'affiche et le synopsis d'origine (Archive.org, partenaire) sont
      conservés ; TMDB ne comble que les trous, sauf `overwrite_poster` ;
    - les URL de lecture, licences et identifiants ne sont jamais modifiés.
    """
    if not patch:
        return item
    # Les métadonnées TMDB sont toujours conservées à part (`tmdb_*`) : elles
    # servent de repli et de trace, sans écraser une affiche ou un synopsis
    # déjà fournis par la source d'origine.
    for key, value in patch.items():
        item[key] = value
    if patch.get("tmdb_overview") and len((item.get("description") or "").strip()) < WEAK_DESCRIPTION:
        item["description"] = patch["tmdb_overview"]
        item["description_source"] = "tmdb"
    if patch.get("tmdb_poster") and (overwrite_poster or not item.get("poster")):
        item["poster"] = patch["tmdb_poster"]
        item.setdefault("poster_source", "tmdb")
    if patch.get("tmdb_year") and not str(item.get("year") or "").strip():
        item["year"] = str(patch["tmdb_year"])
    return item


def is_stale(item: dict) -> bool:
    """Fiche enrichie il y a plus de RESYNC_AFTER_DAYS jours (règle TMDB)."""
    stamp = item.get("tmdb_synced_at")
    if not stamp:
        return True
    try:
        seen = datetime.strptime(stamp, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return True
    return (datetime.now(timezone.utc) - seen).days > RESYNC_AFTER_DAYS


# --------------------------------------------------------------------------- #
# Enrichissement d'une liste de fiches
# --------------------------------------------------------------------------- #
def enrich_item(item: dict, media_type: str, client: TmdbClient,
                refresh: bool = False, min_score: float = MIN_SCORE,
                overwrite_poster: bool = False) -> str:
    """Renvoie 'matched' | 'skipped' | 'unmatched' | 'error'."""
    title = (item.get("title") or item.get("name") or "").strip()
    if not title:
        return "unmatched"
    if item.get("tmdb_id") and not refresh and not is_stale(item):
        return "skipped"
    year = extract_year(item.get("year") or item.get("release_year"))
    try:
        candidates = client.search(media_type, title, year)
        best = pick_best(candidates, title, year, min_score=min_score)
        if best is None:
            return "unmatched"
        detail = client.detail(media_type, best["id"])
        patch = build_patch(detail or best, media_type, score_candidate(title, year, best)[0])
        if not patch:
            return "unmatched"
        apply_patch(item, patch, overwrite_poster=overwrite_poster)
        item.pop("tmdb_error", None)      # une erreur passée ne reste pas collée
        return "matched"
    except TmdbError as e:
        item["tmdb_error"] = str(e)[:200]
        return "error"


def enrich_document(doc: dict, key: str, media_type: str, client: TmdbClient,
                    refresh: bool = False, limit: int | None = None,
                    min_score: float = MIN_SCORE,
                    overwrite_poster: bool = False) -> dict:
    items = doc.get(key)
    if not isinstance(items, list):
        return {"source": key, "total": 0, "matched": 0, "skipped": 0,
                "unmatched": 0, "error": 0, "unmatched_titles": []}
    stats = {"source": key, "type": media_type, "total": len(items),
             "matched": 0, "skipped": 0, "unmatched": 0, "error": 0,
             "unmatched_titles": []}
    for index, item in enumerate(items):
        if limit is not None and stats["matched"] >= limit:
            break
        if not isinstance(item, dict):
            continue
        result = enrich_item(item, media_type, client, refresh=refresh,
                             min_score=min_score, overwrite_poster=overwrite_poster)
        stats[result] += 1
        if result == "unmatched":
            stats["unmatched_titles"].append(f"{item.get('title') or item.get('name')}"
                                             f" ({item.get('year') or '?'})")
        elif result == "error":
            stats["unmatched_titles"].append(f"{item.get('title')} — {item.get('tmdb_error')}")
        if result == "matched" and (stats["matched"] % 25 == 0):
            print(f"  … {stats['matched']} fiches enrichies ({index + 1}/{len(items)})")
    return stats


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    tmp.replace(path)


def print_help() -> None:
    print("TMDB n'est pas configuré — aucun fichier n'a été modifié.\n"
          "\n  1. Crée une clé gratuite : https://www.themoviedb.org/settings/api\n"
          "  2. Puis, au choix :\n"
          "       export TMDB_API_KEY=xxxxxxxx          (clé v3)\n"
          "       export TMDB_READ_ACCESS_TOKEN=eyJ…    (jeton v4)\n"
          "     ou crée tmdb.local.json (ignoré par Git) :\n"
          '       {"api_key": "xxxxxxxx"}\n'
          "\n  Rappel : TMDB fournit des métadonnées, pas des flux. Le catalogue\n"
          "  reste jouable uniquement via ses sources d'origine.\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Enrichit movies.json et content.json avec les métadonnées TMDB.")
    parser.add_argument("--only", choices=["all", "movies", "content"], default="all")
    parser.add_argument("--limit", type=int, default=None,
                        help="nombre maximum de fiches enrichies par fichier")
    parser.add_argument("--lang", default=DEFAULT_LANG, help="langue TMDB (fr-FR par défaut)")
    parser.add_argument("--min-score", type=float, default=MIN_SCORE,
                        help=f"seuil d'appariement (défaut {MIN_SCORE})")
    parser.add_argument("--refresh", action="store_true",
                        help="réinterroge TMDB même si la fiche est déjà enrichie")
    parser.add_argument("--no-cache", action="store_true", help="ignore le cache disque")
    parser.add_argument("--overwrite-poster", action="store_true",
                        help="remplace les affiches existantes par celles de TMDB")
    parser.add_argument("--dry-run", action="store_true", help="n'écrit aucun fichier")
    parser.add_argument("--report", type=Path, default=None,
                        help="écrit un rapport JSON de correspondance")
    args = parser.parse_args(argv)

    credentials = load_credentials()
    if not credentials:
        print_help()
        return 2

    try:
        client = TmdbClient(credentials, lang=args.lang, use_cache=not args.no_cache)
    except TmdbError as e:
        print(f"✗ {e}")
        return 2

    print(f"TMDB — enrichissement ({args.lang}, cache "
          f"{'désactivé' if args.no_cache else f'{CACHE_TTL_DAYS} jours'})")

    docs: dict[Path, dict] = {}
    reports = []
    failures = 0
    for filename, key, media_type in FILES:
        if args.only == "movies" and filename != "movies.json":
            continue
        if args.only == "content" and filename != "content.json":
            continue
        path = ROOT / filename
        if not path.exists():
            continue
        doc = docs.setdefault(path, load_json(path))
        stats = enrich_document(doc, key, media_type, client, refresh=args.refresh,
                                limit=args.limit, min_score=args.min_score,
                                overwrite_poster=args.overwrite_poster)
        stats["file"] = filename
        reports.append(stats)
        failures += stats["error"]
        print(f"  {filename} [{key}] : {stats['matched']} enrichies, "
              f"{stats['skipped']} déjà à jour, {stats['unmatched']} sans correspondance"
              + (f", {stats['error']} erreur(s)" if stats["error"] else ""))

    if not reports:
        print("Aucun fichier à enrichir.")
        return 1

    # Attribution + horodatage dans chaque document touché
    for path, doc in docs.items():
        doc["tmdb_attribution"] = ATTRIBUTION
        doc["tmdb_updated"] = iso_now() if not args.dry_run else doc.get("tmdb_updated")
        if args.dry_run:
            doc.pop("tmdb_updated", None)

    total_matched = sum(r["matched"] for r in reports)
    unmatched = [{"source": r["source"], "title": t}
                 for r in reports for t in r["unmatched_titles"]]

    if args.dry_run:
        print(f"\n(dry-run) {total_matched} fiches auraient été enrichies, "
              f"{len(unmatched)} sans correspondance — rien n'a été écrit.")
    else:
        for path, doc in docs.items():
            save_json(path, doc)
        print(f"\n{total_matched} fiches enrichies · appariement TMDB enregistré "
              f"(score minimal {args.min_score})")

    if unmatched[:12]:
        print("Sans correspondance fiable (à corriger à la main si besoin) :")
        for entry in unmatched[:12]:
            print(f"  · [{entry['source']}] {entry['title']}")
        if len(unmatched) > 12:
            print(f"  · … et {len(unmatched) - 12} autre(s)")

    if args.report:
        payload = {"generated": iso_now(), "lang": args.lang,
                   "cache_hits": client.cache_hits, "requests": client.calls,
                   "attribution": ATTRIBUTION, "sources": reports,
                   "unmatched": unmatched}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        save_json(args.report, payload)
        print(f"Rapport : {args.report}")

    if client.cache_hits:
        print(f"Cache : {client.cache_hits} réponses réutilisées, "
              f"{client.calls} requête(s) réseau")
    return 3 if failures and total_matched == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
