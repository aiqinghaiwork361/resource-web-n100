"""Application factory and historical import-time wiring."""
import os

from webapp.extensions import PROJECT_ROOT, app, csrf
from webapp.middleware import (
    add_gzip,
    add_security_headers,
    cache_static,
    require_login_gate,
)


BLUEPRINT_MODULES = (
    "webapp.routes.media",
    "webapp.routes.auth",
    "webapp.routes.telegram",
    "webapp.routes.pages",
    "webapp.routes.catalog",
    "webapp.routes.user",
    "webapp.routes.home",
    "webapp.routes.admin_users",
    "webapp.routes.admin_content",
    "webapp.routes.admin_resources",
    "webapp.routes.admin_import",
    "webapp.routes.admin_deadlinks",
    "webapp.routes.admin_ops",
)


def _setup_logging(flask_app):
    """落盘到 <project>/logs/app.log（卷挂载持久化），RotatingFileHandler 防止无限增长"""
    try:
        import logging as _logging
        from logging.handlers import RotatingFileHandler as _RotatingFileHandler

        _log_dir = os.path.join(PROJECT_ROOT, "logs")
        os.makedirs(_log_dir, exist_ok=True)
        _fh = _RotatingFileHandler(
            os.path.join(_log_dir, "app.log"),
            maxBytes=10 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
            delay=True,
        )
        _fh.setFormatter(
            _logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        flask_app.logger.addHandler(_fh)
        flask_app.logger.setLevel(_logging.INFO)
    except Exception as _log_e:
        flask_app.logger.warning("日志轮转初始化失败: %s", _log_e)


def _restore_legacy_endpoints(flask_app, blueprint_name):
    """Keep original endpoint names (view function names) after blueprint registration.

    Flask prefixes blueprint endpoints as ``<bp>.<view>``. Existing code such as
    ``/api/docs`` looks up ``app.view_functions[rule.endpoint]``, and some callers
    may still resolve views by the historical un-prefixed names.
    """
    prefix = blueprint_name + "."
    renamed = {}
    for endpoint in list(flask_app.view_functions):
        if not endpoint.startswith(prefix):
            continue
        legacy = endpoint[len(prefix) :]
        if legacy in flask_app.view_functions and legacy != endpoint:
            continue
        flask_app.view_functions[legacy] = flask_app.view_functions.pop(endpoint)
        renamed[endpoint] = legacy
    if not renamed:
        return
    # Snapshot first: Map._rules is derived from _rules_by_endpoint.
    rules = list(flask_app.url_map.iter_rules())
    for rule in rules:
        if rule.endpoint in renamed:
            rule.endpoint = renamed[rule.endpoint]
    flask_app.url_map._rules_by_endpoint = {}
    for rule in rules:
        flask_app.url_map._rules_by_endpoint.setdefault(rule.endpoint, []).append(rule)


def _register_blueprints(flask_app):
    from importlib import import_module

    for mod_name in BLUEPRINT_MODULES:
        mod = import_module(mod_name)
        bp = mod.bp
        flask_app.register_blueprint(bp)
        _restore_legacy_endpoints(flask_app, bp.name)


def init_app():
    """Configure the Flask app once, matching the original app.py import side effects."""
    if getattr(app, "_resource_web_initialized", False):
        return app, csrf

    _setup_logging(app)

    # ==================== CSRF 保护 ====================
    csrf.init_app(app)
    # 允许 API 端点通过 Header 传递 CSRF token
    app.config["WTF_CSRF_HEADERS"] = ["X-CSRFToken", "X-CSRF-Token"]

    # ==================== Gzip / cache / security headers ====================
    app.after_request(add_gzip)
    app.after_request(cache_static)
    app.after_request(add_security_headers)

    # DB pool + settings helpers (import triggers PooledDB, same as original)
    from webapp.db import _get_setting
    import webapp.config as config

    # 设置 secret_key（_get_setting 可用后）
    app.secret_key = _get_setting("secret_key") or os.environ.get("SECRET_KEY")

    config.ADMIN_USER = _get_setting("admin_user") or os.environ.get("ADMIN_USER")
    config.ADMIN_PASS = _get_setting("admin_pass") or os.environ.get("ADMIN_PASS")

    if not config.ADMIN_USER or not config.ADMIN_PASS or not app.secret_key:
        raise RuntimeError("环境变量 ADMIN_USER、ADMIN_PASS 和 SECRET_KEY 必须设置")

    if not os.environ.get("DB_PASSWORD"):
        raise RuntimeError("环境变量 DB_PASSWORD 必须设置")

    app.before_request(require_login_gate)
    _register_blueprints(app)

    app._resource_web_initialized = True
    return app, csrf


def create_app():
    """Public factory alias used by the thin app.py entrypoint."""
    flask_app, _csrf = init_app()
    return flask_app
