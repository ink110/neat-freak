"""Round-trip offline report data and check the embedded client assets."""

import unittest

import review_report


class ReviewRenderTest(unittest.TestCase):
    def test_small_and_large_reports(self):
        for count in (1, 100000):
            with self.subTest(count=count):
                record = {"reportId": "sample", "title": "</script>中文®" * count}
                page = review_report.render(record)
                self.assertEqual(review_report.read_payload(page), record)
                self.assertIn("GSAP 3.", page)
                self.assertIn("data:font/woff2;base64,", page)
                self.assertIn("prefers-reduced-motion", page)
                self.assertNotIn("/*DASHBOARD*/", page)
                self.assertNotIn("</script>中文", page)
                self.assertNotIn("<script src=", page)
                if count > 1:
                    self.assertLess(len(page), len(record["title"]))

    def test_wrong_document(self):
        with self.assertRaises(ValueError):
            review_report.read_payload("<html></html>")
