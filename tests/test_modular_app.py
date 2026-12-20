#!/usr/bin/env python3
"""Smoke tests for the modular Flask layout.

Covers app initialization, route-map parity with the pre-refactor monolith,
and imports of the extracted helper/route modules.
"""
import importlib
import json
import os
import pkgutil
import sys
import unittest

os.environ.setdefault("DB_PASSWORD", "x")
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("ADMIN_USER", "test")
os.environ.setdefault("ADMIN_PASS", "test")
os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_USER", "root")
os.environ.setdefault("DB_NAME", "pan_resource")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "original_route_map.json")


def _route_map(flask_app):
    rules = []
    for rule in flask_app.url_map.iter_rules():
        methods = sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS"))
        rules.append({"rule": rule.rule, "methods": methods, "endpoint": rule.endpoint})
    rules.sort(key=lambda item: (item["rule"], ",".join(item["methods"]), item["endpoint"]))
    return rules


class TestAppInit(unittest.TestCase):
    def test_entrypoint_exposes_flask_app(self):
        import app

        self.assertEqual(app.app.name, "app")
        self.assertEqual(app.app.root_path, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertTrue(app.app.secret_key)
        self.assertIs(app.csrf, __import__("webapp.extensions", fromlist=["csrf"]).csrf)

    def test_middleware_order_preserved(self):
        import app

        before = [f.__name__ for f in app.app.before_request_funcs.get(None, [])]
        after = [f.__name__ for f in app.app.after_request_funcs.get(None, [])]
        self.assertEqual(before, ["csrf_protect", "require_login_gate"])
        self.assertEqual(after, ["add_gzip", "cache_static", "add_security_headers"])

    def test_compat_symbols_for_existing_tests(self):
        import app

        for name in (
            "hash_password",
            "verify_password",
            "_norm_role",
            "_is_staff_role",
            "_is_superadmin_role",
            "_safe_next_url",
            "_make_cache_key",
            "_json_default",
            "get_db",
            "db_session",
            "_img_proxy_url_ok",
        ):
            self.assertTrue(hasattr(app, name), name)


class TestRouteParity(unittest.TestCase):
    def test_route_map_matches_original(self):
        import app

        with open(FIXTURE, encoding="utf-8") as fh:
            original = json.load(fh)
        current = _route_map(app.app)
        self.assertEqual(current, original)

    def test_api_docs_lists_legacy_view_names(self):
        import app

        client = app.app.test_client()
        resp = client.get("/api/docs")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertEqual(payload["total"], 153)
        names = {item["name"] for item in payload["docs"]}
        self.assertIn("index", names)
        self.assertIn("login_page", names)
        self.assertIn("api_resources", names)


class TestModuleImports(unittest.TestCase):
    def test_webapp_submodules_import(self):
        import webapp

        names = [m.name for m in pkgutil.walk_packages(webapp.__path__, prefix="webapp.")]
        self.assertGreaterEqual(len(names), 20)
        for name in names:
            importlib.import_module(name)

    def test_key_helpers_live_in_extracted_modules(self):
        from webapp.cache import _make_cache_key, get_redis
        from webapp.catalog import _merge_source
        from webapp.db import db_session, get_db
        from webapp.identity import _telegram_required_chat
        from webapp.security import hash_password, verify_password

        self.assertTrue(callable(get_db))
        self.assertTrue(callable(db_session))
        self.assertTrue(callable(get_redis))
        self.assertTrue(_make_cache_key("resources", "q").startswith("res_web:resources:"))
        self.assertEqual(_merge_source("plugin:demo"), "other")
        hashed = hash_password("modular-pass")
        self.assertTrue(verify_password("modular-pass", hashed))
        self.assertTrue(callable(_telegram_required_chat))


class TestHttpSmoke(unittest.TestCase):
    def setUp(self):
        import app

        self.client = app.app.test_client()

    def test_public_pages_and_assets(self):
        for path, status in (
            ("/", 200),
            ("/login", 200),
            ("/terms", 200),
            ("/robots.txt", 200),
            ("/favicon.svg", 200),
            ("/static/fonts.css", 200),
            ("/api/health", 200),
            ("/api/csrf-token", 200),
            ("/api/user/me", 200),
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, status, path)

    def test_security_headers_and_api_cache(self):
        home = self.client.get("/")
        self.assertEqual(home.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", home.headers)
        health = self.client.get("/api/health")
        self.assertIn("no-store", health.headers.get("Cache-Control", ""))

    def test_csrf_blocks_non_exempt_post(self):
        resp = self.client.post("/api/import", json={"keyword": "x"})
        self.assertEqual(resp.status_code, 400)

    def test_csrf_exempt_visit_reaches_handler(self):
        resp = self.client.post("/api/visit")
        # Exempt routes skip CSRF (400). Handler may 200 or 500 depending on Redis/schema.
        self.assertNotEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
