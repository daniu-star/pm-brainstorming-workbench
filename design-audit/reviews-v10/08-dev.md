# 08 开发组评审（部署 / 可观测 / 数据 / 安全）

- 评审对象：仓库当前 HEAD `bf83b87`；线上前端 Vercel `https://www.brainstorming.top`，后端 HF Space `123chenjunliang/pm-brainstorm-workbench`（Docker SDK，`app_port: 7860`）。
- 评审方式：只读。逐行读 `Dockerfile`、`backend/main.py`、`backend/core/config.py`、`backend/core/auth.py`、`backend/api/auth_routes.py`、`backend/api/v2/public_reports.py`、`frontend/app/api/email-proxy/route.ts`、`frontend/next.config.js`、`frontend/lib/apiTransport.ts`、`frontend/components/auth/AuthGate.tsx`、`frontend/components/auth/LoginForm.tsx`、`scripts/container_start.py`、`.github/workflows/keep-warm.yml`。
- 纪律：本轮不写代码、不改配置，全部结论可回溯到下文 `文件:行号`。

## 1. 四维评分

| 维度 | 分数 | 一句话依据 |
| --- | --- | --- |
| 部署可靠性 | **66** | 健康端点分三层、SQLite 快照带写触发与失败降级、keep-warm 定时、容器内双进程 fail-fast 都成立；但 Vercel→HF 反代是单点，仓库自己记录了 5%~10% 请求悬挂 ~21s 后断开（curl 返回 000）。 |
| 可观测性 | **58** | `request_id` 已进日志格式与响应头、`/health/detail` 有 Worker 心跳与持久化真值；但无指标、无追踪、无错误聚合、无告警，监控实际只看 HTTP 200。 |
| 数据一致性 | **60** | WAL + `foreign_keys=ON` + `busy_timeout=5000` + 幂等键 + 乐观版本都在用；但快照是最终一致（最坏丢 `min(120, 5+10)=15s`），且无版本化迁移通道。 |
| 安全 | **45** | 通配符 CORS 被显式拒绝、Cookie `HttpOnly`、会话 HMAC 常量时间比对是加分项；但生产镜像把验证码打进日志、公开链接不可撤销、SMTP 授权码穿越第三方。 |

## 2. 证据性检查（逐项）

**2.1 密钥硬编码兜底：有，且落在免登录路径上**
- `backend/api/v2/public_reports.py:55-58`：`_signing_key()` 在 `settings.auth_secret_key` 为空时回落固定串 `"pm-brainstorm-dev-secret"`。这是 fail-open：`backend/main.py:163-167` 把 `/api/v2/public/` 划为免登录前缀，只要漏配 `AUTH_SECRET_KEY`，任何人用这个公开字符串就能签出合法报告令牌。
- 反例（做对了）：`backend/core/config.py:143-145` 的 `AUTH_SECRET_KEY` 兼容旧名 `JWT_SECRET`，属显式兼容而非静默兜底；`backend/core/auth.py:682-684` 在缺配置时抛 `AuthConfigurationError`，而不是拿空 key 去签。
- `frontend/next.config.js:13-15`：`BACKEND_ORIGIN` 缺失时回落硬编码 `https://123chenjunliang-pm-brainstorm-workbench.hf.space`。后端换 Space 必须重建前端，属构建期绑死。

**2.2 `AUTH_CODE_LOG_FALLBACK` 生产打印验证码：会，默认就开着**
- `Dockerfile:47` `ENV AUTH_CODE_LOG_FALLBACK="true"` 写进生产镜像；`backend/core/config.py:137` 的代码默认值是 `False`，被镜像覆盖。
- 触发路径：`backend/core/auth.py:559-560` 先试 HTTP 代理，失败落到 `:562-589` 直连 SMTP，再失败进 `:590-597`；开关为真则调 `:520-532` 的 `_deliver_code_via_log`，`logger.warning("event=auth.code_log_fallback email=%s code=%s …")` 打印**明文邮箱 + 明文六位码**。
- 后果：`backend/api/auth_routes.py:134` 会把 `log_fallback: true` 如实回给前端，登录页于是引导用户「去问平台所有者要日志」。任何能读 Space 日志的人都能接管任意邮箱。

