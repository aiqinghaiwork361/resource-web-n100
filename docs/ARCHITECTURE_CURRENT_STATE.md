# VaultDrive 当前代码基线审计

> 审计分支：`refactor/product-experience-v1`
> 基线提交：`26499c8f85557f19b83898aca22011369bf4d2a0`
> 审计日期：2026-12-19
> 范围：GitHub 当前快照中的代码结构与配置；未连接生产数据库或 N100/N200 运行环境。

## 1. 可验证的代码规模

| 项目 | 当前观察 |
|---|---:|
| `app.py` | 8,016 行，Git blob 约 294 KB |
| `@app.route` 装饰器 | 153 处 |
| `app.py` 顶层/嵌套函数定义匹配数 | 291 |
| `index.html` | 约 122 KB |
| `admin.html` | 约 94 KB |
| 自动化测试 | 当前可见核心测试文件为 `tests/test_core.py` |

旧版 `ARCHITECTURE_REPORT.md` 中的 2,629 行、69 个路由、84 个函数等数字不代表当前快照，不能作为本次重构的基准。

## 2. 已有基础（重构时必须保留）

- Flask 3.x + Gunicorn 入口：`app:app`。
- MySQL 连接池与 `db_session()` 上下文管理器。
- Redis 缓存、资源缓存失效与图片代理缓存。
- Flask-WTF CSRF、会话配置、安全响应头相关逻辑。
- bcrypt 密码哈希，并保留旧 SHA256 校验兼容逻辑。
- Celery + Redis 的死链检测任务流水线。
- `services/` 已有清理、去重、主页动态、链接检测、订阅推送等服务。
- Docker Compose 使用非 root 用户、只读根文件系统、tmpfs 与持久化数据卷。
- 已有 GitHub OAuth、Telegram 登录/绑定、收藏、订阅、搜索历史、推荐、分享、资源导入与死链管理等业务接口。

## 3. 当前主要结构问题

### 后端
- 153 个路由装饰器集中在单一 `app.py`，路由、认证、缓存、数据库、第三方集成和任务编排仍有较强耦合。
- `app.py` 包含约 291 个函数定义匹配项，文件职责边界不清晰。
- 静态扫描发现约 155 处 `get_db()` 调用文本匹配、12 处裸 `except:`；需逐项区分事务语义和预期降级，不应机械替换。
- `db_session()` 已存在，但尚未成为全项目统一的数据访问边界。
- 部分 Celery/后台任务已有服务模块，仍需梳理哪些逻辑留在 Flask 入口、哪些应移入 task/service。

### 前端
- 前台 `index.html`、后台 `admin.html` 是大体量单页文件，页面结构、事件绑定、网络请求和展示逻辑需要分离。
- CSS 已有 tokens/base/theme/admin 等多层历史样式；同一控件可能被多处覆盖，语义颜色存在不一致。
- 前台存在全局函数与内联事件处理；应先抽 API client 与基础 UI 模块，逐步迁移，不能一次性更换所有 DOM ID。
- 前台与后台尚未形成一致的表单、状态、提示、弹窗和空状态组件规范。

### 测试与交付
- 现有 `tests/test_core.py` 主要验证密码、角色、跳转 URL、缓存键、JSON 序列化和 DB 上下文语义。
- 需要补充路由/API 集成测试、权限矩阵、任务幂等性、数据库迁移和前端关键交互 smoke tests。
- 本次通过 GitHub 读取源文件，未在真实部署环境运行 pytest、Docker build 或端到端测试；后续验收必须补足。

## 4. 建议重构顺序

1. **冻结契约**：导出 153 个路由、方法、鉴权要求、请求/响应字段和关键数据表；建立 API 合约测试。
2. **前端低风险统一**：统一 token 和公共控件，再逐页抽离 JS；保持现有 API、DOM 钩子和 PWA 能力。
3. **提取服务层**：按资源、搜索、用户、导入、死链、TMDB 分组；service 不依赖 Flask request/session。
4. **提取 Blueprint**：先迁移低耦合路由，保留原 URL 与权限装饰器；最后迁移 admin 大模块。
5. **数据层治理**：统一连接生命周期、事务边界、SQL 参数绑定、分页与索引；每个 schema 变更配迁移脚本。
6. **任务层治理**：任务幂等、可取消、限并发、可观测；保持 Redis/Celery 队列与现有运维命令兼容。
7. **发布验收**：pytest、API 回归、Docker build、N100/N200 compose 启停、备份恢复与旧数据兼容。

