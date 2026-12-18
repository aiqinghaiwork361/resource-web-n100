"""Public static page routes kept outside the application composition module."""
from flask import current_app, send_from_directory


def register_public_pages(app):
    """Register public informational pages without changing their URL contract."""

    @app.route("/terms")
    @app.route("/disclaimer")
    def page_terms():
        """使用条款与免责声明页面。"""
        return send_from_directory(current_app.root_path, "terms.html")

    return app
