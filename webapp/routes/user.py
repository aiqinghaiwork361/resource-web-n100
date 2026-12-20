"""Extracted from app.py — user routes."""
from flask import jsonify, request, send_from_directory, session, redirect
import re
from flask import Blueprint
from webapp.extensions import csrf
from webapp.cache import get_redis
from webapp.db import get_db
from webapp.identity import _growth_info, _user_pass_internal_beta_gate, group_required_for_favorites
from webapp.ops import _ensure_watchlist_table
from webapp.security import _is_staff_role, _is_superadmin_role, _norm_role, hash_password, verify_password

bp = Blueprint("user", __name__)



# ==================== API: 统计 ====================
# ── 用户信息 API ──
@bp.route("/api/user/me")
def api_user_me():
    """返回当前登录用户信息（角色以数据库为准，避免升超管后会话过期）。"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"logged_in": False, "in_group": False, "growth": _growth_info()})
    payload = {
        "logged_in": True,
        "user_id": uid,
        "username": session.get("username", ""),
        "is_admin": bool(session.get("is_admin")),
        "is_superadmin": bool(session.get("is_superadmin")),
        "role": session.get("role") or "user",
        "github_id": None,
        "telegram_id": None,
        "in_group": False,
        "growth": _growth_info(),
    }
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "SELECT username, role, github_id, telegram_id, status, points, checkin_streak, last_checkin_at, email, nickname FROM users WHERE id=%s",
            (uid,),
        )
        row = cur.fetchone()
        if row:
            if int(row.get("status") or 0) != 1:
                session.clear()
                return jsonify({"logged_in": False, "error": "账号已禁用"})
            role = _norm_role(row.get("role"))
            session["username"] = row.get("username") or session.get("username")
            session["role"] = role
            session["is_admin"] = _is_staff_role(role)
            session["is_superadmin"] = _is_superadmin_role(role)
            payload["username"] = session["username"]
            payload["nickname"] = row.get("nickname") or session["username"]
            payload["email"] = row.get("email") or ""
            payload["role"] = role
            payload["is_admin"] = session["is_admin"]
            payload["is_superadmin"] = session["is_superadmin"]
            payload["github_id"] = row.get("github_id")
            payload["telegram_id"] = row.get("telegram_id")
            payload["points"] = int(row.get("points") or 0)
            payload["checkin_streak"] = int(row.get("checkin_streak") or 0)
            last_dt = row.get("last_checkin_at")
            payload["last_checkin_at"] = str(last_dt) if last_dt else None
            
            # 判断今日是否已签到
            import datetime
            today_str = datetime.date.today().isoformat()
            payload["already_checked"] = bool(last_dt and str(last_dt).startswith(today_str))
            # 统计用户个人的收藏数、追剧单数、订阅数
            cur.execute("SELECT count(*) as c FROM favorites WHERE user_id=%s", (uid,))
            payload["favorites_count"] = cur.fetchone()["c"]
            cur.execute("SELECT count(*) as c FROM watchlist WHERE user_id=%s", (uid,))
            payload["watchlist_count"] = cur.fetchone()["c"]
            cur.execute("SELECT count(*) as c FROM subscriptions WHERE user_id=%s", (uid,))
            payload["subscriptions_count"] = cur.fetchone()["c"]
    except Exception:
        pass
    finally:
        db.close()
    ok, _ = _user_pass_internal_beta_gate(user_id=uid, telegram_id=payload.get("telegram_id"), role=payload.get("role"))
    payload["in_group"] = bool(ok)
    return jsonify(payload)



@bp.route("/api/user/bind_github", methods=["POST"])
@csrf.exempt
def api_user_bind_github_self():
    """当前登录用户解绑 GitHub（绑定请走 /login/github?bind=1 OAuth）"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    data = request.get_json() or {}
    # 仅允许解绑；绑定必须走 GitHub OAuth，避免手填 ID
    if data.get("github_id") not in (None, "", False):
        return jsonify({"error": "请使用 GitHub 登录完成绑定", "oauth": "/login/github?bind=1&next=/profile"}), 400
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("UPDATE users SET github_id=NULL WHERE id=%s", (uid,))
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()



