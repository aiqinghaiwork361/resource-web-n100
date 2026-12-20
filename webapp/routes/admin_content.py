"""Extracted from app.py — admin_content routes."""
from flask import jsonify, request, send_from_directory, session, redirect
import time
from flask import Blueprint
from webapp.extensions import app
from webapp.cache import _cache, _clear_filter_words_cache, _get_cached_filter_words
from webapp.catalog import _get_import_api_urls
from webapp.db import get_db
from webapp.identity import _ensure_telegram_settings_keys, _growth_metrics, _mask_secret, _telegram_bot_token, _telegram_bot_username, _telegram_required_chat, _telegram_superadmin_ids
from webapp.ops import _get_visit_counts, _log_op
from webapp.security import admin_required

bp = Blueprint("admin_content", __name__)



@bp.route("/api/admin/announcements")
@admin_required
def api_admin_announcements():
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT id, title, content, type, active, start_time, end_time, created_at, updated_at FROM announcements ORDER BY id DESC")
        items = cur.fetchall()
        for i in items:
            i["start_time"] = str(i["start_time"]) if i.get("start_time") else ""
            i["end_time"] = str(i["end_time"]) if i.get("end_time") else ""
            i["created_at"] = str(i["created_at"]) if i.get("created_at") else ""
            i["updated_at"] = str(i["updated_at"]) if i.get("updated_at") else ""
        return jsonify({"items": items})
    finally:
        db.close()



@bp.route("/api/admin/announcements", methods=["POST"])
@admin_required
def api_admin_announcements_create():
    data = request.get_json() or {}
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "INSERT INTO announcements (title, content, type, active, start_time, end_time) VALUES (%s,%s,%s,%s,%s,%s)",
            (
                data.get("title", ""),
                data.get("content", ""),
                data.get("type", "banner"),
                1 if data.get("active", True) else 0,
                data.get("start_time") or None,
                data.get("end_time") or None,
            ),
        )
        db.commit()
        return jsonify({"ok": True, "id": cur.lastrowid})
    finally:
        db.close()



@bp.route("/api/admin/announcements/<int:aid>", methods=["POST"])
@admin_required
def api_admin_announcements_update(aid):
    data = request.get_json() or {}
    db = get_db()
    try:
        cur = db.cursor()
        sets, vals = [], []
        for k in ("title", "content", "type", "start_time", "end_time"):
            if k in data:
                sets.append(f"{k}=%s")
                vals.append(data[k])
        if "active" in data:
            sets.append("active=%s")
            vals.append(1 if data["active"] else 0)
        if not sets:
            return jsonify({"error": "无有效字段"}), 400
        vals.append(aid)
        cur.execute(f"UPDATE announcements SET {','.join(sets)} WHERE id=%s", vals)
        db.commit()
        return jsonify({"ok": True, "affected": cur.rowcount})
    finally:
        db.close()



@bp.route("/api/admin/announcements/<int:aid>", methods=["DELETE"])
@admin_required
def api_admin_announcements_delete(aid):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM announcements WHERE id=%s", (aid,))
        db.commit()
        return jsonify({"ok": True, "affected": cur.rowcount})
    finally:
        db.close()



# ==================== API: 资源来源管理 ====================
@bp.route("/api/admin/sources")
@admin_required
def api_admin_sources():
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT id, name, label, color, active, created_at, updated_at FROM sources ORDER BY id ASC")
        items = cur.fetchall()
        for i in items:
            i["created_at"] = str(i["created_at"]) if i.get("created_at") else ""
            i["updated_at"] = str(i["updated_at"]) if i.get("updated_at") else ""
        return jsonify({"items": items})
    finally:
        db.close()



@bp.route("/api/admin/sources", methods=["POST"])
@admin_required
def api_admin_sources_create():
    data = request.get_json() or {}
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "INSERT INTO sources (name, label, color, active) VALUES (%s,%s,%s,%s)",
            (
                data.get("name", ""),
                data.get("label", ""),
                data.get("color", "#58a6ff"),
                1 if data.get("active", True) else 0,
            ),
        )
        db.commit()
        return jsonify({"ok": True, "id": cur.lastrowid})
    finally:
        db.close()



