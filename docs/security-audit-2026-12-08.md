# 网络安全审计 — FFXIV固定队工具 0.2.0（Electron / 网页服务器）

- 审计时间：2026-12-08
- 适用版本：0.2.0（审计时为 0.2.0-beta，代码一致）
- 审计对象：Electron 桌面端内置网页服务器、FastAPI 后端、静态前端、便携版数据目录
- 审计方式：源码静态审查、FastAPI 路由依赖审计、本机 HTTP 探测、打包产物冒烟
- 结论：**没有发现可直接绕过管理员鉴权的远程漏洞**；主要风险集中在“网页服务器暴露范围”“明文 HTTP”“默认口令 / 无限尝试”“本地数据与密钥保护”。**建议以个人 / 固定队自用为主，不要将网页服务器直接暴露到公网。** 本次已顺手修复两个低风险项（桌面版 API 文档暴露、安全响应头缺失），其余需要产品或部署决策。

> **使用建议（自用为主）**
> 本项目默认在 Electron 内通过 `127.0.0.1` 使用，网页服务器默认关闭。除非明确需要让队友通过浏览器查看，否则不要开启；更不要把网页端口直接映射到公网。需要远程访问时，优先使用 VPN / Tailscale 等私有网络，或 HTTPS 反向代理并自行加认证。下文的风险项按“最坏情况”（开启网页服务器并暴露到不可信网络）列出，供部署时逐项确认。

---

## 1. 网络暴露面

Electron 启动内置后端时按网页服务器开关设置监听地址：

```text
网页服务器关闭（默认）：FFXIVSP_HOST=127.0.0.1
网页服务器开启：      FFXIVSP_HOST=0.0.0.0
FFXIVSP_GUEST_ONLY=1
FFXIVSP_DESKTOP_TOKEN=<每次启动随机 32 字节>
```

即：默认只有 Electron 内部通过回环地址访问；用户在系统设置手动开启后，网页服务器才监听所有网卡。浏览器访问同一端口时没有桌面令牌，只能进入游客模式。

当前测试实例 `18097` 同样监听 `0.0.0.0:18097`。

---

## 2. 发现

### 严重度：高

#### H1. 网页服务器开启后对所有网卡开放，防火墙规则为所有网络配置文件（默认已关闭）
- 证据：Electron `FFXIVSP_HOST=0.0.0.0`；防火墙脚本使用 `profile=any`（[main.js](ElectronBuild/apps/ffxiv-staticparse/src/main/main.js)，Electron 外壳工程）。
- 影响：一旦用户同意 UAC 放行，**公用 Wi-Fi / 不可信网络**也能访问网页服务器；所有 `access_mode=public` 的项目（含项目备注、名册、战斗记录、DPS、FFLogs 报告链接）对该网络可见。
- 建议：
  - 防火墙规则改为 `profile=private,domain`，公用网络默认不放行；
  - 或增加「允许局域网访问 / 允许公用网络」开关，默认关闭；
  - 在系统设置明确提示“公开项目 = 同网络任何人都能看”。
- **2026-12-09 调整**：网页服务器已改为**默认关闭**，关闭时后端只绑定 `127.0.0.1`；用户手动开启后才绑定 `0.0.0.0`。H1 剩余风险是“开启后防火墙规则仍为 `profile=any`”，建议继续按上面收紧。

#### H2. 局域网访问是明文 HTTP；口令模式与管理员 Cookie 可被同网段嗅探
- 证据：后端只提供 HTTP；管理员 Cookie 与项目口令 Cookie 均为 `secure=False`（[auth.py](../backend/app/api/auth.py:35)、[projects.py](../backend/app/api/projects.py:614)）。
- 影响：同一 Wi-Fi / 交换机下的攻击者可嗅探项目访问口令、管理员 Cookie（普通服务器模式），以及所有游客数据。Electron 管理员令牌只发往回环地址，不在 LAN 明文传输，这一点是安全的。
- 建议：
  - 对非回环访问强制 HTTPS（反向代理 / Caddy / nginx），或只允许回环访问；
  - 使用 HTTPS 时把 Cookie 改为 `Secure`；
  - 不要在不可信网络使用项目口令模式。

### 严重度：中

