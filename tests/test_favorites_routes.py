import unittest
from datetime import datetime
from flask import Flask

from routes.favorites import register_favorites_routes, register_watchlist_routes


class FakeCursor:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchall(self):
        return self.rows


class FakeDB:
    def __init__(self, rows=None):
        self.cur = FakeCursor(rows)
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cur

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


class FakeCSRF:
    @staticmethod
    def exempt(fn):
        return fn


def identity(fn):
    return fn


class FavoritesRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test"
        self.db = FakeDB([{
            "id": 7, "resource_id": 42, "created_at": datetime(2026, 1, 2),
            "title": "Example", "source": "test", "url": "https://example.com",
            "password": "", "type": "movie", "quality": "1080p",
        }])
        csrf = FakeCSRF()
        register_favorites_routes(
            self.app, get_db=lambda: self.db,
            group_required=identity, csrf=csrf,
        )
        register_watchlist_routes(
            self.app, get_db=lambda: self.db,
            group_required=identity, csrf=csrf,
        )
        self.client = self.app.test_client()

    def test_list_preserves_payload_and_closes_connection(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 9
        response = self.client.get("/api/favorites")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["items"][0]["resource_id"], 42)
        self.assertEqual(payload["items"][0]["created_at"], "2026-01-02 00:00:00")
        self.assertTrue(self.db.closed)
        self.assertIn("LEFT JOIN resources", self.db.cur.calls[0][0])

    def test_add_validates_and_commits(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 9
        missing = self.client.post("/api/favorites", json={})
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.get_json(), {"error": "缺少resource_id"})
        self.db = FakeDB()
        response = self.client.post("/api/favorites", json={"resource_id": 42})
        self.assertEqual(response.get_json(), {"ok": True})
        self.assertEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)

    def test_delete_scopes_by_user_and_resource(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 9
        response = self.client.delete("/api/favorites/42")
        self.assertEqual(response.get_json(), {"ok": True})
        self.assertEqual(self.db.cur.calls[0][1], (9, 42))
        self.assertEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)


    def test_watchlist_add_validates_and_persists(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 9
        invalid = self.client.post("/api/watchlist", json={"tmdb_id": "bad", "title": "X"})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.get_json(), {"error": "tmdb_id 无效"})
        self.db = FakeDB()
        response = self.client.post("/api/watchlist", json={
            "tmdb_id": "123", "title": "A Movie", "media_type": "movie",
            "poster": "/poster.jpg", "year": 2026, "rating": 8.1, "overview": "Plot",
        })
        self.assertEqual(response.get_json(), {"ok": True})
        insert = [call for call in self.db.cur.calls if "INSERT INTO watchlist" in call[0]]
        self.assertEqual(len(insert), 1)
        self.assertEqual(insert[0][1][0:4], (9, 123, "movie", "A Movie"))
        self.assertGreaterEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)

    def test_watchlist_delete_scopes_media_type_and_user(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 9
        response = self.client.delete("/api/watchlist/123?media_type=tv")
        self.assertEqual(response.get_json(), {"ok": True})
        delete = [call for call in self.db.cur.calls if call[0].startswith("DELETE FROM watchlist")]
        self.assertEqual(delete[0][1], (9, 123, "tv"))
        self.assertTrue(self.db.closed)


if __name__ == "__main__":
    unittest.main()