@bp.route("/api/admin/sources/<int:sid>", methods=["POST"])
@admin_required
def api_admin_sources_update(sid):
    data = request.get_json() or {}
    db = get_db()
    try:
        cur = db.cursor()
        sets, vals = [], []
        for k in ("name", "label", "color"):
            if k in data:
                sets.append(f"{k}=%s")
                vals.append(data[k])
        if "active" in data:
            sets.append("active=%s")
            vals.append(1 if data["active"] else 0)
        if not sets:
            return jsonify({"error": "无有效字段"}), 400
        vals.append(sid)
        cur.execute(f"UPDATE sources SET {','.join(sets)} WHERE id=%s", vals)
        db.commit()
        return jsonify({"ok": True, "affected": cur.rowcount})
    finally:
        db.close()



@bp.route("/api/admin/sources/<int:sid>", methods=["DELETE"])
@admin_required
def api_admin_sources_delete(sid):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM sources WHERE id=%s", (sid,))
        db.commit()
        return jsonify({"ok": True, "affected": cur.rowcount})
    finally:
        db.close()



# ==================== 管理员：待导入搜索词 ====================
@bp.route("/api/admin/pending_imports")
@admin_required
def api_pending_imports():
    """获取待导入的搜索关键词（聚合去重，排除已有资源的关键词）"""
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("""
            SELECT sl.keyword, COUNT(*) as search_count, MAX(created_at) as last_search
            FROM search_logs sl
            WHERE sl.is_imported = 0
              AND NOT EXISTS (
                  SELECT 1 FROM resources r WHERE r.keyword = sl.keyword
              )
            GROUP BY sl.keyword ORDER BY search_count DESC, last_search DESC
            LIMIT 100
        """)
        items = cur.fetchall()
        for i in items:
            i["last_search"] = str(i["last_search"]) if i["last_search"] else ""
        return jsonify({"items": items, "total": len(items)})
    finally:
        db.close()



# ==================== 管理员：确认导入 ====================
@bp.route("/api/admin/confirm_import", methods=["POST"])
@admin_required

def api_confirm_import():
    """管理员确认导入指定关键词"""
    data = request.get_json()
    keywords = data.get("keywords", [])
    if not keywords:
        return jsonify({"error": "请选择关键词"}), 400

    import requests as http_requests
    API_URL = _get_import_api_urls()[0]
    results = {"total_imported": 0, "details": []}

    db = get_db()
    try:
        cur = db.cursor()
        for kw in keywords:
            try:
                resp = http_requests.post(API_URL, json={"kw": kw, "limit": 30}, timeout=60)
                api_data = resp.json()
                if api_data.get("code") != 0:
                    results["details"].append({"keyword": kw, "error": "API错误"})
                    continue
                merged = api_data["data"].get("merged_by_type", {})
                imported = 0
                for source, items in merged.items():
                    for item in items:
                        cur.execute("""INSERT IGNORE INTO resources
                            (keyword, source, url, title, note, password, datetime, quality, type, year, created_at)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())""",
                            (kw, source, item.get("url", ""), item.get("note", "") or item.get("title", ""),
                             item.get("note", ""), item.get("password", ""), item.get("datetime", ""), "", "", 0))
                        imported += 1
                # 标记为已导入
                cur.execute("UPDATE search_logs SET is_imported = 1 WHERE keyword = %s", (kw,))
                db.commit()
                results["total_imported"] += imported
                results["details"].append({"keyword": kw, "imported": imported})
                time.sleep(1)
            except Exception as e:
                results["details"].append({"keyword": kw, "error": str(e)})
        _log_op(session.get("user_id"), session.get("username"), "import", f"导入{len(keywords)}个关键词")
    finally:
        db.close()
    return jsonify(results)



