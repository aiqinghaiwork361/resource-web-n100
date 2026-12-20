"""Extracted from app.py — db."""
from dbutils.pooled_db import PooledDB
from contextlib import contextmanager
import os
import pymysql
from webapp.config import DB_CONFIG


_pool = PooledDB(
    creator=pymysql,
    maxconnections=30,
    mincached=3,
    maxcached=8,
    blocking=True,
    maxusage=None,
    setsession=["SET NAMES utf8mb4", "SET time_zone = '+08:00'"],
    ping=1,  # ping before use
    **DB_CONFIG,
)



def get_db():
    return _pool.connection()


@contextmanager
def db_session():
    """数据库会话上下文管理器：统一 cursor 获取/commit/异常回滚/连接归还。

    消除散落在 60+ 路由里的 db=get_db(); try: ... finally: db.close() 样板。
    用法:
        with db_session() as cur:
            cur.execute(...)
            rows = cur.fetchall()
    语义: 正常退出自动 commit；抛异常自动 rollback 并向上抛；连接始终归还池。
    """
    db = get_db()
    try:
        cur = db.cursor()
        yield cur
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()



def _get_tmdb_api_key():
    """从 settings 表中获取 TMDB API Key，环境变量 TMDB_API_KEY 优先"""
    env_key = os.environ.get("TMDB_API_KEY")
    if env_key:
        return env_key
    try:
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute("SELECT `value` FROM settings WHERE `key`='tmdb_api_key'")
            row = cur.fetchone()
            if row and row.get("value"):
                return row["value"]
        finally:
            db.close()
    except Exception:
        pass
    raise RuntimeError("TMDB API Key 未配置：请设置环境变量 TMDB_API_KEY 或在 settings 表中添加 tmdb_api_key")




def _get_setting(key, default=None):
    """从 settings 表读取配置，环境变量优先，数据库兜底"""
    env_val = os.environ.get(key.upper())
    if env_val:
        return env_val
    try:
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute("SELECT `value` FROM settings WHERE `key`=%s", (key.lower(),))
            row = cur.fetchone()
            if row and row.get("value"):
                return row["value"]
        finally:
            db.close()
    except Exception:
        pass
    return default



def _setting_db(key, default=None):
    """只读 settings 表（不读环境变量）"""
    try:
        db = get_db()
        try:
            cur = db.cursor()
            cur.execute("SELECT `value` FROM settings WHERE `key`=%s", (key.lower(),))
            row = cur.fetchone()
            if row and row.get("value") is not None and str(row.get("value")).strip() != "":
                return row["value"]
        finally:
            db.close()
    except Exception:
        pass
    return default



def _upsert_setting(key, value, description=None):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT `key` FROM settings WHERE `key`=%s", (key,))
        if cur.fetchone():
            cur.execute("UPDATE settings SET value=%s WHERE `key`=%s", (str(value), key))
        else:
            cur.execute(
                "INSERT INTO settings (`key`, value, description) VALUES (%s, %s, %s)",
                (key, str(value), description or ""),
            )
        db.commit()
    finally:
        db.close()