**2.3 公开报告链接可撤销性：不可撤销**
- `backend/api/v2/public_reports.py:31-32` 固定 `LINK_TTL_SECONDS = 30 * 24 * 60 * 60`；`verify_token()` `:78-104` 只校验签名与过期时间，没有吊销表、没有 `revoked_at`、没有按会话盐失效。
- `:132` 令牌直接放进 `/r/{token}` 路径，会进 Referer、浏览器历史、IM 链接预览与代理访问日志。
- 唯一止血手段是删会话：`:149-151` 里 `SessionRow.deleted_at` 非空即 404。文件头 `:5-7` 自己也写明了「无法逐个撤销，只能靠 30 天过期」。

**2.4 跨域与 Cookie 属性：配置合理，默认值 fail-open**
- 合理处：`backend/core/config.py:26-56` 的 `_parse_cors_origins` 显式丢弃 `*` 并打告警日志，是对「通配符 + `allow_credentials=True`」这个经典绕过的正确修复；`backend/main.py:123-136` 只放行具体域名，方法与请求头都走白名单。
- Cookie：`backend/api/auth_routes.py:46-59` 同时设 `httponly=True` / `secure=settings.auth_cookie_secure` / `samesite=settings.auth_cookie_samesite` / `domain=auth_cookie_domain or None`；`logout` `:227-237` 用同一组属性删除，属规范写法。
- 隐患：`backend/core/config.py:147` `auth_cookie_secure: bool = False`、`:148` `samesite="lax"`。生产安全完全依赖 `Dockerfile:38-39` 两个 `ENV` 兜住，换部署平台或漏配即静默降级为明文 Cookie。`lax` 对当前同源反代够用，但挡不住同站子域发起的表单提交。

**2.5 Vercel rewrite 到 HF Space 的单点：确认，且被自家事故数据印证**
- `frontend/next.config.js:25-31` 把 `/backend/:path*` 反代到 `${BACKEND_ORIGIN}/:path*`；`frontend/lib/api.ts:67-86` 在生产环境强制 `return "/backend"`（`:83`）。于是每次业务请求都是「浏览器 → Vercel 边缘 → HF Space」两跳。这样换来 Cookie 同源、`SameSite=lax` 才生效，设计取舍是对的，代价是一个明确单点。
- 单点证据写在仓库自己的注释里：`.github/workflows/keep-warm.yml` 开头「Vercel → HF Space 的反向代理偶发把请求挂起 ~21 秒后直接断开（curl 返回 000），比例约 5%~10%；Space 空闲休眠后的第一次请求更慢」。keep-warm 每小时第 7 分钟打 `/backend/health`，属缓解不是消除。
- 单容器只起一个 uvicorn：`scripts/container_start.py:130` 先起 Worker，`:139` 起 `uvicorn main:app` 且**没有 `--workers`**；Worker 空转轮询间隔默认 2s（`backend/workers/run_worker.py:344`）。API 与 Worker 抢同一份 CPU 与同一个事件循环，长任务期间登录被拖慢是结构性结果。

## 3. 登录慢专项

- **实测**：`POST /api/auth/email/code` 首次 4.3s；其余接口 0.6–1.0s。
- **链路**：一次点击串行 4 段网络 + 1 次完整 SMTP 握手。浏览器 → Vercel Edge（rewrite）→ HF Space uvicorn → `backend/core/auth.py:411-472` 的 `_send_via_proxy`（`urllib.request.urlopen`，`:449` `timeout=25`）→ 再回到同一个 Vercel 的 `/api/email-proxy`（`frontend/app/api/email-proxy/route.ts:204-253`）→ `tls.connect` 到 `smtp.163.com:465`（`:30` `SMTP_TIMEOUT_MS = 20_000`）→ EHLO / AUTH LOGIN 两轮 334 / MAIL / RCPT / DATA / QUIT → 逐跳回程。
- **4.3s 拆解**：首跳 Vercel→HF 0.6–1.0s（等于其他接口的基线）；HF 内建表、限流、发码落库 0.05–0.2s；HF→Vercel 代理 HTTPS 0.3–0.6s；Vercel→163 TLS 与全握手 1.2–2.0s；回程与 `_record_channel_state` 写库 0.1–0.3s。合计 2.3–4.1s，实测 4.3s 落在上限。
- **头号原因**：`backend/api/auth_routes.py:74` 的 `await asyncio.to_thread(issue_verification_code_with_delivery, email)`——接口**同步等待整条投递链返回后才回 200**。发码在登录关键路径上，却把 3 秒量级的第三方链路串行压在用户那一次点击上。

