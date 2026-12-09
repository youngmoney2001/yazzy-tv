import json
import unittest
from unittest.mock import patch

import check_sports_sources as checker


class SportsSourceChecks(unittest.TestCase):
    def test_https_only(self):
        self.assertTrue(checker.valid_https("https://www.uefa.tv/"))
        self.assertFalse(checker.valid_https("http://example.org/live.m3u8"))
        self.assertFalse(checker.valid_https("https://user:pass@example.org/"))

    def test_probe_requires_hls_or_mp4_signature(self):
        class Response:
            status = 206
            headers = {"Content-Type": "application/octet-stream"}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size): return b"#EXTM3U\n#EXT-X-VERSION:3"
            def geturl(self): return "https://cdn.example/live.m3u8"
        with patch.object(checker.urllib.request, "build_opener") as build_opener:
            build_opener.return_value.open.return_value = Response()
            result = checker.probe(
                "https://cdn.example/live.m3u8",
                expect_stream=True,
                allowed_hosts={"cdn.example"},
            )
        self.assertEqual(result["status"], "playable_candidate")
        self.assertEqual(result["format"], "hls")

    def test_stream_probe_requires_allowlisted_initial_host(self):
        result = checker.probe(
            "https://unapproved.example/live.m3u8",
            expect_stream=True,
            allowed_hosts={"approved.example"},
        )
        self.assertEqual(result["status"], "blocked_by_policy")

    def test_stream_redirect_rejects_unapproved_host(self):
        handler = checker._AllowlistedRedirectHandler({"approved.example"})
        request = checker.urllib.request.Request("https://approved.example/live.m3u8")
        with self.assertRaises(checker.urllib.error.URLError):
            handler.redirect_request(
                request, None, 302, "Found", {}, "https://private.example/secret"
            )

    def test_sources_have_stable_ids_and_official_https_pages(self):
        data = json.loads(checker.INPUT.read_text(encoding="utf-8"))
        ids = [source["id"] for source in data["free"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("crtv-sport", ids)
        self.assertIn("fifa-plus", ids)
        self.assertIn("uefa-tv", ids)
        for source in data["free"]:
            self.assertTrue(checker.valid_https(source["url"]))
            self.assertFalse(source.get("playback_url"))
            self.assertIs(source.get("relay_allowed"), False)

    def test_registry_has_no_unapproved_playback_urls(self):
        data = json.loads(checker.INPUT.read_text(encoding="utf-8"))
        for source in data.get("free", []):
            if source.get("playback_url"):
                self.assertEqual(source.get("rights_status"), "authorized")
                self.assertIs(source.get("relay_allowed"), True)
                self.assertIn(source["playback_url"].split("/")[2].lower(),
                              [h.lower() for h in data.get("allowed_stream_hosts", [])])


if __name__ == "__main__":
    unittest.main()
