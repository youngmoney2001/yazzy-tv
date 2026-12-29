"""Tests hors réseau de l'enrichissement TMDB (build_tmdb.py).

Aucune requête n'est émise : le client est remplacé par un faux qui sert des
réponses figées. On vérifie surtout les règles qui protègent le catalogue —
appariement strict, aucune perte d'affiche/synopsis d'origine, aucune URL de
lecture modifiée, rafraîchissement après 150 jours.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build_tmdb as tmdb


class FakeClient(tmdb.TmdbClient):
    """Client sans réseau : `routes` associe une sous-chaîne d'URL à une réponse."""

    def __init__(self, routes):
        super().__init__({"api_key": "test"}, use_cache=False,
                         min_interval=0.0, sleep=lambda _s: None)
        self.routes = routes
        self.urls = []

    def _request(self, url):
        self.urls.append(url)
        for needle, payload in self.routes:
            if needle in url:
                return payload
        return {}


def candidate(title, year, tmdb_id=1, popularity=10.0, media="movie"):
    entry = {"id": tmdb_id, "popularity": popularity, "vote_count": 50}
    if media == "movie":
        entry.update({"title": title, "release_date": f"{year}-04-01" if year else ""})
    else:
        entry.update({"name": title, "first_air_date": f"{year}-04-01" if year else ""})
    return entry


class NormalizeTitleTests(unittest.TestCase):
    def test_accents_and_case(self):
        self.assertEqual(tmdb.normalize_title("Amélie"), "amelie")
        self.assertEqual(tmdb.normalize_title("L'Étrange Histoire"), "etrange histoire")

    def test_articles_removed(self):
        self.assertEqual(tmdb.normalize_title("The Matrix"), "matrix")
        self.assertEqual(tmdb.normalize_title("Les 400 Coups"), "400 coups")

    def test_year_and_punctuation(self):
        self.assertEqual(tmdb.normalize_title("The Matrix (1999)"), "matrix")
        self.assertEqual(tmdb.normalize_title("Spider-Man: No Way Home"), "spider man no way home")

    def test_empty(self):
        self.assertEqual(tmdb.normalize_title(None), "")
        self.assertEqual(tmdb.normalize_title("   "), "")


class ExtractYearTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(tmdb.extract_year("2008"), 2008)
        self.assertEqual(tmdb.extract_year(2008), 2008)
        self.assertEqual(tmdb.extract_year("2008-05-01"), 2008)
        self.assertEqual(tmdb.extract_year("2008 (France)"), 2008)

    def test_rejects_noise(self):
        self.assertIsNone(tmdb.extract_year(None))
        self.assertIsNone(tmdb.extract_year("inconnu"))
        self.assertIsNone(tmdb.extract_year("1080"))
        self.assertIsNone(tmdb.extract_year("1850"))


class TitleRatioTests(unittest.TestCase):
    def test_identity_and_empty(self):
        self.assertEqual(tmdb.title_ratio("Matrix", "The Matrix"), 1.0)
        self.assertEqual(tmdb.title_ratio("", "Matrix"), 0.0)

    def test_similar_but_not_identical(self):
        ratio = tmdb.title_ratio("Sita Sings the Blues", "Sita Sings the Blues!")
        self.assertGreater(ratio, 0.99)


class PickBestTests(unittest.TestCase):
    def test_exact_match_wins(self):
        results = [candidate("Matrix Reloaded", 2003, 2, 90),
                   candidate("The Matrix", 1999, 603, 50)]
        best = tmdb.pick_best(results, "The Matrix", 1999)
        self.assertIsNotNone(best)
        self.assertEqual(best["id"], 603)

    def test_year_gap_rejects_wrong_remake(self):
        results = [candidate("The Matrix", 2021, 9, 90)]
        self.assertIsNone(tmdb.pick_best(results, "The Matrix", 1999))

    def test_one_year_tolerance(self):
        results = [candidate("Sita Sings the Blues", 2009, 12, 5)]
        self.assertIsNotNone(tmdb.pick_best(results, "Sita Sings the Blues", 2008))

    def test_unrelated_title_rejected(self):
        results = [candidate("Completely Different", 1999, 5, 99)]
        self.assertIsNone(tmdb.pick_best(results, "The Matrix", 1999))

    def test_original_title_considered(self):
        results = [{"id": 77, "title": "Le Fabuleux Destin d'Amélie Poulain",
                    "original_title": "Amélie", "release_date": "2001-04-25",
                    "popularity": 20}]
        self.assertIsNotNone(tmdb.pick_best(results, "Amélie", 2001))

    def test_empty_results(self):
        self.assertIsNone(tmdb.pick_best([], "Anything", 2000))


