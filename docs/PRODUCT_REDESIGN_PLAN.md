# VaultDrive 产品体验与架构升级方案

> 分支：`refactor/product-experience-v1`
> 基线：`main` 当前快照（2026-12-19）
> 原则：渐进式重构、保留业务能力、兼容 N100/N200 部署与现有数据。

## 1. 产品定位

VaultDrive 是影视与网盘资源发现、检索、收藏和可用性管理平台。升级目标不是简单换色，而是把“搜索入口 + 资源发现 + 个人空间 + 运营后台”做成一致、清晰、可持续扩展的产品。

核心用户路径：
1. 首页发现内容或直接搜索。
2. 搜索结果按资源类型、网盘来源、画质、年份和可用状态筛选。
3. 查看资源详情、复制/打开分享链接、收藏。
4. 登录后使用收藏、订阅、搜索历史和个人推荐。
5. 管理员在后台管理资源、导入队列、死链巡检、用户、过滤词和系统配置。

## 2. UI/UX 设计方向

### 品牌与视觉
- 采用克制的“媒体资料库”视觉语言：暖白/石墨双层级表面、琥珀色作为唯一主强调色。
- 减少大面积渐变、发光、玻璃拟态和装饰动画；让海报、标题、资源状态成为视觉重点。
- 建立统一设计 token：颜色、字号、间距、圆角、阴影、层级、动效时长。
- 统一按钮、输入框、筛选器、标签、卡片、表格、弹窗、空状态、加载骨架和通知反馈。
- 明确键盘焦点、hover/active/disabled 状态；支持窄屏、触控和减少动态效果偏好。

### 前台信息架构
- 首页：品牌搜索、快捷分类、热门/最新/精选内容、最近更新、个人动态入口。
- 搜索：固定搜索条件区、筛选面板、排序、结果数量、分页/渐进加载、清晰的无结果与错误状态。
- 资源卡片：海报、标题、年份/类型、来源数量、可用状态；避免信息重复和过度角标。
- 资源详情：来源分组、链接状态、复制/打开操作、收藏、举报/反馈。
- 个人中心：收藏、订阅、订阅更新、历史记录、账户安全。
- 登录：简洁表单、明确错误提示、可访问性与移动端适配。

### 管理后台信息架构
- 总览：资源总量、今日新增、待处理导入、死链率、搜索趋势与系统健康。
- 资源管理：组合筛选、批量选择、批量测活/删除、分页、操作确认与结果反馈。
- 导入中心：队列状态、失败原因、重试、审核、批量处理。
- 死链中心：任务进度、检测批次、异常明细、重试与安全删除。
- 用户与权限：用户状态、角色、登录/操作审计。
- 运营配置：过滤词、来源配置、公告、订阅推送与系统设置。
- 后台侧栏、表格、表单、状态色和操作反馈与前台共享同一套 token。

## 3. 架构目标

保留 Flask、MySQL、Redis、Celery、原生 JavaScript 和 Docker。当前项目已有 bcrypt/旧 SHA256 迁移兼容、CSRFProtect、Redis 缓存、Celery 任务模块及服务层；旧版架构报告中部分“尚未实现”的判断已过时，重构以当前代码为准。

目标目录（按迁移节奏落地，不一次性搬空）：

```text
resource_web/
  __init__.py                 # create_app 工厂、扩展初始化
  config.py                   # 环境配置与校验
  extensions.py               # DB/Redis/CSRF 等扩展
  middleware/
    security.py               # 安全头、限流、会话策略
    compression.py            # 响应压缩
  routes/
    auth.py
    resources.py
    search.py
    favorites.py
    profile.py
    public.py
    admin/
      dashboard.py
      resources.py
      imports.py
      deadlinks.py
      users.py
      settings.py
  services/
    resource_service.py
    search_service.py
    import_service.py
    availability_service.py
    account_service.py
  repositories/
    resources.py
    users.py
    favorites.py
  integrations/
    tmdb.py
    cloud_drives/
  tasks/
    celery_app.py
    deadlinks.py
  utils/
    db.py
    cache.py
    validation.py
app.py                         # 兼容入口：导出 app，供 gunicorn app:app 使用
templates/                     # 页面模板（按风险与收益逐步迁移）
static/
  css/
    tokens.css
    components.css
    pages/
  js/
    core/
    pages/
tests/
  unit/
  integration/
  smoke/
migrations/
docs/
```

