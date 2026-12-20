"""Extracted from app.py — security."""
import threading as _threading
import bcrypt
import hashlib
from flask import jsonify, request, send_from_directory, session, redirect
import time
from functools import wraps
from webapp.extensions import app
from webapp.cache import get_redis
from webapp.config import LOGIN_FAIL_MAX, LOGIN_LOCK_SECONDS, RATE_LIMIT_MAX, RATE_LIMIT_WINDOW, REQUIRE_LOGIN
from webapp.db import get_db


# ==================== 密码哈希工具（bcrypt） ====================
def hash_password(password: str) -> str:
    """使用 bcrypt 对密码进行哈希"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(password: str, stored_hash: str) -> bool:
    """验证密码，兼容旧版 SHA256 哈希（迁移期）"""
    if not stored_hash:
        return False
    # 新格式：bcrypt 哈希以 $2b$ 开头
    if stored_hash.startswith('$2b$') or stored_hash.startswith('$2a$'):
        return bcrypt.checkpw(password.encode('utf-8'), stored_hash.encode('utf-8'))
    # 旧格式：SHA256 hex（64位十六进制字符串）
    if len(stored_hash) == 64 and all(c in '0123456789abcdef' for c in stored_hash.lower()):
        old_hash = hashlib.sha256(password.encode()).hexdigest()
        if old_hash == stored_hash:
            # 验证成功，自动迁移到 bcrypt
            return True
        return False
    return False


_rate_limits = {}  # 降级兜底: key -> [count, window_start]

_rate_limits_lock = _threading.Lock()



def check_rate_limit(key):
    """通用限流。返回 True 表示放行。优先 Redis(跨 worker 共享)，失败降级内存。"""
    try:
        rkey = "res_web:rl:" + hashlib.md5(str(key).encode()).hexdigest()
        r = get_redis()
        cnt = r.incr(rkey)
        if cnt == 1:
            r.expire(rkey, RATE_LIMIT_WINDOW)
        return cnt <= RATE_LIMIT_MAX
    except Exception as e:
        app.logger.warning("限流降级到内存 (Redis 不可用): %s", type(e).__name__)

    now = time.time()
    with _rate_limits_lock:
        if key not in _rate_limits:
            _rate_limits[key] = [1, now]
            return True
        count, start = _rate_limits[key]
        if now - start > RATE_LIMIT_WINDOW:
            _rate_limits[key] = [1, now]
            return True
        if count >= RATE_LIMIT_MAX:
            return False
        _rate_limits[key][0] += 1
        return True



# ==================== 登录限流 ====================
_login_failures = {}  # 降级兜底: ip -> [fail_count, last_fail_time]

_login_failures_lock = _threading.Lock()



def _login_key(ip):
    return "res_web:loginfail:" + hashlib.md5(str(ip).encode()).hexdigest()



def check_login_limit(ip):
    """检查IP是否被登录限流锁定。返回 (allowed, remaining_seconds)"""
    try:
        r = get_redis()
        k = _login_key(ip)
        cnt = r.get(k)
        if cnt and int(cnt) >= LOGIN_FAIL_MAX:
            ttl = r.ttl(k)
            return False, max(int(ttl), 0) if ttl and ttl > 0 else 0
        return True, 0
    except Exception as e:
        app.logger.warning("登录限流降级到内存 (Redis 不可用): %s", type(e).__name__)

    now = time.time()
    with _login_failures_lock:
        if ip in _login_failures:
            count, last_time = _login_failures[ip]
            if count >= LOGIN_FAIL_MAX:
                elapsed = now - last_time
                if elapsed < LOGIN_LOCK_SECONDS:
                    return False, int(LOGIN_LOCK_SECONDS - elapsed)
                _login_failures.pop(ip, None)
                return True, 0
        return True, 0



def record_login_failure(ip):
    """记录一次登录失败"""
    try:
        r = get_redis()
        k = _login_key(ip)
        cnt = r.incr(k)
        # 每次失败都刷新锁定窗口，持续攻击会一直被锁住
        r.expire(k, LOGIN_LOCK_SECONDS)
        return
    except Exception:
        pass

    now = time.time()
    with _login_failures_lock:
        if ip in _login_failures:
            count, _ = _login_failures[ip]
            _login_failures[ip] = [count + 1, now]
        else:
            _login_failures[ip] = [1, now]



def reset_login_failures(ip):
    """登录成功后重置失败计数"""
    try:
        get_redis().delete(_login_key(ip))
    except Exception:
        pass
    with _login_failures_lock:
        _login_failures.pop(ip, None)





# ==================== Admin 认证 ====================
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"error": "未登录，请先登录后台"}), 401
            return redirect("/login")
        return f(*args, **kwargs)

    return decorated



def _norm_role(role) -> str:
    r = str(role or "").strip().lower()
    if r in ("superadmin", "super", "root"):
        return "superadmin"
    if r == "admin":
        return "admin"
    return "user"



def _is_superadmin_role(role) -> bool:
    return _norm_role(role) == "superadmin"



def _is_staff_role(role) -> bool:
    """能进后台：管理员 + 超管"""
    return _norm_role(role) in ("admin", "superadmin")



def _is_admin_role(role) -> bool:
    """普通管理员（不含超管）"""
    return _norm_role(role) == "admin"



def _grant_session(user, touch_login=True):
    role = _norm_role(user.get("role"))
    session["user_id"] = user["id"]
    session["username"] = user.get("username")
    session["role"] = role
    session["is_admin"] = _is_staff_role(role)
    session["is_superadmin"] = _is_superadmin_role(role)
    session.permanent = True
    session.modified = True
    if touch_login:
        try:
            db2 = get_db()
            try:
                db2.cursor().execute("UPDATE users SET last_login=NOW() WHERE id=%s", (user["id"],))
                db2.commit()
            finally:
                db2.close()
        except Exception:
            pass



def _admin_peer_guard(target_uid, target_role):
    """普通管理员不能动管理员/超管；超管可管管理员，不能动其他超管。"""
    my_id = session.get("user_id")
    if target_uid == my_id:
        return "不能对自己执行该操作", 403
    if session.get("is_superadmin"):
        if _is_superadmin_role(target_role):
            return "不能操作其他超管", 403
        return None, None
    if _is_staff_role(target_role):
        return "不能操作其他管理员", 403
    return None, None



def _safe_next_url(raw: str) -> str:
    """只允许站内相对路径，防开放重定向。"""
    u = (raw or "").strip()
    if not u.startswith("/") or u.startswith("//") or "\\" in u:
        return "/"
    if u.startswith("/login"):
        return "/"
    return u[:500]



def _is_guest():
    """未登录访客判定（与 require_login_gate 同一口径）。"""
    return not session.get("user_id")



def _mask_secrets(items, key="password"):
    """未登录访客不应拿到网盘提取码（password）。

    已登录用户保持原样；返回新 list/dict，不改原对象。
    REQUIRE_LOGIN=0 时全站读取面公开，提取码必须对访客屏蔽。
    """
    if items is None:
        return items
    single = isinstance(items, dict)
    seq = [items] if single else list(items)
    if not session.get("user_id"):
        masked = []
        for it in seq:
            if isinstance(it, dict) and it.get(key):
                it = dict(it)
                it[key] = ""
            masked.append(it)
        seq = masked
    return seq[0] if single else seq



def login_required(f):
    """路由级登录校验（可选，全局 before_request 已覆盖大部分）。"""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not REQUIRE_LOGIN or session.get("user_id"):
            return f(*args, **kwargs)
        if request.is_json or request.path.startswith("/api/"):
            return jsonify({"error": "请先登录", "login_required": True}), 401
        return redirect(f"/login?next={_safe_next_url(request.path)}")
    return decorated
