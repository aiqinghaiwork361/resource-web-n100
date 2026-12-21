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


## 8. 第四阶段：前后台模块边界、系统路由与设置数据层

本轮继续在独立重构分支落地了以下代码迁移：

### 前端模块
- 新增 `static/admin-utils.js`，将后台 HTML 转义、数字格式化、来源颜色映射收敛到 `window.AdminUtils`；`admin.html` 通过独立脚本加载，并以解构别名维持旧调用点。
- 新增 `static/admin-api.js`，将后台统一 API 请求器迁出内联脚本，收敛到 `window.AdminApi.api`；`admin.html` 保留 `api` 局部别名，现有页面业务函数不需要改调用方式。
- 新增 `static/admin-dashboard.js`，将后台仪表盘加载、增长展示、趋势图与分布列表渲染迁出约 5.8 KB 逻辑；通过 `AdminDashboard.create(dependencies)` 注入 API 与格式化函数，页面保留原有函数名调用契约。
- 新增 Node 测试覆盖 HTML 转义、数字格式化、来源颜色、CSRF Header、写请求 body、401 跳转与仪表盘模块导出契约。
- 前台已有 `static/resource-utils.js`；前后台现在都开始形成独立静态脚本模块，但大部分页面控制器、DOM 渲染和事件绑定仍在 HTML 内联脚本中，尚未完成整体模块化。

### Flask 路由
- 新增 `routes/public_pages.py`，将 `/terms`、`/disclaimer`、`/profile`、`/profile.html`、`/api-docs` 与 `/api-docs.html` 从 `app.py` 迁出，保留 URL、endpoint 名称、登录跳转和页面缓存策略。
- 新增 `routes/system.py`，将 `/api/csrf-token` 与 `/api/health` 迁出；通过依赖注入传入数据库连接工厂和 CSRF token 生成器，保持原路径与响应字段。
- 健康检查现在在 finally 中归还数据库连接，避免查询异常时连接未关闭。
- 新增 Flask test-client 测试覆盖 public pages、CSRF token 和 health API；另有 AST 合约测试锁定后台设置路由、后台页面权限与积分调整接口的 admin/CSRF 装饰器。
- 目前只迁移了低耦合公共/系统路由；Telegram、用户、资源、导入、死链和后台管理路由仍待按业务域迁移，不能视为路由拆分完成。

### Repository / Service
- 新增 `repositories/settings.py`：封装 settings 表的 SQL 读取与连接归还。
- 新增 `services/settings_service.py`：封装环境变量优先、数据库兜底、默认值与 TMDB Key 必填规则。
- `app.py` 的 `_get_setting` 和 `_get_tmdb_api_key` 保留原函数签名，内部委托 SettingsService，兼容已有调用点。
- 新增单元测试覆盖环境变量优先级、数据库 fallback、异常降级、连接关闭与 TMDB Key 缺失。

### 当前边界与验证
- 本轮没有迁移数据库 schema，也没有连接生产 MySQL/Redis。
- API 路由安全合约测试目前验证源码中的路径、HTTP 方法和关键装饰器；系统端点及公共页面使用 Flask test-client 实际调用。
- 新增 CI 步骤：settings repository/service、public page routes、system API routes、API route security contracts、admin JS utility/API client/dashboard 的 Node 测试与语法检查；测试依赖安装 Flask 与 bcrypt。
- 最新已完成的 GitHub Actions run #65（head `42e351df51e41c10a655d80e0b0283436f641370`）成功；Python 安全/数据库/设置/路由测试、前端 JS 语法检查与 Node 行为测试全部通过。该 run 覆盖本节所述模块与路由迁移。后续若再提交代码，仍需以新 head SHA 的 CI 结果为准。
- `app.py` 当前约 7,798 行，较 8,016 行基线减少约 218 行；这主要来自基础函数与低耦合页面/系统路由迁出，不代表主体业务已模块化。


## 9. 第五阶段：用户收藏功能模块与媒体路由拆分

### 前端用户功能
- 新增 `static/favorites-feature.js`，从首页内联脚本迁出约 7.2 KB 的收藏/追看功能，包括个人中心收藏列表、取消收藏、CSRF token 获取、资源收藏切换、TMDB 追看切换及状态回填。
- 通过 `FavoritesFeature.create({ handleFavoriteBlocked, showToast })` 注入页面交互依赖；`index.html` 保留原有全局函数名，既有 onclick 和页面控制器调用方式不变。
- Node 测试覆盖模块导出契约与 CSRF token 缓存行为；CI 增加模块语法检查和行为测试。

### Flask 媒体路由
- 新增 `routes/media.py`，将 `/api/img_proxy` 和进程内图片缓存实现从 `app.py` 迁出。
- 通过依赖注入传入 Redis 工厂与 SSRF URL 校验器，支持测试时注入 HTTP 客户端。
- 保留原 URL、endpoint 名称、L1 内存/L2 Redis/L3 回源缓存、ETag、缓存头、图片 Content-Type 检查及禁止重定向策略。
- 新增 Flask test-client 回归测试，覆盖缺少 URL、SSRF 拒绝不触发 Redis/回源，以及上游重定向拒绝。