### 依赖规则
- routes 只处理 HTTP 参数、鉴权、响应；不得承载复杂业务和跨表 SQL。
- services 承载用例与事务编排；不依赖 Flask request/session。
- repositories 负责 SQL 与数据持久化；统一参数化查询。
- integrations 封装第三方 API、网盘差异和超时/重试。
- tasks 只调度后台任务，通过 services/integrations 执行业务。
- 前端页面通过统一 API client 调用后端；页面状态与 DOM 渲染分离，逐步消除全局函数和重复事件绑定。
- `app.py` 保留兼容入口，确保现有 Gunicorn 命令不变。

## 4. 功能升级清单

### 用户侧
- 搜索：关键词联想、搜索历史、热门词、筛选组合、排序、空结果建议。
- 资源：来源分组、存活状态、复制链接、打开链接、收藏、反馈。
- 个人空间：收藏管理、订阅管理、订阅更新、历史记录、账户安全。
- 发现：热门/最新/分类内容、内容卡片骨架、图片懒加载与失败占位。
- 体验：移动端导航、操作 toast、错误恢复、离线/PWA 状态提示。

### 管理侧
- 总览：指标口径统一、趋势可读、队列/任务健康状态。
- 资源：筛选、排序、批量操作、操作审计、危险操作二次确认。
- 导入：队列可观测、失败原因、重试和去重提示。
- 死链：任务进度、可取消/可重试、检测结果可追溯。
- 用户：角色/状态管理、审计日志。
- 设置：配置分组、输入校验、敏感字段脱敏、保存结果反馈。

## 5. 安全与可靠性要求

- 任何密钥、OAuth secret、数据库密码只从环境/密钥管理读取；禁止提交 `.env`、数据目录、日志、字体二进制和生产备份。
- SQL 全部使用参数绑定；动态排序/列名使用白名单映射。
- 保持 CSRF 防护；所有管理 API 执行服务端权限校验。
- 登录密码继续使用 bcrypt；成功验证旧 SHA256 后应完成持久化升级，而非仅返回验证成功。
- 对外请求设置超时、重试上限和域名/IP 校验；图片代理与资源链接检测防 SSRF。
- Redis 不可用时明确降级，不得让缓存故障破坏核心读写。
- 后台任务必须幂等、限并发、可追踪，避免重复调度与无限重试。
- 日志脱敏，不记录密码、token、Cookie 和完整敏感 URL。

## 6. 迁移与验收策略

每个阶段独立提交、可回滚；不删除旧 API、不改数据库语义，除非有迁移脚本和兼容期。

1. 基线：盘点路由、数据表、前端事件、部署变量；建立 smoke tests。
2. 设计系统：统一 tokens/components，先修复前台/后台视觉冲突。
3. 前端模块化：抽 API client、状态/渲染工具和页面模块，保持现有 DOM ID/API 契约。
4. 后端分层：先抽无副作用工具与 service，再按 Blueprint 分组迁移路由。
5. 数据访问：统一连接生命周期、事务与 SQL 参数；补 schema 版本检查。
6. 功能完善：优先搜索/资源详情/个人空间，再管理端队列与巡检。
7. 验收：pytest、静态检查、API 冒烟、Docker build、N100/N200 部署回归、旧数据兼容检查。

## 7. 本轮已确认的现状与风险

- `app.py` 是大型 Flask 单体入口（Git blob 约 294 KB）。
- `index.html` 与 `admin.html` 同时承载页面结构和大量内联交互。
- 已存在 `services/`、Celery、Redis、CSRF、bcrypt、Docker 非 root/只读根文件系统等基础，不应在重构时回退。
- 设计 token 使用暖白/琥珀色，但部分基础样式仍有黑色搜索框、红色选中态、旧版深色注释等残留，需统一语义颜色。
- `ARCHITECTURE_REPORT.md` 是旧报告，包含与当前代码不一致的判断；后续应按当前分支代码逐项核实，不能照单全收。
- 仓库 README 当前为空；应在项目功能和部署命令核实后补齐。
- N100 快照明确排除了环境变量、数据、日志和字体文件；提交必须继续保持该边界。
