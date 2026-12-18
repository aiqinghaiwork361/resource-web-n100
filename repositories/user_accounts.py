"""Persistence boundary for user accounts and profile data."""
class UserAccountRepository:
    def __init__(self, connection_factory, dict_cursor=None):
        self._connection_factory = connection_factory
        self._dict_cursor = dict_cursor

    def _cursor(self, connection):
        return connection.cursor(self._dict_cursor) if self._dict_cursor else connection.cursor()

    def get_role_and_username(self, user_id):
        db = self._connection_factory()
        try:
            cur = self._cursor(db)
            cur.execute("SELECT role, username FROM users WHERE id=%s", (user_id,))
            return cur.fetchone()
        finally:
            db.close()

    def list_users(self, *, include_privileged, query, role, limit, offset):
        db = self._connection_factory()
        try:
            cur = self._cursor(db)
            conditions, params = [], []
            if not include_privileged:
                conditions.append("role NOT IN ('superadmin','super','root')")
            if query:
                conditions.append("(username LIKE %s OR email LIKE %s OR telegram_id LIKE %s)")
                params.extend([f"%{query}%"] * 3)
            if role:
                conditions.append("role = %s")
                params.append(role)
            where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
            cur.execute(f"SELECT COUNT(*) as total FROM users {where}", params)
            total = cur.fetchone()["total"]
            cur.execute(
                f"""SELECT id, username, email, role, status, points, checkin_streak,
                last_login, created_at, updated_at, github_id, telegram_id
                FROM users {where} ORDER BY id DESC LIMIT %s OFFSET %s""",
                params + [limit, offset],
            )
            items = cur.fetchall()
            for item in items:
                for key in ("last_login", "created_at", "updated_at"):
                    item[key] = str(item[key]) if item.get(key) else ""
            cur.execute("""SELECT COUNT(*) as total_users,
                SUM(CASE WHEN created_at >= CURDATE() THEN 1 ELSE 0 END) as today_new,
                SUM(CASE WHEN last_login >= CURDATE() THEN 1 ELSE 0 END) as today_active,
                SUM(CASE WHEN telegram_id IS NOT NULL AND telegram_id != '' THEN 1 ELSE 0 END) as tg_bound,
                SUM(CASE WHEN github_id IS NOT NULL AND github_id != '' THEN 1 ELSE 0 END) as gh_bound
                FROM users""")
            raw = cur.fetchone() or {}
            stats = {key: int(raw.get(key) or 0) for key in
                     ("total_users", "today_new", "today_active", "tg_bound", "gh_bound")}
            return {"items": items, "total": total, "stats": stats}
        finally:
            db.close()

    def get_user(self, user_id, fields="id, role"):
        allowed = {"id, role", "role", "password"}
        if fields not in allowed:
            raise ValueError("unsupported user projection")
        db = self._connection_factory()
        try:
            cur = self._cursor(db)
            cur.execute(f"SELECT {fields} FROM users WHERE id=%s", (user_id,))
            return cur.fetchone()
        finally:
            db.close()

    def update_fields(self, user_id, fields):
        allowed = {"username", "email", "password", "role", "status", "points", "telegram_id"}
        if not fields or not set(fields).issubset(allowed):
            raise ValueError("unsupported user fields")
        db = self._connection_factory()
        try:
            cur = db.cursor()
            assignments = [f"{key}=%s" for key in fields]
            values = list(fields.values())
            assignments.append("updated_at=NOW()")
            cur.execute(f"UPDATE users SET {','.join(assignments)} WHERE id=%s", values + [user_id])
            db.commit()
            return cur.rowcount
        finally:
            db.close()

    def delete_user(self, user_id):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute("DELETE FROM users WHERE id=%s", (user_id,))
            db.commit()
        finally:
            db.close()

    def create_user(self, username, email, role, password_hash=None):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            if password_hash:
                cur.execute("INSERT INTO users (username, email, role, status, password) VALUES (%s, %s, %s, %s, %s)",
                            (username, email, role, 1, password_hash))
            else:
                cur.execute("INSERT INTO users (username, email, role, status) VALUES (%s, %s, %s, %s)",
                            (username, email, role, 1))
            db.commit()
            return cur.lastrowid
        finally:
            db.close()

    def set_github_id(self, user_id, github_id):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            if github_id:
                cur.execute("UPDATE users SET github_id=%s WHERE id=%s", (str(github_id), user_id))
            else:
                cur.execute("UPDATE users SET github_id=NULL WHERE id=%s", (user_id,))
            db.commit()
        finally:
            db.close()

    def update_profile(self, user_id, nickname, email):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute("UPDATE users SET nickname=%s, email=%s, updated_at=NOW() WHERE id=%s",
                        (nickname, email, user_id))
            db.commit()
        finally:
            db.close()

    def set_password(self, user_id, password_hash):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute("UPDATE users SET password=%s, updated_at=NOW() WHERE id=%s", (password_hash, user_id))
            db.commit()
        finally:
            db.close()
