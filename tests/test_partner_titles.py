import unittest

import build_content


class PartnerTitleCatalogTests(unittest.TestCase):
    def test_partner_entries_are_external_official_pages(self):
        titles = build_content.load_partner_titles()
        self.assertGreaterEqual(len(titles), 1)
        for item in titles:
            with self.subTest(title=item["title"]):
                self.assertIn(item["kind"], ("film", "series"))
                self.assertTrue(item["external"])
                self.assertTrue(item["playable"])
                self.assertTrue(item["url"].startswith("https://"))
                self.assertIsNone(item["poster"])

    def test_partner_titles_have_unique_ids_and_titles(self):
        titles = build_content.load_partner_titles()
        ids = [item["id"] for item in titles]
        names = [(item["kind"], item["title"].casefold()) for item in titles]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
