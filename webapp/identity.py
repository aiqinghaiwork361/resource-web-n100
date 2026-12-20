"""Extracted from app.py — identity."""
from requests_oauthlib import OAuth2Session
from datetime import datetime, timedelta
import hashlib
import requests as http_requests
import json
from flask import jsonify, request, send_from_directory, session, redirect
import os
import pymysql
import re
import secrets
import time
from functools import wraps
from webapp.extensions import app
from webapp.cache import _get_cached_filter_words, get_redis
from webapp.config import GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, GROWTH_MEMBER_GOAL, TELEGRAM_AUTH_MAX_AGE, TG_BIND_PREFIX, TG_BIND_TTL, TG_LOGIN_PREFIX, TG_LOGIN_TTL, _DEFAULT_TG_SUPERADMINS
from webapp.db import _setting_db, get_db
from webapp.security import _grant_session, _is_staff_role, _is_superadmin_role, _norm_role



def _oauth_http_proxies():
    """容器直连 github.com 常超时；走本机代理（可用 HTTPS_PROXY / GITHUB_HTTP_PROXY）"""
    proxy = (
        os.environ.get("GITHUB_HTTP_PROXY")
        or os.environ.get("HTTPS_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("http_proxy")
        or ""
    ).strip()
    if not proxy:
        return None
    return {"http": proxy, "https": proxy}



def _oauth_serializer():
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(app.secret_key, salt="github-oauth-v1")



def _pack_oauth_state(next_url="/", bind=False, uid=None):
    """把 bind/next/uid 打进 state，避免内网开绑 → 公网回调丢 session"""
    return _oauth_serializer().dumps({
        "n": secrets.token_urlsafe(12),
        "next": next_url or "/",
        "bind": bool(bind),
        "uid": uid,
    })



def _unpack_oauth_state(state, max_age=600):
    from itsdangerous import BadSignature, SignatureExpired
    if not state:
        return None
    try:
        return _oauth_serializer().loads(state, max_age=max_age)
    except (BadSignature, SignatureExpired, Exception):
        return None



def _get_oauth_github():
    if not GITHUB_CLIENT_ID or not GITHUB_CLIENT_SECRET:
        return None
    redirect_uri = _build_oauth_redirect_uri()
    return OAuth2Session(
        GITHUB_CLIENT_ID,
        redirect_uri=redirect_uri,
        scope=["user:email"],
    )



def _build_oauth_redirect_uri():
    """动态构建重定向 URI，优先环境变量，否则用当前请求 Host"""
    env_uri = os.environ.get("GITHUB_REDIRECT_URI", "")
    if env_uri:
        return env_uri
    scheme = request.scheme
    host = request.host
    return f"{scheme}://{host}/login/github/callback"



def _find_or_create_oauth_user(github_id, username, email):
    """通过 github_id 查找用户，找不到则自动创建并返回角色"""
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "SELECT id, username, role, status FROM users WHERE github_id=%s",
            (str(github_id),),
        )
        user = cur.fetchone()
        if user:
            if user.get("status") != 1:
                return None, "账号已被禁用"
            # 已有 GitHub 账号也必须过群门禁
            ok_gate, gate_msg = _user_pass_internal_beta_gate(user_id=user["id"], role=user.get("role"))
            if not ok_gate:
                return None, gate_msg
            return user, None

        # 开启必加群后，禁止仅用 GitHub 自动注册（须 Telegram 入群登录）
        if _telegram_required_chat():
            return None, "纯内测：请使用 Telegram 登录（需加入指定群组后自动开户）"

        display_name = username or f"github_{github_id}"
        safe_email = (email or "").strip() or None
        cur.execute(
            "INSERT INTO users (username, email, role, status, github_id) VALUES (%s, %s, %s, %s, %s)",
            (display_name, safe_email, "user", 1, str(github_id)),
        )
        db.commit()
        cur.execute(
            "SELECT id, username, role, status FROM users WHERE github_id=%s",
            (str(github_id),),
        )
        new_user = cur.fetchone()
        return new_user, None
    finally:
        db.close()