@bp.route("/api/user/profile", methods=["POST"])
@csrf.exempt
def api_user_update_profile():
    """更新个人资料（昵称、邮箱）"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    data = request.get_json() or {}
    nickname = str(data.get("nickname") or "").strip()[:50]
    email = str(data.get("email") or "").strip()[:100]
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("UPDATE users SET nickname=%s, email=%s, updated_at=NOW() WHERE id=%s", (nickname or None, email or None, uid))
        db.commit()
        return jsonify({"ok": True, "message": "个人资料已更新"})
    finally:
        db.close()



@bp.route("/api/user/change-password", methods=["POST"])
@csrf.exempt
def api_user_change_password():
    """用户自行修改密码"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    data = request.get_json() or {}
    old_pass = str(data.get("old_password") or "").strip()
    new_pass = str(data.get("new_password") or "").strip()
    if not old_pass or not new_pass:
        return jsonify({"error": "请输入旧密码和新密码"}), 400
    if len(new_pass) < 6:
        return jsonify({"error": "新密码至少需要 6 个字符"}), 400
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT password FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
        if not row or not row.get("password"):
            return jsonify({"error": "用户状态异常"}), 400
        if not verify_password(old_pass, row["password"]):
            return jsonify({"error": "原密码不正确"}), 400
        new_hash = hash_password(new_pass)
        cur.execute("UPDATE users SET password=%s, updated_at=NOW() WHERE id=%s", (new_hash, uid))
        db.commit()
        return jsonify({"ok": True, "message": "密码修改成功"})
    finally:
        db.close()



@bp.route("/api/user/checkin/status")
def api_user_checkin_status():
    """获取当前用户的签到状态与连续签到统计"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"logged_in": False, "already_checked": False, "points": 0, "streak": 0})
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT points, checkin_streak, last_checkin_at FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
        if not row:
            return jsonify({"logged_in": False, "already_checked": False, "points": 0, "streak": 0})
        import datetime
        today = datetime.date.today()
        last_checkin = row.get("last_checkin_at")
        already_checked = (last_checkin == today)
        streak = int(row.get("checkin_streak") or 0)
        # 计算今日若签到可得积分
        next_reward = min(10 + streak * 5, 50) if already_checked else min(10 + (streak if last_checkin == today - datetime.timedelta(days=1) else 0) * 5, 50)
        return jsonify({
            "logged_in": True,
            "already_checked": already_checked,
            "points": int(row.get("points") or 0),
            "streak": streak,
            "next_reward": next_reward,
            "last_checkin_at": str(last_checkin) if last_checkin else None,
        })
    finally:
        db.close()



@bp.route("/api/user/points/logs")
def api_user_point_logs():
    """获取用户个人积分变动明细列表"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"items": [], "total": 0})
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "SELECT id, action, change_amount, balance_after, remark, created_at "
            "FROM point_logs WHERE user_id=%s ORDER BY id DESC LIMIT 50",
            (uid,),
        )
        logs = cur.fetchall()
        for l in logs:
            l["created_at"] = str(l["created_at"]) if l.get("created_at") else ""
        return jsonify({"items": logs, "total": len(logs)})
    finally:
        db.close()



@bp.route("/api/user/checkin", methods=["POST"])
@csrf.exempt
def api_user_checkin():
    """每日签到领积分（防重入、阶梯奖励、流水记录）"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT points, checkin_streak, last_checkin_at FROM users WHERE id=%s FOR UPDATE", (uid,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "用户不存在"}), 404
        import datetime
        today = datetime.date.today()
        last_checkin = row.get("last_checkin_at")
        if last_checkin == today:
            return jsonify({
                "error": "今天已经签过到啦，明天再来吧！",
                "points": row.get("points", 0),
                "streak": row.get("checkin_streak", 0),
                "already_checked": True,
            }), 400
        streak = int(row.get("checkin_streak") or 0)
        yesterday = today - datetime.timedelta(days=1)
        if last_checkin == yesterday:
            streak += 1
        else:
            streak = 1
        # 基础 10 积分 + 连续签到递增（每多1天+5分，上限 50 分）
        reward = min(10 + (streak - 1) * 5, 50)
        curr = int(row.get("points") or 0)
        new_bal = curr + reward
        cur.execute(
            "UPDATE users SET points=%s, checkin_streak=%s, last_checkin_at=%s, updated_at=NOW() WHERE id=%s",
            (new_bal, streak, today, uid),
        )
        cur.execute(
            "INSERT INTO point_logs (user_id, action, change_amount, balance_after, remark, created_at) "
            "VALUES (%s, 'checkin', %s, %s, %s, NOW())",
            (uid, reward, new_bal, f"每日签到 (连续第 {streak} 天)"),
        )
        db.commit()
        return jsonify({
            "ok": True,
            "message": f"签到成功！获得 +{reward} 积分，已连续签到 {streak} 天！",
            "reward": reward,
            "points": new_bal,
            "streak": streak,
            "already_checked": True,
        })
    finally:
        db.close()



@bp.route("/api/user/bind-email", methods=["POST"])
@csrf.exempt
def api_user_bind_email():
    """个人中心：绑定 / 换绑邮箱（需验证码）"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"ok": False, "error": "请先登录"}), 401

    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    code = str(data.get("code") or "").strip()

    if not email or not re.match(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$", email):
        return jsonify({"ok": False, "error": "请输入有效的电子邮箱地址"}), 400
    if not code or len(code) != 6:
        return jsonify({"ok": False, "error": "请输入6位有效数字验证码"}), 400

    r = get_redis()
    otp_key = f"res_web:email_otp:{email}:bind"
    cached_code = r.get(otp_key).decode("utf-8") if (r and r.get(otp_key)) else None

    if not cached_code or cached_code != code:
        return jsonify({"ok": False, "error": "验证码错误或已过期，请重新获取"}), 400

    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT id FROM users WHERE email=%s AND id!=%s LIMIT 1", (email, uid))
        if cur.fetchone():
            return jsonify({"ok": False, "error": "该邮箱已被其他账号绑定"}), 400

        cur.execute("UPDATE users SET email=%s, updated_at=NOW() WHERE id=%s", (email, uid))
        db.commit()

        if r:
            r.delete(otp_key)

        return jsonify({"ok": True, "message": "邮箱绑定成功！", "email": email})
    finally:
        db.close()



# ==================== 用户信息 API ====================
@bp.route("/api/me")
def api_me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"logged_in": False})
    # 从数据库读取最新角色（避免session过期问题）
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT username, role FROM users WHERE id=%s", (uid,))
        u = cur.fetchone()
    finally:
        db.close()
    if not u:
        return jsonify({"logged_in": False})
    role = _norm_role(u["role"])
    session["is_admin"] = _is_staff_role(role)
    session["is_superadmin"] = _is_superadmin_role(role)
    session["role"] = role
    session["username"] = u["username"]
    return jsonify({
        "logged_in": True,
        "user_id": uid,
        "username": u["username"],
        "role": role,
        "is_admin": _is_staff_role(role),
        "is_superadmin": _is_superadmin_role(role),
    })


