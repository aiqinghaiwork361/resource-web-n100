"""Media delivery routes and their bounded per-process image cache."""
import hashlib
import threading
import time
from collections import OrderedDict

from flask import current_app, request


_IMAGE_CACHE = OrderedDict()
_IMAGE_CACHE_MAX = 200
_IMAGE_TTL = 604800
_IMAGE_CACHE_LOCK = threading.Lock()


def _evict_image_cache():
    while len(_IMAGE_CACHE) > _IMAGE_CACHE_MAX:
        _IMAGE_CACHE.popitem(last=False)


def _redis_key(url):
    return "res_web:img:" + hashlib.md5(url.encode()).hexdigest()


def register_media_routes(app, get_redis, url_validator, http_get=None):
    """Register the image proxy while injecting infrastructure dependencies."""

    @app.route("/api/img_proxy")
    def img_proxy():
        """三级缓存：进程内存 -> Redis -> TMDB 回源；禁止 HTTP 重定向。"""
        import hashlib as hash_lib

        url = request.args.get("url", "")
        if not url:
            return "", 400
        valid, reason = url_validator(url)
        if not valid:
            current_app.logger.warning(
                "img_proxy 拒绝非白名单 URL (reason=%s): %.200s", reason, url
            )
            return "", 400
        now = time.time()

        def respond(data, content_type):
            etag = '"' + hash_lib.md5(data).hexdigest() + '"'
            if request.headers.get("If-None-Match") == etag:
                return "", 304
            return data, 200, {
                "Content-Type": content_type,
                "Cache-Control": "public, max-age=604800, immutable",
                "ETag": etag,
            }

        with _IMAGE_CACHE_LOCK:
            cached_item = _IMAGE_CACHE.get(url)
        if cached_item:
            data, content_type, expires = cached_item
            if now < expires:
                return respond(data, content_type)

        redis_key = _redis_key(url)
        try:
            cached = get_redis().hgetall(redis_key)
            if cached:
                data = cached.get(b"d")
                content_type = (cached.get(b"c") or b"image/jpeg").decode()
                if data:
                    with _IMAGE_CACHE_LOCK:
                        _IMAGE_CACHE[url] = (data, content_type, now + _IMAGE_TTL)
                        _evict_image_cache()
                    return respond(data, content_type)
        except Exception as error:
            current_app.logger.warning(
                "img_proxy Redis 读取失败: %s: %s", type(error).__name__, error
            )

        try:
            if http_get is None:
                import requests
                fetch = requests.get
            else:
                fetch = http_get
            response = fetch(
                url,
                timeout=10,
                headers={"User-Agent": "Mozilla/5.0"},
                allow_redirects=False,
            )
            if response.status_code in (301, 302, 303, 307, 308):
                current_app.logger.warning(
                    "img_proxy 回源重定向被拒 %s -> %.200s",
                    url, response.headers.get("Location", "")
                )
                return "", 400
            if response.status_code == 200:
                content_type = response.headers.get("Content-Type", "image/jpeg")
                if not content_type.lower().startswith("image/"):
                    current_app.logger.warning(
                        "img_proxy 回源非图片内容 (%s): %.200s", content_type, url
                    )
                    return "", 400
                with _IMAGE_CACHE_LOCK:
                    _IMAGE_CACHE[url] = (response.content, content_type, now + _IMAGE_TTL)
                    _evict_image_cache()
                try:
                    pipeline = get_redis().pipeline()
                    pipeline.hset(redis_key, mapping={"d": response.content, "c": content_type})
                    pipeline.expire(redis_key, _IMAGE_TTL)
                    pipeline.execute()
                except Exception as error:
                    current_app.logger.warning(
                        "img_proxy Redis 写入失败: %s: %s", type(error).__name__, error
                    )
                return respond(response.content, content_type)
        except Exception as error:
            current_app.logger.warning(
                "img_proxy 回源失败 %s: %s: %s", url, type(error).__name__, error
            )
        return "", 404

    return app