class BuildPatchTests(unittest.TestCase):
    DETAIL = {
        "id": 603, "title": "The Matrix", "original_title": "The Matrix",
        "overview": "Un programmeur découvre la vérité sur sa réalité.",
        "genres": [{"name": "Action"}, {"name": "Science-Fiction"},
                   {"name": "Thriller"}, {"name": "A"}, {"name": "B"}],
        "poster_path": "/poster.jpg", "backdrop_path": "/back.jpg",
        "vote_average": 8.21, "vote_count": 24000, "runtime": 136,
        "release_date": "1999-03-30",
    }

    def test_fields_and_images(self):
        patch = tmdb.build_patch(self.DETAIL, "movie", 0.97)
        self.assertEqual(patch["tmdb_id"], 603)
        self.assertEqual(patch["tmdb_type"], "movie")
        self.assertEqual(patch["tmdb_url"], "https://www.themoviedb.org/movie/603")
        self.assertEqual(patch["tmdb_poster"], "https://image.tmdb.org/t/p/w500/poster.jpg")
        self.assertEqual(patch["tmdb_backdrop"], "https://image.tmdb.org/t/p/w780/back.jpg")
        self.assertEqual(patch["rating"], 8.2)
        self.assertEqual(patch["votes"], 24000)
        self.assertEqual(patch["runtime"], 136)
        self.assertEqual(patch["tmdb_year"], 1999)
        self.assertLessEqual(len(patch["genres"]), tmdb.MAX_GENRES)
        self.assertNotIn("original_title", patch)

    def test_low_vote_count_hides_rating(self):
        detail = dict(self.DETAIL, vote_count=3)
        self.assertNotIn("rating", tmdb.build_patch(detail, "movie", 0.9))

    def test_tv_runtime_from_episodes(self):
        detail = {"id": 1396, "name": "Breaking Bad", "overview": "…",
                  "episode_run_time": [47], "vote_count": 100, "vote_average": 8.9,
                  "first_air_date": "2008-01-20", "genres": []}
        patch = tmdb.build_patch(detail, "tv", 0.9)
        self.assertEqual(patch["runtime"], 47)
        self.assertEqual(patch["tmdb_url"], "https://www.themoviedb.org/tv/1396")

    def test_missing_id_is_noop(self):
        self.assertEqual(tmdb.build_patch({}, "movie", 0.9), {})


class ApplyPatchTests(unittest.TestCase):
    def setUp(self):
        self.item = {
            "id": "Sita_Sings_the_Blues", "title": "Sita Sings the Blues",
            "year": "2008", "description": "x" * 120,
            "poster": "https://archive.org/services/img/Sita",
            "url": "https://archive.org/download/Sita/film.mp4",
            "license": "http://creativecommons.org/publicdomain/zero/1.0/",
        }
        self.patch = {
            "tmdb_id": 12, "tmdb_type": "movie", "tmdb_url": "u", "tmdb_match_score": 0.95,
            "tmdb_synced_at": tmdb.today(), "tmdb_overview": "Un long synopsis TMDB.",
            "tmdb_poster": "https://image.tmdb.org/t/p/w500/p.jpg", "tmdb_year": 2008,
        }

    def test_existing_poster_and_description_kept(self):
        tmdb.apply_patch(self.item, self.patch)
        self.assertEqual(self.item["poster"], "https://archive.org/services/img/Sita")
        self.assertEqual(self.item["description"], "x" * 120)
        self.assertNotIn("description_source", self.item)
        self.assertEqual(self.item["tmdb_id"], 12)

    def test_read_protected_fields_untouched(self):
        tmdb.apply_patch(self.item, self.patch)
        self.assertEqual(self.item["url"], "https://archive.org/download/Sita/film.mp4")
        self.assertTrue(self.item["license"].startswith("http://creativecommons.org"))

    def test_fills_missing_year_poster_description(self):
        item = {"title": "Sans métadonnées", "description": "", "year": None}
        tmdb.apply_patch(item, self.patch)
        self.assertEqual(item["poster"], "https://image.tmdb.org/t/p/w500/p.jpg")
        self.assertEqual(item["description"], "Un long synopsis TMDB.")
        self.assertEqual(item["description_source"], "tmdb")
        self.assertEqual(item["year"], "2008")

    def test_overwrite_poster_is_explicit(self):
        tmdb.apply_patch(self.item, self.patch, overwrite_poster=True)
        self.assertEqual(self.item["poster"], "https://image.tmdb.org/t/p/w500/p.jpg")


