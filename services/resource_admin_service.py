"""Business rules for the administrator resource-management API."""
class ResourceAdminService:
    def __init__(self, repository):
        self.repository = repository

    def list_resources(self, *, page, per_page, filters, sort, order):
        offset = (page - 1) * per_page
        result = self.repository.list_resources(
            filters=filters, sort=sort, order=order, limit=per_page, offset=offset)
        result.update({"page": page, "per_page": per_page,
                       "total_pages": max(1, (result["total"] + per_page - 1) // per_page)})
        return result

    def update_resource(self, resource_id, data):
        fields = {key: data[key] for key in ("title", "url", "source", "type", "quality", "year") if key in data}
        if not fields:
            return {"error": "无更新字段"}, 400
        affected = self.repository.update_resource(resource_id, fields)
        return {"ok": True, "affected": affected}, 200

    def batch_resources(self, data):
        action = data.get("action", "")
        ids = data.get("ids", [])
        keyword = data.get("keyword", "")
        if not ids and not keyword:
            return {"error": "请选择资源或指定关键词"}, 400
        if action not in ("delete", "export", "update_quality", "update_type"):
            return {"error": f"未知操作: {action}"}, 400
        return self.repository.batch(action, ids, keyword, data.get("value")), 200