# ==================== 管理员：操作日志 ====================
@bp.route("/api/admin/logs")
@admin_required
def api_operation_logs():
    """获取操作日志"""
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 50, type=int), 200)
    action = request.args.get("action", "")
    offset = (page - 1) * per_page
    db = get_db()
    try:
        cur = db.cursor()
        conditions, params = [], []
        if action:
            conditions.append("action = %s")
            params.append(action)
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        cur.execute(f"SELECT COUNT(*) as total FROM operation_logs {where}", params)
        total = cur.fetchone()["total"]
        cur.execute(f"SELECT * FROM operation_logs {where} ORDER BY created_at DESC LIMIT %s OFFSET %s",
                    params + [per_page, offset])
        items = cur.fetchall()
        for i in items:
            i["created_at"] = str(i["created_at"]) if i["created_at"] else ""
        return jsonify({"items": items, "total": total, "page": page})
    finally:
        db.close()



# ==================== 过滤词管理 ====================
@bp.route("/api/admin/filter_words")
@admin_required

def api_filter_words():
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT * FROM filter_words ORDER BY category, id")
        items = cur.fetchall()
        for i in items: i["created_at"] = str(i["created_at"]) if i["created_at"] else ""
        return jsonify({"items": items, "total": len(items)})
    finally:
        db.close()


@bp.route("/api/admin/filter_words", methods=["POST"])
@admin_required
def api_filter_words_add():
    data = request.get_json()
    word = data.get("word", "").strip()
    cat = data.get("category", "general")
    if not word: return jsonify({"error": "请输入过滤词"}), 400
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("INSERT IGNORE INTO filter_words (word, category) VALUES (%s, %s)", (word, cat))
        db.commit()
        _clear_filter_words_cache()
        # 后台异步更新这一个新词的打标，不卡前台响应
        import threading
        def _bg_update_one_word(w):
            try:
                d = get_db()
                c = d.cursor()
                c.execute("UPDATE resources SET is_filtered = 1 WHERE is_filtered = 0 AND (title LIKE %s OR note LIKE %s OR keyword LIKE %s)", (f"%{w}%", f"%{w}%", f"%{w}%"))
                d.commit()
                d.close()
            except Exception as e:
                app.logger.error(f"后台更新过滤词 {w} 失败: {e}")
        threading.Thread(target=_bg_update_one_word, args=(word,)).start()
        return jsonify({"ok": True})
    finally:
        db.close()


@bp.route("/api/admin/filter_words/<int:fid>", methods=["DELETE"])
@admin_required
def api_filter_words_del(fid):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM filter_words WHERE id = %s", (fid,))
        db.commit()
        _clear_filter_words_cache()
        # 后台异步重建全量打标
        import threading
        def _bg_rebuild_all():
            try:
                import time
                time.sleep(1) # wait for cache clear
                d = get_db()
                c = d.cursor()
                c.execute("UPDATE resources SET is_filtered = 0")
                words = _get_cached_filter_words()
                for w in words:
                    c.execute("UPDATE resources SET is_filtered = 1 WHERE is_filtered = 0 AND (title LIKE %s OR note LIKE %s OR keyword LIKE %s)", (f"%{w}%", f"%{w}%", f"%{w}%"))
                d.commit()
                d.close()
            except Exception as e:
                app.logger.error(f"后台重建过滤词失败: {e}")
        threading.Thread(target=_bg_rebuild_all).start()
        return jsonify({"ok": True})
    finally:
        db.close()