**按收益排序的 5 条优化**

1. **发码异步化**。改 `backend/api/auth_routes.py:67-111`：`:74` 拆成「同步发码落库 + 立即返回」与「后台投递」。省掉整条 SMTP 链 2.5–3.3s，首跳从 4.3s 降到 0.8–1.2s（回到普通接口基线）。风险：返回时信还没投出去，手快的用户会在信到手前输码，靠 60s 冷却与「发送中」态兜住；`backend/core/auth.py:637-643` 的「投递失败即作废码」语义要挪进后台任务，失败态改由 `/api/auth/methods` 的 `last_delivery` 或新增轻量状态接口告知。
2. **压缩超时预算，砍掉叠加的最坏路径**。改 `backend/core/auth.py:449` `timeout=25` → `3`；`Dockerfile:46` 的 `SMTP_TIMEOUT_SECONDS="8"` 直连回落仅在实际未配 `EMAIL_PROXY_URL` 时启用（`:559-597`）。最坏耗时从 25+8=33s 压到 3s，P99 尾部消失。风险：163 偶发在 3s 内完不成 AUTH，会从「慢成功」变成「失败进日志兜底」，须先看投递成功率分布再定阈值。
3. **登录成功后就地置位鉴权缓存**。改 `frontend/components/auth/LoginForm.tsx:122-129` 的 `finish()`，在 `frontend/components/auth/AuthGate.tsx:25` 旁新增并调用 `markAuthVerified()`。现在 `:23` 的 `authVerified` 只有 `/api/auth/me` 成功才置真，登录跳转受保护页必然再发一次 `/api/auth/me`（`:51`），白串一跳 0.6–1.0s，并伴随一帧「正在验证登录状态…」白屏。风险：cookie 若因属性问题没落地，会放行一个注定 401 的页面，需在首个业务请求 401 时立刻 `resetAuthVerification()` 兜底。
4. **去掉 `router.refresh()`**。改 `frontend/components/auth/LoginForm.tsx:128`：`router.replace()` 已完成客户端导航，紧挨着的 `refresh()` 让 Next 再取一次 RSC payload 并重挂 `AuthGate`，等于把第 3 条省下的往返又放回去。省 0.3–1.0s。风险：落点页若有依赖 cookie 的服务端渲染数据，要改到业务组件里拉取，避免首屏用旧快照。
5. **登录页首屏不再预取 `/api/auth/methods`**。改 `frontend/components/auth/LoginForm.tsx:100-117`：`:104` 只为决定默认展示邮箱还是密码，却让每次进登录页多一次冷往返（0.6–1.0s）。改为静态默认邮箱模式，只有发码失败（`:169` 已有 502/503/504 分支）或用户手动切换时才读。风险：邮件通道不可用的部署上，用户要先填邮箱点发送才知道该走密码登录。

## 4. 问题清单