#### M1. 普通服务器模式存在默认管理员口令，且登录 / 项目口令无速率限制
- 证据：`FFXIVSP_ADMIN_PASSWORD` 默认 `admin123`（[config.py](../backend/app/core/config.py:60)）；`/admin/login` 与 `/projects/{id}/access` 没有失败次数限制或锁定（[auth.py](../backend/app/api/auth.py:26)、[projects.py](../backend/app/api/projects.py:606)）。
- 影响：普通服务器模式暴露在 LAN 时，默认口令可直接登录；即使改了口令，也可被持续爆破。scrypt 只降低单次尝试速度，不防持续尝试。
- 补充：Electron 桌面版登录被禁用，且启动时注入随机管理员口令，因此**打包桌面端不受默认口令影响**。
- 建议：首次启动强制设置口令；为登录 / 解锁增加按 IP 的速率限制与失败锁定；普通服务器模式不要使用默认值。

#### M2. FFLogs Secret 与会话签名密钥明文存在 SQLite
- 证据：`app_setting` 表保存 `fflogs_client_secret`、`secret_key`（[main.py](../backend/app/main.py:27-36)）；`secret_key` 可伪造普通服务器模式的管理员 / 项目 Cookie。
- 影响：便携版 `data/` 被复制、放在共享目录、或备份泄露时，FFLogs 凭证与会话签名密钥一起泄露。
- 建议：data 目录使用当前 Windows 用户 ACL；不要把便携版放在共享盘；后续可用 DPAPI 加密 secret 字段；备份文件按敏感文件管理。

#### M3. 普通服务器模式暴露 Swagger / ReDoc / OpenAPI
- 证据：本次审计时 `GET /docs`、`GET /openapi.json` 返回 200；OpenAPI 约 148 KB，列出全部管理接口。
- 已修复：桌面版（`guest_only`）现在关闭 `/docs`、`/redoc`、`/openapi.json`；普通服务器模式仍保留，便于开发。
- 建议：正式部署时也关闭，或仅管理员可访问。

#### M4. 公开项目返回完整 `ProjectOut`，包含项目备注等自由文本
- 证据：`/api/v1/projects/public` 与公开项目读取接口复用 `ProjectOut`，其中含 `note`、名册、战斗指标、报告链接等（[projects.py](../backend/app/api/projects.py:85)）。
- 影响：用户把项目设为“公开”时，备注里如果写了内部安排、账号信息、请假原因等，会一并暴露给游客。
- 建议：为游客使用独立 DTO（只含名称、副本、进度等展示字段），或至少在 UI 明确“公开项目备注对游客可见”。

#### M5. 缺少安全响应头
- 证据：审计时响应无 `X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、CSP。
- 已修复：新增 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy`（[main.py](../backend/app/main.py:68)）。
- 仍缺 CSP：前端有内联主题脚本和大量内联样式，直接加严格 CSP 可能破坏报表导出；建议后续用 nonce 逐步收紧。

#### M6. 没有 Host 头校验，存在 DNS rebinding 风险
- 证据：未使用 `TrustedHostMiddleware`，任意 `Host` 都会被接受。
- 影响：恶意网站可把自己的域名 rebind 到 `127.0.0.1:端口`，以同源方式读取游客公开数据。由于管理员令牌与 Cookie 不随该域名发送，不能直接获得管理员权限；影响主要是公开数据被第三方页面读取。
- 建议：加入 Host 白名单（localhost、局域网 IP、自定义域名）；自定义域名通过 Electron 启动参数传给后端。

### 严重度：低

#### L1. 管理员令牌存在于后端进程环境变量
- 设计：每次启动随机生成、仅注入回环请求、常量时间比较；这是当前 Electron 管理员模式的核心。
- 风险：同一 Windows 用户下的其他进程可读取进程环境变量；但同一用户本来也能读 `data/` 数据库，因此属于本地信任边界内。
- 建议：保持；不要把令牌写入日志 / 配置文件 / 前端。

#### L2. 测试实例 18097 监听 0.0.0.0 且使用真实数据
- 现状：本机 `netstat` 显示 `0.0.0.0:18097` 正在监听，数据目录为 testcase 数据。
- 建议：不测试时停止实例；不要把测试实例长期暴露在办公室 / 公用网络；为测试数据单独使用低权限账户或隔离网络。