# ── ⑨ 后台数据统计面板 ──
@bp.route("/api/admin/stats/dashboard")
@admin_required
def api_admin_dashboard():
    """后台统计数据（图表用）"""
    payload = {}
    db = get_db()
    try:
        cur = db.cursor()

        # 1. 每日新增资源（最近30天）
        cur.execute(
            "SELECT DATE(created_at) as date, COUNT(*) as count "
            "FROM resources WHERE created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY) "
            "GROUP BY DATE(created_at) ORDER BY date"
        )
        daily_resources = cur.fetchall()

        # 2. 每日搜索量（最近30天）
        cur.execute(
            "SELECT DATE(created_at) as date, COUNT(*) as count "
            "FROM search_logs WHERE created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY) "
            "GROUP BY DATE(created_at) ORDER BY date"
        )
        daily_searches = cur.fetchall()

        # 3. Top 20 搜索词
        cur.execute(
            "SELECT keyword, COUNT(*) as count FROM search_logs "
            "GROUP BY keyword ORDER BY count DESC LIMIT 20"
        )
        top_searches = cur.fetchall()

        # 4. 资源类型分布
        cur.execute(
            "SELECT COALESCE(type, '未分类') as type, COUNT(*) as count "
            "FROM resources GROUP BY type ORDER BY count DESC"
        )
        type_dist = cur.fetchall()

        # 5. 来源分布
        cur.execute(
            "SELECT source, COUNT(*) as count FROM resources "
            "GROUP BY source ORDER BY count DESC LIMIT 10"
        )
        source_dist = cur.fetchall()

        # 6. 画质分布
        cur.execute(
            "SELECT COALESCE(quality, '未知') as quality, COUNT(*) as count "
            "FROM resources GROUP BY quality ORDER BY count DESC"
        )
        quality_dist = cur.fetchall()

        # 7. 总览数据
        stats = {}
        for tbl in ["resources", "users", "search_logs", "favorites", "filter_words"]:
            cur.execute(f"SELECT COUNT(*) as c FROM {tbl}")
            stats[tbl] = cur.fetchone()["c"]
        total_visits, today_visits = _get_visit_counts()
        stats["total_visits"] = total_visits
        stats["today_visits"] = today_visits

        payload = {
            "daily_resources": daily_resources,
            "daily_searches": daily_searches,
            "top_searches": top_searches,
            "type_dist": type_dist,
            "source_dist": source_dist,
            "quality_dist": quality_dist,
            "overview": stats,
            "total_visits": total_visits,
            "today_visits": today_visits,
        }
    finally:
        db.close()
    try:
        payload["growth"] = _growth_metrics()
    except Exception as e:
        app.logger.warning("growth metrics: %s", e)
        payload["growth"] = {"error": str(e)[:160]}
    return jsonify(payload)




# ==================== 后台管理增强 API ====================

# ── 系统设置 ──
@bp.route("/api/admin/settings")
@admin_required
def api_admin_settings():
    """获取所有系统设置（敏感值脱敏）"""
    _ensure_telegram_settings_keys()
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT `key`, value, description, updated_at FROM settings ORDER BY `key`")
        items = cur.fetchall()
        secret_keys = {"telegram_bot_token", "admin_pass", "tmdb_api_key", "secret_key"}
        for i in items:
            i["updated_at"] = str(i["updated_at"]) if i.get("updated_at") else ""
            if i.get("key") in secret_keys and i.get("value"):
                i["value_masked"] = _mask_secret(i["value"])
                i["has_value"] = True
                # 前端编辑用：不回传明文；有值时用占位提示
                i["value"] = ""
            else:
                i["has_value"] = bool(i.get("value"))
                i["value_masked"] = ""
        # 附带当前生效的 TG 登录状态（env 兜底也算）
        return jsonify({
            "items": items,
            "telegram_login": {
                "enabled": bool(_telegram_bot_token() and _telegram_bot_username()),
                "bot_username": _telegram_bot_username(),
                "token_configured": bool(_telegram_bot_token()),
                "superadmin_ids": sorted(_telegram_superadmin_ids()),
                "required_chat": _telegram_required_chat(),
                "required_chat_link": (
                    (lambda c: (c if c.startswith("http") else f"https://t.me/{c.lstrip('@')}"))(_telegram_required_chat())
                    if _telegram_required_chat() else ""
                ),
            },
        })
    finally:
        db.close()



