"""Extracted from app.py — ops."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import os
from flask import jsonify, request, send_from_directory, session, redirect
import threading
import time
from webapp.extensions import app
from webapp.cache import _invalidate_resource_cache, get_redis
from webapp.catalog import _check_single_link, _get_import_api_urls
from webapp.config import _VISIT_DAILY_PREFIX, _VISIT_REDIS_KEY
from webapp.db import _get_tmdb_api_key, _setting_db, _upsert_setting, get_db



def _visit_today_key():
    return f"{_VISIT_DAILY_PREFIX}{datetime.now().strftime('%Y-%m-%d')}"



def _get_visit_counts():
    """读取累计/今日访问；Redis 优先，settings 兜底并回填 Redis。"""
    total, today = 0, 0
    daily_key = _visit_today_key()
    try:
        r = get_redis()
        raw = r.get(_VISIT_REDIS_KEY)
        if raw is not None:
            total = int(raw)
        else:
            total = int(_setting_db("total_visits", "0") or 0)
            r.set(_VISIT_REDIS_KEY, total)
        raw_d = r.get(daily_key)
        today = int(raw_d) if raw_d is not None else 0
    except Exception:
        try:
            total = int(_setting_db("total_visits", "0") or 0)
        except (TypeError, ValueError):
            total = 0
        today = 0
    return total, today



def _incr_visit_counts():
    """原子自增累计/今日访问，并持久化到 settings。"""
    daily_key = _visit_today_key()
    try:
        r = get_redis()
        # 首次从 DB 回填，避免 Redis 空 key 从 0 重新计
        if r.get(_VISIT_REDIS_KEY) is None:
            seed = int(_setting_db("total_visits", "0") or 0)
            r.set(_VISIT_REDIS_KEY, seed)
        total = int(r.incr(_VISIT_REDIS_KEY))
        today = int(r.incr(daily_key))
        r.expire(daily_key, 86400 * 3)
        if total % 10 == 0:
            _upsert_setting("total_visits", str(total), "累计访问量")
        return total, today
    except Exception:
        # Redis 不可用时走 MySQL 原子更新
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute(
                "INSERT INTO settings (`key`, value, description) VALUES ('total_visits', '1', '累计访问量') "
                "ON DUPLICATE KEY UPDATE value = CAST(value AS UNSIGNED) + 1"
            )
            db.commit()
            cur.execute("SELECT value FROM settings WHERE `key`='total_visits'")
            row = cur.fetchone()
            total = int((row or {}).get("value") or 1)
            return total, 0
        finally:
            db.close()

def add_user_points(cur, user_id: int, action: str, amount: int, remark: str = "") -> int:
    """原子化变动用户积分并记入流水日志，返回变动后积分"""
    cur.execute("SELECT points FROM users WHERE id=%s FOR UPDATE", (user_id,))
    row = cur.fetchone()
    if not row:
        return 0
    curr = int(row.get("points") or 0)
    new_bal = max(0, curr + amount)
    cur.execute("UPDATE users SET points=%s, updated_at=NOW() WHERE id=%s", (new_bal, user_id))
    cur.execute(
        "INSERT INTO point_logs (user_id, action, change_amount, balance_after, remark, created_at) "
        "VALUES (%s, %s, %s, %s, %s, NOW())",
        (user_id, action, amount, new_bal, remark),
    )
    return new_bal



# ==================== TMDB 海报片单（首页海报墙收藏） ====================
def _ensure_watchlist_table():
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
              id BIGINT NOT NULL AUTO_INCREMENT,
              user_id INT NOT NULL,
              tmdb_id BIGINT NOT NULL,
              media_type VARCHAR(16) NOT NULL DEFAULT 'movie',
              title VARCHAR(255) NOT NULL DEFAULT '',
              poster TEXT NULL,
              year VARCHAR(8) NULL,
              rating VARCHAR(16) NULL,
              overview TEXT NULL,
              created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY (id),
              UNIQUE KEY uk_user_tmdb (user_id, tmdb_id, media_type),
              KEY idx_watchlist_user (user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        db.commit()
    except Exception as e:
        app.logger.warning("ensure watchlist table: %s", e)
    finally:
        db.close()



def _ensure_announcements_table():
    """公告表：历史上漏建 CREATE TABLE，导致首页 /api/announcements 必现 500。

    列名以 app.py 内实际 SELECT/INSERT/UPDATE 用到的为准：
      id, title, content, type, active, start_time, end_time, created_at, updated_at
    幂等（IF NOT EXISTS）；失败只告警不抛，不影响请求。
    """
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS announcements (
              id BIGINT NOT NULL AUTO_INCREMENT,
              title VARCHAR(255) NOT NULL DEFAULT '',
              content MEDIUMTEXT NULL,
              type VARCHAR(32) NOT NULL DEFAULT 'text',
              active TINYINT(1) NOT NULL DEFAULT 1,
              start_time DATETIME NULL DEFAULT NULL,
              end_time DATETIME NULL DEFAULT NULL,
              created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
              updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
              PRIMARY KEY (id),
              KEY idx_active_window (active, start_time, end_time)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        db.commit()
    except Exception as e:
        app.logger.warning("ensure announcements table: %s", e)
    finally:
        db.close()



def _log_op(uid, username, action, detail, ip=None):
    """记录操作日志的内部函数"""
    try:
        db = get_db()
        cur = db.cursor()
        cur.execute("INSERT INTO operation_logs (user_id, username, action, detail, ip) VALUES (%s, %s, %s, %s, %s)",
                    (uid, username, action, detail, ip or request.remote_addr))
        db.commit()
        db.close()
    except: pass



# ==================== TMDB Crawler ====================

_tmdb_crawler_status = {"running": False, "progress": 0, "total": 0, "imported": 0, "log": []}



def _tmdb_crawler_worker():
    """TMDB 爬虫后台工作线程"""
    import socket as _sock
    import ssl as _ssl
    import requests as _req
    import json as _json

    TMDB_KEY = API_KEY = _get_tmdb_api_key()
    SEARCH_URL = _get_import_api_urls()[0]
    endpoints = {
        "趋势(日)": "trending/all/day",
        "趋势(周)": "trending/all/week",
        "电影-热门": "movie/popular",
        "电影-影院": "movie/now_playing",
        "电影-即将": "movie/upcoming",
        "剧集-热门": "tv/popular",
        "剧集-今日播出": "tv/airing_today",
        "剧集-正在播出": "tv/on_the_air",
    }

    def log(m):
        ts = datetime.now().strftime("%H:%M:%S")
        _tmdb_crawler_status["log"].append(f"[{ts}] {m}")

    def tmdb_get(ep, p=1):
        try:
            ip = _sock.getaddrinfo("www.themoviedb.org", 443, _sock.AF_INET)[0][4][0]
            path = f"/3/{ep}?api_key={TMDB_KEY}&language=zh-CN&page={p}"
            s = _sock.create_connection((ip, 443), 10)
            ss = _ssl.create_default_context().wrap_socket(s, server_hostname="api.themoviedb.org")
            ss.sendall(f"GET {path} HTTP/1.1\r\nHost: api.themoviedb.org\r\nAccept: application/json\r\nConnection: close\r\n\r\n".encode())
            r = b""
            while True:
                c = ss.recv(65536)
                if not c: break
                r += c
            ss.close()
            h = r.find(b"\r\n\r\n")
            if h < 0: return None
            body = r[h+4:]
            if b"chunked" in r[:h]:
                lines = body.split(b"\r\n")
                decoded = b""
                for line in lines:
                    if line and not all(c in b"0123456789abcdefABCDEF" for c in line[:8]):
                        decoded += line
                body = decoded
            return _json.loads(body.decode())
        except:
            return None

    try:
        # Phase 1: Fetch TMDB titles
        log("📡 Phase 1: 获取 TMDB 热门标题...")
        titles = []
        seen = set()
        for label, ep in endpoints.items():
            log(f"  [{label}] ...")
            data = tmdb_get(ep)
            if not data:
                log(f"  ✗ 获取失败")
                continue
            count = 0
            for item in data.get("results", []):
                t = (item.get("title") or item.get("name", "")).strip()
                k = t.lower()
                if t and k not in seen:
                    seen.add(k)
                    titles.append(t)
                    count += 1
            log(f"  +{count} (共{len(seen)})")
            time.sleep(0.3)

        _tmdb_crawler_status["total"] = len(titles)
        log(f"📊 共{len(titles)}个标题\n")

        # Phase 2: Search and import
        log("🔍 Phase 2: 搜索网盘资源并导入...")
        db = get_db()
        cur = db.cursor()
        imported = 0

        for i, title in enumerate(titles, 1):
            _tmdb_crawler_status["progress"] = i
            log(f"[{i}/{len(titles)}] 🔍 {title}")
            try:
                resp = _req.post(SEARCH_URL, json={"kw": title, "limit": 30}, timeout=60)
                result = resp.json()
                if result.get("code") != 0:
                    continue
                merged = result.get("data", {}).get("merged_by_type", {})
                items = []
                for src, its in merged.items():
                    items.extend(its)
                if not items:
                    log("  ℹ️ 无结果")
                    continue

                added = 0
                nw = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                for it in items:
                    url = it.get("url", "")
                    if not url:
                        continue
                    cur.execute("SELECT 1 FROM resources WHERE url=%s", (url,))
                    if cur.fetchone():
                        continue
                    title_text = it.get("note") or it.get("title") or title
                    src = (it.get("source") or "other").lower()
                    cur.execute(
                        "INSERT INTO resources(url,title,keyword,password,source,datetime,created_at) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                        (url, title_text, title, it.get("password", ""), src, nw, nw)
                    )
                    added += 1
                db.commit()
                imported += added
                _tmdb_crawler_status["imported"] = imported
                log(f"  ✅ +{added}" if added else "  ℹ️ 已存在")
            except Exception as e:
                log(f"  ✗ 错误: {str(e)[:60]}")
            time.sleep(0.3)

        cur.close()
        db.close()
        log(f"\n🎉 完成！共{len(titles)}个标题，新增{imported}条资源")
    except Exception as e:
        log(f"\n❌ 爬虫异常: {e}")
    finally:
        _tmdb_crawler_status["running"] = False



# ==================== Multi-Source Crawler ====================

_multi_crawler_status = {"running": False, "phase": "", "progress": 0, "total": 0, "imported": 0, "log": []}



# ==================== OMDb Rating Crawler ====================

_omdb_crawler_status = {"running": False, "progress": 0, "total": 0, "success": 0, "failed": 0, "log": []}


_bg_scan_state = {
    "running": False,
    "total": 0,
    "scanned": 0,
    "alive": 0,
    "dead": 0,
    "start_time": 0,
    "elapsed_s": 0,
    "last_error": "",
    "source_filter": "",
    "rescan_alive": False,
}

_bg_scan_stop_event = threading.Event()


def _bg_scan_worker_thread(source_filter="", batch_size=1000, rescan_alive=False, stale_days=3):
    """进程内兜底巡检（无独立 worker 容器时使用）。"""
    global _bg_scan_state
    _bg_scan_state["running"] = True
    _bg_scan_state["scanned"] = 0
    _bg_scan_state["alive"] = 0
    _bg_scan_state["dead"] = 0
    _bg_scan_state["start_time"] = time.time()
    _bg_scan_state["source_filter"] = source_filter
    _bg_scan_state["rescan_alive"] = rescan_alive
    _bg_scan_stop_event.clear()

    try:
        db = get_db()
        cur = db.cursor()
        exclude_sources = "('magnet', 'ed2k', 'plugin:thepiratebay', 'plugin:nyaa')"
        conds = [f"source NOT IN {exclude_sources} AND url NOT LIKE 'magnet:%' AND url NOT LIKE 'ed2k:%'"]
        params = []
        if source_filter:
            conds.append("source = %s")
            params.append(source_filter)
        if rescan_alive:
            conds.append(
                "(last_checked IS NULL OR link_status IS NULL OR link_status IN ('','unknown','timeout','error','suspect') "
                "OR (link_status='alive' AND (last_checked IS NULL OR last_checked < DATE_SUB(NOW(), INTERVAL %s DAY))))"
            )
            params.append(int(stale_days))
        else:
            conds.append("(last_checked IS NULL OR link_status IS NULL OR link_status = '' OR link_status = 'unknown')")

        where = " AND ".join(conds)
        cur.execute(f"SELECT COUNT(*) as c FROM resources WHERE {where}", params)
        total_links = cur.fetchone()["c"]
        _bg_scan_state["total"] = total_links
        db.close()

        workers = int(os.environ.get("DEADLINK_THREADS", "25"))
        while not _bg_scan_stop_event.is_set():
            db = get_db()
            cur = db.cursor()
            cur.execute(
                f"SELECT id, url, source FROM resources WHERE {where} ORDER BY id DESC LIMIT %s",
                params + [batch_size],
            )
            rows = cur.fetchall()
            db.close()

            if not rows:
                break

            def _check_row(row):
                if _bg_scan_stop_event.is_set():
                    return None
                rid = row["id"]
                url = row["url"]
                src = (row.get("source") or "").lower()
                status, code, msg = _check_single_link(url, src)
                return rid, status

            with ThreadPoolExecutor(max_workers=workers) as executor:
                results = list(executor.map(_check_row, rows))

            db = get_db()
            cur = db.cursor()
            for res in results:
                if not res:
                    continue
                rid, status = res
                cur.execute(
                    "UPDATE resources SET link_status=%s, last_checked=NOW() WHERE id=%s",
                    (status, rid),
                )
                _bg_scan_state["scanned"] += 1
                if status == "dead":
                    _bg_scan_state["dead"] += 1
                elif status == "alive":
                    _bg_scan_state["alive"] += 1

            db.commit()
            db.close()
            _bg_scan_state["elapsed_s"] = int(time.time() - _bg_scan_state["start_time"])
            _invalidate_resource_cache()
            time.sleep(0.5)

    except Exception as e:
        _bg_scan_state["last_error"] = str(e)
    finally:
        _bg_scan_state["running"] = False
        _bg_scan_state["elapsed_s"] = int(time.time() - _bg_scan_state["start_time"])


def _cluster_workers_online() -> int:
    try:
        from services.celery_app import app as celery_app

        insp = celery_app.control.inspect(timeout=1.0)
        pings = insp.ping() if insp else None
        if pings:
            return len(pings)
    except Exception:
        pass
    try:
        from services.deadlink_queue import get_state

        return int(get_state().get("workers") or 0)
    except Exception:
        return 0
