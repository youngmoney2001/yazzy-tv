"""Tests hors réseau de l'import Xtream / M3U (build_xtream.py).

Deux familles de vérifications :
- la normalisation (noms lisibles, catégories, doublons, URL de lecture) ;
- le garde-fou « droits déclarés » : aucun fournisseur sans titulaire, base
  légale et date documentée ne peut être importé, et un fichier de sortie qui
  n'est pas ignoré par Git est refusé (il contient des identifiants).
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build_xtream as xt


def provider(**overrides):
    base = {
        "key": "mon-fournisseur",
        "label": "Mon fournisseur",
        "kind": "xtream",
        "host": "panel.exemple.tld:8080",
        "username": "u123",
        "password": "p456",
        "country": "cm",
        "authorization": {
            "rights_holder": "Exemple Média SARL",
            "basis": "licensed-distribution",
            "documented_at": "2026-01-15",
            "evidence": "contrat 2026-001",
        },
    }
    base.update(overrides)
    return base


class SecretHandlingTests(unittest.TestCase):
    def test_mask(self):
        self.assertEqual(xt.mask_secret("secretvalue"), "se***")
        self.assertEqual(xt.mask_secret("ab"), "***")
        self.assertEqual(xt.mask_secret(""), "***")

    def test_redact_url(self):
        url = "http://host/live/user/password123/1.m3u8"
        redacted = xt.redact_url(url, "password123")
        self.assertNotIn("password123", redacted)
        self.assertIn("***", redacted)


class CleanNameTests(unittest.TestCase):
    def test_country_prefix_and_quality(self):
        self.assertEqual(xt.clean_name("FR | TF1 HD"), "TF1")
        self.assertEqual(xt.clean_name("| CANAL+ SPORT |"), "CANAL+ SPORT")

    def test_brackets_removed(self):
        self.assertEqual(xt.clean_name("[4K] Bein Sports"), "Bein Sports")
        self.assertEqual(xt.clean_name("TF1 (1080)"), "TF1")

    def test_legit_names_untouched(self):
        self.assertEqual(xt.clean_name("France 2"), "France 2")
        self.assertEqual(xt.clean_name("Canal+ Cinéma"), "Canal+ Cinéma")

    def test_empty_falls_back(self):
        self.assertEqual(xt.clean_name("  "), "")


class CategoryTests(unittest.TestCase):
    def test_sport_variants(self):
        self.assertEqual(xt.map_category("SPORT | FR"), ["sports"])
        self.assertEqual(xt.map_category("Football"), ["sports"])

    def test_films_and_series(self):
        self.assertEqual(xt.map_category("Cinéma"), ["movies"])
        self.assertEqual(xt.map_category("Séries TV"), ["series"])

    def test_unknown_defaults_to_general(self):
        self.assertEqual(xt.map_category("Divers"), ["general"])
        self.assertEqual(xt.map_category(""), ["general"])

    def test_several_labels_combined(self):
        cats = xt.map_category("Actualités", "News 24")
        self.assertEqual(cats, ["news"])

    def test_adult_detection(self):
        self.assertTrue(xt.is_adult("XXX Adulte"))
        self.assertFalse(xt.is_adult("Cinéma"))
        self.assertTrue(xt.is_adult("Érotique"))


class HostAndUrlTests(unittest.TestCase):
    def test_normalize_host(self):
        self.assertEqual(xt.normalize_host("panel.tld:8080"), "http://panel.tld:8080")
        self.assertEqual(xt.normalize_host("https://panel.tld/"), "https://panel.tld")
        self.assertEqual(xt.normalize_host(""), "")

    def test_credentials_in_host_rejected(self):
        self.assertEqual(xt.normalize_host("http://user:pass@panel.tld"), "")

    def test_stream_urls(self):
        self.assertEqual(xt.live_url("http://h", "u", "p", 42),
                         "http://h/live/u/p/42.m3u8")
        self.assertEqual(xt.vod_url("http://h", "u", "p", 42, "mkv"),
                         "http://h/movie/u/p/42.mkv")
        self.assertEqual(xt.series_url("http://h", "u", "p", 7),
                         "http://h/series/u/p/7.mp4")

    def test_url_encoding_of_credentials(self):
        url = xt.live_url("http://h", "user@x", "p ss", 1)
        self.assertIn("user%40x", url)
        self.assertIn("p%20ss", url)


class M3uTests(unittest.TestCase):
    TEXT = """#EXTM3U
