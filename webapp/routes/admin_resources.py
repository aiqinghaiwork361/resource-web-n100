"""Extracted from app.py — admin_resources routes."""
from flask import jsonify, request, send_from_directory, session, redirect
import pymysql
import pymysql.cursors
from flask import Blueprint
from webapp.extensions import app
from webapp.cache import _invalidate_resource_cache
from webapp.catalog import _check_single_link
from webapp.config import DB_CONFIG
from webapp.db import get_db
from webapp.ops import _log_op
from webapp.security import admin_required

bp = Blueprint("admin_resources", __name__)



# ── 资源批量操作 ──
@bp.route("/api/admin/resources/batch", methods=["POST"])
@admin_required
def api_admin_resources_batch():
    """批量操作资源: delete/export/update_quality/update_type"""
    data = request.get_json() or {}
    action = data.get("action", "")
    ids = data.get("ids", [])
    keyword = data.get("keyword", "")
    
    if not ids and not keyword:
        return jsonify({"error": "请选择资源或指定关键词"}), 400

    db = get_db()
    try:
        cur = db.cursor()
        
        if keyword:
            where = "WHERE keyword = %s"
            params = [keyword]
        else:
            placeholders = ",".join(["%s"] * len(ids))
            where = f"WHERE id IN ({placeholders})"
            params = ids

        if action == "delete":
            cur.execute(f"DELETE FROM resources {where}", params)
            db.commit()
            _invalidate_resource_cache()
            return jsonify({"ok": True, "affected": cur.rowcount})

        elif action == "export":
            cur.execute(
                f"SELECT id, title, note, source, url, quality, type, password, keyword "
                f"FROM resources {where} ORDER BY created_at DESC LIMIT 5000",
                params
            )
            items = cur.fetchall()
            lines = []
            for it in items:
                title = it.get("title") or it.get("note") or ""
                lines.append(f"{title}	{it.get('source','')}	{it.get('url','')}	{it.get('password','')}")
            return jsonify({"ok": True, "data": "\n".join(lines), "count": len(items)})

        elif action == "update_quality":
            quality = data.get("value", "")
            cur.execute(f"UPDATE resources SET quality = %s {where}", [quality] + params)
            db.commit()
            _invalidate_resource_cache()
            return jsonify({"ok": True, "affected": cur.rowcount})

        elif action == "update_type":
            rtype = data.get("value", "")
            cur.execute(f"UPDATE resources SET type = %s {where}", [rtype] + params)
            db.commit()
            _invalidate_resource_cache()
            return jsonify({"ok": True, "affected": cur.rowcount})

        return jsonify({"error": f"未知操作: {action}"}), 400
    finally:
        db.close()



# ── 资源列表（后台增强版） ──
@bp.route("/api/admin/resources")
@admin_required

