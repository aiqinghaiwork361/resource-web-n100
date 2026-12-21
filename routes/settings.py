"""Administrator settings routes."""
from flask import jsonify, request


def register_settings_routes(app, *, service, admin_required,
                             ensure_telegram_settings_keys,
                             telegram_login_status,
                             clear_api_memory_cache):
    @app.route("/api/admin/settings")
    @admin_required
    def api_admin_settings():
        """获取所有系统设置（敏感值脱敏）"""
        ensure_telegram_settings_keys()
        payload = service.list_admin_settings()
        payload["telegram_login"] = telegram_login_status()
        return jsonify(payload)

    @app.route("/api/admin/settings", methods=["POST"])
    @admin_required
    def api_admin_settings_update():
        """更新系统设置（upsert）"""
        ensure_telegram_settings_keys()
        updated = service.update_admin_settings(request.get_json() or {})
        clear_api_memory_cache()
        return jsonify({"ok": True, "updated": updated})
