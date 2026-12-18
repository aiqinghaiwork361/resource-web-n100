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
            register_public_pages(app, safe_next_url=lambda value: value)
            client = app.test_client()

            for path in ("/terms", "/disclaimer"):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<h1>Terms</h1>", response.data)

            rules = {rule.rule: rule.endpoint for rule in app.url_map.iter_rules()}
            self.assertEqual(rules["/terms"], "page_terms")
            self.assertEqual(rules["/disclaimer"], "page_terms")
            self.assertEqual(rules["/profile"], "profile_page")
            self.assertEqual(rules["/profile.html"], "profile_page")
            self.assertEqual(rules["/api-docs"], "api_docs_page")
            self.assertEqual(rules["/api-docs.html"], "api_docs_page")

    def test_profile_requires_login_and_preserves_next_path(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__, root_path=directory)
            register_public_pages(app, safe_next_url=lambda value: value)
            response = app.test_client().get("/profile")
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.headers["Location"], "/login?next=/profile")


if __name__ == "__main__":
    unittest.main()
