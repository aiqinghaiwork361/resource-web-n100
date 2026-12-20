"""Extracted from app.py — media routes."""
from flask import jsonify, request, send_from_directory, session, redirect
import time
from flask import Blueprint
from webapp.extensions import app
from webapp.cache import _IMG_TTL, _img_cache, _img_cache_evict, _img_cache_lock, _img_proxy_url_ok, _img_redis_key, get_redis

bp = Blueprint("media", __name__)



@bp.route("/api/img_proxy")
def img_proxy():
    """代理 TMDB 图片。三级缓存: 进程内存 -> Redis(跨 worker 共享) -> 回源 TMDB。

    注意: 早期版本只有进程内存缓存，但 gunicorn 跑 4 个 worker 是独立进程、
    内存不共享，同一张图最多要回源下载 4 次，首屏 20 张图实测需 8.8 秒。
    加 Redis 层后 4 个 worker 共享缓存。
    """
    import hashlib as _hl
    url = request.args.get("url", "")
    if not url:
        return "", 400
    ok, reason = _img_proxy_url_ok(url)
    if not ok:
        app.logger.warning("img_proxy 拒绝非白名单 URL (reason=%s): %.200s", reason, url)
        return "", 400
    now = time.time()

    def _respond(data, ct):
        etag = '"' + _hl.md5(data).hexdigest() + '"'
        if request.headers.get("If-None-Match") == etag:
            return "", 304
        return data, 200, {
            "Content-Type": ct,
            "Cache-Control": "public, max-age=604800, immutable",
            "ETag": etag,
        }

    # L1: 进程内存
    with _img_cache_lock:
        hit = _img_cache.get(url)
    if hit:
        data, ct, expire = hit
        if now < expire:
            return _respond(data, ct)

    # L2: Redis（跨 worker 共享）
    rkey = _img_redis_key(url)
    try:
        cached = get_redis().hgetall(rkey)
        if cached:
            data = cached.get(b"d")
            ct = (cached.get(b"c") or b"image/jpeg").decode()
            if data:
                with _img_cache_lock:
                    _img_cache[url] = (data, ct, now + _IMG_TTL)
                    _img_cache_evict()
                return _respond(data, ct)
    except Exception as e:
        app.logger.warning("img_proxy Redis 读取失败: %s: %s", type(e).__name__, e)

    # L3: 回源 TMDB
    # 禁止重定向：白名单域名仍可能 302 到内网/第三方，跟随等于绕过上面的 SSRF 校验
    try:
        import requests as _req
        r = _req.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"},
                     allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308):
            app.logger.warning("img_proxy 回源重定向被拒 %s -> %.200s",
                               url, r.headers.get("Location", ""))
            return "", 400
        if r.status_code == 200:
            ct = r.headers.get("Content-Type", "image/jpeg")
            if not ct.lower().startswith("image/"):
                # 防止把 HTML/脚本等内容以图片名义代理回来
                app.logger.warning("img_proxy 回源非图片内容 (%s): %.200s", ct, url)
                return "", 400
            with _img_cache_lock:
                _img_cache[url] = (r.content, ct, now + _IMG_TTL)
                _img_cache_evict()
            try:
                pipe = get_redis().pipeline()
                pipe.hset(rkey, mapping={"d": r.content, "c": ct})
                pipe.expire(rkey, _IMG_TTL)
                pipe.execute()
            except Exception as e:
                app.logger.warning("img_proxy Redis 写入失败: %s: %s", type(e).__name__, e)
            return _respond(r.content, ct)
    except Exception as e:
        app.logger.warning("img_proxy 回源失败 %s: %s: %s", url, type(e).__name__, e)
    return "", 404
