import tempfile
import unittest
from pathlib import Path
from flask import Flask

from routes.public_pages import register_public_pages


class PublicPageRouteTests(unittest.TestCase):
    def test_terms_and_disclaimer_keep_their_urls_and_content(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "terms.html").write_text("<h1>Terms</h1>", encoding="utf-8")
            app = Flask(__name__, root_path=directory)
            register_public_pages(app)
            client = app.test_client()

            for path in ("/terms", "/disclaimer"):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<h1>Terms</h1>", response.data)

            rules = {rule.rule: rule.endpoint for rule in app.url_map.iter_rules()}
            self.assertEqual(rules["/terms"], "page_terms")
            self.assertEqual(rules["/disclaimer"], "page_terms")


if __name__ == "__main__":
    unittest.main()