def _telegram_bot_token():
    """优先后台 settings，其次环境变量"""
    v = (_setting_db("telegram_bot_token") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    return v



def _telegram_bot_username():
    """网站登录 Bot，固定 vaultdrive_bot；搜片引流用 _telegram_search_bot。"""
    v = (_setting_db("telegram_bot_username") or os.environ.get("TELEGRAM_BOT_USERNAME") or "vaultdrive_bot").strip().lstrip("@")
    return v or "vaultdrive_bot"



def _telegram_superadmin_ids():
    ids = set(_DEFAULT_TG_SUPERADMINS)
    extra = (_setting_db("telegram_superadmin_ids") or os.environ.get("TELEGRAM_SUPERADMIN_IDS") or "").strip()
    if extra:
        for part in re.split(r"[\s,;]+", extra):
            if part:
                ids.add(part.strip())
    return ids



def _mask_secret(val: str) -> str:
    if not val:
        return ""
    s = str(val)
    if len(s) <= 10:
        return "*" * len(s)
    return s[:6] + "…" + s[-4:]



def _ensure_telegram_id_column():
    """幂等：确保 users.telegram_id 存在"""
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SHOW COLUMNS FROM users LIKE 'telegram_id'")
        if not cur.fetchone():
            cur.execute(
                "ALTER TABLE users ADD COLUMN telegram_id VARCHAR(64) NULL UNIQUE AFTER github_id"
            )
            db.commit()
    except Exception as e:
        app.logger.warning("ensure telegram_id column: %s", e)
    finally:
        db.close()



def _ensure_telegram_settings_keys():
    """确保后台可编辑的 TG 登录相关 settings 键存在"""
    defaults = [
        ("telegram_bot_token", "", "Telegram Login 用 Bot API Token"),
        ("telegram_bot_username", "vaultdrive_bot", "网站登录用 Bot 用户名（不含@）；搜片引流另见 telegram_search_bot"),
        ("telegram_superadmin_ids", "1562902842", "Telegram 超管 ID，逗号分隔"),
        ("telegram_required_chat", "@heikuangchangshare", "仅该群成员可登录/注册（@群用户名或 -100 数字 ID；空=不限制）"),
        ("telegram_search_bot", "tg38haokuangchang_bot", "搜片 Bot 用户名（引流展示，开发中）"),
        ("telegram_channel", "@heikuangchang", "官方频道"),
    ]
    db = get_db()
    try:
        cur = db.cursor()
        for k, v, desc in defaults:
            cur.execute("SELECT `key` FROM settings WHERE `key`=%s", (k,))
            if not cur.fetchone():
                cur.execute(
                    "INSERT INTO settings (`key`, value, description) VALUES (%s, %s, %s)",
                    (k, v, desc),
                )
        db.commit()
    except Exception as e:
        app.logger.warning("ensure telegram settings: %s", e)
    finally:
        db.close()



def _telegram_required_chat():
    """必加群：settings > env > 默认矿场群；off/0/false/none/- 关闭"""
    try:
        v = (_setting_db("telegram_required_chat") or os.environ.get("TELEGRAM_REQUIRED_CHAT") or "@heikuangchangshare").strip()
    except Exception:
        v = (os.environ.get("TELEGRAM_REQUIRED_CHAT") or "@heikuangchangshare").strip()
    if v.lower() in ("off", "0", "false", "none", "-", "disable", "disabled"):
        return ""
    if "t.me/" in v:
        v = v.rstrip("/").split("/")[-1]
    if v and not v.startswith("@") and not v.lstrip("-").isdigit():
        v = "@" + v
    return v



def _tme_url(handle: str) -> str:
    h = (handle or "").strip()
    if not h:
        return ""
    if h.startswith("http://") or h.startswith("https://"):
        return h
    return f"https://t.me/{h.lstrip('@')}"



def _telegram_search_bot() -> str:
    try:
        v = (_setting_db("telegram_search_bot") or os.environ.get("TELEGRAM_SEARCH_BOT") or "tg38haokuangchang_bot").strip()
    except Exception:
        v = (os.environ.get("TELEGRAM_SEARCH_BOT") or "tg38haokuangchang_bot").strip()
    return (v or "tg38haokuangchang_bot").lstrip("@")



def _telegram_channel() -> str:
    try:
        v = (_setting_db("telegram_channel") or os.environ.get("TELEGRAM_CHANNEL") or "@heikuangchang").strip()
    except Exception:
        v = (os.environ.get("TELEGRAM_CHANNEL") or "@heikuangchang").strip()
    if not v:
        v = "@heikuangchang"
    if v.startswith("http") or v.startswith("@"):
        return v
    return "@" + v.lstrip("@")




def _is_foreign_ip(client_ip: str) -> bool:
    """精准判断客户端是否为境外 IP。国内 IP / 内网 IP 均返回 False（隐藏 TG 登录）。"""
    import ipaddress
    if not client_ip:
        return False
    try:
        ip_obj = ipaddress.ip_address(client_ip.strip())
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            return False
    except Exception:
        return False

    r = get_redis()
    cache_key = f"res_web:ip_geo:{client_ip}"
    if r:
        try:
            cached = r.get(cache_key)
            if cached:
                return cached.decode("utf-8") == "foreign"
        except Exception:
            pass

    # 双通道地理位置解析
    is_foreign = False
    try:
        import urllib.request
        # 1. 优先查国内权威库 pconline，国内 IP 100% 极速命中
        req = urllib.request.Request(
            f"http://whois.pconline.com.cn/ipJson.jsp?ip={client_ip}&json=true",
            headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            data = json.loads(resp.read().decode("gbk", errors="ignore"))
            if data.get("proCode") and data.get("proCode") != "999999":
                is_foreign = False
            else:
                # 2. 非国内库省份时，查 ip-api
                req2 = urllib.request.Request(
                    f"http://ip-api.com/json/{client_ip}?fields=countryCode",
                    headers={"User-Agent": "Mozilla/5.0"}
                )
                with urllib.request.urlopen(req2, timeout=1.2) as resp2:
                    d2 = json.loads(resp2.read().decode("utf-8"))
                    is_foreign = bool(d2.get("countryCode") and d2.get("countryCode") != "CN")
    except Exception:
        is_foreign = False

    if r:
        try:
            r.setex(cache_key, 86400, "foreign" if is_foreign else "china")
        except Exception:
            pass

    return is_foreign


def _growth_info() -> dict:
    """首页/登录/收藏拦截共用的引流文案。"""
    chat = _telegram_required_chat() or "@heikuangchangshare"
    bot = _telegram_search_bot()
    channel = _telegram_channel()
    site = _public_site_url() or "https://vault.aaaaaaaa.host"
    if not site.endswith("/"):
        site = site + "/"
    group_label = chat if (chat.startswith("@") or chat.startswith("http")) else f"@{chat}"
    return {
        "title": "黑矿场资源内测：先进群",
        "group": group_label,
        "group_link": _tme_url(chat),
        "channel": channel if channel.startswith("@") else f"@{channel}",
        "channel_link": _tme_url(channel),
        "search_bot": f"@{bot}",
        "search_bot_link": _tme_url(bot),
        "search_bot_note": "发片名搜片（开发中）",
        "site": site,
        "fav_need_group": True,
        "copy": (
            "黑矿场资源内测：先进群，\n"
            f"私聊 @{bot} 发片名搜片（开发中）。\n"
            f"网站 {site}\n"
            f"频道 {channel if channel.startswith('@') else '@' + channel.lstrip('@')}"
        ),
    }



def _favorites_gate_response():
    """收藏必须登录且在必加群。放行返回 None。"""
    growth = _growth_info()
    uid = session.get("user_id")
    if not uid:
        return jsonify({
            "error": "未进群不能使用收藏，请先加入内测群",
            "join_required": True,
            "login_required": True,
            "growth": growth,
        }), 401
    ok, msg = _user_pass_internal_beta_gate(user_id=uid, role=session.get("role"))
    if not ok:
        return jsonify({
            "error": msg or "未进群不能使用收藏，请先加入内测群",
            "join_required": True,
            "growth": growth,
        }), 403
    return None



def group_required_for_favorites(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        blocked = _favorites_gate_response()
        if blocked is not None:
            return blocked
        return f(*args, **kwargs)
    return decorated



def _ensure_growth_tables(cur=None):
    own = cur is None
    db = None
    if own:
        db = get_db()
        cur = db.cursor()
    try:
        cur.execute(
            """CREATE TABLE IF NOT EXISTS group_activity (
                tg_id VARCHAR(32) NOT NULL,
                day DATE NOT NULL,
                PRIMARY KEY (tg_id, day),
                INDEX idx_day (day)
            )"""
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS group_member_snapshots (
                id INT AUTO_INCREMENT PRIMARY KEY,
                counted_at DATETIME NOT NULL,
                member_count INT NOT NULL,
                INDEX idx_counted (counted_at)
            )"""
        )
        if own:
            db.commit()
    finally:
        if own and db:
            db.close()



def _is_required_group_chat(chat: dict) -> bool:
    req = _telegram_required_chat()
    if not req or not chat:
        return False
    ctype = (chat.get("type") or "").lower()
    if ctype not in ("group", "supergroup"):
        return False
    uname = (chat.get("username") or "").lstrip("@").lower()
    cid = str(chat.get("id") or "")
    raw = req.lstrip("@")
    if raw.lstrip("-").isdigit():
        return cid == raw or cid == str(req)
    return uname == raw.lower()



def _record_group_chat_activity(chat: dict, from_user: dict):
    """记录必加群内发言（按人/天去重），用于 7 日活跃。"""
    if not from_user or from_user.get("is_bot"):
        return
    if not _is_required_group_chat(chat):
        return
    tg_id = str(from_user.get("id") or "").strip()
    if not tg_id:
        return
    db = get_db()
    try:
        cur = db.cursor()
        _ensure_growth_tables(cur)
        cur.execute(
            "INSERT IGNORE INTO group_activity (tg_id, day) VALUES (%s, CURDATE())",
            (tg_id,),
        )
        db.commit()
    except Exception as e:
        app.logger.debug("group_activity: %s", e)
    finally:
        db.close()



def _telegram_member_count():
    """必加群当前人数。成功则顺带写快照。"""
    chat = _telegram_required_chat()
    if not chat:
        return None, "未配置必加群"
    cache_key = "growth:member_count"
    r = None
    try:
        r = get_redis()
        if r:
            cached = r.get(cache_key)
            if cached:
                return int(cached), None
    except Exception:
        r = None
    try:
        result = _telegram_api("getChatMemberCount", {"chat_id": chat}, timeout=12)
        count = int(result)
    except Exception as e:
        return None, str(e)[:160]
    try:
        if r:
            r.setex(cache_key, 600, str(count))
    except Exception:
        pass
    try:
        db = get_db()
        try:
            cur = db.cursor()
            _ensure_growth_tables(cur)
            cur.execute(
                "SELECT member_count, counted_at FROM group_member_snapshots ORDER BY id DESC LIMIT 1"
            )
            last = cur.fetchone()
            should = True
            if last:
                last_c = last.get("member_count")
                last_t = last.get("counted_at")
                if last_c == count and isinstance(last_t, datetime):
                    if datetime.now() - last_t < timedelta(hours=6):
                        should = False
            if should:
                cur.execute(
                    "INSERT INTO group_member_snapshots (counted_at, member_count) VALUES (NOW(), %s)",
                    (count,),
                )
                db.commit()
        finally:
            db.close()
    except Exception as e:
        app.logger.debug("member snapshot: %s", e)
    return count, None



def _growth_metrics():
    """引流监测：群人数、7 日群活跃、7 日登录、7 日搜索。"""
    goal = GROWTH_MEMBER_GOAL
    members, member_err = _telegram_member_count()
    db = get_db()
    try:
        cur = db.cursor()
        _ensure_growth_tables(cur)
        db.commit()
        cur.execute(
            "SELECT COUNT(*) c FROM group_activity WHERE day >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)"
        )
        chatters_7d = (cur.fetchone() or {}).get("c") or 0
        cur.execute(
            """SELECT day, COUNT(*) c FROM group_activity
               WHERE day >= DATE_SUB(CURDATE(), INTERVAL 13 DAY)
               GROUP BY day ORDER BY day"""
        )
        activity_daily = []
        for row in cur.fetchall() or []:
            activity_daily.append({
                "date": str(row.get("day") or "")[:10],
                "count": row.get("c") or 0,
            })
        cur.execute(
            "SELECT COUNT(*) c FROM users WHERE last_login >= DATE_SUB(NOW(), INTERVAL 7 DAY)"
        )
        logins_7d = (cur.fetchone() or {}).get("c") or 0
        cur.execute(
            "SELECT COUNT(*) c FROM users WHERE last_login >= CURDATE()"
        )
        logins_today = (cur.fetchone() or {}).get("c") or 0
        cur.execute(
            "SELECT COUNT(*) c, COUNT(DISTINCT user_id) u FROM search_logs WHERE created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)"
        )
        row = cur.fetchone() or {}
        searches_7d = row.get("c") or 0
        searchers_7d = row.get("u") or 0
        cur.execute(
            "SELECT COUNT(*) c FROM search_logs WHERE created_at >= CURDATE()"
        )
        searches_today = (cur.fetchone() or {}).get("c") or 0
        cur.execute(
            """SELECT DATE(counted_at) d, MAX(member_count) member_count
               FROM group_member_snapshots
               WHERE counted_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
               GROUP BY DATE(counted_at)
               ORDER BY d"""
        )
        snaps = []
        for s in cur.fetchall() or []:
            snaps.append({
                "date": str(s.get("d") or "")[:10],
                "count": s.get("member_count") or 0,
            })
    finally:
        db.close()
    progress = 0.0
    if members:
        progress = min(1.0, members / float(goal))
    watery = bool(members and members >= 8000 and chatters_7d < 300)
    return {
        "goal": goal,
        "chat": _telegram_required_chat(),
        "members": members,
        "members_error": member_err,
        "progress": round(progress, 4),
        "ready_to_monetize": False,  # 现阶段只引流，暂不变现
        "watery": watery,
        "group_chatters_7d": int(chatters_7d),
        "group_activity_daily": activity_daily,
        "site_logins_7d": int(logins_7d),
        "site_logins_today": int(logins_today),
        "searches_7d": int(searches_7d),
        "searchers_7d": int(searchers_7d),
        "searches_today": int(searches_today),
        "member_history": snaps[-30:],
    }



def _telegram_user_in_required_group(telegram_id) -> tuple[bool, str]:
    """校验 TG 用户是否在必加群。未配置必加群时直接放行。
    返回 (ok, detail) detail 为 status 或错误说明。
    """
    chat = _telegram_required_chat()
    if not chat:
        return True, "disabled"
    tg_id = str(telegram_id or "").strip()
    if not tg_id:
        return False, "缺少 Telegram ID"
    # 超管仍建议在群里，但允许兜底以免把自己锁死
    if tg_id in _telegram_superadmin_ids():
        return True, "superadmin"
    if not _telegram_bot_token():
        return False, "未配置 Bot Token，无法校验群成员"
    try:
        member = _telegram_api("getChatMember", {
            "chat_id": chat,
            "user_id": int(tg_id),
        })
    except Exception as e:
        err = str(e)
        app.logger.warning("getChatMember failed chat=%s user=%s: %s", chat, tg_id, err)
        low = err.lower()
        if "participant_id_invalid" in low or "user not found" in low:
            return False, "not_member"
        if "chat not found" in low:
            return False, "群不存在或 Bot 未入群"
        return False, f"无法校验群成员（Bot 需为群管理员）: {err}"
    status = (member or {}).get("status") or ""
    # restricted 也可能仍在群内
    if status == "restricted" and member.get("is_member") is False:
        return False, "restricted"
    if status in ("creator", "administrator", "member", "restricted"):
        return True, status
    return False, status or "not_member"



def _telegram_group_gate(telegram_id) -> tuple[bool, str]:
    """统一门禁文案"""
    ok, detail = _telegram_user_in_required_group(telegram_id)
    if ok:
        return True, ""
    chat = _telegram_required_chat() or "@heikuangchangshare"
    link = chat if chat.startswith("http") else f"https://t.me/{chat.lstrip('@')}"
    return False, f"纯内测：仅限群组成员。请先加入 {link} 后再试（当前状态: {detail}）"



def _user_pass_internal_beta_gate(user_id=None, telegram_id=None, role=None) -> tuple[bool, str]:
    """纯内测总闸：开启必加群后，已绑定 Telegram 的账号需在群内；普通邮箱/站内账号允许正常登录。"""
    if not _telegram_required_chat():
        return True, ""
    if _is_staff_role(role) or _is_superadmin_role(role):
        return True, ""
    tg_id = str(telegram_id or "").strip() or None
    has_email_or_local = False
    if user_id:
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute("SELECT telegram_id, role, email, username FROM users WHERE id=%s", (user_id,))
            row = cur.fetchone() or {}
            if not tg_id:
                tg_id = row.get("telegram_id")
            if role is None:
                role = row.get("role")
            if row.get("email") or row.get("username"):
                has_email_or_local = True
        finally:
            db.close()
    if not tg_id:
        if has_email_or_local:
            return True, ""
        chat = _telegram_required_chat()
        link = chat if chat.startswith("http") else f"https://t.me/{chat.lstrip('@')}"
        return False, f"纯内测：请使用 Telegram 登录，并先加入 {link}"
    return _telegram_group_gate(tg_id)



def _verify_telegram_login(data: dict) -> tuple[bool, str]:
    """校验 Telegram Login Widget 返回的 hash。
    文档: https://core.telegram.org/widgets/login#checking-authorization
    """
    token = _telegram_bot_token()
    if not token:
        return False, "服务端未配置 Telegram Bot Token（请在后台系统设置添加）"
    recv_hash = (data.get("hash") or "").strip()
    if not recv_hash:
        return False, "缺少 hash"
    try:
        auth_date = int(data.get("auth_date") or 0)
    except (TypeError, ValueError):
        return False, "auth_date 无效"
    if not auth_date:
        return False, "缺少 auth_date"
    if TELEGRAM_AUTH_MAX_AGE > 0 and (time.time() - auth_date) > TELEGRAM_AUTH_MAX_AGE:
        return False, "登录信息已过期，请重试"

    check_fields = []
    for key in sorted(k for k in data.keys() if k != "hash"):
        val = data.get(key)
        if val is None or val == "":
            continue
        check_fields.append(f"{key}={val}")
    data_check_string = "\n".join(check_fields)
    secret_key = hashlib.sha256(token.encode("utf-8")).digest()
    import hmac as _hmac

    calc = _hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not _hmac.compare_digest(calc, recv_hash):
        return False, "Telegram 签名校验失败"
    return True, ""



def _promote_telegram_superadmin(cur, user, telegram_id):
    """超管 TG ID 强制 role=superadmin"""
    if str(telegram_id) not in _telegram_superadmin_ids():
        return user
    if _norm_role(user.get("role")) != "superadmin":
        cur.execute("UPDATE users SET role='superadmin' WHERE id=%s", (user["id"],))
        user = dict(user)
        user["role"] = "superadmin"
    return user



def _find_or_create_telegram_user(telegram_id, username, first_name, last_name):
    """通过 telegram_id 查找或自动创建用户；超管名单自动升为 admin；需通过必加群门禁"""
    tg_id = str(telegram_id)
    ok_gate, gate_msg = _telegram_group_gate(tg_id)
    if not ok_gate:
        return None, gate_msg
    is_super = tg_id in _telegram_superadmin_ids()
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            "SELECT id, username, role, status FROM users WHERE telegram_id=%s",
            (tg_id,),
        )
        user = cur.fetchone()
        if not user:
            # 兼容：老账号 username 直接等于 TG 数字 ID
            cur.execute(
                "SELECT id, username, role, status, telegram_id FROM users WHERE username=%s",
                (tg_id,),
            )
            legacy = cur.fetchone()
            if legacy:
                if not legacy.get("telegram_id"):
                    cur.execute(
                        "UPDATE users SET telegram_id=%s WHERE id=%s",
                        (tg_id, legacy["id"]),
                    )
                user = {
                    "id": legacy["id"],
                    "username": legacy["username"],
                    "role": legacy["role"],
                    "status": legacy["status"],
                }

        if user:
            if user.get("status") != 1:
                return None, "账号已被禁用"
            user = _promote_telegram_superadmin(cur, user, tg_id)
            db.commit()
            return user, None

        display = (username or "").strip()
        if not display:
            parts = [p for p in [(first_name or "").strip(), (last_name or "").strip()] if p]
            display = " ".join(parts) or f"tg_{tg_id}"
        base = display[:80]
        candidate = base
        n = 1
        while True:
            cur.execute("SELECT id FROM users WHERE username=%s", (candidate,))
            if not cur.fetchone():
                break
            n += 1
            candidate = f"{base}_{n}"[:100]

        role = "superadmin" if is_super else "user"
        cur.execute(
            """INSERT INTO users (username, email, role, status, telegram_id, points, created_at, updated_at) 
            VALUES (%s, %s, %s, 1, %s, 100, NOW(), NOW())""",
            (candidate, None, role, tg_id),
        )
        new_uid = cur.lastrowid
        cur.execute(
            """INSERT INTO point_logs (user_id, action, change_amount, balance_after, remark, created_at) 
            VALUES (%s, 'register', 100, 100, 'Telegram 注册赠送初始积分', NOW())""",
            (new_uid,),
        )
        db.commit()
        cur.execute(
            "SELECT id, username, role, status FROM users WHERE telegram_id=%s",
            (tg_id,),
        )
        return cur.fetchone(), None
    except pymysql.err.IntegrityError as e:
        return None, f"创建用户失败: {e}"
    finally:
        db.close()



def _session_login_user(user):
    _grant_session(user, touch_login=True)



def _telegram_webhook_secret():
    raw = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if raw:
        return raw
    # 稳定派生，避免明文 token 进 URL
    material = f"{app.secret_key or 'vault'}:tg-webhook"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]



def _telegram_api(method, payload=None, timeout=20):
    """调用 Bot API；优先直连，失败再走代理（api.telegram.org 在部分网络不稳定）"""
    token = _telegram_bot_token()
    if not token:
        raise RuntimeError("未配置 TELEGRAM_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{token}/{method}"
    proxies_list = [None]
    p = _oauth_http_proxies()
    if p:
        proxies_list.append(p)
    last_err = None
    for proxies in proxies_list:
        for attempt in range(2):
            try:
                r = http_requests.post(
                    url,
                    json=payload or {},
                    timeout=timeout,
                    proxies=proxies,
                )
                data = r.json() if r.content else {}
                if not data.get("ok"):
                    raise RuntimeError(data.get("description") or f"Telegram API {method} failed: {r.status_code}")
                return data.get("result")
            except Exception as e:
                last_err = e
                time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(str(last_err) if last_err else f"Telegram API {method} failed")



def _telegram_api_proxies():
    return _oauth_http_proxies()



def _telegram_webhook_base():
    """公网基址：优先 TELEGRAM_WEBHOOK_BASE，否则从 GITHUB_REDIRECT_URI 推断"""
    base = (os.environ.get("TELEGRAM_WEBHOOK_BASE") or "").strip().rstrip("/")
    if base:
        return base
    redir = (os.environ.get("GITHUB_REDIRECT_URI") or "").strip()
    if redir:
        from urllib.parse import urlparse
        p = urlparse(redir)
        if p.scheme and p.netloc:
            return f"{p.scheme}://{p.netloc}"
    return ""



def _ensure_telegram_webhook():
    """幂等设置 webhook（Redis 标记，避免每次请求打 TG）"""
    base = _telegram_webhook_base()
    if not base or not _telegram_bot_token():
        return False, "未配置公网域名或 Bot Token"
    r = get_redis()
    cache_key = "tg_webhook:ready:v3"
    if r is not None:
        try:
            cached = r.get(cache_key)
            if isinstance(cached, bytes):
                cached = cached.decode()
            if cached == base:
                return True, "cached"
        except Exception:
            pass
    secret = _telegram_webhook_secret()
    hook = f"{base}/api/telegram/bot-webhook/{secret}"
    try:
        _telegram_api("setWebhook", {
            "url": hook,
            "allowed_updates": ["message", "inline_query"],
            "drop_pending_updates": False,
        })
        try:
            _telegram_api("setMyCommands", {
                "commands": [
                    {"command": "s", "description": "搜索资源，例：/s 流浪地球"},
                    {"command": "search", "description": "搜索资源"},
                    {"command": "help", "description": "使用说明"},
                ]
            })
        except Exception as e:
            app.logger.debug("setMyCommands: %s", e)
        if r is not None:
            try:
                r.delete("tg_webhook:ready")
                r.setex(cache_key, 86400, base)
            except Exception:
                pass
        app.logger.info("Telegram webhook set: %s", hook)
        return True, hook
    except Exception as e:
        app.logger.warning("setWebhook failed: %s", e)
        return False, str(e)



def _public_site_url():
    return (_telegram_webhook_base() or "https://vault.aaaaaaaa.host").rstrip("/")



def _tg_help_text():
    """对外引流文案：搜片 Bot 固定为 @tg38haokuangchang_bot。"""
    return _growth_info()["copy"]



def _sanitize_ft_query(q: str):
    q = re.sub(r"[+\-<>()~*\"'@]", " ", (q or "").strip())[:80]
    parts = [p for p in re.split(r"\s+", q) if p][:5]
    if not parts:
        return "", ""
    display = " ".join(parts)
    return display, " ".join(f"+{p}*" for p in parts)



def _tg_search_rate_ok(tg_id) -> bool:
    try:
        r = get_redis()
        if not r:
            return True
        key = f"tg_search:{tg_id}:{int(time.time()) // 60}"
        n = int(r.incr(key))
        if n == 1:
            r.expire(key, 70)
        return n <= 12
    except Exception:
        return True



def _bot_search_resources(query, limit=8):
    """站内 FULLTEXT 搜索，供 TG Bot 使用。"""
    display, ft = _sanitize_ft_query(query)
    if not display:
        return [], display
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            """SELECT id, title, url, source, quality, type, year, password, note, keyword
               FROM resources
               WHERE MATCH(title, note) AGAINST(%s IN BOOLEAN MODE)
                 AND (link_status IS NULL OR link_status != 'dead')
               ORDER BY created_at DESC
               LIMIT 24""",
            (ft,),
        )
        blocked = [w.lower() for w in _get_cached_filter_words() if w and len(w) >= 2]
        qlow = display.lower()
        if any(w == qlow or w in qlow for w in blocked):
            return [], display
        items = []
        for row in cur.fetchall() or []:
            blob = f"{row.get('title') or ''} {row.get('note') or ''} {row.get('keyword') or ''}".lower()
            if any(w in blob for w in blocked):
                continue
            items.append(row)
            if len(items) >= limit:
                break
        return items, display
    finally:
        db.close()



def _format_tg_search_results(items, query):
    from urllib.parse import quote
    site = _public_site_url()
    qurl = f"{site}/?q={quote(query)}"
    if not items:
        return f"没找到「{query}」。\n到网站再搜：{qurl}"
    lines = [f"🔍 {query} · {len(items)} 条\n"]
    for i, it in enumerate(items, 1):
        title = (it.get("title") or it.get("keyword") or "未命名").strip()[:64]
        meta = " · ".join(
            str(x) for x in (it.get("year"), it.get("source"), it.get("quality")) if x
        )
        url = (it.get("url") or "").strip()
        pwd = (it.get("password") or "").strip()
        lines.append(f"{i}. {title}" + (f"\n{meta}" if meta else ""))
        if url:
            lines.append(url)
        if pwd:
            lines.append(f"提取码: {pwd}")
        lines.append("")
    lines.append(f"更多：{qurl}")
    return "\n".join(lines).strip()[:3900]



def _tg_log_search(query, tg_id):
    try:
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "INSERT INTO search_logs (keyword, ip, user_id) VALUES (%s, %s, %s)",
                (query[:190], f"tg:{tg_id}", None),
            )
            db.commit()
        finally:
            db.close()
    except Exception:
        pass



def _tg_handle_search(from_user, reply_fn, keyword):
    tg_id = from_user.get("id") if from_user else None
    if not tg_id:
        reply_fn("无法读取你的 Telegram ID。")
        return
    ok_gate, gate_msg = _telegram_group_gate(tg_id)
    if not ok_gate:
        reply_fn(gate_msg)
        return
    kw = (keyword or "").strip()
    if len(kw) < 2:
        reply_fn("用法：直接发片名，或 /s 流浪地球")
        return
    if not _tg_search_rate_ok(tg_id):
        reply_fn("搜得太快了，稍等一会儿再试。")
        return
    try:
        items, display = _bot_search_resources(kw, limit=8)
    except Exception as e:
        app.logger.warning("tg search failed: %s", e)
        reply_fn("搜索暂时不可用，请稍后再试或打开网站。")
        return
    _tg_log_search(display or kw, tg_id)
    reply_fn(_format_tg_search_results(items, display or kw))



def _tg_handle_inline_query(iq: dict):
    qid = iq.get("id")
    if not qid:
        return
    from_user = iq.get("from") or {}
    tg_id = from_user.get("id")
    query = (iq.get("query") or "").strip()
    payload = {
        "inline_query_id": qid,
        "results": [],
        "cache_time": 10,
        "is_personal": True,
    }
    if not tg_id:
        _telegram_api("answerInlineQuery", payload)
        return
    ok_gate, _gate = _telegram_group_gate(tg_id)
    if not ok_gate:
        payload["switch_pm_text"] = "请先加群再搜索"
        payload["switch_pm_parameter"] = "join"
        payload["cache_time"] = 5
        _telegram_api("answerInlineQuery", payload)
        return
    if len(query) < 2:
        bot = _telegram_bot_username() or "vaultdrive_bot"
        payload["switch_pm_text"] = "私聊发片名搜索"
        payload["switch_pm_parameter"] = "search"
        _telegram_api("answerInlineQuery", payload)
        return
    if not _tg_search_rate_ok(tg_id):
        _telegram_api("answerInlineQuery", payload)
        return
    items, display = _bot_search_resources(query, limit=10)
    _tg_log_search(display or query, tg_id)
    results = []
    for it in items:
        title = (it.get("title") or it.get("keyword") or "资源").strip()[:64]
        meta = " · ".join(
            str(x) for x in (it.get("year"), it.get("source"), it.get("quality")) if x
        )
        url = (it.get("url") or "").strip()
        pwd = (it.get("password") or "").strip()
        body = title
        if meta:
            body += f"\n{meta}"
        if url:
            body += f"\n{url}"
        if pwd:
            body += f"\n提取码: {pwd}"
        results.append({
            "type": "article",
            "id": str(it.get("id"))[:64],
            "title": title,
            "description": (meta or url or "打开查看链接")[:120],
            "input_message_content": {
                "message_text": body[:4096],
                "disable_web_page_preview": False,
            },
        })
    payload["results"] = results
    payload["cache_time"] = 20
    _telegram_api("answerInlineQuery", payload)



def _tg_bind_store(code, user_id):
    r = get_redis()
    if r is None:
        raise RuntimeError("Redis 不可用，无法生成绑定码")
    r.setex(TG_BIND_PREFIX + code, TG_BIND_TTL, str(user_id))



def _tg_bind_pop(code):
    r = get_redis()
    if r is None:
        return None
    key = TG_BIND_PREFIX + code
    uid = r.get(key)
    if uid is not None:
        r.delete(key)
        if isinstance(uid, bytes):
            uid = uid.decode()
        try:
            return int(uid)
        except (TypeError, ValueError):
            return None
    return None



def _bind_telegram_to_user(user_id, telegram_id):
    """把 telegram_id 绑到指定用户；冲突返回 (False, msg)"""
    _ensure_telegram_id_column()
    tg_id = str(telegram_id)
    ok_gate, gate_msg = _telegram_group_gate(tg_id)
    if not ok_gate:
        return False, gate_msg
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT id, username, role, status, telegram_id FROM users WHERE id=%s", (user_id,))
        user = cur.fetchone()
        if not user:
            return False, "用户不存在"
        if user.get("status") != 1:
            return False, "账号已被禁用"
        if user.get("telegram_id") and str(user.get("telegram_id")) != tg_id:
            return False, "该账号已绑定其他 Telegram"
        if user.get("telegram_id") and str(user.get("telegram_id")) == tg_id:
            return True, "already"
        cur.execute(
            "SELECT id, username FROM users WHERE telegram_id=%s AND id<>%s",
            (tg_id, user_id),
        )
        taken = cur.fetchone()
        if taken:
            return False, "该 Telegram 已绑定其他账号"
        cur.execute("UPDATE users SET telegram_id=%s WHERE id=%s", (tg_id, user_id))
        user = _promote_telegram_superadmin(cur, user, tg_id)
        db.commit()
        return True, "bound"
    finally:
        db.close()



def _tg_login_store_pending(code):
    r = get_redis()
    if r is None:
        raise RuntimeError("Redis 不可用")
    r.setex(TG_LOGIN_PREFIX + code, TG_LOGIN_TTL, json.dumps({"status": "pending"}))



def _tg_login_mark_ready(code, tg_user):
    r = get_redis()
    if r is None:
        return False
    key = TG_LOGIN_PREFIX + code
    if not r.exists(key):
        return False
    r.setex(key, TG_LOGIN_TTL, json.dumps({
        "status": "ready",
        "tg_id": str(tg_user.get("id") or ""),
        "username": tg_user.get("username") or "",
        "first_name": tg_user.get("first_name") or "",
        "last_name": tg_user.get("last_name") or "",
    }, ensure_ascii=False))
    return True



def _tg_login_get(code):
    r = get_redis()
    if r is None:
        return None
    raw = r.get(TG_LOGIN_PREFIX + code)
    if not raw:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode()
    try:
        return json.loads(raw)
    except Exception:
        return None



def _tg_login_consume(code):
    r = get_redis()
    if r is None:
        return None
    key = TG_LOGIN_PREFIX + code
    raw = r.get(key)
    if not raw:
        return None
    r.delete(key)
    if isinstance(raw, bytes):
        raw = raw.decode()
    try:
        return json.loads(raw)
    except Exception:
        return None