| 级别 | 问题 | 位置 | 风险 | 改法 |
| --- | --- | --- | --- | --- |
| P0 | 生产镜像把明文验证码与邮箱写进日志 | `Dockerfile:47`、`backend/core/auth.py:520-532` | 读日志即可接管任意邮箱；`/api/auth/methods` 还会把该开关状态告诉前端 | 镜像置 `false`；失败只记事件名与哈希后邮箱；兜底改为 503 并引导密码登录 |
| P0 | 公开报告签名密钥有硬编码兜底 | `backend/api/v2/public_reports.py:55-58`、`backend/main.py:163-167` | 漏配 `AUTH_SECRET_KEY` 时任何人可伪造令牌读任意报告 | 缺配置直接 503；用独立 `PUBLIC_REPORT_SECRET` 做域分离 |
| P1 | SMTP 授权码随请求体穿越 Vercel 函数 | `backend/core/auth.py:433-436`、`frontend/app/api/email-proxy/route.ts:224-232` | 邮箱授权码进第三方请求体；代理接受任意 host/password，密钥一泄即成开放中继 | 凭据只留在代理侧环境变量；body 只传 to/subject/text/html |
| P1 | 587 端口无 STARTTLS 却照发 AUTH LOGIN | `frontend/app/api/email-proxy/route.ts:235` | `SMTP_PORT=587` 时账号口令明文过网 | 587 走 EHLO→STARTTLS→EHLO，或直接拒绝该端口 |
| P1 | 代理鉴权非常量时间比较且暴露配置 | `frontend/app/api/email-proxy/route.ts:213`、`:255-260` | 时序侧信道 + 攻击面探测 | `crypto.timingSafeEqual` 比较定长摘要；删 GET 的 `configured` |
| P1 | 公开报告链接不可撤销、令牌在路径里 | `backend/api/v2/public_reports.py:31-32`、`:132` | 撤回一人要等 30 天；token 进 Referer、历史、预览 | 加吊销表或会话盐；令牌改 query 或换短时 cookie |
| P1 | 发码接口同步等待投递链 | `backend/api/auth_routes.py:74` | 登录关键路径被第三方链路串行压住，4.3s 的直接成因 | 见第 3 节第 1 条 |
| P1 | 代理超时与后端超时叠加 | `frontend/app/api/email-proxy/route.ts:30`、`backend/core/auth.py:449` | 最坏 33s，而前端 `REQUEST_TIMEOUT_MS=15s`（`frontend/lib/apiTransport.ts:429`）先超时，用户重试后收两封信 | 代理 20s→4s；后端 25s→3s |
| P1 | 生产靠 ENV 兜住 Cookie 与后端地址 | `backend/core/config.py:147`、`frontend/next.config.js:13-15` | 换平台漏配即明文 Cookie；Space 迁移必须重建前端 | 非 localhost 强制 `secure=True`；origin 改必填环境变量，缺失即启动失败 |
| P1 | `/health` 永远 200，监控只看 200 | `backend/main.py:738-760`、`.github/workflows/keep-warm.yml` | 持久化降级、Worker 卡死、库不可用全是「绿」 | keep-warm 断言 `status=="ok"` 且 `/health/ready` 为 200 |
| P1 | 单 uvicorn + 同容器 Worker | `scripts/container_start.py:139`、`backend/workers/run_worker.py:344` | API 与 Worker 抢 CPU 与事件循环，登录被拖慢；任一子进程退出整容器重启 | uvicorn 加 `--workers 2..4`，或把 Worker 拆出容器 |
| P2 | `BUILD_ID` 手工递增、不与提交绑定 | `backend/main.py:118` | 无法证明线上容器跑的是哪个 commit | 构建期注入 `GIT_SHA`，`/health` 回带并让 keep-warm 断言 |
| P2 | SQLite `synchronous=NORMAL` + 无持久卷 | `backend/repositories/database.py:163`、`Dockerfile:28` | 容器被杀时最后若干已提交事务可丢；快照最坏丢 15s | 改 `synchronous=FULL` 或迁外部 Postgres，并把最坏丢窗暴露给前端 |
| P2 | 匿名可读 `/health/detail` | `backend/core/config.py:186` | 队列深度、库大小、Worker 心跳对外可见 | 默认 `false`，给监控单独发只读 token |

## 5. 最狠的一条判断

这个项目的工程密度不低——健康端点分 live/ready/detail 三层、SQLite 快照带写触发与连续失败降级、容器内双进程 fail-fast、跨域通配符被显式拒绝，都是踩过坑之后才写进去的东西；但它把登录入口这件唯一的事，架在了一条四段串行、超时预算 33 秒、且两头都不受自己控制的链路上（Vercel 反代 + HF Space + 163 SMTP），还用一个「验证码写进日志」的开关给这条链路兜底——于是「登录慢」和「账号可被接管」这两件事，被同一个兜底开关同时牺牲掉了。