class StalenessTests(unittest.TestCase):
    def test_fresh_and_stale(self):
        self.assertFalse(tmdb.is_stale({"tmdb_synced_at": tmdb.today()}))
        old = (datetime.now(timezone.utc) - timedelta(days=tmdb.RESYNC_AFTER_DAYS + 10))
        self.assertTrue(tmdb.is_stale({"tmdb_synced_at": old.strftime("%Y-%m-%d")}))

    def test_missing_or_invalid(self):
        self.assertTrue(tmdb.is_stale({}))
        self.assertTrue(tmdb.is_stale({"tmdb_synced_at": "hier"}))


class EnrichItemTests(unittest.TestCase):
    ROUTES = [
        ("query=Sita+Sings+the+Blues", {"results": [{"id": 12, "title": "Sita Sings the Blues",
                                                     "release_date": "2008-02-11", "popularity": 3}]}),
        ("/movie/12?", {"id": 12, "title": "Sita Sings the Blues", "overview": "Synopsis.",
                        "poster_path": "/sita.jpg", "genres": [{"name": "Animation"}],
                        "vote_average": 7.0, "vote_count": 30, "release_date": "2008-02-11"}),
    ]

    def test_matches_and_enriches(self):
        client = FakeClient(self.ROUTES)
        item = {"title": "Sita Sings the Blues", "year": "2008", "url": "https://example/f.mp4"}
        self.assertEqual(tmdb.enrich_item(item, "movie", client), "matched")
        self.assertEqual(item["tmdb_id"], 12)
        self.assertEqual(item["tmdb_poster"], "https://image.tmdb.org/t/p/w500/sita.jpg")
        self.assertEqual(item["url"], "https://example/f.mp4")
        self.assertEqual(len(client.urls), 2)

    def test_no_match_reports_unmatched(self):
        client = FakeClient([("query=", {"results": [candidate("Autre film", 1990, 99)]})])
        item = {"title": "Titre introuvable", "year": "2008"}
        self.assertEqual(tmdb.enrich_item(item, "movie", client), "unmatched")
        self.assertNotIn("tmdb_id", item)

    def test_already_enriched_is_skipped_without_request(self):
        client = FakeClient(self.ROUTES)
        item = {"title": "Sita Sings the Blues", "tmdb_id": 12,
                "tmdb_synced_at": tmdb.today()}
        self.assertEqual(tmdb.enrich_item(item, "movie", client), "skipped")
        self.assertEqual(client.urls, [])

    def test_stale_entry_is_refreshed(self):
        client = FakeClient(self.ROUTES)
        item = {"title": "Sita Sings the Blues", "year": "2008", "tmdb_id": 12,
                "tmdb_synced_at": "2001-01-01"}
        self.assertEqual(tmdb.enrich_item(item, "movie", client), "matched")
        self.assertEqual(item["tmdb_synced_at"], tmdb.today())

    def test_missing_title_is_unmatched(self):
        client = FakeClient(self.ROUTES)
        self.assertEqual(tmdb.enrich_item({}, "movie", client), "unmatched")


