"""Extracted from app.py — home routes."""
from flask import jsonify, request, send_from_directory, session, redirect
from flask import Blueprint
from webapp.extensions import app, csrf
from webapp.cache import get_redis
from webapp.db import _get_tmdb_api_key, get_db

bp = Blueprint("home", __name__)



# ==================== 主页增强 API ====================

@bp.route("/api/home/posters", methods=["POST"])
@csrf.exempt
def api_home_posters():
    """批量给片名补封面。body: {titles:[...]}"""
    data = request.get_json(silent=True) or {}
    titles = data.get("titles") or []
    if not isinstance(titles, list):
        return jsonify({"items": {}}), 400
    titles = [str(t)[:80] for t in titles if t][:24]
    try:
        from services import tmdb_poster as tp
        items = tp.lookup_posters(titles, get_redis(), _get_tmdb_api_key())
        return jsonify({"items": items})
    except Exception as e:
        app.logger.warning("home posters: %s", e)
        return jsonify({"items": {}, "error": str(e)})



@bp.route("/api/home/availability", methods=["POST"])
@csrf.exempt
def api_home_availability():
    """批量片名有源检测。body: {titles:[...]}"""
    data = request.get_json(silent=True) or {}
    titles = data.get("titles") or []
    if not isinstance(titles, list):
        return jsonify({"error": "titles must be list"}), 400
    titles = [str(t)[:80] for t in titles if t][:40]
    db = get_db()
    try:
        from services import home_feed as hf
        cur = db.cursor()
        return jsonify({"items": hf.availability_for_titles(cur, titles)})
    except Exception as e:
        return jsonify({"items": {}, "error": str(e)}), 500
    finally:
        db.close()



@bp.route("/api/home/personal")
def api_home_personal():
    """登录用户个性化摘要。"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"login": False, "subscriptions": [], "watchlist_ready": [],
                        "favorites_count": 0, "subscription_new_total": 0})
    db = get_db()
    try:
        from services import home_feed as hf
        cur = db.cursor()
        summary = hf.personal_summary(cur, int(uid))
        summary["login"] = True
        return jsonify(summary)
    except Exception as e:
        return jsonify({"login": True, "error": str(e), "subscriptions": [],
                        "watchlist_ready": [], "favorites_count": 0,
                        "subscription_new_total": 0}), 500
    finally:
        db.close()



@bp.route("/api/home/title_detail")
def api_home_title_detail():
    """详情抽屉：按片名聚合本站链接。"""
    title = (request.args.get("title") or "").strip()
    if not title:
        return jsonify({"error": "缺少 title"}), 400
    db = get_db()
    try:
        from services import home_feed as hf
        cur = db.cursor()
        return jsonify(hf.title_detail(cur, title, limit=40))
    except Exception as e:
        return jsonify({"error": str(e), "items": []}), 500
    finally:
        db.close()
