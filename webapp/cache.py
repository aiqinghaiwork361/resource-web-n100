"""Extracted from app.py — cache."""
from collections import OrderedDict
import hashlib
import json
from flask import jsonify, request, send_from_directory, session, redirect
import os
import threading
import time
from functools import wraps
from webapp.config import _FW_CACHE_KEY, _FW_CACHE_TTL
from webapp.db import _get_setting, get_db


# ==================== Redis 缓存 ====================
_redis_client = None


def get_redis():
    global _redis_client
    if _redis_client is None:
        import redis
        _redis_client = redis.Redis(
            host=os.environ.get("REDIS_HOST", "127.0.0.1"),
            port=int(os.environ.get("REDIS_PORT", "6379")),
            db=int(os.environ.get("REDIS_DB", "0")),
            password=os.environ.get("REDIS_PASSWORD") or _get_setting("redis_password"),
            socket_timeout=2,
            socket_connect_timeout=2,
        )
    return _redis_client


def _make_cache_key(*args):
    """生成 Redis 缓存 key，保留第一个参数作为可扫描的前缀。

    例如 _make_cache_key("resources", q, page) → res_web:resources:<md5>
    前缀化后 _invalidate_resource_cache 才能用 scan_iter("res_web:resources:*")
    精确清掉对应缓存（旧版本 key 无前缀，失效逻辑形同虚设）。
    """
    raw = "|".join(str(a) for a in args)
    prefix = str(args[0]) if args else "k"
    return f"res_web:{prefix}:" + hashlib.md5(raw.encode()).hexdigest()



def _json_default(o):
    """JSON 序列化兜底：datetime/date/Decimal 等非原生类型转字符串。

    注意: 缓存写入用的是标准库 json.dumps，它不像 Flask 的 jsonify 那样
    支持 datetime。缺少这个 default 会让 json.dumps 抛 TypeError，
    进而被调用处的 except 静默吞掉，导致缓存永远写不进去。
    """
    import datetime as _dt
    import decimal as _dec
    if isinstance(o, (_dt.datetime, _dt.date, _dt.time)):
        return o.isoformat()
    if isinstance(o, _dt.timedelta):
        return o.total_seconds()
    if isinstance(o, _dec.Decimal):
        return float(o)
    if isinstance(o, (bytes, bytearray)):
        return o.decode("utf-8", "replace")
    return str(o)



def _invalidate_resource_cache():
    """导入/删除资源后清缓存：resources 列表 + stats/keywords/hot_searches 统计缓存"""
    try:
        r = get_redis()
        # 清资源列表缓存
        for key in r.scan_iter("res_web:resources:*"):
            r.delete(key)
        # 清 COUNT 缓存（写库后 total 会变）
        for key in r.scan_iter("res_web:rcount:*"):
            r.delete(key)
        # 清统计类缓存（导入后 total/types/keywords/hot 都会变）
        for prefix in ("res_web:stats:", "res_web:keywords:", "res_web:hot_searches:"):
            for key in r.scan_iter(prefix + "*"):
                r.delete(key)
    except Exception:
        pass

_img_cache = OrderedDict()  # url -> (data, content_type, expire)

_IMG_CACHE_MAX = 200  # 单进程内存缓存条目数（Redis 才是主缓存，这里只做热点快取）

_IMG_TTL = 604800  # 7 天

_img_cache_lock = threading.Lock()  # gunicorn 每 worker 2 线程，OrderedDict 需要保护


def _img_cache_evict():
    """淘汰最早的缓存条目，保持 _img_cache 不超过 _IMG_CACHE_MAX"""
    while len(_img_cache) > _IMG_CACHE_MAX:
        _img_cache.popitem(last=False)  # 删除最早插入的条目



def _img_redis_key(url):
    return "res_web:img:" + hashlib.md5(url.encode()).hexdigest()


# 图片代理白名单（精确域名后缀匹配；校验见 _img_proxy_url_ok）
_IMG_ALLOWED_HOSTS = ("tmdb.org", "doubanio.com")



