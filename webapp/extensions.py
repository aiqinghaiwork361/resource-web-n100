"""Flask application and CSRF extension objects.

Created at import time so existing entrypoints (`gunicorn app:app`, `import app`)
keep the historical eager-init behavior.
"""
import os

from flask import Flask
from flask_wtf.csrf import CSRFProtect

# webapp/ -> project root (HTML, static/, logs/)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Keep the Flask import name "app" and serve files from the project root,
# matching the original `Flask(__name__)` layout in app.py.
app = Flask("app", root_path=PROJECT_ROOT)
# 与 :5001 生产站隔离 Cookie，避免同主机登录会话互相覆盖
app.config["SESSION_COOKIE_NAME"] = os.environ.get("SESSION_COOKIE_NAME", "session")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Initialized in factory.init_app() so @csrf.exempt on blueprints shares this instance.
csrf = CSRFProtect()