# ==================== 修改密码（任意登录用户） ====================
@bp.route("/api/change_password", methods=["POST"])

def api_change_password():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    data = request.get_json()
    old_pw = data.get("old_password", "")
    new_pw = data.get("new_password", "").strip()
    if not old_pw:
        return jsonify({"error": "请输入旧密码"}), 400
    if not new_pw or len(new_pw) < 6:
        return jsonify({"error": "密码至少6位"}), 400
    # 验证旧密码（兼容旧版 SHA256）
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT password FROM users WHERE id=%s", (uid,))
        user = cur.fetchone()
        if not user:
            return jsonify({"error": "用户不存在"}), 404
        if not verify_password(old_pw, user.get("password", "")):
            return jsonify({"error": "旧密码错误"}), 403
        new_hash = hash_password(new_pw)
        cur.execute("UPDATE users SET password=%s, updated_at=NOW() WHERE id=%s", (new_hash, uid))
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()


# ==================== 收藏 API ====================
@bp.route("/api/favorites")
@group_required_for_favorites
def api_favorites():
    uid = session.get("user_id")
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT f.id, f.resource_id, f.created_at, r.title, r.source, r.url, r.password, r.type, r.quality FROM favorites f LEFT JOIN resources r ON f.resource_id = r.id WHERE f.user_id = %s ORDER BY f.created_at DESC", (uid,))
        items = cur.fetchall()
        for i in items: i["created_at"] = str(i["created_at"]) if i["created_at"] else ""
        return jsonify({"items": items, "total": len(items)})
    finally: db.close()


@bp.route("/api/favorites", methods=["POST"])
@csrf.exempt
@group_required_for_favorites
def api_fav_add():
    uid = session.get("user_id")
    data = request.get_json()
    rid = data.get("resource_id")
    if not rid: return jsonify({"error": "缺少resource_id"}), 400
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("INSERT IGNORE INTO favorites (user_id, resource_id) VALUES (%s, %s)", (uid, rid))
        db.commit()
        return jsonify({"ok": True})
    finally: db.close()


@bp.route("/api/favorites/<int:rid>", methods=["DELETE"])
@csrf.exempt
@group_required_for_favorites
def api_fav_del(rid):
    uid = session.get("user_id")
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM favorites WHERE user_id = %s AND resource_id = %s", (uid, rid))
        db.commit()
        return jsonify({"ok": True})
    finally: db.close()



@bp.route("/api/watchlist")
@group_required_for_favorites
def api_watchlist():
    uid = session.get("user_id")
    _ensure_watchlist_table()
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "SELECT id, tmdb_id, media_type, title, poster, year, rating, overview, created_at "
            "FROM watchlist WHERE user_id=%s ORDER BY created_at DESC",
            (uid,),
        )
        items = cur.fetchall()
        for i in items:
            i["created_at"] = str(i["created_at"]) if i.get("created_at") else ""
        return jsonify({"items": items, "total": len(items)})
    finally:
        db.close()



