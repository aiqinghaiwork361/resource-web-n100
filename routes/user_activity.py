"""Authenticated user activity routes."""
from flask import jsonify, request, session


def register_user_activity_routes(app, *, get_db, csrf):
    @app.route("/api/search_history")
    def api_search_hist():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "SELECT keyword, COUNT(*) as cnt, MAX(created_at) as last_at "
                "FROM search_history WHERE user_id = %s GROUP BY keyword "
                "ORDER BY last_at DESC LIMIT 30",
                (uid,),
            )
            items = cur.fetchall()
            for item in items:
                item["last_at"] = str(item["last_at"]) if item["last_at"] else ""
            return jsonify({"items": items})
        finally:
            db.close()

    @app.route("/api/search_history", methods=["POST"])
    @csrf.exempt
    def api_search_hist_add():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"ok": False}), 200
        data = request.get_json()
        keyword = data.get("keyword", "").strip()
        if not keyword:
            return jsonify({"ok": False}), 200
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "INSERT INTO search_history (user_id, keyword) VALUES (%s, %s)",
                (uid, keyword),
            )
            db.commit()
            return jsonify({"ok": True})
        finally:
            db.close()

    @app.route("/api/search_history", methods=["DELETE"])
    @csrf.exempt
    def api_search_hist_clear():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "DELETE FROM search_history WHERE user_id = %s",
                (uid,),
            )
            db.commit()
            return jsonify({"ok": True})
        finally:
            db.close()
