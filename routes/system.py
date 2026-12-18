"""System endpoints: CSRF token and health status."""
from datetime import datetime

from flask import jsonify


def register_system_routes(app, get_db, generate_csrf):
    """Register unauthenticated system endpoints with injected dependencies."""

    @app.route("/api/csrf-token")
    def api_csrf_token():
        """返回 CSRF token 给前端。"""
        return jsonify({"csrf_token": generate_csrf()})

    @app.route("/api/health")
    def api_health():
        health = {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "services": {},
        }
        connection = None
        try:
            connection = get_db()
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) as total FROM resources")
            total = cursor.fetchone()["total"]
            health["services"]["database"] = {
                "status": "connected",
                "resource_count": total,
            }
        except Exception as error:
            health["services"]["database"] = {
                "status": "error",
                "error": str(error),
            }
            health["status"] = "degraded"
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
        return jsonify(health)

    return app
