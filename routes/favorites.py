"""Resource favorites API routes.

The module keeps the legacy URL, endpoint names, response payloads and SQL
semantics while receiving Flask/application dependencies explicitly.
"""
from flask import jsonify, request, session


def register_favorites_routes(app, *, get_db, group_required, csrf):
    @app.route("/api/favorites")
    @group_required
    def api_favorites():
        uid = session.get("user_id")
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "SELECT f.id, f.resource_id, f.created_at, r.title, r.source, r.url, r.password, r.type, r.quality "
                "FROM favorites f LEFT JOIN resources r ON f.resource_id = r.id "
                "WHERE f.user_id = %s ORDER BY f.created_at DESC",
                (uid,),
            )
            items = cur.fetchall()
            for item in items:
                item["created_at"] = str(item["created_at"]) if item["created_at"] else ""
            return jsonify({"items": items, "total": len(items)})
        finally:
            db.close()

    @app.route("/api/favorites", methods=["POST"])
    @csrf.exempt
    @group_required
    def api_fav_add():
        uid = session.get("user_id")
        data = request.get_json()
        rid = data.get("resource_id")
        if not rid:
            return jsonify({"error": "缺少resource_id"}), 400
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "INSERT IGNORE INTO favorites (user_id, resource_id) VALUES (%s, %s)",
                (uid, rid),
            )
            db.commit()
            return jsonify({"ok": True})
        finally:
            db.close()

    @app.route("/api/favorites/<int:rid>", methods=["DELETE"])
    @csrf.exempt
    @group_required
    def api_fav_del(rid):
        uid = session.get("user_id")
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "DELETE FROM favorites WHERE user_id = %s AND resource_id = %s",
                (uid, rid),
            )
            db.commit()
            return jsonify({"ok": True})
        finally:
            db.close()


def register_watchlist_routes(app, *, get_db, group_required, csrf):
    def ensure_watchlist_table():
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist (
                  id BIGINT NOT NULL AUTO_INCREMENT,
                  user_id INT NOT NULL,
                  tmdb_id BIGINT NOT NULL,
                  media_type VARCHAR(16) NOT NULL DEFAULT 'movie',
                  title VARCHAR(255) NOT NULL DEFAULT '',
                  poster TEXT NULL,
                  year VARCHAR(8) NULL,
                  rating VARCHAR(16) NULL,
                  overview TEXT NULL,
                  created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
                  PRIMARY KEY (id),
                  UNIQUE KEY uk_user_tmdb (user_id, tmdb_id, media_type),
                  KEY idx_watchlist_user (user_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            db.commit()
        except Exception:
            # Preserve legacy behavior: table bootstrap failure is logged by the
            # caller's app logger in the monolith; requests continue to query.
            pass
        finally:
            db.close()

    @app.route("/api/watchlist")
    @group_required
    def api_watchlist():
        uid = session.get("user_id")
        ensure_watchlist_table()
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "SELECT id, tmdb_id, media_type, title, poster, year, rating, overview, created_at "
                "FROM watchlist WHERE user_id=%s ORDER BY created_at DESC",
                (uid,),
            )
            items = cur.fetchall()
            for item in items:
                item["created_at"] = str(item["created_at"]) if item.get("created_at") else ""
            return jsonify({"items": items, "total": len(items)})
        finally:
            db.close()

    @app.route("/api/watchlist", methods=["POST"])
    @csrf.exempt
    @group_required
    def api_watchlist_add():
        uid = session.get("user_id")
        data = request.get_json() or {}
        tmdb_id = data.get("tmdb_id")
        if not tmdb_id:
            return jsonify({"error": "缺少 tmdb_id"}), 400
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError):
            return jsonify({"error": "tmdb_id 无效"}), 400
        media_type = (data.get("media_type") or "movie").strip()[:16] or "movie"
        title = (data.get("title") or "").strip()[:255]
        if not title:
            return jsonify({"error": "缺少标题"}), 400
        poster = (data.get("poster") or "")[:2000]
        year = str(data.get("year") or "")[:8]
        rating = str(data.get("rating") or "")[:16]
        overview = (data.get("overview") or "")[:2000]
        ensure_watchlist_table()
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                """
                INSERT INTO watchlist (user_id, tmdb_id, media_type, title, poster, year, rating, overview)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                  title=VALUES(title), poster=VALUES(poster), year=VALUES(year),
                  rating=VALUES(rating), overview=VALUES(overview)
                """,
                (uid, tmdb_id, media_type, title, poster, year, rating, overview),
            )
            db.commit()
            return jsonify({"ok": True})
        finally:
            db.close()

    @app.route("/api/watchlist/<int:tmdb_id>", methods=["DELETE"])
    @csrf.exempt
    @group_required
    def api_watchlist_del(tmdb_id):
        uid = session.get("user_id")
        media_type = (request.args.get("media_type") or "movie").strip()[:16] or "movie"
        ensure_watchlist_table()
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "DELETE FROM watchlist WHERE user_id=%s AND tmdb_id=%s AND media_type=%s",
                (uid, tmdb_id, media_type),
            )
            db.commit()
            return jsonify({"ok": True})
        finally:
            db.close()
