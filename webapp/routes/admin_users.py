"""Extracted from app.py — admin_users routes."""
from flask import jsonify, request, send_from_directory, session, redirect
import pymysql
import pymysql.cursors
from flask import Blueprint
from webapp.extensions import app, csrf
from webapp.db import get_db
from webapp.ops import _log_op, add_user_points
from webapp.security import _admin_peer_guard, _is_staff_role, _is_superadmin_role, _norm_role, admin_required, hash_password

bp = Blueprint("admin_users", __name__)



# ==================== 用户管理 API ====================
@bp.route("/api/users")
@admin_required
def api_users():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 20, type=int)
    offset = (page - 1) * per_page

    db = get_db()
    try:
        cur = db.cursor(pymysql.cursors.DictCursor)
        # 会话角色与库同步（升超管后无需重登）
        my_id = session.get("user_id")
        if my_id:
            cur.execute("SELECT role, username FROM users WHERE id=%s", (my_id,))
            me_row = cur.fetchone()
            if me_row:
                role = _norm_role(me_row.get("role"))
                session["role"] = role
                session["is_admin"] = _is_staff_role(role)
                session["is_superadmin"] = _is_superadmin_role(role)
                if me_row.get("username"):
                    session["username"] = me_row["username"]

        me_super = bool(session.get("is_superadmin"))
        q = (request.args.get("q") or "").strip()
        role_f = (request.args.get("role") or "").strip()

        conds = []
        params_cnt = []
        if not me_super:
            conds.append("role NOT IN ('superadmin','super','root')")
        if q:
            conds.append("(username LIKE %s OR email LIKE %s OR telegram_id LIKE %s)")
            params_cnt.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        if role_f:
            conds.append("role = %s")
            params_cnt.append(role_f)

        where_sql = ("WHERE " + " AND ".join(conds)) if conds else ""
        cur.execute(f"SELECT COUNT(*) as total FROM users {where_sql}", params_cnt)
        total = cur.fetchone()["total"]

        cur.execute(
            f"""SELECT id, username, email, role, status, points, checkin_streak, last_login, created_at, updated_at, github_id, telegram_id
            FROM users {where_sql} ORDER BY id DESC LIMIT %s OFFSET %s""",
            params_cnt + [per_page, offset],
        )
        items = cur.fetchall()

        for i in items:
            i["last_login"] = str(i["last_login"]) if i["last_login"] else ""
            i["created_at"] = str(i["created_at"]) if i["created_at"] else ""
            i["updated_at"] = str(i["updated_at"]) if i["updated_at"] else ""
            i["role"] = _norm_role(i.get("role"))

        # 用户看板全局统计指标
        cur.execute("""
            SELECT 
                COUNT(*) as total_users,
                SUM(CASE WHEN created_at >= CURDATE() THEN 1 ELSE 0 END) as today_new,
                SUM(CASE WHEN last_login >= CURDATE() THEN 1 ELSE 0 END) as today_active,
                SUM(CASE WHEN telegram_id IS NOT NULL AND telegram_id != '' THEN 1 ELSE 0 END) as tg_bound,
                SUM(CASE WHEN github_id IS NOT NULL AND github_id != '' THEN 1 ELSE 0 END) as gh_bound
            FROM users
        """)
        user_stats_raw = cur.fetchone() or {}
        user_stats = {
            "total_users": int(user_stats_raw.get("total_users") or 0),
            "today_new": int(user_stats_raw.get("today_new") or 0),
            "today_active": int(user_stats_raw.get("today_active") or 0),
            "tg_bound": int(user_stats_raw.get("tg_bound") or 0),
            "gh_bound": int(user_stats_raw.get("gh_bound") or 0),
        }

        return jsonify({
            "items": items,
            "total": total,
            "page": page,
            "stats": user_stats,
            "me": {
                "user_id": session.get("user_id"),
                "is_superadmin": me_super,
                "role": session.get("role") or ("superadmin" if me_super else "admin"),
            },
        })
    finally:
        db.close()



