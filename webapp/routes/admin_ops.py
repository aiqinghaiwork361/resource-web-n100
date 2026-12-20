"""Extracted from app.py — admin_ops routes."""
import json
from flask import jsonify, request, send_from_directory, session, redirect
from flask import Blueprint
from webapp.extensions import app, csrf
from webapp.cache import _invalidate_resource_cache, get_redis
from webapp.db import get_db
from webapp.identity import _telegram_api
from webapp.ops import _multi_crawler_status, _omdb_crawler_status, _tmdb_crawler_status
from webapp.security import admin_required

bp = Blueprint("admin_ops", __name__)


@bp.route("/api/admin/tmdb/crawl", methods=["POST"])
@admin_required
def api_tmdb_crawl():
    """启动 TMDB 爬虫（subprocess）"""
    if _tmdb_crawler_status["running"]:
        return jsonify({"ok": False, "error": "爬虫正在运行中"})
    _tmdb_crawler_status.update({"running": True, "progress": 0, "total": 0, "imported": 0, "log": []})
    import subprocess
    subprocess.Popen(
        ["python3", "/app/tmdb_crawler_web.py"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True
    )
    return jsonify({"ok": True, "message": "爬虫已启动"})



@bp.route("/api/admin/tmdb/status")
@admin_required
def api_tmdb_status():
    """获取 TMDB 爬虫状态（从 JSON 文件读取）"""
    try:
        with open("/app/data/tmdb_status.json", "r") as f:
            return jsonify(json.load(f))
    except:
        return jsonify(_tmdb_crawler_status)


@bp.route("/api/admin/multi-crawl", methods=["POST"])
@admin_required
def api_multi_crawl():
    """启动多源爬虫（TVmaze + Trakt + 豆瓣 + TMDB）"""
    if _multi_crawler_status["running"]:
        return jsonify({"ok": False, "error": "多源爬虫正在运行中"})
    _multi_crawler_status.update({"running": True, "phase": "启动中", "progress": 0, "total": 0, "imported": 0, "log": []})
    with open("/app/data/multi_source_status.json", "w") as f:
        json.dump(_multi_crawler_status, f)
    import subprocess
    subprocess.Popen(
        ["python3", "-u", "/app/multi_source_crawler_web.py"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True
    )
    return jsonify({"ok": True, "message": "多源爬虫已启动（TVmaze+Trakt+豆瓣+TMDB）"})



@bp.route("/api/admin/multi-crawl/status")
@admin_required
def api_multi_crawl_status():
    """获取多源爬虫状态"""
    try:
        with open("/app/data/multi_source_status.json", "r") as f:
            return jsonify(json.load(f))
    except:
        return jsonify(_multi_crawler_status)


@bp.route("/api/admin/omdb/crawl", methods=["POST"])
@admin_required
def api_omdb_crawl():
    """启动OMDb评分爬虫（IMDb+烂番茄+Metacritic）"""
    if _omdb_crawler_status["running"]:
        return jsonify({"ok": False, "error": "评分爬虫正在运行中"})
    _omdb_crawler_status.update({"running": True, "progress": 0, "total": 0, "success": 0, "failed": 0, "log": []})
    with open("/app/data/omdb_status.json", "w") as f:
        json.dump(_omdb_crawler_status, f)
    import subprocess
    subprocess.Popen(
        ["python3", "-u", "/app/omdb_rating_crawler_web.py"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True
    )
    return jsonify({"ok": True, "message": "OMDb评分爬虫已启动（IMDb+烂番茄+Metacritic）"})



@bp.route("/api/admin/omdb/status")
@admin_required
def api_omdb_status():
    """获取OMDb评分爬虫状态"""
    try:
        with open("/app/data/omdb_status.json", "r") as f:
            return jsonify(json.load(f))
    except:
        return jsonify(_omdb_crawler_status)



# ==================== 数据清洗与分类归一化 ====================

@bp.route("/api/admin/cleaner/preview")
@admin_required
def api_admin_cleaner_preview():
    limit = request.args.get("limit", 20, type=int)
    db = get_db()
    try:
        from services import cleaner
        cur = db.cursor()
        preview = cleaner.preview_clean_batch(cur, limit=limit)
        return jsonify(preview)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()



@bp.route("/api/admin/cleaner/run", methods=["POST"])
@admin_required
@csrf.exempt
def api_admin_cleaner_run():
    data = request.get_json(silent=True) or {}
    batch_size = int(data.get("batch_size") or 1000)
    db = get_db()
    try:
        from services import cleaner
        cur = db.cursor()
        result = cleaner.run_clean_batch(cur, batch_size=batch_size)
        db.commit()
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    finally:
        db.close()



# ==================== 去重 / 自动清理 / 订阅推送 ====================

@bp.route("/api/admin/dedup/rebuild", methods=["POST"])
@admin_required
@csrf.exempt
def api_admin_dedup_rebuild():
    data = request.get_json(silent=True) or {}
    only_multi = data.get("only_multi", True)
    max_groups = int(data.get("max_groups") or 5000)
    db = get_db()
    try:
        from services import dedup as dedup_svc
        cur = db.cursor()
        result = dedup_svc.rebuild_aggregate(cur, only_multi=bool(only_multi), max_groups=max_groups)
        db.commit()
        try:
            cur.execute(
                "INSERT INTO operation_logs (action, detail) VALUES (%s, %s)",
                ("dedup_rebuild", json.dumps(result, ensure_ascii=False)[:500]),
            )
            db.commit()
        except Exception:
            pass
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    finally:
        db.close()



@bp.route("/api/admin/sub_push/check", methods=["POST"])
@admin_required
@csrf.exempt
def api_admin_sub_push_check():
    data = request.get_json(silent=True) or {}
    dry_run = bool(data.get("dry_run"))
    since_hours = data.get("since_hours")
    since_hours = int(since_hours) if since_hours is not None else None
    db = get_db()
    try:
        from services import sub_push as sp
        cur = db.cursor()
        hits = sp.find_new_for_subscriptions(cur, since_hours=since_hours)
        if dry_run:
            return jsonify({
                "ok": True,
                "dry_run": True,
                "hits": len(hits),
                "preview": [
                    {
                        "user_id": h["user_id"],
                        "keyword": h["keyword"],
                        "telegram_id": h.get("telegram_id"),
                        "count": len(h["resources"]),
                    }
                    for h in hits
                ],
            })

        def _send_tg(chat_id, text):
            _telegram_api("sendMessage", {"chat_id": chat_id, "text": text})

        def _mk_ann(title, content):
            cur.execute(
                "INSERT INTO announcements (title, content, type, active) VALUES (%s,%s,%s,1)",
                (title[:200], content[:2000], "info"),
            )

        result = sp.push_hits(hits, send_telegram=_send_tg, create_announcement=_mk_ann)
        db.commit()
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    finally:
        db.close()


@bp.route("/api/admin/system/flush_cache", methods=["POST"])
@admin_required
def api_admin_system_flush_cache():
    """清空应用缓存。

    修复历史 bug：原实现引用了未定义的 `redis_client`（全局变量实际名为
    `_redis_client`），该分支永远抛 NameError，被外层 except 吞掉后返回泛化错误，
    功能实际从未生效。同时原来的 `flushdb()` 会清空整个 Redis db0 —— 而 db0 与
    Celery broker 共用，flushdb 会连任务队列一起清掉，掀翻死链流水线。

    现改为：只按前缀精确删除本应用的缓存键，绝不触碰 Celery / 访问统计等其他键。
    """
    _APP_CACHE_PREFIXES = (
        "res_web:resources:",
        "res_web:rcount:",
        "res_web:stats:",
        "res_web:keywords:",
        "res_web:hot_searches:",
        "res_web:img:",
        "res_web:ip_geo:",
    )
    try:
        _invalidate_resource_cache()
        removed = 0
        r = get_redis()
        if r is not None:
            for prefix in _APP_CACHE_PREFIXES:
                for key in r.scan_iter(match=prefix + "*", count=500):
                    r.delete(key)
                    removed += 1
        return jsonify({
            "ok": True,
            "msg": f"应用缓存已清空（{removed} 个 Redis 键）",
            "removed": removed,
            "note": "仅清理本应用缓存前缀，Celery 队列与访问统计未受影响",
        })
    except Exception as e:
        app.logger.exception("flush_cache failed")
        return jsonify({"ok": False, "error": str(e)}), 500
