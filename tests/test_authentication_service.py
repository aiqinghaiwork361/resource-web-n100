import unittest
from unittest.mock import Mock

from repositories.authentication import AuthenticationRepository
from services.authentication_service import AuthenticationService


class Cursor:
    def __init__(self, row=None):
        self.row = row
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return self.row


class Connection:
    def __init__(self, row=None):
        self.cur = Cursor(row)
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True

    def commit(self):
        self.commits += 1


class AuthenticationRepositoryTests(unittest.TestCase):
    def test_login_lookup_uses_username_and_lowercase_email_and_closes(self):
        db = Connection({"id": 3})
        repo = AuthenticationRepository(lambda: db)
        self.assertEqual(repo.find_login_user("Example@Email.com"), {"id": 3})
        self.assertEqual(db.cur.calls[0][1], ("Example@Email.com", "example@email.com"))
        self.assertTrue(db.closed)

    def test_password_update_commits_and_closes(self):
        db = Connection()
        AuthenticationRepository(lambda: db).update_password_hash(3, "bcrypt-hash")
        self.assertEqual(db.cur.calls[0][1], ("bcrypt-hash", 3))
        self.assertEqual(db.commits, 1)
        self.assertTrue(db.closed)


class AuthenticationServiceTests(unittest.TestCase):
    def setUp(self):
        self.repo = Mock()
        self.logger = Mock()
        self.service = AuthenticationService(
            self.repo,
            verify_password=lambda raw, stored: stored == "legacy:" + raw or stored == "$2b$" + raw,
            hash_password=lambda raw: "bcrypt:" + raw,
            logger=self.logger,
        )

    def test_failed_password_never_upgrades_hash(self):
        self.repo.find_login_user.return_value = {
            "id": 4, "status": 1, "password": "legacy:correct"}
        user, error = self.service.authenticate_password("user", "attacker")
        self.assertIsNone(user)
        self.assertEqual(error, ("用户名或密码错误", 401))
        self.repo.update_password_hash.assert_not_called()

    def test_successful_legacy_password_is_upgraded(self):
        self.repo.find_login_user.return_value = {
            "id": 4, "status": 1, "password": "legacy:correct"}
        user, error = self.service.authenticate_password("user", "correct")
        self.assertEqual(user["id"], 4)
        self.assertIsNone(error)
        self.repo.update_password_hash.assert_called_once_with(4, "bcrypt:correct")

    def test_disabled_user_is_rejected_without_password_upgrade(self):
        self.repo.find_login_user.return_value = {
            "id": 4, "status": 0, "password": "legacy:correct"}
        user, error = self.service.authenticate_password("user", "correct")
        self.assertIsNone(user)
        self.assertEqual(error, ("账号已被禁用", 401))
        self.repo.update_password_hash.assert_not_called()

    def test_missing_user_returns_generic_error(self):
        self.repo.find_login_user.return_value = None
        user, error = self.service.authenticate_password("missing", "password")
        self.assertIsNone(user)
        self.assertEqual(error, ("用户名或密码错误", 401))

    def test_record_login_delegates_to_repository(self):
        self.service.record_login(22)
        self.repo.touch_last_login.assert_called_once_with(22)


if __name__ == "__main__":
    unittest.main()
