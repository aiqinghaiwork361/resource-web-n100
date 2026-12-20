# VaultDrive 资源浏览器

VaultDrive（仓库内亦称 `resource_web`）是一套网盘影视资源浏览与管理站点。后端使用 Flask 提供页面与 API，数据存放在 MySQL，缓存与死链任务队列使用 Redis。前端页面位于仓库根目录的 HTML 文件，静态资源位于 `static/`。

当前版本见 [`VERSION`](VERSION)。更细的爬虫说明见 [`CRAWLER_README.md`](CRAWLER_README.md)，N200 部署备忘见 [`DEPLOY-N200.md`](DEPLOY-N200.md)。

## 核心功能

- 资源检索与浏览：首页海报墙、关键词搜索、来源筛选、详情与分享页
- 用户体系：账号登录、GitHub OAuth、Telegram 登录 / 绑定、个人中心、收藏与搜索历史
- 管理后台：资源维护、用户与角色、导入队列、系统设置、统计面板
- 多源采集：`multi_source_crawler*.py` 对接 TVmaze / Trakt / 豆瓣 / TMDB；`omdb_rating_crawler*.py` 补全 OMDb 评分
- 失效链接治理：按网盘类型检测分享链接，Celery 流水线拆成 extract / check / write 三段
- 内容运营：TMDB 海报代理、首页动态、资源去重聚合、失效资源自动清理、订阅关键词推送

默认情况下前台可以浏览，搜索 / 详情 / 收藏是否强制登录由环境变量 `REQUIRE_LOGIN` 控制。`docker-compose.yml` 里当前设为 `REQUIRE_LOGIN=0`。

## 技术栈

| 类别 | 实际使用 |
|------|----------|
| 语言 / 运行时 | Python 3.11（见 `Dockerfile`） |
| Web 框架 | Flask 3.0.x、Flask-WTF（CSRF）、Gunicorn |
| 数据库 | MySQL / MariaDB，驱动 PyMySQL，连接池 DBUtils |
| 缓存 / 队列 | Redis 7、Celery（broker 为 Redis） |
| 认证与安全 | bcrypt 密码哈希、服务端 Session、GitHub OAuth、Telegram Login |
| 前端 | 原生 HTML / CSS / JavaScript，无独立构建步骤 |
| 部署 | Docker、Docker Compose |

Python 依赖以 [`requirements.txt`](requirements.txt) 为准。

## 目录结构

```
.
├── app.py                      # Flask 入口（gunicorn app:app）
├── index.html / login.html     # 前台首页与登录页
├── admin.html / profile.html   # 管理后台与个人中心
├── api-docs.html / terms.html  # API 说明与条款页
├── static/                     # CSS / JS / 演示页等静态资源
├── services/                   # 死链、清洗、去重、邮件、首页动态等服务模块
├── scripts/                    # 备份、版本管理、死链巡检与运维脚本
├── tests/test_core.py          # 不依赖真实库表读写的核心纯函数单测
├── multi_source_crawler*.py    # 多源影视标题采集
├── omdb_rating_crawler*.py     # OMDb 评分采集
├── migrate_filters.py          # 过滤词相关库表迁移脚本
├── docker-compose.yml          # Web、Redis、死链 Celery worker
├── Dockerfile                  # Python 3.11 应用镜像
├── requirements.txt
├── CRAWLER_README.md
├── DEPLOY-N200.md
└── VERSION
```

`services/` 中的模块由 `app.py` 按需注入数据库与回调，自身不反向 import `app`。常用脚本：

- `scripts/backup.sh`：MySQL 全库 + Redis + 配置备份
- `scripts/vm.sh`：基于 Git tag 的版本快照 / 回滚
- `scripts/auto_deadlink_cron.py`：定时触发死链巡检
- `scripts/scan_all_deadlinks.py`：批量扫描失效链接

## 环境变量

应用通过进程环境变量读取配置。Compose 部署时把这些值写进项目根目录的 `.env`（该文件已被 `.gitignore` 忽略，不要提交）。下面只列出代码里实际读取的变量，不引入仓库中不存在的配置项。

### 启动必填

`app.py` 在导入时就会检查这些变量，缺一不可：

