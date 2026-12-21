"""Database access for the settings table."""
class SettingsRepository:
    def __init__(self, connection_factory):
        self._connection_factory = connection_factory

    def get_value(self, key):
        connection = self._connection_factory()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT `value` FROM settings WHERE `key`=%s", (str(key).lower(),))
            row = cursor.fetchone()
            return row.get("value") if row else None
        finally:
            connection.close()

    def list_all(self):
        connection = self._connection_factory()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT `key`, value, description, updated_at FROM settings ORDER BY `key`")
            return cursor.fetchall()
        finally:
            connection.close()

    def upsert_many(self, pairs, admin_pass=None):
        connection = self._connection_factory()
        try:
            cursor = connection.cursor()
            updated = 0
            for key, value in pairs:
                cursor.execute("SELECT `key` FROM settings WHERE `key`=%s", (key,))
                if cursor.fetchone():
                    cursor.execute("UPDATE settings SET value=%s WHERE `key`=%s", (str(value), key))
                else:
                    cursor.execute(
                        "INSERT INTO settings (`key`, value, description) VALUES (%s, %s, %s)",
                        (key, str(value), ""),
                    )
                updated += 1
            if admin_pass:
                cursor.execute("SELECT `key` FROM settings WHERE `key`='admin_pass'")
                if cursor.fetchone():
                    cursor.execute("UPDATE settings SET value=%s WHERE `key`='admin_pass'", (str(admin_pass),))
                else:
                    cursor.execute(
                        "INSERT INTO settings (`key`, value, description) VALUES ('admin_pass', %s, '管理员密码')",
                        (str(admin_pass),),
                    )
                updated += 1
            connection.commit()
            return updated
        finally:
            connection.close()