#EXTINF:-1 tvg-id="tf1.fr" tvg-logo="http://logo/tf1.png" group-title="Général",FR | TF1 HD
http://stream/tf1.m3u8
#EXTINF:-1 group-title="Cinéma",[4K] Un film
http://stream/movie/u/p/9.mp4
# commentaire ignoré
"""

    def test_parse_entries(self):
        entries = xt.parse_m3u(self.TEXT)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["name"], "TF1")
        self.assertEqual(entries[0]["logo"], "http://logo/tf1.png")
        self.assertEqual(entries[0]["group"], "Général")
        self.assertEqual(entries[0]["url"], "http://stream/tf1.m3u8")
        self.assertEqual(entries[1]["name"], "Un film")

    def test_empty_playlist(self):
        self.assertEqual(xt.parse_m3u(""), [])
        self.assertEqual(xt.parse_m3u("#EXTM3U\n"), [])

    def test_stable_id(self):
        self.assertEqual(xt.stable_id("a"), xt.stable_id("a"))
        self.assertNotEqual(xt.stable_id("a"), xt.stable_id("b"))


class AuthorizationGateTests(unittest.TestCase):
    def test_complete_declaration_passes(self):
        errors, warnings = xt.check_authorization(provider())
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_missing_declaration_blocks(self):
        errors, _ = xt.check_authorization(provider(authorization=None))
        self.assertTrue(errors)
        self.assertIn("authorization", errors[0])

    def test_unknown_basis_blocks(self):
        bad = provider()
        bad["authorization"] = dict(bad["authorization"], basis="parce que")
        errors, _ = xt.check_authorization(bad)
        self.assertTrue(any("basis" in e for e in errors))

    def test_future_date_blocks(self):
        bad = provider()
        bad["authorization"] = dict(bad["authorization"], documented_at="2999-01-01")
        errors, _ = xt.check_authorization(bad)
        self.assertTrue(any("futur" in e for e in errors))

    def test_bad_date_format_blocks(self):
        bad = provider()
        bad["authorization"] = dict(bad["authorization"], documented_at="15/01/2026")
        errors, _ = xt.check_authorization(bad)
        self.assertTrue(any("AAAA-MM-JJ" in e for e in errors))

    def test_missing_holder_blocks(self):
        bad = provider()
        bad["authorization"] = dict(bad["authorization"], rights_holder=" ")
        errors, _ = xt.check_authorization(bad)
        self.assertTrue(any("rights_holder" in e for e in errors))

    def test_missing_evidence_is_only_a_warning(self):
        soft = provider()
        soft["authorization"] = dict(soft["authorization"], evidence="")
        errors, warnings = xt.check_authorization(soft)
        self.assertEqual(errors, [])
        self.assertTrue(warnings)


class ValidateProviderTests(unittest.TestCase):
    def test_normalizes(self):
        seen = set()
        normalized, errors, _ = xt.validate_provider(provider(), seen)
        self.assertEqual(errors, [])
        self.assertEqual(normalized["host"], "http://panel.exemple.tld:8080")
        self.assertEqual(normalized["country"], "CM")
        self.assertEqual(normalized["live_ext"], "m3u8")
        self.assertIn("mon-fournisseur", seen)

    def test_key_slugified_and_unique(self):
        seen = set()
        normalized, _, _ = xt.validate_provider(provider(key="Mon Fournisseur!"), seen)
        self.assertEqual(normalized["key"], "mon-fournisseur")
        rejected, errors, _ = xt.validate_provider(provider(key="Mon Fournisseur!"), seen)
        self.assertIsNone(rejected)
        self.assertTrue(any("double" in e for e in errors))

    def test_missing_credentials_rejected(self):
        rejected, errors, _ = xt.validate_provider(provider(password=""), set())
        self.assertIsNone(rejected)
        self.assertTrue(any("password" in e for e in errors))

    def test_bad_kind_rejected(self):
        rejected, errors, _ = xt.validate_provider(provider(kind="ftp"), set())
        self.assertIsNone(rejected)
        self.assertTrue(any("kind" in e for e in errors))

    def test_m3u_provider(self):
        normalized, errors, _ = xt.validate_provider(
            provider(kind="m3u", playlist_url="https://exemple.tld/p.m3u", host=None,
                     username=None, password=None), set())
        self.assertEqual(errors, [])
        self.assertEqual(normalized["playlist_url"], "https://exemple.tld/p.m3u")


class ConfigLoadingTests(unittest.TestCase):
    def test_env_fallback(self):
        env = {"XTREAM_HOST": "http://h", "XTREAM_USER": "u", "XTREAM_PASSWORD": "p",
               "XTREAM_AUTHORIZATION": json.dumps({"rights_holder": "X", "basis": "own-service",
                                                   "documented_at": "2026-01-01"})}
        conf = xt.load_config(Path("/nonexistent/iptv.local.json"), env=env)
        entry = conf["providers"][0]
        self.assertEqual(entry["host"], "http://h")
        self.assertEqual(entry["authorization"]["basis"], "own-service")

    def test_nothing_configured(self):
        conf = xt.load_config(Path("/nonexistent/iptv.local.json"), env={})
        self.assertEqual(conf["providers"], [])

    def test_file_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "iptv.local.json"
            path.write_text(json.dumps({"providers": [provider()]}), encoding="utf-8")
            conf = xt.load_config(path, env={})
            self.assertEqual(conf["providers"][0]["key"], "mon-fournisseur")


class ChannelNormalizationTests(unittest.TestCase):
    CATS = {"1": "SPORT | FR", "2": "Cinéma", "3": "Adult XXX"}

    def test_make_channel(self):
        channel = xt.make_channel(provider(), {
            "stream_id": 42, "name": "FR | beIN Sport HD", "category_id": "1",
            "stream_icon": "http://logo/b.png", "epg_channel_id": "bein.fr",
        }, self.CATS)
        self.assertEqual(channel["id"], "xt:mon-fournisseur:42")
        self.assertEqual(channel["name"], "beIN Sport")
        self.assertEqual(channel["cats"], ["sports"])
        self.assertEqual(channel["country"], "CM")
        self.assertEqual(channel["streams"], ["http://panel.exemple.tld:8080/live/u123/p456/42.m3u8"])
        self.assertEqual(channel["epg_id"], "bein.fr")
        self.assertEqual(channel["provider"], "mon-fournisseur")

    def test_adult_and_empty_channels_dropped(self):
        self.assertIsNone(xt.make_channel(provider(), {"stream_id": 1, "name": "XXX 1",
                                                       "category_id": "3"}, self.CATS))
        self.assertIsNone(xt.make_channel(provider(), {"stream_id": 2, "name": "  "}, self.CATS))
        self.assertIsNone(xt.make_channel(provider(), {"name": "Sans id"}, self.CATS))

    def test_make_vod(self):
        item = xt.make_vod(provider(), {
            "stream_id": 9, "name": "Film [4K]", "year": "2008", "duration": "124",
            "plot": "Synopsis", "stream_icon": "http://logo/f.png",
            "container_extension": "mkv", "genre": "Action / Drame", "rating": "7.5",
            "category_id": "2",
        }, self.CATS)
        self.assertEqual(item["id"], "xt:mon-fournisseur:vod:9")
        self.assertEqual(item["title"], "Film")
        self.assertEqual(item["year"], "2008")
        self.assertEqual(item["duration"], 124)
        self.assertEqual(item["videoUrl"], "http://panel.exemple.tld:8080/movie/u123/p456/9.mkv")
        self.assertEqual(item["genres"], ["Action", "Drame"])
        self.assertEqual(item["rating"], 7.5)
        self.assertTrue(item["playable"])

    def test_make_vod_requires_title(self):
        self.assertIsNone(xt.make_vod(provider(), {"stream_id": 9, "name": ""}, self.CATS))


class MergeTests(unittest.TestCase):
    def test_same_channel_merged(self):
        merged = xt.merge_channels([
            {"id": "a", "name": "TF1", "country": "FR", "cats": ["general"],
             "streams": ["u1"], "provider": "p1"},
            {"id": "b", "name": "tf1 hd", "country": "FR", "cats": ["general"],
             "streams": ["u2"], "provider": "p2"},
        ])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["streams"], ["u1", "u2"])
        self.assertEqual(merged[0]["providers"], ["p1", "p2"])

    def test_stream_cap_and_distinct_countries(self):
        merged = xt.merge_channels([
            {"id": "a", "name": "TF1", "country": "FR", "cats": [], "streams": ["u1"]},
            {"id": "b", "name": "TF1", "country": "FR", "cats": [], "streams": ["u2"]},
            {"id": "c", "name": "TF1", "country": "FR", "cats": [], "streams": ["u3"]},
            {"id": "d", "name": "TF1", "country": "FR", "cats": [], "streams": ["u4"]},
            {"id": "e", "name": "TF1", "country": "BE", "cats": [], "streams": ["u5"]},
        ])
        self.assertEqual(len(merged), 2)
        self.assertEqual(len(merged[0]["streams"]), 3)


class OutputSafetyTests(unittest.TestCase):
    def test_refuses_tracked_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xtream.json"
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                ok = xt.write_output(path, {"channels": []}, ignored_check=lambda _p: False)
            self.assertFalse(ok)
            self.assertFalse(path.exists())
            self.assertIn("identifiants", buffer.getvalue())

    def test_writes_ignored_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xtream.json"
            ok = xt.write_output(path, {"channels": [], "contains_credentials": True},
                                 ignored_check=lambda _p: True)
            self.assertTrue(ok)
            self.assertTrue(path.exists())
            self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["contains_credentials"])

    def test_unknown_git_state_warns_but_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xtream.json"
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                ok = xt.write_output(path, {"channels": []}, ignored_check=lambda _p: None)
            self.assertTrue(ok)
            self.assertIn("Git indisponible", buffer.getvalue())


class CliTests(unittest.TestCase):
    def run_main(self, argv, environ=None):
        buffer = io.StringIO()
        with mock.patch.dict("os.environ", environ or {}, clear=True), redirect_stdout(buffer):
            code = xt.main(argv)
        return code, buffer.getvalue()

    def test_no_config_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "xtream.json"
            code, output = self.run_main(["--config", str(Path(tmp) / "absent.json"),
                                          "--out", str(out)])
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())
            self.assertIn("Aucun fournisseur configuré", output)

    def test_list_validates_without_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "iptv.local.json"
            conf.write_text(json.dumps({"providers": [provider()]}), encoding="utf-8")
            out = Path(tmp) / "xtream.json"
            code, output = self.run_main(["--config", str(conf), "--out", str(out), "--list"])
            self.assertEqual(code, 0)
            self.assertFalse(out.exists())
            self.assertIn("Exemple Média SARL", output)
            self.assertNotIn("p456", output)

    def test_unauthorized_provider_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = provider()
            bad["authorization"] = {"rights_holder": "", "basis": "aucune",
                                    "documented_at": "2026-01-01"}
            conf = Path(tmp) / "iptv.local.json"
            conf.write_text(json.dumps({"providers": [bad]}), encoding="utf-8")
            out = Path(tmp) / "xtream.json"
            code, output = self.run_main(["--config", str(conf), "--out", str(out)])
            self.assertEqual(code, 3)
            self.assertFalse(out.exists())
            self.assertIn("refusé", output)


class ImportProviderTests(unittest.TestCase):
    """Import Xtream complet avec un client simulé (aucune requête réseau)."""

    def fake_client(self):
        class FakeClient(xt.XtreamClient):
            def __init__(self, prov):
                super().__init__(prov, fetch=lambda *a, **k: b"{}")

            def authenticate(self):
                self.user_info = {"auth": 1, "status": "Active", "exp_date": "2030-01-01"}
                return self.user_info

            def live_categories(self):
                return {"1": "SPORT", "2": "Cinéma"}

            def live_streams(self):
                return [{"stream_id": 1, "name": "FR | TF1 HD", "category_id": "1"},
                        {"stream_id": 2, "name": "FR | TF1", "category_id": "1"},
                        {"stream_id": 3, "name": "XXX", "category_id": "4"}]

            def vod_categories(self):
                return {"2": "Cinéma"}

            def vod_streams(self):
                return [{"stream_id": 9, "name": "Un film", "year": "2008",
                         "container_extension": "mp4", "category_id": "2"}]

        return FakeClient

    def test_import_builds_catalogue(self):
        args = mock.Mock(include_vod=True, include_series=False, series_limit=10)
        with mock.patch.object(xt, "XtreamClient", self.fake_client()):
            result = xt.import_provider(xt.validate_provider(provider(), set())[0],
                                        args, log=lambda *_: None)
        names = [c["name"] for c in result["channels"]]
        self.assertEqual(names, ["TF1"])              # doublon fusionné, adulte écarté
        self.assertEqual(len(result["channels"][0]["streams"]), 2)
        self.assertEqual(len(result["vod"]), 1)
        self.assertEqual(result["vod"][0]["title"], "Un film")

    def test_auth_failure_raises(self):
        class Refused(self.fake_client()):
            def authenticate(self):
                raise xt.ProviderError("connexion refusée (statut « Expired »)")

        args = mock.Mock(include_vod=False, include_series=False, series_limit=10)
        with mock.patch.object(xt, "XtreamClient", Refused):
            with self.assertRaises(xt.ProviderError):
                xt.import_provider(xt.validate_provider(provider(), set())[0],
                                   args, log=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