| 变量 | 用途 |
|------|------|
| `DB_PASSWORD` | MySQL 密码 |
| `SECRET_KEY` | Flask Session 密钥；也可由 settings 表中的 `secret_key` 提供 |
| `ADMIN_USER` | 管理员用户名；也可由 settings 表中的 `admin_user` 提供 |
| `ADMIN_PASS` | 管理员密码；也可由 settings 表中的 `admin_pass` 提供 |

### 数据库与 Redis

| 变量 | 默认值（代码内） | 说明 |
|------|------------------|------|
| `DB_HOST` | `172.23.0.2` | MySQL 主机。Compose 部署时应指向实际数据库主机名或地址 |
| `DB_PORT` | `3306` | MySQL 端口 |
| `DB_USER` | `root` | MySQL 用户 |
| `DB_NAME` | `pan_resource` | 数据库名 |
| `REDIS_HOST` | `127.0.0.1` | Redis 主机。Compose 中应用与 worker 使用 `resource_web_redis` |
| `REDIS_PORT` | `6379` | Redis 端口 |
| `REDIS_DB` | `0` | Redis DB 编号 |
| `REDIS_PASSWORD` | 空 | Redis 密码；也可由 settings 表中的 `redis_password` 提供 |
| `CELERY_REDIS_DB` | 回退到 `REDIS_DB` | Celery broker / result 使用的 Redis DB |

本仓库的 `docker-compose.yml` 只定义了 Web、Redis 和死链 worker，**没有**内置 MySQL 服务。数据库需要事先可用，并在 `.env` 中填写上述 `DB_*`。

### 登录、OAuth 与代理

| 变量 | 说明 |
|------|------|
| `REQUIRE_LOGIN` | `0` / `false` / `no` / `off` 表示不强制登录；其他值打开登录门禁。代码默认值为 `0` |
| `SESSION_COOKIE_NAME` | Session Cookie 名，默认 `session` |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | GitHub OAuth。未设置时 GitHub 登录不可用 |
| `GITHUB_REDIRECT_URI` | OAuth 回调地址。未设置时按当前请求 Host 拼出 `/login/github/callback` |
| `GITHUB_HTTP_PROXY` | 访问 GitHub 时优先使用的代理 |
| `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY` | 通用 HTTP 代理。`docker-compose.yml` 为 Web 服务写了内网代理示例，部署时按实际网络改掉 |
| `TMDB_API_KEY` | TMDB API Key。未设置时回退读取 settings 表的 `tmdb_api_key` |

### Telegram

| 变量 | 说明 |
|------|------|
| `TELEGRAM_BOT_TOKEN` | Bot Token；也可由 settings 表提供 |
| `TELEGRAM_BOT_USERNAME` | Bot 用户名，代码默认 `vaultdrive_bot` |
| `TELEGRAM_SUPERADMIN_IDS` | 额外超管 Telegram ID，逗号分隔 |
| `TELEGRAM_REQUIRED_CHAT` | 登录后要求加入的群 / 频道 |
| `TELEGRAM_SEARCH_BOT` | 搜索 Bot 用户名 |
| `TELEGRAM_CHANNEL` | 频道用户名 |
| `TELEGRAM_AUTH_MAX_AGE` | Telegram 登录数据有效期（秒），默认 `86400` |
| `TELEGRAM_WEBHOOK_SECRET` | Webhook 校验密钥。未设置时由 `SECRET_KEY` 派生 |
| `TELEGRAM_WEBHOOK_BASE` | Webhook 公网基址。未设置时尝试从 `GITHUB_REDIRECT_URI` 推断 |

### 邮件、采集与死链