@bp.route("/api/users/<int:uid>", methods=["POST"])
@admin_required
def api_user_update(uid):
    """超管可改管理员含密码；普通管理员不能改管理员/超管。"""
    data = request.get_json()
    if not data:
        return jsonify({"error": "无数据"}), 400
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT id, role FROM users WHERE id=%s", (uid,))
        target = cur.fetchone()
        if not target:
            return jsonify({"error": "用户不存在"}), 404
        my_id = session.get("user_id")
        me_super = bool(session.get("is_superadmin"))
        target_role = _norm_role(target.get("role"))

        if uid != my_id:
            err, code = _admin_peer_guard(uid, target_role)
            if err:
                return jsonify({"error": err}), code
        else:
            if "role" in data and _norm_role(data.get("role")) != target_role:
                return jsonify({"error": "不能改自己的角色"}), 403
            if "status" in data and int(data.get("status") or 0) != 1:
                return jsonify({"error": "不能禁用自己"}), 403

        new_role = _norm_role(data["role"]) if "role" in data else None
        if new_role == "superadmin" and not me_super:
            return jsonify({"error": "只有超管能设置超管角色"}), 403
        if target_role == "superadmin" and not me_super:
            return jsonify({"error": "不能修改超管"}), 403

        sets, vals = [], []
        if "username" in data:
            sets.append("username=%s"); vals.append(data["username"])
        if "email" in data:
            sets.append("email=%s"); vals.append(data["email"])
        if "password" in data and data["password"]:
            if not me_super and _is_staff_role(target_role) and uid != my_id:
                return jsonify({"error": "只有超管能改管理员密码"}), 403
            pw = str(data["password"])
            if len(pw) < 6:
                return jsonify({"error": "密码至少6位"}), 400
            sets.append("password=%s"); vals.append(hash_password(pw))
        if new_role:
            sets.append("role=%s"); vals.append(new_role)
        if "status" in data:
            sets.append("status=%s"); vals.append(data["status"])
        if "points" in data and data["points"] is not None:
            try:
                pts = int(data["points"])
                sets.append("points=%s"); vals.append(pts)
            except Exception:
                pass
        if "telegram_id" in data:
            if not me_super:
                return jsonify({"error": "只有超管能改 Telegram ID"}), 403
            tg = str(data.get("telegram_id") or "").strip()
            if tg and not tg.isdigit():
                return jsonify({"error": "Telegram ID 须为数字"}), 400
            sets.append("telegram_id=%s")
            vals.append(tg or None)
        if not sets:
            return jsonify({"error": "无有效字段"}), 400
        sets.append("updated_at=NOW()")
        vals.append(uid)
        cur.execute(f"UPDATE users SET {','.join(sets)} WHERE id=%s", vals)
        db.commit()
        return jsonify({"ok": True, "affected": cur.rowcount})
    except pymysql.err.IntegrityError as e:
        msg = str(e)
        if "telegram" in msg.lower():
            return jsonify({"error": "该 Telegram ID 已被其他账号绑定"}), 409
        return jsonify({"error": "用户名已存在"}), 409
    finally:
        db.close()



@bp.route("/api/users/<int:uid>", methods=["DELETE"])
@admin_required
def api_user_delete(uid):
    """超管可删管理员；不能删超管、不能删自己。普通管理员只能删普通用户。"""
    my_id = session.get("user_id")
    if uid == my_id:
        return jsonify({"error": "不能删除自己"}), 403
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT role FROM users WHERE id=%s", (uid,))
        u = cur.fetchone()
        if not u:
            return jsonify({"error": "用户不存在"}), 404
        err, code = _admin_peer_guard(uid, u.get("role"))
        if err:
            return jsonify({"error": err}), code
        cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()


