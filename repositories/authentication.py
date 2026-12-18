"""Credential and login persistence for local account authentication."""
class AuthenticationRepository:
    def __init__(self, connection_factory):
        self._connection_factory = connection_factory

    def find_login_user(self, username):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute(
                "SELECT id, username, role, status, password, telegram_id "
                "FROM users WHERE username=%s OR email=%s LIMIT 1",
                (username, username.lower()),
            )
            return cur.fetchone()
        finally:
            db.close()

    def update_password_hash(self, user_id, password_hash):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute("UPDATE users SET password=%s WHERE id=%s", (password_hash, user_id))
            db.commit()
        finally:
            db.close()

    def touch_last_login(self, user_id):
        db = self._connection_factory()
        try:
            db.cursor().execute("UPDATE users SET last_login=NOW() WHERE id=%s", (user_id,))
            db.commit()
        finally:
            db.close()