| 变量 | 说明 |
|------|------|
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASS` / `SMTP_FROM_NAME` | `services/mailer.py` 发信配置 |
| `SEARCH_API` | 采集脚本使用的资源搜索 API |
| `TRAKT_CLIENT_ID` | Trakt 采集，可选 |
| `OMDB_API_KEY` | OMDb 评分采集必填 |
| `DEADLINK_THREADS` | 应用内死链检测线程数，默认 `25` |
| `DEADLINK_FETCH_BATCH` | Celery extract 批量大小，Compose 中为 `3000` |
| `DEADLINK_CHECK_CHUNK` | Celery check 分块大小，Compose 中为 `1` |
| `DEADLINK_NO_PROXY` | Compose 中为死链 worker 设为 `1`，检测时不走代理 |

`.env` 示例（占位符需换成真实值）：

```bash
DB_HOST=resource-mysql
DB_PORT=3306
DB_USER=root
DB_PASSWORD=change-me
DB_NAME=pan_resource
SECRET_KEY=change-me-to-a-long-random-string
ADMIN_USER=admin
ADMIN_PASS=change-me
REDIS_HOST=resource_web_redis
REDIS_PORT=6379
REQUIRE_LOGIN=0
```

## 启动

### Docker Compose

1. 准备可访问的 MySQL，库名为 `pan_resource`（或与 `DB_NAME` 一致）。
2. 在项目根目录创建 `.env`，至少写入上一节的启动必填项，以及实际的 `DB_HOST` / `DB_USER`。
3. 创建 Compose 使用的外部网络（名称以 `docker-compose.yml` 为准）：

```bash
docker network inspect resource_web_resource-net >/dev/null 2>&1 \
  || docker network create resource_web_resource-net
```

4. 准备可写目录并启动：

```bash
mkdir -p logs data
docker compose up -d --build
```

5. 浏览器访问 `http://<主机>:5000/`。

Compose 会启动：

- `resource-web`：Gunicorn 监听 `5000`
- `redis`：容器名 `resource_web_redis`
- `deadlink-celery-extract` / `deadlink-celery-check` / `deadlink-celery-write`

`N200` 机器上的路径、面板地址和镜像备忘见 [`DEPLOY-N200.md`](DEPLOY-N200.md)。该文档里的 Docker 网络名与当前 `docker-compose.yml` 不完全相同，以 Compose 文件中的 `resource_web_resource-net` 为准。

### 本地直接运行

本地运行同样需要可用的 MySQL 与 Redis，并导出启动必填环境变量。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export DB_HOST=127.0.0.1
export DB_PORT=3306
export DB_USER=root
export DB_PASSWORD=change-me
export DB_NAME=pan_resource
export SECRET_KEY=change-me-to-a-long-random-string
export ADMIN_USER=admin
export ADMIN_PASS=change-me
export REDIS_HOST=127.0.0.1
export REDIS_PORT=6379

mkdir -p logs data
gunicorn --bind 0.0.0.0:5000 --workers 4 --threads 2 --timeout 60 app:app
```

开发时也可以：

```bash
python3 app.py
```

但生产与 Compose 使用的是 Gunicorn + `app:app`。

如需跑死链队列，另外启动 Celery worker（需 Redis 已就绪）：

```bash
celery -A services.celery_app worker -Q deadlink.extract -c 1 -l info
celery -A services.celery_app worker -Q deadlink.check --pool=threads -c 16 -l info
celery -A services.celery_app worker -Q deadlink.write -c 8 -l info
```

采集脚本的用法见 [`CRAWLER_README.md`](CRAWLER_README.md)。

## 测试

核心单测在 [`tests/test_core.py`](tests/test_core.py)，覆盖密码哈希、角色规范化、登录跳转校验、缓存 key、JSON 序列化和 `db_session` 的提交 / 回滚语义。测试会导入 `app`，因此需要先装好 `requirements.txt`。导入阶段会读取 `DB_PASSWORD`、`SECRET_KEY`、`ADMIN_USER`、`ADMIN_PASS`；测试文件会为这些变量填入占位值。由于 `app.py` 在导入时会预创建 MySQL 连接池，测试文件会安装内存假连接，因此跑这组单测不需要真实的 MySQL 或 Redis 服务。

```bash
pip install -r requirements.txt pytest
python3 -m pytest tests/test_core.py -q
```

也可以直接：

```bash
python3 tests/test_core.py
```

仓库 CI（`.github/workflows/ci.yml`）在 push 到 `main` 以及所有 Pull Request 上执行：安装依赖、对仓库内 Python 文件做语法编译检查、再运行上述核心单测。

语法检查命令：

```bash
python3 -m compileall -q -x '(^|/)\.git(/|$)' .
```
