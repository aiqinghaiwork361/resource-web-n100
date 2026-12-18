"""Public page routes extracted from the Flask composition module."""
from flask import current_app, redirect, request, send_from_directory, session


def register_public_pages(app, safe_next_url=None):
    """Register public pages while retaining the existing login redirect contract."""
    safe_next_url = safe_next_url or (lambda value: value)

    @app.route("/terms")
    @app.route("/disclaimer")
    def page_terms():
        """使用条款与免责声明页面。"""
        return send_from_directory(current_app.root_path, "terms.html")

    @app.route("/profile")
    @app.route("/profile.html")
    def profile_page():
        if not session.get("user_id"):
            return redirect(f"/login?next={safe_next_url(request.path)}")
        response = send_from_directory(".", "profile.html")
        response.cache_control.max_age = 0
        response.cache_control.no_cache = True
        response.cache_control.no_store = True
        response.cache_control.must_revalidate = True
        return response

    @app.route("/api-docs")
    @app.route("/api-docs.html")
    def api_docs_page():
        return send_from_directory(".", "api-docs.html")

    return app
