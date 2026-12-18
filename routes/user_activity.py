"""Authenticated user activity routes."""
from flask import jsonify, request, session


def register_user_activity_routes(app, *, service, csrf):
    @app.route("/api/search_history")
    def api_search_hist():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        return jsonify({"items": service.list_search_history(uid)})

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
        service.add_search_history(uid, keyword)
        return jsonify({"ok": True})

    @app.route("/api/search_history", methods=["DELETE"])
    @csrf.exempt
    def api_search_hist_clear():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        service.clear_search_history(uid)
        return jsonify({"ok": True})
