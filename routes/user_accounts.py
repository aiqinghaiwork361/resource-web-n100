"""Administrator account management and self-service profile routes."""
from flask import jsonify, request, session


def register_user_account_routes(app, *, service, admin_required, csrf,
                                 is_staff_role, is_superadmin_role,
                                 integrity_error):
    @app.route("/api/users")
    @admin_required
    def api_users():
        page = request.args.get("page", 1, type=int)
        per_page = request.args.get("per_page", 20, type=int)
        result = service.list_users(
            actor_id=session.get("user_id"),
            actor_is_superadmin=bool(session.get("is_superadmin")),
            query=(request.args.get("q") or "").strip(),
            role=(request.args.get("role") or "").strip(),
            page=page, per_page=per_page,
        )
        session_user = result.pop("session_user", None)
        if session_user:
            role = session_user["role"]
            session["role"] = role
            session["is_admin"] = is_staff_role(role)
            session["is_superadmin"] = is_superadmin_role(role)
            if session_user.get("username"):
                session["username"] = session_user["username"]
        result["page"] = page
        return jsonify(result)

    @app.route("/api/users/<int:uid>", methods=["POST"])
    @admin_required
    def api_user_update(uid):
        data = request.get_json()
        try:
            payload, status = service.update_user(
                uid, data, actor_id=session.get("user_id"),
                actor_is_superadmin=bool(session.get("is_superadmin")),
            )
            return jsonify(payload), status
        except integrity_error as error:
            if "telegram" in str(error).lower():
                return jsonify({"error": "该 Telegram ID 已被其他账号绑定"}), 409
            return jsonify({"error": "用户名已存在"}), 409

    @app.route("/api/users/<int:uid>", methods=["DELETE"])
    @admin_required
    def api_user_delete(uid):
        payload, status = service.delete_user(
            uid, actor_id=session.get("user_id"),
            actor_is_superadmin=bool(session.get("is_superadmin")),
        )
        return jsonify(payload), status

    @app.route("/api/users", methods=["POST"])
    @admin_required
    def api_user_add():
        try:
            payload, status = service.create_user(
                request.get_json() or {},
                actor_is_superadmin=bool(session.get("is_superadmin")),
            )
            return jsonify(payload), status
        except integrity_error:
            username = (request.get_json() or {}).get("username", "")
            return jsonify({"error": f'用户名 "{username}" 已存在'}), 409

    @app.route("/api/users/<int:uid>/github", methods=["POST"])
    @admin_required
    def api_user_bind_github(uid):
        data = request.get_json() or {}
        payload, status = service.bind_github(
            uid, data.get("github_id"), actor_id=session.get("user_id"),
            actor_is_superadmin=bool(session.get("is_superadmin")),
        )
        return jsonify(payload), status

    @app.route("/api/user/bind_github", methods=["POST"])
    @csrf.exempt
    def api_user_bind_github_self():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        data = request.get_json() or {}
        if data.get("github_id") not in (None, "", False):
            return jsonify({"error": "请使用 GitHub 登录完成绑定", "oauth": "/login/github?bind=1&next=/profile"}), 400
        service.unbind_github(uid)
        return jsonify({"ok": True})

    @app.route("/api/user/profile", methods=["POST"])
    @csrf.exempt
    def api_user_update_profile():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        payload, status = service.update_profile(uid, request.get_json() or {})
        return jsonify(payload), status

    @app.route("/api/user/change-password", methods=["POST"])
    @csrf.exempt
    def api_user_change_password():
        uid = session.get("user_id")
        if not uid:
            return jsonify({"error": "未登录"}), 401
        payload, status = service.change_password(uid, request.get_json() or {})
        return jsonify(payload), status