def api_admin_resources():
    """后台资源列表，支持搜索/排序/分页"""
    page = max(int(request.args.get("page", 1)), 1)
    per_page = min(int(request.args.get("per_page", 50)), 200)
    q = request.args.get("q", "").strip()
    source = request.args.get("source", "")
    rtype = request.args.get("type", "")
    quality = request.args.get("quality", "")
    sort = request.args.get("sort", "created_at")
    order = request.args.get("order", "desc")

    offset = (page - 1) * per_page
    db = get_db()
    try:
        cur = db.cursor()
        conditions, params = [], []
        if q:
            conditions.append("(title LIKE %s OR note LIKE %s OR keyword LIKE %s)")
            params.extend([f"%{q}%"] * 3)
        if source:
            conditions.append("source = %s")
            params.append(source)
        if rtype:
            conditions.append("type = %s")
            params.append(rtype)
        if quality:
            conditions.append("quality = %s")
            params.append(quality)

        link_status = request.args.get("link_status", "").strip()
        if link_status in ("dead", "alive", "unknown"):
            conditions.append("link_status = %s")
            params.append(link_status)
        elif link_status == "unchecked":
            conditions.append("link_status IS NULL AND last_checked IS NULL")

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        allowed_sorts = {"created_at", "id", "title", "source", "quality", "type", "click_count"}
        if sort not in allowed_sorts:
            sort = "created_at"
        order_dir = "DESC" if order == "desc" else "ASC"

        cur.execute(f"SELECT COUNT(*) as total FROM resources {where}", params)
        total = cur.fetchone()["total"]

        cur.execute(
            f"SELECT id, title, note, source, url, quality, type, year, keyword, "
            f"click_count, created_at, link_status, last_checked FROM resources {where} "
            f"ORDER BY {sort} {order_dir} LIMIT %s OFFSET %s",
            params + [per_page, offset]
        )
        items = cur.fetchall()
        for i in items:
            i["created_at"] = str(i["created_at"]) if i.get("created_at") else ""

        # 统计信息
        cur.execute("SELECT COUNT(*) as c FROM resources")
        total_all = cur.fetchone()["c"]
        cur.execute("SELECT COUNT(DISTINCT source) as c FROM resources")
        source_count = cur.fetchone()["c"]
        cur.execute("SELECT COUNT(DISTINCT keyword) as c FROM resources")
        kw_count = cur.fetchone()["c"]

        return jsonify({
            "items": items, "total": total, "page": page, "per_page": per_page,
            "total_pages": max(1, (total + per_page - 1) // per_page),
            "stats": {"total_all": total_all, "source_count": source_count, "keyword_count": kw_count}
        })
    finally:
        db.close()



@bp.route("/api/admin/resources/<int:rid>", methods=["POST"])
@admin_required
def api_admin_resource_update(rid):
    """单条资源编辑"""
    data = request.get_json() or {}
    fields = []
    params = []
    for col in ("title", "url", "source", "type", "quality", "year"):
        if col in data:
            fields.append(f"{col} = %s")
            params.append(data[col])
    if not fields:
        return jsonify({"error": "无更新字段"}), 400
    params.append(rid)
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(f"UPDATE resources SET {', '.join(fields)} WHERE id = %s", params)
        db.commit()
        _invalidate_resource_cache()
        _log_op(session.get("user_id"), session.get("username"), "resource_update", f"编辑资源 rid={rid}")
        return jsonify({"ok": True, "affected": cur.rowcount})
    finally:
        db.close()



@bp.route("/api/admin/duplicates")
@admin_required
def api_admin_duplicates():
    """资源去重：按 URL 或标题分组统计重复（毫秒级高并发子查询优化版）"""
    by = request.args.get("by", "url").strip()
    if by not in ("url", "title", "keyword"):
        by = "url"
    limit = min(int(request.args.get("limit", 50)), 200)
    scan_scope = min(int(request.args.get("scope", 100000)), 300000)
    db = get_db()
    try:
        cur = db.cursor(pymysql.cursors.DictCursor)
        if by == "url":
            cur.execute(
                f"""
                SELECT url as key_val, COUNT(*) as cnt, GROUP_CONCAT(id ORDER BY id DESC) as ids,
                       GROUP_CONCAT(title SEPARATOR ' | ') as titles,
                       GROUP_CONCAT(source SEPARATOR ',') as sources
                FROM (
                    SELECT id, url, title, source FROM resources WHERE url IS NOT NULL AND url != '' ORDER BY id DESC LIMIT %s
                ) sub
                GROUP BY url HAVING cnt > 1 ORDER BY cnt DESC LIMIT %s
                """,
                (scan_scope, limit)
            )
        elif by == "title":
            cur.execute(
                f"""
                SELECT title as key_val, COUNT(*) as cnt, GROUP_CONCAT(id ORDER BY id DESC) as ids,
                       GROUP_CONCAT(url SEPARATOR ' | ') as urls,
                       GROUP_CONCAT(source SEPARATOR ',') as sources
                FROM (
                    SELECT id, title, url, source FROM resources WHERE title IS NOT NULL AND title != '' ORDER BY id DESC LIMIT %s
                ) sub
                GROUP BY title HAVING cnt > 1 ORDER BY cnt DESC LIMIT %s
                """,
                (scan_scope, limit)
            )
        else:
            cur.execute(
                f"""
                SELECT keyword as key_val, COUNT(*) as cnt, GROUP_CONCAT(id ORDER BY id DESC) as ids,
                       GROUP_CONCAT(title SEPARATOR ' | ') as titles,
                       GROUP_CONCAT(source SEPARATOR ',') as sources
                FROM (
                    SELECT id, keyword, title, source FROM resources WHERE keyword IS NOT NULL AND keyword != '' ORDER BY id DESC LIMIT %s
                ) sub
                GROUP BY keyword HAVING cnt > 1 ORDER BY cnt DESC LIMIT %s
                """,
                (scan_scope, limit)
            )
        items = cur.fetchall() or []
        return jsonify({"items": items, "by": by, "total": len(items)})
    finally:
        db.close()



@bp.route("/api/admin/duplicates/clean", methods=["POST"])
@admin_required
def api_admin_duplicates_clean():
    """执行真实资源库物理去重：彻底删除多余记录，极速安全版"""
    data = request.get_json() or {}
    by = data.get("by", "url")
    keep = data.get("keep", "newest")
    group_key = data.get("key")

    import pymysql
    conn = pymysql.connect(
        host=DB_CONFIG["host"],
        port=DB_CONFIG["port"],
        user=DB_CONFIG["user"],
        password=DB_CONFIG["password"],
        database=DB_CONFIG["database"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        read_timeout=60,
        write_timeout=60,
    )
    try:
        cur = conn.cursor()
        deleted_count = 0
        
        if group_key:
            field = "url" if by == "url" else ("title" if by == "title" else "keyword")
            cur.execute(f"SELECT id FROM resources WHERE {field} = %s ORDER BY id {'DESC' if keep == 'newest' else 'ASC'}", (group_key,))
            rows = cur.fetchall()
            if len(rows) > 1:
                del_ids = [r["id"] for r in rows[1:]]
                for i in range(0, len(del_ids), 200):
                    batch = del_ids[i:i+200]
                    fmt = ','.join(['%s'] * len(batch))
                    cur.execute(f"DELETE FROM resources WHERE id IN ({fmt})", tuple(batch))
                    deleted_count += cur.rowcount
        else:
            order_clause = "ORDER BY id DESC" if keep == "newest" else "ORDER BY id ASC"
            partition_field = "url" if by == "url" else ("title" if by == "title" else "keyword")
            
            cur.execute(f"""
                SELECT r.id 
                FROM (
                    SELECT id, {partition_field},
                           ROW_NUMBER() OVER(PARTITION BY {partition_field} {order_clause}) as rn
                    FROM resources
                    WHERE {partition_field} IS NOT NULL AND {partition_field} != ''
                ) r
                WHERE r.rn > 1
            """)
            rows = cur.fetchall() or []
            del_ids = [row["id"] for row in rows]
            
            if del_ids:
                for i in range(0, len(del_ids), 200):
                    batch = del_ids[i:i+200]
                    fmt = ','.join(['%s'] * len(batch))
                    cur.execute(f"DELETE FROM resources WHERE id IN ({fmt})", tuple(batch))
                    deleted_count += cur.rowcount

        conn.commit()
        _invalidate_resource_cache()
        return jsonify({"ok": True, "deleted_count": deleted_count})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    finally:
        conn.close()


@bp.route("/api/admin/resources/<int:rid>/check", methods=["POST"])
@admin_required
def api_admin_resource_check_one(rid):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT id, url, source FROM resources WHERE id=%s", (rid,))
        row = cur.fetchone()
        if not row:
            return jsonify({"ok": False, "error": "资源不存在"}), 404
        status, code, msg = _check_single_link(row["url"], (row.get("source") or "").lower())
        cur.execute("UPDATE resources SET link_status=%s, last_checked=NOW() WHERE id=%s", (status, rid))
        db.commit()
        _invalidate_resource_cache()
        return jsonify({"ok": True, "id": rid, "link_status": status, "code": code, "msg": msg})
    finally:
        db.close()
