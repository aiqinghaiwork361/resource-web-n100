import unittest

from repositories.resource_admin import ResourceAdminRepository
from services.resource_admin_service import ResourceAdminService


class Cursor:
    def __init__(self):
        self.calls = []
        self.one = {"total": 1, "c": 3}
        self.many = [{"id": 1, "title": "Film", "created_at": "2026-12-19"}]
        self.rowcount = 2

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


class Connection:
    def __init__(self):
        self.cur = Cursor()
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True

    def commit(self):
        self.commits += 1


class ResourceAdminLayerTests(unittest.TestCase):
    def setUp(self):
        self.db = Connection()
        self.repository = ResourceAdminRepository(lambda: self.db)
        self.service = ResourceAdminService(self.repository)

    def test_list_filters_paginates_and_closes_connection(self):
        result = self.service.list_resources(
            page=2, per_page=20,
            filters={"q": "drama", "source": "drive", "type": "剧集",
                     "quality": "", "link_status": "unchecked"},
            sort="unsafe_column", order="asc")
        self.assertEqual(result["page"], 2)
        self.assertEqual(result["total_pages"], 1)
        sql, params = self.db.cur.calls[1]
        self.assertIn("ORDER BY created_at ASC", sql)
        self.assertIn("link_status IS NULL AND last_checked IS NULL", sql)
        self.assertEqual(params[-2:], [20, 20])
        self.assertTrue(self.db.closed)

    def test_update_uses_only_allowed_fields_and_commits(self):
        payload, status = self.service.update_resource(7, {"title": "new", "url": "https://x"})
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True, "affected": 2})
        self.assertEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)
        self.assertEqual(self.db.cur.calls[0][1], ["new", "https://x", 7])

    def test_empty_update_is_rejected_without_database_access(self):
        payload, status = self.service.update_resource(7, {"unknown": "value"})
        self.assertEqual(status, 400)
        self.assertEqual(self.db.cur.calls, [])

    def test_batch_requires_selection_and_unknown_action_is_rejected(self):
        payload, status = self.service.batch_resources({"action": "delete"})
        self.assertEqual(status, 400)
        payload, status = self.service.batch_resources({"action": "invalid", "ids": [1]})
        self.assertEqual(status, 400)
        self.assertEqual(self.db.cur.calls, [])

    def test_batch_delete_commits_and_scopes_by_ids(self):
        payload, status = self.service.batch_resources({"action": "delete", "ids": [1, 2]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["affected"], 2)
        self.assertIn("WHERE id IN (%s,%s)", self.db.cur.calls[0][0])
        self.assertEqual(self.db.cur.calls[0][1], [1, 2])
        self.assertEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)


if __name__ == "__main__":
    unittest.main()