### 尚未完成
- 首页主控制器仍有大量搜索、资源卡片、分页、分类、推荐和弹窗逻辑内联；本轮只迁移收藏/追看边界。
- 后台页面仍有大量业务控制器内联；仪表盘已抽离，但用户、资源、导入、死链、设置等模块仍待迁移。
- Flask 的认证、用户、资源、导入、后台管理业务路由仍有大量留在 `app.py`；媒体路由迁移只是低耦合业务域的第一步。
- 尚未完成完整浏览器端交互测试，也未连接生产数据库或 N100/N200 设备做端到端验收。


## 10. 第六阶段：资源收藏 API 路由迁移

- 新增 `routes/favorites.py`，将 `GET/POST /api/favorites` 与 `DELETE /api/favorites/<rid>` 从 Flask 单体入口迁出。
- 通过依赖注入接收数据库连接工厂、内测群门禁装饰器和 CSRF 扩展；保留原 URL、HTTP 方法、endpoint 函数名、JSON 字段、SQL 行为及连接关闭语义。
- 写请求继续保持旧版 `csrf.exempt` 行为；门禁装饰器仍在路由处理函数外执行，没有绕过内测群校验。
- 新增 `tests/test_favorites_routes.py`，以 Flask test-client 验证列表响应、时间序列化、缺少 resource_id 的 400、用户维度删除条件、写入 commit 与数据库连接归还。
- GitHub Actions 增加该路由测试步骤。该测试尚待最新工作流执行确认。
- 本次只迁移资源收藏 API；TMDB watchlist 仍留在 `app.py`，Repository/Service 数据访问层尚未建立，不能把收藏业务整体宣称为完成。


- 本次收藏 API 迁移提交后的 `app.py` 为 7,705 行（以 GitHub 分支文件当前版本计）；本次删除旧入口路由定义约 45 行，模块与测试分别落在 `routes/favorites.py`、`tests/test_favorites_routes.py`。

## 11. 第七阶段：TMDB 追看清单 API 迁移

- 将 `/api/watchlist` 的列表、写入、删除路由及 `watchlist` 表的幂等初始化逻辑迁入 `routes/favorites.py`，由应用入口统一注册。
- 保留原路径、endpoint、用户隔离条件、字段截断/校验、upsert 行为和 `csrf.exempt` 写请求策略；门禁装饰器仍然保留。
- 新增追看清单测试，覆盖 TMDB ID 校验、写入字段、媒体类型隔离删除及连接关闭。与资源收藏路由共用同一 CI 测试文件。
- 本次未迁移 watchlist Repository/Service，也未改变数据库 schema；表初始化失败仍按旧逻辑继续请求流程，需后续改进为可观测且可控的 schema migration。


## 12. 第八阶段：用户搜索历史 Repository / Service 分层

- 将 `GET/POST/DELETE /api/search_history` 从 `app.py` 迁入 `routes/user_activity.py`，保留原 endpoint、匿名访问响应、登录要求、CSRF 豁免及用户 ID 条件。
- 新增 `repositories/search_history.py`，集中处理按用户聚合查询、写入和清空 SQL；所有数据库连接均在 finally 中归还。
- 新增 `services/user_activity_service.py`，处理最近搜索记录的展示格式，并将路由层与 SQL 解耦。
- 应用入口显式构造 Repository / Service 并注入路由；测试通过 Flask test-client 调用真实路由，并使用伪数据库验证用户隔离、提交、时间格式和连接关闭。
- 该模块只覆盖用户搜索历史；搜索日志收集、点击统计、用户资料和账户认证尚未迁移。

- 当前入口文件经本轮迁移为 7,537 行（以该分支实际文件计）；本次搜索历史从入口迁出约 43 行，用户搜索历史的 SQL 已下沉到 Repository，展示格式由 Service 处理。
- 首轮 CI 发现 Repository 参数化 LIMIT 与旧 SQL 参数契约不一致；已恢复固定 `LIMIT 30`，并增加查询上限断言。修复后的完整 CI 结果待确认。

## 13. 第九阶段：用户账户 Repository / Service 分层

- 新增 `repositories/user_accounts.py`：集中用户列表分页/筛选与统计、角色查询、用户字段更新、创建/删除、GitHub 绑定、个人资料和密码持久化。Repository 负责 SQL、事务提交和连接归还；动态更新字段采用白名单，避免把请求字段直接拼入 SQL。
- 新增 `services/user_account_service.py`：承接管理员/超管之间的账户操作边界、禁止自我提权/自我禁用/自我删除、超管角色限制、Telegram ID 校验、密码长度与旧密码验证、个人资料字段长度等业务规则。
- `app.py` 中用户管理和个人资料 API 改为调用 Service；保留现有 URL、HTTP 方法、endpoint、响应字段、管理员装饰器、个人资料/密码/GitHub 自助解绑接口的 CSRF 豁免行为。
- Repository 通过注入 DictCursor 与连接工厂工作，不依赖 Flask request/session；Service 通过函数注入角色规范化与密码哈希/验证策略。
- 新增 `tests/test_user_account_layers.py`，覆盖 Repository SQL 白名单、连接关闭/提交，以及普通管理员与超管权限矩阵、自身角色修改限制、密码校验与个人资料长度。
- GitHub Actions 已增加该层测试步骤。当前仍需以最新分支 head 对应的 CI 结果确认全部测试通过。
- 本阶段只完成用户账户管理与自助资料/密码相关的分层；登录注册、GitHub/Telegram OAuth 身份生命周期与认证失败限流仍在 `app.py`，资源管理读写仍待建立独立 Repository / Service，尚未完成账户/认证/资源域整体重构。


