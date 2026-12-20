#!/usr/bin/env python3
"""
网盘资源浏览 Web 应用 v3.0
Flask + MySQL，支持连接池、admin认证、搜索限流

Thin compatibility entrypoint. Implementation lives in ``webapp/``.
Existing startup commands (`gunicorn app:app`) and ``import app`` keep working.
"""
from contextlib import contextmanager

from webapp.factory import create_app, init_app

# Eager init matches historical import-time startup.
app, csrf = init_app()


def _export_module(mod):
    for name, value in vars(mod).items():
        if name.startswith("__"):
            continue
        globals()[name] = value


# Re-export helpers and view functions so tests/scripts can keep using `import app`.
from webapp import cache as _cache_mod
from webapp import catalog as _catalog_mod
from webapp import config as _config_mod
from webapp import db as _db_mod
from webapp import identity as _identity_mod
from webapp import middleware as _middleware_mod
from webapp import ops as _ops_mod
from webapp import security as _security_mod
from webapp.routes import (  # noqa: F401
    admin_content,
    admin_deadlinks,
    admin_import,
    admin_ops,
    admin_resources,
    admin_users,
    auth,
    catalog,
    home,
    media,
    pages,
    telegram,
    user,
)

for _mod in (
    _config_mod,
    _db_mod,
    _cache_mod,
    _security_mod,
    _identity_mod,
    _catalog_mod,
    _ops_mod,
    _middleware_mod,
    media,
    auth,
    telegram,
    pages,
    catalog,
    user,
    home,
    admin_users,
    admin_content,
    admin_resources,
    admin_import,
    admin_deadlinks,
    admin_ops,
):
    _export_module(_mod)

# Keep Flask objects as the canonical module attributes.
from webapp.extensions import app as app  # noqa: F401
from webapp.extensions import csrf as csrf  # noqa: F401


@contextmanager
def db_session():
    """Database session wrapper that honors patches to ``app.get_db`` in tests."""
    db = get_db()
    try:
        cur = db.cursor()
        yield cur
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
