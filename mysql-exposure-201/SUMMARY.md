# 192.168.0.201 暴露面评估（只读探查报告）

- 探测时间：2026-09-22 06:0x UTC
- 探测方：本机 N200（工作目录 /vol1/1000/docker/resource_web），探测源地址 **192.168.0.202**
- 目标：**N100 server（Samba TRIM）**，MAC `76:f1:d7:09:f9:3f`，ARP REACHABLE，RTT 16–21ms
- 方式：仅 TCP 连接 + 协议握手 + 只读查询。**未做任何口令尝试/爆破、未执行任何 SQL、未写入任何数据。**

## 1. 本机 → 目标的可达性

| 项 | 值 |
|---|---|
| 路径 | **ZeroTier 私有网络** |
| 网络名 / ID | `home` / **166359304eabc575**（PRIVATE, managed routes, MTU 2800） |
| 本机 ZT 身份 | 节点 `723ee15e5f`，ZeroTier **1.16.2**，ONLINE，9 peers |
| 本机 ZT 地址 | 192.168.0.202/24（接口 `zteyw7f5j3`，TUN） |
| 目标 ZT 地址 | 192.168.0.201（目标自身也开放 9993 = ZeroTier 服务端口） |
| 路由 | `192.168.0.0/24 dev zteyw7f5j3`（非物理局域网，隧道对端在远端） |
| 容器侧 | `resource_web` 容器同样可直连目标全部端口（Redis 亦返回 +PONG） |

**含义：可达性不取决于物理位置/VLAN，而取决于"是否是该 ZeroTier 网络的成员"。**

## 2. 服务版本标识（71 个 TCP 端口开放，两轮扫描 + 容器侧复核确认）

| 端口 | 服务 / 版本 | 认证 | 备注 |
|---|---|---|---|
| **3306** | **MariaDB 10.11.18**（Debian 12，`5.5.5-` 兼容前缀） | **需要密码** | auth plugin `mysql_native_password`；**不支持 TLS**（capabilities `0x81fff7fe` 无 `CLIENT_SSL`） |
| 13306 | **MySQL 5.7.44**（同机第二实例） | 需要密码 | 支持 TLS |
| 22 | OpenSSH 9.2p1 Debian-2+deb12u5 | publickey,password | — |
| 80 / 443 | nginx（302 Moved Temporarily） | — | 反向代理角色 |
| 445 | Samba（"N100 server (Samba TRIM)"） | **匿名会话可建立** | 匿名仅见 IPC$，未见文件共享 |
| 111 / 2049 / 35487 / 36823 / 38253 / 54627 / 58153 | rpcbind + NFS + mountd + nlockmgr | — | `showmount -e` 无导出 |
| **6379** | **Redis 7.0.15** | **无认证** | `PING → +PONG`（主机与容器均确认） |
| 5672 / 25672 / 4369 | RabbitMQ AMQP 0-9-1（SASL PLAIN / AMQPLAIN） | 需凭据 | — |
| **9090** | **mihomo v1.19.30 控制 API** | **无认证** | `/version /configs /proxies /connections` 全部 HTTP 200 |
| 11434 | Ollama | 无认证 | — |
| **5000 / 5001** | **VaultDrive（resource_web 本体，gunicorn）** | — | 即资源浏览站 |
| 7890–7894 | 代理端口组（含 mihomo mixed） | — | 7890 作 HTTP_PROXY 被本机 .env 使用；对外直接请求返回 400（非开放正向代理） |
| 3002 / 3008 / 3051 / 3333 / 4533 / 5011 / 5022 / 5050 / 8890 / 8899 / 12366 / 13000 / 13001 / 13800 / 15244 / 17001 / 18082 / 18317 / 18318 / 18328 / 19092 / 19093 / 19991 / 25500 / 49152 / 7005 / 7725 / 7726 / 7863 / 8005 / 8024 / 8099 / 8317 / 8501 / 8540 / 8787 / 8790 / 5005 / 5006 / 9993 / 5438 / 5666 / 5667 | 各类面板/API（VaultDrive、Rainform、Bitmagnet、Arena OS、RomM、PanSou、TG Sync、GroupBot、subconverter、UPnP 等） | 混合 | 多数无 TLS |