def _img_proxy_url_ok(url):
    """校验 img_proxy 的 url 参数，防 SSRF。

    历史 bug: 旧实现用 `"tmdb.org" in url` 子串匹配，可被绕过：
      - https://evil.com/?x=image.tmdb.org       (子串命中，实际回源 evil.com)
      - https://tmdb.org.evil.com/steal          (域名伪装，实际回源攻击者域名)
      - https://image.tmdb.org@evil.com/x.jpg    (userinfo 混淆)
    正确做法: 解析 URL 后只对 hostname 做后缀比对（且域名边界必须是 '.'），
    并把域名解析到 IP，拒绝私网/环回/保留地址，避免 DNS 重绑定与直连内网。

    返回 (ok, reason)。
    """
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    raw = (url or "").strip()
    if not raw:
        return False, "empty"
    try:
        parts = urlsplit(raw)
    except ValueError:
        return False, "unparsable"
    if parts.scheme != "https":
        return False, "scheme"
    if parts.username or parts.password:
        return False, "userinfo"
    host = (parts.hostname or "").lower()
    if not host:
        return False, "no-host"
    # 后缀比对，且必须落在域名边界上（evil-tmdb.org 通过，tmdb.org.evil.com 拒绝）
    if not any(host == d or host.endswith("." + d) for d in _IMG_ALLOWED_HOSTS):
        return False, "host"
    # 域名解析后校验 IP：拒绝私网/环回/链路本地/保留地址
    try:
        infos = socket.getaddrinfo(host, parts.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False, "dns"
    if not infos:
        return False, "dns"
    for info in infos:
        ip = info[4][0]
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False, "bad-ip"
        if (addr.is_private or addr.is_loopback or addr.is_link_local
                or addr.is_reserved or addr.is_multicast or addr.is_unspecified):
            return False, "private-ip"
    return True, ""



# ==================== 内存缓存 ====================
_cache = {}  # key -> (data, expire_time)

_CACHE_MAX_SIZE = 500  # 最大缓存条目数，防止内存泄漏



def _cleanup_cache():
    """清理过期条目，必要时淘汰最旧条目以控制内存"""
    now = time.time()
    expired = [k for k, (_, expire) in _cache.items() if now >= expire]
    for k in expired:
        _cache.pop(k, None)
    if len(_cache) > _CACHE_MAX_SIZE:
        # FIFO 淘汰，只保留最新的一半
        keep = list(_cache.items())[-_CACHE_MAX_SIZE // 2:]
        _cache.clear()
        _cache.update(keep)



def cached(ttl=300):
    """简单内存缓存装饰器，ttl秒内返回缓存数据"""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            key = request.url
            now = time.time()
            if len(_cache) > _CACHE_MAX_SIZE:
                _cleanup_cache()
            if key in _cache:
                data, expire = _cache[key]
                if now < expire:
                    return data
            result = f(*args, **kwargs)
            _cache[key] = (result, now + ttl)
            return result
        wrapper.__name__ = f.__name__
        wrapper.__doc__ = f.__doc__
        return wrapper
    return decorator



def redis_cached(ttl=300, key_prefix="api"):
    """Redis 缓存装饰器：跨 worker 共享缓存，解决进程内 _cache 命中率低的问题。

    - key = res_web:{key_prefix}:{md5(request.url)}
    - 命中返回缓存的 JSON；miss 则执行原函数并回写
    - Redis 不可用时自动降级为直接计算（不缓存），与原有逻辑一致
    """
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            key = _make_cache_key(key_prefix, request.url)
            try:
                r = get_redis()
                cached = r.get(key)
                if cached:
                    return jsonify(json.loads(cached))
            except Exception:
                pass  # Redis 不可用 → 直接计算
            result = f(*args, **kwargs)
            try:
                data = result.get_json()
                if data is not None:
                    r = get_redis()
                    r.setex(key, ttl, json.dumps(data, default=_json_default))
            except Exception:
                pass  # 写入失败不影响响应
            return result
        wrapper.__name__ = f.__name__
        wrapper.__doc__ = f.__doc__
        return wrapper
    return decorator



def _get_cached_filter_words():
    """从内存缓存获取filter_words列表，TTL 300秒"""
    now = time.time()
    if _FW_CACHE_KEY in _cache:
        data, expire = _cache[_FW_CACHE_KEY]
        if now < expire:
            return data
    # 缓存过期，从DB加载
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT word FROM filter_words")
        fwords = [r["word"] for r in cur.fetchall()]
    finally:
        db.close()
    _cache[_FW_CACHE_KEY] = (fwords, now + _FW_CACHE_TTL)
    return fwords



def _clear_filter_words_cache():
    """清除filter_words缓存"""
    _cache.pop(_FW_CACHE_KEY, None)
    _invalidate_resource_cache()
