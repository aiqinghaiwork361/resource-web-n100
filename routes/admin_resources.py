"""Administrator resource-management routes.

HTTP parsing, admin guard and response shaping only. Persistence and
validation stay in ResourceAdminService.
"""
from flask import jsonify, request, session


def register_admin_resource_routes(app, *, service, admin_required,
                                   invalidate_resource_cache, log_op):
    @app.route("/api/admin/resources/batch", methods=["POST"])
    @admin_required
    def api_admin_resources_batch():
        """批量操作资源: delete/export/update_quality/update_type"""
        payload, status = service.batch_resources(request.get_json() or {})
        if status == 200 and payload.get("ok") and "affected" in payload:
            invalidate_resource_cache()
        return jsonify(payload), status

    @app.route("/api/admin/resources")
    @admin_required
    def api_admin_resources():
        """后台资源列表，支持搜索/排序/分页"""
        page = max(int(request.args.get("page", 1)), 1)
        per_page = min(int(request.args.get("per_page", 50)), 200)
        filters = {
            "q": request.args.get("q", "").strip(),
            "source": request.args.get("source", ""),
            "type": request.args.get("type", ""),
            "quality": request.args.get("quality", ""),
            "link_status": request.args.get("link_status", "").strip(),
        }
        result = service.list_resources(
            page=page, per_page=per_page, filters=filters,
            sort=request.args.get("sort", "created_at"),
            order=request.args.get("order", "desc"),
        )
        return jsonify(result)

    @app.route("/api/admin/resources/<int:rid>", methods=["POST"])
    @admin_required
    def api_admin_resource_update(rid):
        """单条资源编辑"""
        payload, status = service.update_resource(rid, request.get_json() or {})
        if status == 200:
            invalidate_resource_cache()
            log_op(session.get("user_id"), session.get("username"),
                   "resource_update", f"编辑资源 rid={rid}")
        return jsonify(payload), status
