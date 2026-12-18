import unittest
from unittest.mock import Mock

from repositories.user_accounts import UserAccountRepository
from services.user_account_service import UserAccountService


class Cursor:
    def __init__(self):
        self.rowcount = 1
        self.lastrowid = 41
        self.calls = []
        self.one = None
        self.many = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


class Connection:
    def __init__(self, cursor):
        self.cur = cursor
        self.closed = False
        self.commits = 0

    def cursor(self, *args):
        return self.cur

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def make_service(repository):
    return UserAccountService(
        repository,
        normalize_role=lambda role: {"super": "superadmin", "root": "superadmin"}.get(role, role or "user"),
        is_staff_role=lambda role: role in ("admin", "superadmin"),
        is_superadmin_role=lambda role: role in ("superadmin", "super", "root"),
        hash_password=lambda value: "hashed:" + value,
        verify_password=lambda raw, hashed: hashed == "stored:" + raw,
    )


class UserAccountRepositoryTests(unittest.TestCase):
    def test_profile_update_commits_and_closes(self):
        cursor = Cursor()
        connection = Connection(cursor)
        repository = UserAccountRepository(lambda: connection)
        repository.update_profile(8, "nickname", "mail@example.com")
        self.assertEqual(cursor.calls[0][1], ("nickname", "mail@example.com", 8))
        self.assertEqual(connection.commits, 1)
        self.assertTrue(connection.closed)

    def test_update_fields_only_accepts_known_columns(self):
        repository = UserAccountRepository(lambda: self.fail("must not connect"))
        with self.assertRaises(ValueError):
            repository.update_fields(1, {"role; DROP TABLE users": "admin"})


class UserAccountServiceTests(unittest.TestCase):
    def setUp(self):
        self.repository = Mock()
        self.service = make_service(self.repository)
        self.repository.get_user.return_value = {"id": 9, "role": "user"}

    def test_regular_admin_cannot_change_admin_account(self):
        self.repository.get_user.return_value = {"id": 9, "role": "admin"}
        payload, status = self.service.update_user(
            9, {"username": "changed"}, actor_id=2, actor_is_superadmin=False)
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"], "不能操作其他管理员")
        self.repository.update_fields.assert_not_called()

    def test_superadmin_cannot_change_another_superadmin(self):
        self.repository.get_user.return_value = {"id": 9, "role": "superadmin"}
        payload, status = self.service.delete_user(
            9, actor_id=2, actor_is_superadmin=True)
        self.assertEqual(status, 403)
        self.repository.delete_user.assert_not_called()

    def test_self_role_change_is_rejected(self):
        payload, status = self.service.update_user(
            2, {"role": "admin"}, actor_id=2, actor_is_superadmin=True)
        self.assertEqual(status, 403)
        self.repository.update_fields.assert_not_called()

    def test_password_change_verifies_old_password_and_hashes_new(self):
        self.repository.get_user.return_value = {"password": "stored:old-pass"}
        payload, status = self.service.change_password(
            2, {"old_password": "old-pass", "new_password": "new-pass"})
        self.assertEqual(status, 200)
        self.repository.set_password.assert_called_once_with(2, "hashed:new-pass")

    def test_password_change_rejects_wrong_old_password(self):
        self.repository.get_user.return_value = {"password": "stored:correct"}
        payload, status = self.service.change_password(
            2, {"old_password": "wrong", "new_password": "new-pass"})
        self.assertEqual(status, 400)
        self.repository.set_password.assert_not_called()

    def test_profile_fields_are_trimmed_and_limited(self):
        self.service.update_profile(2, {"nickname": "  " + "n" * 60, "email": " e "})
        self.repository.update_profile.assert_called_once_with(2, "n" * 50, "e")

    def test_create_superadmin_requires_superadmin_actor(self):
        payload, status = self.service.create_user(
            {"username": "new-user", "role": "superadmin"}, actor_is_superadmin=False)
        self.assertEqual(status, 403)
        self.repository.create_user.assert_not_called()


if __name__ == "__main__":
    unittest.main()