## 3. 3306 是否需要密码认证 —— **需要**

两次只读握手探测（均为单次，无任何爆破）：

| 探测 | 服务器响应 |
|---|---|
| 伪造用户名 `exposure_probe_zz9` + 空密码 | `ERROR 1045: Access denied for user 'exposure_probe_zz9'@'192.168.0.202' (using password: NO)` |
| 空用户名 + 空密码 | `ERROR 1698: Access denied for user ''@'192.168.0.202'` |

- 1045/1698 表明 **不存在可用的免密/匿名账户**，认证被强制执行。
- 服务器日志中来源地址为 `192.168.0.202` —— 再次印证流量经 ZeroTier 叠加网。
- **3306 无 TLS**：DB 凭据与 181,458 条资源数据（含网盘提取码）在叠加网中以明文传输。

## 4. "本机可连" 是否意味着更大的暴露 —— **是，且显著**

1. **信任域是叠加网，不是局域网。** 可达范围 = ZeroTier 网络 `home`（166359304eabc575）的全部成员。本机可见 9 个 peer。任何获得该网络准入的节点（被入侵的任意成员设备、或网络中新增的设备）都能访问 201 的 **全部 71 个端口**。
2. **3306 只是冰山一角。** 同机还有 **无认证 Redis（6379）**、**无认证 mihomo 控制 API（9090，可读/改代理配置、读实时连接）**、匿名 SMB（445）、NFS/rpcbind、RabbitMQ、Ollama 及十余个无 TLS 面板/API。
3. **无认证 Redis 是当前最高危项**：典型攻击链可达文件写入/内存读取/横向移动。
4. **201 是本机流量的中间位置**：本机 `.env` 将 `HTTP(S)_PROXY` 指向 `192.168.0.201:7890`，出网流量经 201；同时 201 具备 nginx 反代（80/443）。
5. **本机也是叠加网成员且 `ip_forward=1`、为 Docker 宿主**：本机的容器（resource_web 等）也能直连 201 的全部端口 —— 暴露是双向的。
6. 应用侧：`DB_HOST=192.168.0.201`、`DB_PORT=3306`、`DB_NAME=pan_resource`、`DB_USER`（已脱敏）、`DB_PASSWORD` 存于 `/vol1/1000/docker/resource_web/.env`；容器实测可连 3306。

## 5. 建议（防御向，按优先级）

1. **收紧 ZeroTier 网络**：核对 `166359304eabc575` 的成员清单与授权设备；配置 Flow Rules 仅放行必要端口；确认无未授权节点。
2. **立即处理无认证服务**：Redis 加 `requirepass` 并限制 bind；mihomo 9090 加 `secret` 且仅监听 `127.0.0.1`。
3. **数据库**：为 MariaDB 启用 TLS（或把 DB 账号来源限制为 `192.168.0.202/32`）；**轮换 DB 密码**（其曾在无 TLS 通道中传输）。
4. **收敛端口**：关闭/本地化 SMB 匿名、NFS、RabbitMQ、Ollama 与各类面板（仅保留必需入口）。
5. **审计**：检查 201 上 Redis/mihomo/SMB 的访问日志，确认此前无未授权读取。

## 6. 产物

- `probe_mysql.py` / `mysql_probe_report.json` — 握手与认证探测
- `scan_host.py` / `port_scan_report.json` — 全端口扫描 + banner
- `probe2.py` / `probe2_report.json` — 二轮确定扫描 + 服务指纹 + 认证探测
- `target_cert.der`（若 TLS 可用时保存；本目标 3306 不支持 TLS，未生成）