#### L3. 普通服务器模式 Cookie 有效期较长
- 证据：管理员 7 天、项目口令 30 天；`secure=False`。
- 建议：HTTPS 下启用 `Secure`；对高敏感项目使用更短 TTL。

---

## 3. 已验证的安全设计（做得好的部分）

1. **Electron 进程隔离**：`contextIsolation: true`、`sandbox: true`、`nodeIntegration: false`；preload 只暴露白名单 IPC。
2. **导航白名单**：窗口只允许当前端口的 `127.0.0.1/localhost`，外链交给系统浏览器。
3. **管理员令牌**：每次启动随机 256 位；只对回环 + 当前端口的请求注入；后端用 `hmac.compare_digest` 校验。
4. **游客模式强制**：`guest_only` 下忽略所有管理员 Cookie，只认桌面令牌；登录 / 退出 / 改口令接口直接 403。
5. **写接口鉴权**：自动审计全部 POST/PUT/PATCH/DELETE，除登录、退出、项目口令解锁、已下线的逐场位置写入外，全部要求 `current_admin`。
6. **无 CORS**：未配置 CORS 中间件，浏览器跨源读取被默认阻止；恶意网页无法读取 API 响应。
7. **静态文件**：`StaticFiles` 挂载，无用户可控路径拼接；未发现目录穿越。
8. **日志脱敏**：`applog` 会把 token / cookie / password / secret 值替换为 `***`。
9. **密码哈希**：管理员与项目口令均使用 scrypt + 随机盐。
10. **桌面版 API 文档**：本次修复后，`guest_only` 下 `/docs`、`/openapi.json` 返回 404。
11. **安全响应头**：本次修复后，所有响应带 nosniff / DENY / no-referrer / Permissions-Policy。

---

## 4. 修复与验证

本次已修改：

- [main.py](../backend/app/main.py:57)：桌面版关闭 Swagger / ReDoc / OpenAPI；新增基础安全响应头。
- 重新构建 Python 后端与 Electron 便携版；当前最终便携版 SHA256：`DFF5085A6D641DE94196DD44762D2001642D2142C9C17DAA5A9DFD244563214C`。
- 验证：桌面模式 `/docs`、`/openapi.json` 返回 404；`/api/v1/health` 返回 nosniff / DENY / no-referrer / Permissions-Policy；普通模式 `/docs` 仍为 200（见 M3）。

验证建议：

```powershell
# 桌面模式（guest_only）启动后：
Invoke-WebRequest http://127.0.0.1:<port>/docs          # 期望 404
Invoke-WebRequest http://127.0.0.1:<port>/openapi.json   # 期望 404
Invoke-WebRequest http://127.0.0.1:<port>/api/v1/health  # 检查安全响应头

# 普通服务器模式：
# /docs 仍可用；正式部署建议额外关闭或加管理员限制
```

---

## 5. 建议的处理优先级

1. **使用范围（首要）**：以个人 / 固定队自用为主，默认保持网页服务器关闭；不要将网页端口直接暴露到公网。
2. **P0**：防火墙改为 `private,domain` 或增加“允许公用网络”开关（H1）。
3. **P0**：不要在不可信网络使用 HTTP + 项目口令模式；对外访问用 HTTPS 反代（H2）。
4. **P1**：普通服务器模式取消默认口令、加登录 / 解锁速率限制（M1）。
5. **P1**：data 目录 ACL / secret 加密 / 备份视为敏感文件（M2）。
6. **P2**：公开项目独立 DTO、Host 白名单、CSP（M4/M5/M6）。
7. **P3**：测试实例 18097 不测试时关闭（L2）。

---

## 6. 审计限制

- 未做外部网络渗透测试、TLS 反代测试、浏览器 XSS 全量审计；XSS 仍可能把 Electron 页面内的管理员 IPC 暴露给注入脚本，建议后续单独做前端 XSS/CSP 审计。
- 未检查第三方 `vendor` 前端库的已知 CVE。
- 未验证 Windows 防火墙在不同网络配置文件下的实际拦截效果；结论基于代码与 `netsh` 规则配置。
- 本报告基于 2026-12-08 的代码快照；后续代码变更可能改变结论，部署前请按当前版本复核。