## 5. 本轮已提交的体验层改动

- 新增 `static/css/product-refinement.css`，作为旧样式之上的渐进式视觉统一层。
- 前台 `index.html` 与后台 `admin.html` 引入该样式表。
- 本次只做视觉层接入，不修改业务 API、数据库结构或登录逻辑。
- 样式需在真实桌面/移动端页面上复核；当前尚未执行浏览器视觉回归。

## 6. 第二阶段：安全基础模块抽离

已在本分支完成一项真实的后端模块化迁移：

- 新增 `security/authz.py`：集中角色归一化与 staff/admin/superadmin 判定。
- 新增 `security/passwords.py`：集中 bcrypt 哈希与旧 SHA256 校验。
- `app.py` 改为从 security 包导入这些函数，保留原有 `hash_password`、`verify_password`、`_norm_role` 等模块级名称，兼容现有调用方。
- 新增 `tests/test_security_modules.py`：直接测试纯安全模块，不需要导入 Flask 单体入口。
- 旧 SHA256 校验只负责验证；成功后的 bcrypt 重哈希持久化仍需在认证服务中实现，不能把“验证兼容”误称为“已自动迁移”。

此步骤刻意不移动路由和会话逻辑，以避免破坏 Flask 装饰器、session、CSRF 和现有 URL 契约。下一批迁移将先抽离无 request/session 依赖的配置、验证和数据访问组件。


## 7. 第三阶段：安全 URL 校验与数据库连接池抽离

本阶段在保持现有 HTTP 与数据库契约的前提下，完成了两处可独立测试的基础设施迁移：

- 新增 `security/url_validation.py`，集中图片代理 URL 的 HTTPS、域名边界、userinfo、DNS 解析及公网 IP 校验。
- `app.py` 从该模块导入校验函数，继续使用原有 `_img_proxy_url_ok` 名称；`/api/img_proxy` 路由、缓存层与回源时禁止跟随重定向的策略未改。
- 新增 URL 校验测试，覆盖恶意域名伪装、userinfo、非 HTTPS、私网解析、DNS 失败和畸形 authority。
- 新增 `database/pool.py`，集中构建 MySQL 配置和 DBUtils 连接池；`app.py` 通过 `build_database_pool()` 初始化，并保留 `DB_CONFIG`、`_pool`、`get_db()` 的兼容入口。
- `db_session()` 仍留在 Flask 入口，保留成功 commit、异常 rollback、finally close 的现有行为；现阶段不将它迁入独立模块，以免破坏既有 monkeypatch/调用约定。
- 新增 `tests/test_database_pool.py`，使用注入的 fake driver/pool 验证环境变量映射、DictCursor、连接池容量与会话初始化 SQL，不连接真实数据库。
- GitHub Actions 已增加数据库池配置测试步骤。最新工作流运行结果尚未返回；不能据此宣称 CI 已通过。

当前 `app.py` 已从 8,016 行基线降至约 7,896 行。路由拆分、完整数据库 repository/service 层、前后台 JS 模块化和真实设备验收仍未完成。

- 新增 `utils/json_serialization.py`，抽离 datetime/date/time、timedelta、Decimal、bytes 的 JSON 兜底转换；`app.py` 保留 `_json_default` 名称作为导入别名，缓存序列化调用方不变。
- 新增 `tests/test_json_serialization.py`，覆盖日期时间、Decimal、字节与未知类型回退；GitHub Actions 已增加该测试步骤。

- 新增 `utils/cache_keys.py`，抽离 Redis 可扫描命名空间的确定性缓存键生成；`app.py` 保留 `_make_cache_key` 别名，既有缓存键格式不变。
- 新增 `tests/test_cache_keys.py`，验证键稳定性、命名空间和参数区分；CI 增加该测试步骤。

- 前端首批脚本拆分：新增 `static/resource-utils.js`，迁出 `cleanTitle`、`sourceKey`、`getSourceColor`、`detectSource`、`getSourceName` 五个无 DOM 依赖函数；`index.html` 在主控制器脚本之前同步加载它们，保留全局函数名以兼容现有调用点。
- 本次从首页主内联脚本迁出约 3.1 KB 逻辑；GitHub Actions 增加 `node --check` 语法检查。尚未完成浏览器交互和移动端视觉回归。
