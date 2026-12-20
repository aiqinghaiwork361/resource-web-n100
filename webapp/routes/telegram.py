"""Extracted from app.py — telegram routes."""
from flask import jsonify, request, send_from_directory, session, redirect
import re
import secrets
from flask import Blueprint
from webapp.extensions import app, csrf
from webapp.cache import get_redis
from webapp.config import TG_BIND_TTL
from webapp.db import get_db
from webapp.identity import _bind_telegram_to_user, _ensure_telegram_id_column, _ensure_telegram_webhook, _record_group_chat_activity, _telegram_api, _telegram_bot_token, _telegram_bot_username, _telegram_group_gate, _telegram_webhook_base, _telegram_webhook_secret, _tg_bind_pop, _tg_bind_store, _tg_handle_inline_query, _tg_handle_search, _tg_help_text, _tg_login_mark_ready
from webapp.security import admin_required

bp = Blueprint("telegram", __name__)



@bp.route("/api/user/telegram/bind-code", methods=["POST"])
def api_telegram_bind_code():
    """登录用户生成 Bot 深链绑定码"""
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    if not _telegram_bot_token() or not _telegram_bot_username():
        return jsonify({"error": "服务端未配置 Telegram Bot"}), 500

    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT telegram_id FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
        if row and row.get("telegram_id"):
            return jsonify({"error": "已绑定 Telegram，请先解绑", "telegram_id": row["telegram_id"]}), 400
    finally:
        db.close()

    ok, info = _ensure_telegram_webhook()
    if not ok:
        return jsonify({"error": f"Webhook 未就绪: {info}"}), 503

    code = secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:12]
    try:
        _tg_bind_store(code, uid)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    bot = _telegram_bot_username()
    deep_link = f"https://t.me/{bot}?start=bind_{code}"
    return jsonify({
        "ok": True,
        "code": code,
        "deep_link": deep_link,
        "bot_username": bot,
        "expires_in": TG_BIND_TTL,
        "hint": f"打开 Bot 后发送 /start bind_{code}，或点击下方链接一键绑定",
    })



@bp.route("/api/user/telegram/unbind", methods=["POST"])
def api_telegram_unbind():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"error": "未登录"}), 401
    _ensure_telegram_id_column()
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("UPDATE users SET telegram_id=NULL WHERE id=%s", (uid,))
        db.commit()
        return jsonify({"ok": True})
    finally:
        db.close()



@bp.route("/api/telegram/bot-webhook/<secret>", methods=["POST"])
@csrf.exempt
def api_telegram_bot_webhook(secret):
    """Bot 更新：登录/绑定 + 资源搜索（私聊片名、/s、inline）"""
    if secret != _telegram_webhook_secret():
        return jsonify({"ok": False}), 403
    update = request.get_json(silent=True) or {}

    iq = update.get("inline_query")
    if iq:
        try:
            _tg_handle_inline_query(iq)
        except Exception as e:
            app.logger.warning("inline_query failed: %s", e)
        return jsonify({"ok": True})

    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    from_user = msg.get("from") or {}
    text = (msg.get("text") or "").strip()
    try:
        _record_group_chat_activity(chat, from_user)
    except Exception:
        pass
    if not chat_id or not text:
        return jsonify({"ok": True})

    action = None  # bind | login
    code = None
    lower = text.lower()
    if lower.startswith("/start"):
        parts = text.split(maxsplit=1)
        payload = parts[1].strip() if len(parts) > 1 else ""
        pl = payload.lower()
        if pl.startswith("bind_"):
            action, code = "bind", payload[5:].strip()
        elif pl.startswith("bind"):
            action, code = "bind", payload[4:].lstrip("_").strip()
        elif pl.startswith("login_"):
            action, code = "login", payload[6:].strip()
        elif pl.startswith("login"):
            action, code = "login", payload[5:].lstrip("_").strip()
    elif lower.startswith("/bind"):
        parts = text.split(maxsplit=1)
        action, code = "bind", (parts[1].strip() if len(parts) > 1 else "")
    elif lower.startswith("/login"):
        parts = text.split(maxsplit=1)
        action, code = "login", (parts[1].strip() if len(parts) > 1 else "")

    def _reply(body):
        try:
            _telegram_api("sendMessage", {
                "chat_id": chat_id,
                "text": body,
                "disable_web_page_preview": True,
            })
        except Exception as e:
            app.logger.warning("TG sendMessage failed: %s", e)

    if action and code:
        code = re.sub(r"[^A-Za-z0-9]", "", code)
        if not code:
            _reply("码无效，请回网站重新操作。")
            return jsonify({"ok": True})

        tg_id = from_user.get("id")
        if not tg_id:
            _reply("无法读取你的 Telegram ID。")
            return jsonify({"ok": True})

        if action == "login":
            ok_gate, gate_msg = _telegram_group_gate(tg_id)
            if not ok_gate:
                _reply(gate_msg)
                return jsonify({"ok": True})
            if not _tg_login_mark_ready(code, from_user):
                _reply("登录码无效或已过期，请回网站重新点击登录。")
                return jsonify({"ok": True})
            uname = from_user.get("username") or from_user.get("first_name") or ""
            _reply(
                "登录确认成功 ✅\n"
                f"Telegram ID: {tg_id}"
                + (f"\n@{uname}" if from_user.get("username") else "")
                + "\n\n请回到网页，会自动完成登录。"
            )
            return jsonify({"ok": True})

        uid = _tg_bind_pop(code)
        if not uid:
            _reply("绑定码无效或已过期，请回网站重新生成后重试。")
            return jsonify({"ok": True})

        ok, status = _bind_telegram_to_user(uid, tg_id)
        if not ok:
            _reply(f"绑定失败：{status}")
            return jsonify({"ok": True})

        uname = from_user.get("username") or from_user.get("first_name") or ""
        if status == "already":
            _reply(f"已经绑定过了 ✅\nTelegram ID: {tg_id}" + (f"\n@{uname}" if uname else ""))
        else:
            _reply(
                f"绑定成功 ✅\n"
                f"Telegram ID: {tg_id}"
                + (f"\n@{uname}" if from_user.get("username") else "")
                + "\n\n可回网站「我的收藏」查看。"
            )
        return jsonify({"ok": True})

    if lower.startswith("/start") or lower.startswith("/help") or lower in ("help", "/help@vaultdrive_bot"):
        _reply(_tg_help_text())
        return jsonify({"ok": True})

    search_kw = None
    m = re.match(r"^/(s|search|so)(?:@\w+)?(?:\s+(.*))?$", text, re.I)
    if m:
        search_kw = (m.group(2) or "").strip()
    elif (chat.get("type") or "") == "private" and not text.startswith("/"):
        search_kw = text

    if search_kw is not None:
        _tg_handle_search(from_user, _reply, search_kw)
        return jsonify({"ok": True})

    return jsonify({"ok": True})



@bp.route("/api/admin/telegram/webhook", methods=["POST"])
@admin_required
def api_admin_telegram_webhook():
    """管理员手动刷新 webhook"""
    r = get_redis()
    if r is not None:
        try:
            r.delete("tg_webhook:ready")
            r.delete("tg_webhook:ready:v3")
        except Exception:
            pass
    ok, info = _ensure_telegram_webhook()
    return jsonify({"ok": ok, "info": info, "base": _telegram_webhook_base()})
