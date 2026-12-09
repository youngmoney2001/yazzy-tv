"""Tests unitaires des licences et de la sélection des médias Internet Archive.

Lancer : python -m unittest discover -s tests -p "test_*.py"
"""
import unittest

from build_content import (
    archive_license,
    archive_runtime_seconds,
    archive_video_file,
)


class ArchiveCatalogueTests(unittest.TestCase):
    def test_accepts_cc0_and_attribution_licenses(self):
        self.assertEqual(
            archive_license({"licenseurl": "https://creativecommons.org/publicdomain/zero/1.0/"}),
            "https://creativecommons.org/publicdomain/zero/1.0/",
        )
        self.assertEqual(
            archive_license({"licenseurl": "https://creativecommons.org/licenses/by/4.0/"}),
            "https://creativecommons.org/licenses/by/4.0/",
        )

    def test_rejects_noncommercial_and_missing_rights(self):
        self.assertIsNone(archive_license({
            "licenseurl": "https://creativecommons.org/licenses/by-nc/4.0/"
        }))
        self.assertIsNone(archive_license({}))
        self.assertIsNone(archive_license({"rights": "All rights reserved"}))

    def test_video_selection_prefers_browser_friendly_mp4(self):
        files = [
            {"name": "movie.ogv", "format": "Ogg Video", "size": "1000000"},
            {"name": "movie.mp4", "format": "h.264", "size": "900000"},
            {"name": "movie_sample.mp4", "format": "h.264", "size": "2000000"},
        ]
        self.assertEqual(archive_video_file(files), "movie.mp4")

    def test_runtime_is_not_inferred_from_file_size(self):
        self.assertIsNone(archive_runtime_seconds({"length": "540000000"}))
        self.assertEqual(archive_runtime_seconds({"runtime": "1:30:00"}), 5400)
        self.assertEqual(archive_runtime_seconds({"runtime": 3600}), 3600)

    def test_rejects_unparseable_runtime(self):
        self.assertIsNone(archive_runtime_seconds({"runtime": "unknown"}))


if __name__ == "__main__":
    unittest.main()
