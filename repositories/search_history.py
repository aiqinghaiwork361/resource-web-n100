"""Persistence operations for per-user search history."""
class SearchHistoryRepository:
    def __init__(self, get_db):
        self._get_db = get_db

    def list_grouped(self, user_id, limit=30):
        db = self._get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "SELECT keyword, COUNT(*) as cnt, MAX(created_at) as last_at "
                "FROM search_history WHERE user_id = %s GROUP BY keyword "
                "ORDER BY last_at DESC LIMIT %s",
                (user_id, limit),
            )
            return cur.fetchall()
        finally:
            db.close()

    def add(self, user_id, keyword):
        db = self._get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "INSERT INTO search_history (user_id, keyword) VALUES (%s, %s)",
                (user_id, keyword),
            )
            db.commit()
        finally:
            db.close()

    def clear(self, user_id):
        db = self._get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "DELETE FROM search_history WHERE user_id = %s",
                (user_id,),
            )
            db.commit()
        finally:
            db.close()
