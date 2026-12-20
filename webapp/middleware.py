"""Extracted from app.py — middleware."""
import gzip
import io
from flask import jsonify, request, send_from_directory, session, redirect
from webapp.config import REQUIRE_LOGIN, _LOGIN_PUBLIC_PREFIXES
from webapp.security import _safe_next_url


# ==================== Gzip 压缩 ====================
def add_gzip(response):
    """对 JSON/HTML/CSS/JS 响应启用 gzip 压缩"""
    try:
        if response.status_code != 200:
            return response
        # 已经压缩过的不再压缩（防止双重gzip）
        if response.headers.get("Content-Encoding"):
            return response
        accept = request.headers.get("Accept-Encoding", "")
        if "gzip" not in accept:
            return response
        ct = response.content_type or ""
        if not any(t in ct for t in ["json", "html", "javascript", "css", "text"]):
            return response
        data = response.get_data()
        if len(data) < 500:
            return response
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6) as f:
            f.write(data)
        response.set_data(buf.getvalue())
        response.headers["Content-Encoding"] = "gzip"
        response.headers["Content-Length"] = len(response.get_data())
        response.headers["Vary"] = "Accept-Encoding"
    except (RuntimeError, TypeError):
        pass  # send_from_directory 直接流式响应，跳过压缩
    return response



# ==================== 静态文件长缓存 ====================
def cache_static(response):
    """静态文件长缓存；API 响应禁止缓存（防止登录态/动态数据被浏览器/CDN 缓存）"""
    if request.path.startswith("/api/img_proxy"):
        return response  # 图片代理自带 ETag + immutable 缓存头，不覆盖
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response
    if request.path.startswith("/login"):
        return response
    if response.status_code == 200 and not response.headers.get("Cache-Control"):
        response.headers["Cache-Control"] = "public, max-age=300"
    return response




def add_security_headers(response):
    """添加安全响应头：HSTS / CSP / 防嗅探 / 防嵌框"""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    # 现代浏览器已弃用 X-XSS-Protection，留着反而可能引入反射XSS问题，移除
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    # CSP：默认仅同源，挡 XSS / 注入；图片允许 tmdb/douban 代理域名
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "img-src 'self' https://image.tmdb.org https://*.doubanio.com data:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "script-src 'self' 'unsafe-inline'; "
        "connect-src 'self'"
    )
    return response



def require_login_gate():
    """未登录：主页/海报/登录相关放行；搜索与片源等 API 返回 401；个人中心跳登录页。"""
    if not REQUIRE_LOGIN:
        return None
    if session.get("user_id"):
        return None
    if request.method == "OPTIONS":
        return None
    path = request.path or "/"
    if path == "/":
        return None
    for prefix in _LOGIN_PUBLIC_PREFIXES:
        if path == prefix or path.startswith(prefix):
            return None
    # 管理后台仍由 admin_required 处理（未登录也会 401/跳登录）
    if path.startswith("/api/"):
        next_url = _safe_next_url(request.args.get("next") or "/")
        return jsonify({
            "error": "请先登录后再使用搜索与片源",
            "login_required": True,
            "login_url": f"/login?next={next_url}",
        }), 401
    if path.startswith("/profile") or path.startswith("/admin"):
        return redirect(f"/login?next={_safe_next_url(path)}")
    return None