@bp.route("/api/watchlist", methods=["POST"])
@csrf.exempt
@group_required_for_favorites
def api_watchlist_add():
    uid = session.get("user_id")
    data = request.get_json() or {}
    tmdb_id = data.get("tmdb_id")
    if not tmdb_id:
        return jsonify({"error": "缺少 tmdb_id"}), 400
    try:
        tmdb_id = int(tmdb_id)
    except (TypeError, ValueError):
        return jsonify({"error": "tmdb_id 无效"}), 400
    media_type = (data.get("media_type") or "movie").strip()[:16] or "movie"
    title = (data.get("title") or "").strip()[:255]
    if not title:
        return jsonify({"error": "缺少标题"}), 400
    poster = (data.get("poster") or "")[:2000]
    year = str(data.get("year") or "")[:8]
    rating = str(data.get("rating") or "")[:16]
    overview = (data.get("overview") or "")[:2000]

    _ensure_watchlist_table()
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            """
            INSERT INTO watchlist (user_id, tmdb_id, media_type, title, poster, year, rating, overview)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              title=VALUES(title), poster=VALUES(poster), year=VALUES(year),
              rating=VALUES(rating), overview=VALUES(overview)
            """,
            (uid, tmdb_id, media_type, title, poster, year, rating, overview),
        )
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()



@bp.route("/api/watchlist/<int:tmdb_id>", methods=["DELETE"])
@csrf.exempt
@group_required_for_favorites
def api_watchlist_del(tmdb_id):
    uid = session.get("user_id")
    media_type = (request.args.get("media_type") or "movie").strip()[:16] or "movie"
    _ensure_watchlist_table()
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "DELETE FROM watchlist WHERE user_id=%s AND tmdb_id=%s AND media_type=%s",
            (uid, tmdb_id, media_type),
        )
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()


# ==================== 搜索历史 API ====================
@bp.route("/api/search_history")
def api_search_hist():
    uid = session.get("user_id")
    if not uid: return jsonify({"error": "未登录"}), 401
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT keyword, COUNT(*) as cnt, MAX(created_at) as last_at FROM search_history WHERE user_id = %s GROUP BY keyword ORDER BY last_at DESC LIMIT 30", (uid,))
        items = cur.fetchall()
        for i in items: i["last_at"] = str(i["last_at"]) if i["last_at"] else ""
        return jsonify({"items": items})
    finally: db.close()


@bp.route("/api/search_history", methods=["POST"])
@csrf.exempt
def api_search_hist_add():
    uid = session.get("user_id")
    if not uid: return jsonify({"ok": False}), 200
    data = request.get_json()
    kw = data.get("keyword", "").strip()
    if not kw: return jsonify({"ok": False}), 200
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("INSERT INTO search_history (user_id, keyword) VALUES (%s, %s)", (uid, kw))
        db.commit()
        return jsonify({"ok": True})
    finally: db.close()


@bp.route("/api/search_history", methods=["DELETE"])
@csrf.exempt
def api_search_hist_clear():
    uid = session.get("user_id")
    if not uid: return jsonify({"error": "未登录"}), 401
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM search_history WHERE user_id = %s", (uid,))
        db.commit()
        return jsonify({"ok": True})
    finally: db.close()



# ── ⑤ 关键词订阅 ──
@bp.route("/api/subscriptions")
def api_subscriptions():
    """获取当前用户的关键词订阅"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"items": []})
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "SELECT id, keyword, created_at FROM subscriptions "
            "WHERE user_id = %s ORDER BY created_at DESC", (uid,)
        )
        return jsonify({"items": cur.fetchall()})
    finally:
        db.close()



@bp.route("/api/subscriptions", methods=["POST"])
@csrf.exempt
def api_subscription_add():
    """添加关键词订阅"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "请先登录"}), 401
    data = request.get_json() or {}
    keyword = (data.get("keyword") or "").strip()
    if not keyword:
        return jsonify({"error": "请输入关键词"}), 400
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "INSERT IGNORE INTO subscriptions (user_id, keyword) VALUES (%s, %s)",
            (uid, keyword)
        )
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()



@bp.route("/api/subscriptions/<int:sid>", methods=["DELETE"])
@csrf.exempt
def api_subscription_del(sid):
    """取消关键词订阅"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "请先登录"}), 401
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("DELETE FROM subscriptions WHERE id = %s AND user_id = %s", (sid, uid))
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()



@bp.route("/api/subscriptions/new_count")
def api_subscriptions_new_count():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"login": False, "total": 0, "items": []})
    db = get_db()
    try:
        from services import home_feed as hf
        cur = db.cursor()
        summary = hf.personal_summary(cur, int(uid))
        return jsonify({
            "login": True,
            "total": summary.get("subscription_new_total") or 0,
            "items": summary.get("subscriptions") or [],
        })
    except Exception as e:
        return jsonify({"login": True, "total": 0, "items": [], "error": str(e)}), 500
    finally:
        db.close()
