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