## 14. 第十阶段：后台资源管理 Repository / Service 分层

- 新增 `repositories/resource_admin.py`：集中后台资源列表筛选/分页/排序与统计查询、单条资源字段更新、批量删除/导出/质量或类型更新的 SQL 和事务。
- 新增 `services/resource_admin_service.py`：集中分页结果组装、可编辑字段白名单、空更新校验、批量操作选择校验与动作白名单。
- `app.py` 保留原有 `/api/admin/resources`、`/api/admin/resources/<rid>`、`/api/admin/resources/batch` URL、HTTP 方法与 `@admin_required`，改由 Service 完成数据操作；写操作成功后继续执行原资源缓存失效，单条编辑继续记录操作日志。
- 排序列与更新列均使用 Repository 白名单；查询值仍通过参数绑定，不将用户输入拼接为 SQL 标识符。
- 新增 `tests/test_resource_admin_layers.py`，覆盖筛选/分页/排序降级、连接归还、更新提交、空更新拒绝及批量操作选择/动作校验。
- GitHub Actions 已增加资源管理层测试步骤，需等待当前 head 的完整工作流结果。
- 当前只分层后台资源列表、单条编辑和批量操作；首页公开资源查询、导入管线、资源详情、死链检查、去重与聚合接口尚未迁移。


## 15. 第十一阶段：本地密码认证 Repository / Service 分层

- 新增 `repositories/authentication.py`：封装用户名/邮箱账号查询、密码哈希更新与最后登录时间写入；数据库连接均在 finally 中归还。
- 新增 `services/authentication_service.py`：封装账号状态判断、密码验证和旧 SHA256 成功登录后的 bcrypt 升级。
- `/login` 的限流、失败计数、Telegram 内测群门禁、Telegram 超管提升、Session 写入、next 跳转与 JSON/表单响应仍由 Flask 入口负责；凭据读取、验证和密码升级委托给 AuthenticationService。
- 明确锁定安全不变量：只有旧密码验证成功后才允许写入 bcrypt；错误密码、禁用账号或不存在账号均不会触发哈希升级。
- 新增 `tests/test_authentication_service.py`，覆盖用户名/邮箱查询、连接关闭、成功迁移、错误密码不迁移、禁用账号与最后登录记录。
- CI 已增加认证层测试步骤；OAuth 与 Telegram 第三方登录、注册/邮箱验证码、账号绑定及完整登录路由回归仍需继续迁移和验收。


## 16. 第十二阶段：已分层路由迁出与公开资源查询分层

- 将已完成 Repository / Service 分层的后台资源管理、用户账户/个人资料、系统设置路由从 `app.py` 迁入 `routes/admin_resources.py`、`routes/user_accounts.py`、`routes/settings.py`。注册方式与既有 `routes/favorites.py`、`routes/media.py`、`routes/user_activity.py` 一致：由应用入口注入依赖并保留原 URL、HTTP 方法、endpoint 函数名、管理员装饰器与 CSRF 豁免。
- 设置读写补齐到既有分层：`repositories/settings.py` 增加全量读取与批量 upsert，`services/settings_service.py` 负责敏感值脱敏、空密钥跳过和用户名去 `@`；后台设置路由只处理鉴权、Telegram 状态拼装与响应。
- 新增 `repositories/resources.py`、`services/resource_service.py`、`routes/resources.py`，承接公开资源列表、详情、来源标签与来源统计。列表缓存、COUNT 缓存、过滤词条件、访客提取码屏蔽、空结果在线搜索触发和响应字段保持原契约；写库后的资源缓存失效仍由入口与后台写路由调用。
- `app.py` 继续作为 `gunicorn app:app` 兼容入口。本阶段完成后入口文件为 6,716 行，较本阶段开始时的 7,135 行减少 419 行。
- 新增 `tests/test_resource_layers.py`、`tests/test_resource_routes.py`、`tests/test_admin_resource_routes.py`、`tests/test_user_account_routes.py`、`tests/test_settings_routes.py`，并扩展 `tests/test_api_route_contracts.py` 扫描 `routes/` 中的路径、endpoint 与装饰器。GitHub Actions 已登记上述测试步骤。
- 本阶段未迁移登录注册、OAuth/Telegram、导入队列、死链、首页聚合与 TMDB 路由；这些接口仍留在 `app.py`。
