"""Public resource catalog, detail and source-tag routes."""
from flask import jsonify, request, session


def register_resource_routes(app, *, service):
    @app.route("/api/src_tags")
    def api_src_tags():
        """获取按关键词搜索结果的网盘来源分布"""
        query = request.args.get("q", "").strip()
        return jsonify(service.list_src_tags(query))

    @app.route("/api/resources")
    def api_resources():
        page = request.args.get("page", 1, type=int)
        per_page = min(request.args.get("per_page", 20, type=int), 100)
        query = request.args.get("q", "").strip()
        filter_type = request.args.get("filter", "all")
        source_filter = request.args.get("source", "all")
        payload = service.list_catalog(
            page=page,
            per_page=per_page,
            query=query,
            filter_type=filter_type,
            source_filter=source_filter,
            user_id=session.get("user_id"),
            client_ip=request.remote_addr,
            hide_secrets=not session.get("user_id"),
        )
        return jsonify(payload)

    @app.route("/api/sources")
    def api_sources():
        """获取各来源统计，支持 ?q= 搜索词过滤，插件自动归类"""
        query = request.args.get("q", "").strip()
        return jsonify(service.list_sources(query))

    @app.route("/api/resource/<int:rid>/detail")
    def api_resource_detail(rid):
        """返回资源完整详情（含TMDB数据）"""
        payload, status = service.get_detail(
            rid, hide_secrets=not session.get("user_id"))
        return jsonify(payload), status
