import unittest
from unittest.mock import Mock
from flask import Flask, jsonify, request, session

from routes.user_accounts import register_user_account_routes


class IntegrityError(Exception):
    pass


class CSRF:
    @staticmethod
    def exempt(fn):
        return fn


def admin_required(fn):
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"error": "未登录，请先登录后台"}), 401
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


class UserAccountRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test"
        self.service = Mock()
        register_user_account_routes(
            self.app,
            service=self.service,
            admin_required=admin_required,
            csrf=CSRF(),
            is_staff_role=lambda role: role in ("admin", "superadmin"),
            is_superadmin_role=lambda role: role == "superadmin",
            integrity_error=IntegrityError,
        )
        self.client = self.app.test_client()

    def login_admin(self, superadmin=False):
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
            sess["is_superadmin"] = superadmin
            sess["user_id"] = 2

    def test_user_list_requires_admin_and_refreshes_session_role(self):
        denied = self.client.get("/api/users")
        self.assertEqual(denied.status_code, 401)
        self.login_admin()
        self.service.list_users.return_value = {
            "items": [], "total": 0, "stats": {},
            "me": {"user_id": 2},
            "session_user": {"role": "admin", "username": "boss"},
        }
        response = self.client.get("/api/users?page=3&q=ann")
        payload = response.get_json()
        self.assertEqual(payload["page"], 3)
        self.assertNotIn("session_user", payload)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess["username"], "boss")
            self.assertTrue(sess["is_admin"])

    def test_profile_and_password_require_login(self):
        self.assertEqual(self.client.post("/api/user/profile", json={}).status_code, 401)
        self.assertEqual(self.client.post("/api/user/change-password", json={}).status_code, 401)
        with self.client.session_transaction() as sess:
            sess["user_id"] = 8
        self.service.update_profile.return_value = ({"ok": True, "message": "个人资料已更新"}, 200)
        self.service.change_password.return_value = ({"ok": True, "message": "密码修改成功"}, 200)
        profile = self.client.post("/api/user/profile", json={"nickname": "n"})
        password = self.client.post("/api/user/change-password", json={"old_password": "a", "new_password": "bbbbbb"})
        self.assertEqual(profile.get_json()["message"], "个人资料已更新")
        self.assertEqual(password.get_json()["ok"], True)
        self.service.update_profile.assert_called_once()
        self.service.change_password.assert_called_once()

    def test_self_github_unbind_rejects_direct_bind_and_clears_id(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 8
        blocked = self.client.post("/api/user/bind_github", json={"github_id": "99"})
        self.assertEqual(blocked.status_code, 400)
        self.service.unbind_github.assert_not_called()
        unbound = self.client.post("/api/user/bind_github", json={"github_id": ""})
        self.assertEqual(unbound.get_json(), {"ok": True})
        self.service.unbind_github.assert_called_once_with(8)

    def test_create_user_maps_integrity_error(self):
        self.login_admin()
        self.service.create_user.side_effect = IntegrityError("duplicate")
        response = self.client.post("/api/users", json={"username": "ann"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"], '用户名 "ann" 已存在')

    def test_endpoint_names_remain_stable(self):
        for name in ("api_users", "api_user_add", "api_user_update", "api_user_delete",
                     "api_user_bind_github", "api_user_bind_github_self",
                     "api_user_update_profile", "api_user_change_password"):
            self.assertIn(name, self.app.view_functions)


if __name__ == "__main__":
    unittest.main()
