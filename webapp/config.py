"""Extracted from app.py — config."""
import os
import pymysql
import pymysql.cursors



# ==================== 配置 ====================
DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "172.23.0.2"),
    "port": int(os.environ.get("DB_PORT", 3306)),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD"),
    "database": os.environ.get("DB_NAME", "pan_resource"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
    "connect_timeout": 10,
    "read_timeout": 30,
    "write_timeout": 30,
}

RATE_LIMIT_WINDOW = 60  # seconds

RATE_LIMIT_MAX = 10  # max requests per window

LOGIN_FAIL_MAX = 5

LOGIN_LOCK_SECONDS = 900  # 15 minutes



# ==================== 登录门禁（主页可逛，搜索/详情/收藏要登录）====================
# 前台搜索/片源暂不强制登录；REQUIRE_LOGIN=1 可重新打开
REQUIRE_LOGIN = os.environ.get("REQUIRE_LOGIN", "0").strip().lower() not in (
    "0", "false", "no", "off",
)


# 未登录可访问的前缀（主页逛海报 + 登录链路）
_LOGIN_PUBLIC_PREFIXES = (
    "/login",
    "/logout",
    "/favicon",
    "/static/",
    "/manifest.webmanifest",
    "/sw.js",
    "/site-settings.js",
    "/api/user/me",
    "/api/csrf-token",
    "/api/health",
    "/api/site-settings",
    "/api/tmdb/",
    "/api/img_proxy",
    "/api/announcements",
    "/api/stats",
    "/api/telegram/login-config",
    "/api/auth/telegram/",
    "/api/telegram/bot-webhook/",
    "/api/visit",
    "/api/growth",
)



# ==================== OAuth 2.0 (GitHub) ====================
GITHUB_CLIENT_ID = os.environ.get("GITHUB_CLIENT_ID", "")

GITHUB_CLIENT_SECRET = os.environ.get("GITHUB_CLIENT_SECRET", "")

GITHUB_AUTHORIZATION_BASE_URL = "https://github.com/login/oauth/authorize"

GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"

GITHUB_API_URL = "https://api.github.com/user"



# ==================== Telegram Login Widget ====================
TELEGRAM_AUTH_MAX_AGE = int(os.environ.get("TELEGRAM_AUTH_MAX_AGE", "86400"))

# 硬编码兜底超管 TG ID；后台 settings.telegram_superadmin_ids 可追加（逗号分隔）
_DEFAULT_TG_SUPERADMINS = {"1562902842"}



GROWTH_MEMBER_GOAL = 10000



# ==================== Telegram Bot 绑定（深链 /start bind_xxx） ====================
TG_BIND_TTL = 600  # 绑定码 10 分钟

TG_BIND_PREFIX = "tg_bind:"

TG_LOGIN_TTL = 600

TG_LOGIN_PREFIX = "tg_login:"



# ==================== 累计访问 ====================
_VISIT_REDIS_KEY = "res_web:visits:total"

_VISIT_DAILY_PREFIX = "res_web:visits:daily:"


_FW_CACHE_KEY = "_filter_words"

_FW_CACHE_TTL = 300  # 300秒缓存