class EnrichDocumentTests(unittest.TestCase):
    def test_counts_and_limit(self):
        routes = [
            ("/search/movie", {"results": [{"id": 603, "title": "The Matrix",
                                            "release_date": "1999-03-30", "popularity": 80}]}),
            ("/movie/603?", {"id": 603, "title": "The Matrix", "release_date": "1999-03-30",
                             "poster_path": "/m.jpg", "vote_count": 100, "vote_average": 8.7}),
        ]
        doc = {"movies": [
            {"title": "The Matrix", "year": "1999"},
            {"title": "The Matrix", "year": "1999"},
            {"title": "Œuvre inconnue", "year": "1932"},
        ]}
        stats = tmdb.enrich_document(doc, "movies", "movie", FakeClient(routes))
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["matched"], 2)
        self.assertEqual(stats["unmatched"], 1)
        self.assertEqual(doc["movies"][0]["tmdb_id"], 603)
        self.assertEqual(len(stats["unmatched_titles"]), 1)

        doc2 = {"movies": [{"title": "The Matrix", "year": "1999"},
                           {"title": "The Matrix", "year": "1999"}]}
        limited = tmdb.enrich_document(doc2, "movies", "movie", FakeClient(routes), limit=1)
        self.assertEqual(limited["matched"], 1)

    def test_missing_key_is_tolerated(self):
        stats = tmdb.enrich_document({"films": []}, "films", "movie", FakeClient([]))
        self.assertEqual(stats["total"], 0)


class CredentialTests(unittest.TestCase):
    def test_env_token_and_key(self):
        self.assertEqual(tmdb.load_credentials({"TMDB_READ_ACCESS_TOKEN": " eyJ "}, Path("/nonexistent")),
                         {"token": "eyJ"})
        self.assertEqual(tmdb.load_credentials({"TMDB_API_KEY": "abc"}, Path("/nonexistent")),
                         {"api_key": "abc"})

    def test_nothing_configured(self):
        self.assertIsNone(tmdb.load_credentials({}, Path("/nonexistent/fichier.json")))

    def test_local_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tmdb.local.json"
            path.write_text(json.dumps({"api_key": "localkey"}), encoding="utf-8")
            self.assertEqual(tmdb.load_credentials({}, path), {"api_key": "localkey"})

    def test_invalid_local_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tmdb.local.json"
            path.write_text("pas du json", encoding="utf-8")
            self.assertIsNone(tmdb.load_credentials({}, path))


class ClientCacheTests(unittest.TestCase):
    def test_second_call_hits_cache(self):
        routes = [("search/movie", {"results": [candidate("X", 2000)]})]
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient(routes)
            client.cache_dir = Path(tmp)
            first = client.get("/search/movie", {"query": "X"})
            second = client.get("/search/movie", {"query": "X"})
            self.assertEqual(first, second)
            self.assertEqual(len(client.urls), 1)
            self.assertEqual(client.cache_hits, 1)

    def test_expired_cache_refetches(self):
        routes = [("search/movie", {"results": [candidate("X", 2000)]})]
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient(routes)
            client.cache_dir = Path(tmp)
            client.get("/search/movie", {"query": "X"})
            client.ttl = -1          # tout est périmé
            client.get("/search/movie", {"query": "X"})
            self.assertEqual(len(client.urls), 2)

    def test_search_falls_back_without_year(self):
        class YearFallback(FakeClient):
            def _request(self, url):
                self.urls.append(url)
                if "year=" in url:
                    return {"results": []}
                return {"results": [candidate("X", 1999, 7)]}

        client = YearFallback([])
        results = client.search("movie", "X", 2000)
        self.assertEqual(len(results), 1)
        self.assertEqual(len(client.urls), 2)


class MainGuardsTests(unittest.TestCase):
    def test_missing_credentials_exits_without_writing(self):
        import io
        from contextlib import redirect_stdout
        buffer = io.StringIO()
        with mock.patch.dict("os.environ", {}, clear=True), redirect_stdout(buffer):
            code = tmdb.main(["--only", "movies"])
        self.assertEqual(code, 2)
        self.assertIn("TMDB n'est pas configuré", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