@bp.route("/api/users", methods=["POST"])
@admin_required
def api_user_add():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    if not username:
        return jsonify({"error": "用户名不能为空"}), 400
    role = _norm_role(data.get("role", "user"))
    me_super = bool(session.get("is_superadmin"))
    if role == "superadmin" and not me_super:
        return jsonify({"error": "只有超管能创建超管"}), 403
    pw = (data.get("password") or "").strip()
    db = get_db()
    try:
        cur = db.cursor()
        if pw:
            if len(pw) < 6:
                return jsonify({"error": "密码至少6位"}), 400
            cur.execute(
                "INSERT INTO users (username, email, role, status, password) VALUES (%s, %s, %s, %s, %s)",
                (username, data.get("email", ""), role, 1, hash_password(pw)),
            )
        else:
            cur.execute(
                "INSERT INTO users (username, email, role, status) VALUES (%s, %s, %s, %s)",
                (username, data.get("email", ""), role, 1),
            )
        db.commit()
        return jsonify({"ok": True, "id": cur.lastrowid})
    except pymysql.err.IntegrityError:
        return jsonify({"error": f'用户名 "{username}" 已存在'}), 409
    finally:
        db.close()



@bp.route("/api/users/<int:uid>/github", methods=["POST"])
@admin_required
def api_user_bind_github(uid):
    """管理员绑定/解绑 GitHub：传 {"github_id": "..."} 或 {"github_id": null}"""
    data = request.get_json() or {}
    github_id = data.get("github_id")
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT role FROM users WHERE id=%s", (uid,))
        u = cur.fetchone()
        if not u:
            return jsonify({"error": "用户不存在"}), 404
        err, code = _admin_peer_guard(uid, u.get("role"))
        if err:
            return jsonify({"error": err}), code
        if github_id:
            cur.execute(
                "UPDATE users SET github_id=%s WHERE id=%s",
                (str(github_id), uid),
            )
        else:
            cur.execute(
                "UPDATE users SET github_id=NULL WHERE id=%s",
                (uid,),
            )
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()



# ==================== 积分与签到管理接口 ====================
@bp.route("/api/admin/points/adjust", methods=["POST"])
@csrf.exempt
@admin_required
def api_admin_points_adjust():
    """管理员手动给指定用户增减积分"""
    data = request.get_json() or {}
    user_id = data.get("user_id")
    amount = int(data.get("amount") or 0)
    remark = str(data.get("remark") or "管理员调整").strip()

    if not user_id or amount == 0:
        return jsonify({"ok": False, "error": "参数无效：需要 user_id 和非 0 的 amount"}), 400

    db = get_db()
    try:
        cur = db.cursor()
        new_bal = add_user_points(cur, int(user_id), "admin_adjust", amount, remark)
        db.commit()
        _log_op(session.get("user_id"), session.get("username"), "points_adjust", f"调整用户 uid={user_id} 积分 {amount:+d}，结余={new_bal}")
        return jsonify({"ok": True, "user_id": user_id, "amount": amount, "balance_after": new_bal})
    finally:
        db.close()



@bp.route("/api/admin/points/logs")
@admin_required
def api_admin_points_logs():
    """管理员查看全站积分变动流水记录"""
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 20, type=int), 100)
    user_id = request.args.get("user_id", type=int)
    action = request.args.get("action", "").strip()

    db = get_db()
    try:
        cur = db.cursor()
        conditions = []
        params = []
        if user_id:
            conditions.append("p.user_id = %s")
            params.append(user_id)
        if action:
            conditions.append("p.action = %s")
            params.append(action)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        cur.execute(f"SELECT COUNT(*) as c FROM point_logs p {where}", params)
        total = cur.fetchone()["c"]

        offset = (page - 1) * per_page
        cur.execute(
            f"""
            SELECT p.id, p.user_id, u.username, u.nickname, p.action, p.change_amount, p.balance_after, p.remark, p.created_at
            FROM point_logs p
            LEFT JOIN users u ON p.user_id = u.id
            {where}
            ORDER BY p.id DESC LIMIT %s OFFSET %s
            """,
            params + [per_page, offset],
        )
        items = cur.fetchall()
        for it in items:
            it["created_at"] = str(it["created_at"]) if it.get("created_at") else ""
        return jsonify({
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": max(1, (total + per_page - 1) // per_page),
        })
    finally:
        db.close()