@bp.route("/api/admin/settings", methods=["POST"])
@admin_required
def api_admin_settings_update():
    """更新系统设置（upsert）"""
    _ensure_telegram_settings_keys()
    data = request.get_json() or {}
    db = get_db()
    try:
        cur = db.cursor()
        updated = 0
        settings_list = data.get("settings", [])
        pairs = []
        if settings_list:
            for item in settings_list:
                if isinstance(item, dict) and "key" in item and "value" in item:
                    pairs.append((item["key"], item["value"]))
        else:
            for k, v in data.items():
                if k in ("admin_pass", "settings"):
                    continue
                pairs.append((k, v))

        for k, v in pairs:
            k = str(k).strip()
            if not k:
                continue
            # 敏感字段留空 = 不修改
            if k in ("telegram_bot_token", "admin_pass", "tmdb_api_key") and (v is None or str(v).strip() == ""):
                continue
            if k == "telegram_bot_username":
                v = str(v).strip().lstrip("@")
            cur.execute("SELECT `key` FROM settings WHERE `key`=%s", (k,))
            if cur.fetchone():
                cur.execute("UPDATE settings SET value=%s WHERE `key`=%s", (str(v), k))
            else:
                cur.execute(
                    "INSERT INTO settings (`key`, value, description) VALUES (%s, %s, %s)",
                    (k, str(v), ""),
                )
            updated += 1

        # 可选：单独改管理员密码字段（旧逻辑兼容）
        admin_pass = data.get("admin_pass")
        if admin_pass:
            cur.execute("SELECT `key` FROM settings WHERE `key`='admin_pass'")
            if cur.fetchone():
                cur.execute("UPDATE settings SET value=%s WHERE `key`='admin_pass'", (str(admin_pass),))
            else:
                cur.execute(
                    "INSERT INTO settings (`key`, value, description) VALUES ('admin_pass', %s, '管理员密码')",
                    (str(admin_pass),),
                )
            updated += 1

        db.commit()
        for ck in list(_cache.keys()):
            if "/api/" in ck:
                del _cache[ck]
        return jsonify({"ok": True, "updated": updated})
    finally:
        db.close()



# ── 资源批量操作 ──
@bp.route("/api/admin/search_logs")
@admin_required
def api_admin_search_logs():
    db = get_db()
    try:
        cur = db.cursor()
        per_page = min(int(request.args.get("per_page", 50)), 200)
        page = int(request.args.get("page", 1))
        offset = (page - 1) * per_page
        cur.execute(
            "SELECT id, keyword, user_id, ip, created_at FROM search_logs ORDER BY id DESC LIMIT %s OFFSET %s",
            (per_page, offset),
        )
        items = cur.fetchall()
        cur.execute("SELECT COUNT(*) as c FROM search_logs")
        total = cur.fetchone()["c"]
        return jsonify({"items": items, "total": total, "page": page, "per_page": per_page})
    finally:
        db.close()



@bp.route("/api/admin/search_logs/<int:sid>", methods=["DELETE"])
@admin_required
def api_admin_search_logs_delete(sid):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM search_logs WHERE id=%s", (sid,))
        db.commit()
        return jsonify({"ok": True, "affected": cur.rowcount})
    finally:
        db.close()



@bp.route("/api/admin/search_logs/cleanup", methods=["POST"])
@admin_required
def api_admin_search_logs_cleanup():
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT value FROM settings WHERE `key`='search_log_retention_days'")
        row = cur.fetchone()
        days = int(row["value"]) if row and row["value"] else 90
        if days <= 0:
            return jsonify({"ok": True, "deleted": 0, "msg": "永久保留模式，未清理"})
        cur.execute(
            "DELETE FROM search_logs WHERE created_at < DATE_SUB(NOW(), INTERVAL %s DAY)",
            (days,),
        )
        db.commit()
        return jsonify({"ok": True, "deleted": cur.rowcount, "retention_days": days})
    finally:
        db.close()





@bp.route("/api/admin/logs/clear", methods=["POST"])
@admin_required
def api_admin_logs_clear():
    """清空操作日志"""
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM operation_logs")
        db.commit()
        return jsonify({"ok": True, "deleted": cur.rowcount})
    finally:
        db.close()
