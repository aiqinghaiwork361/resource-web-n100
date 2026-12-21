"""Persistence boundary for the public resource catalog."""
class ResourceRepository:
    def __init__(self, connection_factory):
        self._connection_factory = connection_factory

    def list_src_tags(self, query):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            if query:
                cur.execute(
                    "SELECT source, COUNT(*) as cnt FROM resources "
                    "WHERE (title LIKE %s OR keyword LIKE %s OR note LIKE %s) "
                    "GROUP BY source ORDER BY cnt DESC",
                    (f"%{query}%", f"%{query}%", f"%{query}%"),
                )
            else:
                cur.execute(
                    "SELECT source, COUNT(*) as cnt FROM resources "
                    "GROUP BY source ORDER BY cnt DESC"
                )
            return [{"source": row["source"], "cnt": row["cnt"]} for row in cur.fetchall()]
        finally:
            db.close()

    def log_search(self, keyword, ip, user_id):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute(
                "INSERT INTO search_logs (keyword, ip, user_id) VALUES (%s, %s, %s)",
                (keyword, ip, user_id),
            )
            db.commit()
        finally:
            db.close()

    def count_public(self, where, params):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute(f"SELECT COUNT(*) as total FROM resources {where}", params)
            return cur.fetchone()["total"]
        finally:
            db.close()

    def list_public(self, *, where, params, query, per_page, offset):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            if query:
                like = f"%{query}%"
                cur.execute(
                    f"""SELECT id, keyword, source, url, title, note, password,
                       quality, type, year, rating, datetime, created_at
                FROM resources {where}
                ORDER BY
                  CASE
                    WHEN title LIKE %s THEN 0
                    WHEN IFNULL(note,'') LIKE %s THEN 1
                    WHEN keyword LIKE %s THEN 2
                    ELSE 3
                  END,
                  created_at DESC
                LIMIT %s OFFSET %s""",
                    params + [like, like, like, per_page, offset],
                )
            else:
                cur.execute(
                    f"""SELECT id, keyword, source, url, title, note, password,
                       quality, type, year, rating, datetime, created_at
                FROM resources {where}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s""",
                    params + [per_page, offset],
                )
            return cur.fetchall()
        finally:
            db.close()

    def get_detail(self, resource_id):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            cur.execute(
                "SELECT id, keyword, source, url, title, note, password, "
                "quality, type, year, rating, datetime, images, "
                "tmdb_id, created_at "
                "FROM resources WHERE id = %s",
                (resource_id,),
            )
            return cur.fetchone()
        finally:
            db.close()

    def list_source_counts(self, query, filter_sql, filter_params):
        db = self._connection_factory()
        try:
            cur = db.cursor()
            f_where = "AND " + filter_sql if filter_sql else ""
            if query:
                cur.execute(
                    "SELECT source, COUNT(*) as count FROM resources "
                    "WHERE (title LIKE %s OR note LIKE %s) " + f_where + " "
                    "GROUP BY source ORDER BY count DESC",
                    [f"%{query}%", f"%{query}%"] + list(filter_params),
                )
            else:
                cur.execute(
                    "SELECT source, COUNT(*) as count FROM resources "
                    "WHERE 1=1 " + f_where + " "
                    "GROUP BY source ORDER BY count DESC",
                    list(filter_params),
                )
            return cur.fetchall()
        finally:
            db.close()
