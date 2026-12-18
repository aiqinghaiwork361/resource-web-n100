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
