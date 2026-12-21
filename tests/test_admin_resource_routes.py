import unittest
from flask import Flask, jsonify, redirect, request, session

from routes.admin_resources import register_admin_resource_routes
from services.resource_admin_service import ResourceAdminService


class FakeRepo:
    def list_resources(self, **kwargs):
        self.list_kwargs = kwargs
        return {"items": [{"id": 1}], "total": 1, "stats": {"total_all": 1}}

    def update_resource(self, resource_id, fields):
        self.updated = (resource_id, fields)
        return 1

    def batch(self, action, ids, keyword, value=None):
        self.batched = (action, ids, keyword, value)
        if action == "export":
            return {"ok": True, "data": "row", "count": 1}
        return {"ok": True, "affected": 2}


def admin_required(fn):
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "未登录，请先登录后台"}), 401
            return redirect("/login")
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


class AdminResourceRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test"
        self.repo = FakeRepo()
        self.invalidated = []
        self.logs = []
        register_admin_resource_routes(
            self.app,
            service=ResourceAdminService(self.repo),
            admin_required=admin_required,
            invalidate_resource_cache=lambda: self.invalidated.append(True),
            log_op=lambda *args: self.logs.append(args),
        )
        self.client = self.app.test_client()

    def login_admin(self):
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
            sess["user_id"] = 2
            sess["username"] = "admin"

    def test_list_requires_admin_and_returns_pagination(self):
        denied = self.client.get("/api/admin/resources")
        self.assertEqual(denied.status_code, 401)
        self.login_admin()
        response = self.client.get("/api/admin/resources?page=2&per_page=20&q=film")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["page"], 2)
        self.assertEqual(payload["per_page"], 20)
        self.assertEqual(self.repo.list_kwargs["filters"]["q"], "film")

    def test_update_invalidates_cache_and_logs(self):
        self.login_admin()
        response = self.client.post("/api/admin/resources/9", json={"title": "New"})
        self.assertEqual(response.get_json(), {"ok": True, "affected": 1})
        self.assertEqual(self.invalidated, [True])
        self.assertEqual(self.logs[0][2], "resource_update")

    def test_empty_update_does_not_invalidate_cache(self):
        self.login_admin()
        response = self.client.post("/api/admin/resources/9", json={"unknown": "x"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.invalidated, [])
        self.assertEqual(self.logs, [])

    def test_batch_delete_invalidates_cache_but_export_does_not(self):
        self.login_admin()
        deleted = self.client.post("/api/admin/resources/batch", json={"action": "delete", "ids": [1, 2]})
        self.assertEqual(deleted.get_json()["affected"], 2)
        self.assertEqual(self.invalidated, [True])
        exported = self.client.post("/api/admin/resources/batch", json={"action": "export", "ids": [1]})
        self.assertEqual(exported.get_json()["count"], 1)
        self.assertEqual(self.invalidated, [True])

    def test_endpoint_names_remain_stable(self):
        self.assertIn("api_admin_resources", self.app.view_functions)
        self.assertIn("api_admin_resource_update", self.app.view_functions)
        self.assertIn("api_admin_resources_batch", self.app.view_functions)


if __name__ == "__main__":
    unittest.main()
