# 后端 API 契约清单（v14 前端集成基线）

> 本文为**只读审计**产物：只描述后端现状，不修改任何业务代码。
> 审计对象：`backend/` 全量 Python 源码（`main.py`、`api/`、`core/`、`domain/`、`repositories/`、`services/`、`workflows/`、`workers/`）。
> 审计基准时间：2026-12-04。所有结论均带 `文件:行号`；代码中确实不存在的能力标注「未在代码中找到」。

---

## 0. 全局约定（先读这一节，否则单条路由会读错）

### 0.1 进程模型与路由挂载

| 事实 | 证据 |
| --- | --- |
| FastAPI 应用 `app = FastAPI(title="产品脑暴工作台 API", version="0.1.0", lifespan=lifespan)` | `backend/main.py:114` |
| 统一错误处理安装点 `install_error_handlers(app)` | `backend/main.py:116` |
| CORS：`allow_origins=settings.cors_origins`、`allow_credentials=True`、methods=GET/POST/PUT/DELETE/OPTIONS、allow_headers 含 `Idempotency-Key` / `Last-Event-ID` / `X-Request-ID` | `backend/main.py:118-131` |
| CORS 通配符 `*` 会被丢弃（因为 `allow_credentials` 不能配 `*`） | `backend/core/config.py:26-56` |
| 路由注册顺序：先 `v2_router`（`/api/v2`），再挂旧版适配路由 `auth_router` / `session_router` / `brainstorm_router` / `interview_router` / `canvas_router` / `voice_router` | `backend/main.py:181-189` |
| 后端使用**扁平顶层包导入**（`from api.v2 import common`、`from core.config import settings`），因此进程 cwd 必须是 `backend/` | `backend/api/v2/common.py:1-30`、`backend/main.py:1-40` |
| `v2` 路由前缀 `/api/v2`，子路由 include 顺序：sessions, shares, groups, access, messages, evidence, commands, runs, canvas, audits, controls, loops, quota, llm_config | `backend/api/v2/__init__.py:23-39` |

### 0.2 鉴权闸门在中间件层，不在路由层

`require_authenticated_api`（`backend/main.py:134-178`）对**所有 `/api/` 前缀**请求生效：

| 规则 | 证据 |
| --- | --- |
| `OPTIONS` 直接放行（CORS 预检） | `backend/main.py:140-141` |
| 任何 `/api/` 请求先 `touch_activity()`（online 统计） | `backend/main.py:143-144` |
| 公开例外只有两类：`path == "/health"`、`path.startswith("/api/auth")` | `backend/main.py:157` |
| 其余 `/api/*`（含 `/api/v2/*`、`/api/voice/*`、`/api/session/*`）必须 `verify_session_token(request.cookies[settings.auth_cookie_name])` 通过 | `backend/main.py:158-165` |
| 校验失败返回 401 统一错误体，并**额外回填旧字段 `detail`** 兼容老前端 | `backend/main.py:166-170` |
| 中间件把 `request_id`（`X-Request-ID` → `Idempotency-Key` → 自动生成）写入 `request.state.request_id` 与日志上下文 | `backend/main.py:149-156` |
| 响应头回显 `X-Request-ID` | `backend/main.py:173-177` |

注意：`/health/live`、`/health/ready`、`/health/detail` **不匹配** `path == "/health"`，但它们不走 `/api/` 分支，所以同样免鉴权（`/health/detail` 自身做匿名脱敏或 401，见 §3.12）。

### 0.3 统一错误信封（前端只认这一种）

```json
{
  "error": {
    "code": "SESSION_BUSY",
    "message": "当前会话有正在执行的任务，请稍后再试",
    "retryable": false,
    "request_id": "…",
    "details": {"active_run_id": "…"}
  }
}
```

| 事实 | 证据 |
| --- | --- |
| 信封结构固定四字段 + `details`，由 `error_response()` 组装 | `backend/api/errors.py:43-59` |
| `AppError` handler 用 `exc.http_status` 作状态码 | `backend/api/errors.py:83-96` |
| 422 请求校验失败 → `code=INVALID_REQUEST`，`details.fields=[{field,type,message}]` | `backend/api/errors.py:99-120` |
| `HTTPException` handler 双写旧 `detail` 字段（老前端仍可用） | `backend/api/errors.py:123-148` |
| 状态码→错误码默认映射：401 `UNAUTHENTICATED`、403 `FORBIDDEN`、404 `NOT_FOUND`、405 `INVALID_REQUEST`、409 `VERSION_CONFLICT`、422 `INVALID_REQUEST`、429 `RATE_LIMITED`、503 `FEATURE_NOT_READY`，其余 `INTERNAL` | `backend/api/errors.py:128-140` |
| `retryable = status >= 500` | `backend/api/errors.py:142` |
| 未捕获异常 → 500 `INTERNAL`，`retryable=true`，并把异常留在 `LAST_INTERNAL_ERROR` 供测试 | `backend/api/errors.py:151-161`、`:27` |

### 0.4 错误码全表（`code` 枚举，含默认 HTTP 状态）

| code | 状态 | 语义 | 证据 |
| --- | --- | --- | --- |
| `UNAUTHENTICATED` | 401 | 未登录/Cookie 失效 | `backend/domain/errors.py:12` |
| `FORBIDDEN` | 403 | 已登录但无权限（含共享会话只读仍可读） | `backend/domain/errors.py:13` |
| `NOT_FOUND` | 404 | 资源不存在或已软删 | `backend/domain/errors.py:14` |
| `INVALID_REQUEST` | 422 | 参数非法 | `backend/domain/errors.py:17` |
| `UNKNOWN_ACTION` | 422 | 命令 action 不在枚举内 | `backend/domain/errors.py:18` |
| `INPUT_TOO_LONG` | 422 | 超长输入，`details={length,limit}` | `backend/domain/errors.py:19` |
| `IDEMPOTENCY_KEY_MISMATCH` | 422 | header 与 body.request_id 不一致 | `backend/domain/errors.py:20` |
| `IDEMPOTENCY_KEY_REUSED` | 409 | 同一幂等键被不同 action/scope 复用 | `backend/domain/errors.py:21` |
| `VERSION_CONFLICT` | 409 | 乐观锁版本冲突，`details` 带期望/当前版本 | `backend/domain/errors.py:24` |
| `SESSION_BUSY` | 409 | 会话已有活动 Run，`details.active_run_id` | `backend/domain/errors.py:25` |
| `RATE_LIMITED` | 429 | 命令限流（每用户每分钟 20） | `backend/domain/errors.py:26` |
| `QUEUE_LIMIT_EXCEEDED` | 429 | 排队 Run 数超限（每用户 3） | `backend/domain/errors.py:27` |
| `CANVAS_IS_DERIVED` | 409 | 画布改为派生视图，禁止直接写 | `backend/domain/errors.py:28` |
| `BUDGET_EXCEEDED` | 409 | 单 Run 预算超限 | `backend/domain/errors.py:31` |
| `ACCOUNT_QUOTA_EXCEEDED` | 429 | 账户日配额超限，`details`=quota snapshot | `backend/domain/errors.py:32` |
| `LLM_CONFIG_REQUIRED` | **428** | BYOK 未配置模型 Key（前端必须跳设置页） | `backend/domain/errors.py:33` |
| `RUN_DEADLINE_EXCEEDED` | 409 | Run 超时 | `backend/domain/errors.py:34` |
| `QUEUE_WAIT_EXCEEDED` | 503 | 排队超时 | `backend/domain/errors.py:35` |
| `RETRY_CONTEXT_CHANGED` | 409 | 重试时上下文已变 | `backend/domain/errors.py:36` |
| `RETRY_AUDIT_CONTEXT_CHANGED` | 409 | 重试失败审计任务时审计上下文已变 | `backend/domain/errors.py:37` |
| `CONTEXT_TOO_LARGE` | 422 | 上下文超 token 预算 | `backend/domain/errors.py:38` |
| `MODEL_OUTPUT_INVALID` | 502 | 模型输出不符合 schema | `backend/domain/errors.py:39` |
| `LEASE_LOST` | 409 | Worker 租约丢失 | `backend/domain/errors.py:40` |
| `AUDIT_CLOSED` | 409 | 审计已关闭，不能再答 | `backend/domain/errors.py:43` |
| `AUDIT_ACTIVE` | 409 | 审计已在进行，不能重复开 | `backend/domain/errors.py:44` |
| `QUESTION_ALREADY_ANSWERED` | 409 | 该问题已答 | `backend/domain/errors.py:45` |
| `QUESTION_NOT_ACTIVE` | 409 | 该问题不是当前待答问题 | `backend/domain/errors.py:46` |
| `CONTROL_SUPERSEDED` | 409 | 控制意图被新意图取代 | `backend/domain/errors.py:47` |
| `LOOP_ACTIVE` | 409 | 已有进行中的闭环 | `backend/domain/errors.py:50` |
| `LOOP_NOT_AWAITING_DECISION` | 409 | 闭环不在待决策状态 | `backend/domain/errors.py:51` |
| `LOOP_ROUNDS_EXHAUSTED` | 409 | 闭环轮次用尽 | `backend/domain/errors.py:52` |
| `LOOP_CLAIMED` | 409 | 闭环已被其他 Run 认领 | `backend/domain/errors.py:53` |
| `LOOP_VERSION_CONFLICT` | 409 | 闭环乐观锁冲突 | `backend/domain/errors.py:54` |
| `SANDBOX_DISABLED` | 503 | 沙箱未开启/未配置白名单 | `backend/domain/errors.py:57` |
| `SANDBOX_COMMAND_NOT_ALLOWED` | 422 | 命令不在白名单 | `backend/domain/errors.py:58` |
| `SANDBOX_TIMEOUT` | 504 | 沙箱命令超时 | `backend/domain/errors.py:59` |
| `EVENT_CURSOR_EXPIRED` | 410 | SSE 游标早于保留水位 | `backend/domain/errors.py:62` |
| `INVALID_EVENT_CURSOR` | 422 | SSE 游标非法（负数/非整数/超前） | `backend/domain/errors.py:63` |
| `FEATURE_NOT_READY` | 503 | 该能力尚未实现/未配置 | `backend/domain/errors.py:66` |
| `INTERNAL` | 500 | 兜底 | `backend/domain/errors.py:67` |

### 0.5 时间、ID、JSON 约定

| 约定 | 证据 |
| --- | --- |
| 时间一律 ISO-8601 UTC，形如 `2026-01-01T00:00:00Z` | `backend/domain/contracts/constants.py:164` |
| `session_id` 形状 `^[0-9a-f]{32}$` | `backend/domain/contracts/constants.py:141` |
| Run/消息/审计/闭环等 ID 用 `uuid4().hex`（32 位小写 hex） | `backend/domain/contracts/constants.py:150` |
| `request_id` 用带连字符的 `str(uuid4())` | `backend/domain/contracts/constants.py:155` |
| 支持 12 位旧 session id 别名（`session_id_aliases` 表） | `backend/api/v2/common.py:297-311`、`backend/repositories/database_schema.py:472` |
| 请求/响应模型全部 `extra="forbid"` + `str_strip_whitespace=True`（多传字段会 422） | `backend/domain/contracts/constants.py:212-215` |
| JSON 序列化统一 `canonical_json` | `backend/domain/contracts/constants.py:186` |

### 0.6 SSE 帧格式（所有流式端点共用）

```
id: <event_seq>
event: <type>
data: <RunEvent JSON>

```
心跳帧：`: keepalive\n\n`

| 事实 | 证据 |
| --- | --- |
| 帧拼装 `id:`/`event:`/`data:`，`data` 为 `RunEvent.to_sse_data()` | `backend/api/sse.py:51-58` |
| 心跳 15 秒 | `backend/api/sse.py:35`、`:61-64` |
| 轮询间隔 0.25s、批大小 200 | `backend/api/sse.py:37-39` |
| 响应头 `Cache-Control: no-cache, no-transform` / `Connection: keep-alive` / `X-Accel-Buffering: no` | `backend/api/sse.py:44-48` |
| 起始游标 = `max(Last-Event-ID, ?after_seq=)`，缺省 0（从头回放含 seq=1） | `backend/api/sse.py:101-134` |
| 游标非整数/负数/超前 → 422 `INVALID_EVENT_CURSOR` | `backend/api/sse.py:110-134` |
| 游标早于水位 → 410 `EVENT_CURSOR_EXPIRED` | `backend/api/sse.py:118-124` |
| 遇终结事件（`run.completed`/`run.failed`/`run.cancelled`）立即结束流，且每次订阅至多一次 | `backend/api/sse.py:153-192`、`backend/domain/contracts/enums.py:388` |
| 客户端断开只停止订阅，**不取消** Run | `backend/api/sse.py:14-18`、`backend/api/brainstorm_routes.py:6` |
| `RunEvent` 结构：`{schema_version, session_id, run_id, event_seq(≥1), type, occurred_at, payload}` | `backend/domain/contracts/views.py:117-131` |

事件 `type` 全枚举（`EventType`，`backend/domain/contracts/enums.py:373-385`）：
`run.queued`、`run.started`、`step.started`、`role.output.updated`、`role.completed`、`product_state.updated`、`audit.updated`、`loop.updated`、`run.recovered`、`run.completed`、`run.failed`、`run.cancelled`。
终结集合 `TERMINAL_EVENT_TYPES = {run.completed, run.failed, run.cancelled}`（`backend/domain/contracts/enums.py:388`）。

---

## 1. 路由总表（70 条）

图例：**鉴权** `公开`=无 Cookie 要求；`登录`=必须有效会话 Cookie；`owner`/`editor`/`viewer` 为会话内角色要求；`BYOK` 表示在登录之上还要求已配置模型 Key。
**流** = 是否 SSE/二进制流。

### 1.1 认证端点（公开，6 条）

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `POST /api/auth/email/code` | `backend/api/auth_routes.py:63` | 公开 | `email: str`（必填，RFC 形状 ≤254） | 200 `{ok:true, retry_after:int, delivery:"email"\|"logs", message?, hint?}`；`hint` ∈ `password_login_available` / `read_space_logs` | 否 |
| `GET /api/auth/methods` | `backend/api/auth_routes.py:110` | 公开 | 无 | `{email_code:true, password:bool, password_emails:[str], smtp_configured:bool, email_delivery:"email"\|"logs"\|"unavailable", email_delivery_source:str, log_fallback:bool, last_delivery:{channel,detail}\|null}` | 否 |
| `POST /api/auth/password` | `backend/api/auth_routes.py:165` | 公开 | `password: str`（必填） | 200 `{authenticated:true, email, method:"password"}` + `Set-Cookie` | 否 |
| `POST /api/auth/email/verify` | `backend/api/auth_routes.py:200` | 公开 | `email: str`、`code: str`（必填） | 200 `{authenticated:true, email, method:"email_code"}` + `Set-Cookie` | 否 |
| `GET /api/auth/me` | `backend/api/auth_routes.py:214` | 公开（自校验 Cookie） | 无 | 200 `{authenticated:true, email}`；失效 401 | 否 |
| `POST /api/auth/logout` | `backend/api/auth_routes.py:222` | 公开 | 无 | 200 `{ok:true}` + 清 Cookie（同属性 delete） | 否 |

### 1.2 健康与运维端点（4 条）

| METHOD path | 文件:行号 | 鉴权 | 请求体 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `GET /health` | `backend/main.py:728` | 公开 | 无 | 200 `{status:"ok"\|"degraded", warnings?:[str]}` | 否 |
| `GET /health/live` | `backend/main.py:744` | 公开 | 无 | 200 `{status:"ok"}` | 否 |
| `GET /health/ready` | `backend/main.py:751` | 公开 | 无 | 200/503 `{status, blocking_reasons:[], warnings:[], degraded_reasons:[], persistent:bool, persistence:{…}, probe_skipped:bool}` | 否 |
| `GET /health/detail` | `backend/main.py:848` | 公开（匿名脱敏）/登录（完整） | 无 | 登录：`{view:"full", status, services, worker, persistence, budget_profile, budget_limits, llm:{model,base_url_host,disable_reasoning,timeout_seconds,max_retries}, report_quality, storage, queues, sandbox}`；匿名：`{view:"anonymous", status, services, worker, queues, persistence, storage:{db,db_bytes}, sandbox:{enabled,note}, redacted:[…], note}` | 否 |

> `/health/detail` 匿名分支受 `settings.health_detail_anonymous`（默认 `True`，`backend/core/config.py:173`）控制；关闭时匿名访问返回 401（`backend/main.py:866-882`）。

### 1.3 旧版适配端点（v1 兼容层，16 条）

前缀与挂载：`/api/session`（`backend/api/session_routes.py:20`）、`/api/brainstorm`（`backend/api/brainstorm_routes.py:27`）、`/api/canvas`（`backend/api/canvas_routes.py:20`）、`/api/interview`（`backend/api/interview_routes.py:30`）、`/api/voice`（`backend/api/voice_routes.py:18`）。

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `POST /api/session` | `backend/api/session_routes.py:28` | 登录 | `{problem_statement: str 必填, request_id?: str}` | 200 旧会话结构：`{id, problem_statement, phase(v1 值), owner_email, my_role, messages:[{role,content,timestamp,role_name?}], canvas_tree:null, canvas_last_msg_index:0, created_at, updated_at}` | 否 |
| `GET /api/session/{session_id}` | `backend/api/session_routes.py:45` | 登录（会话成员可读） | 无 | 同上（含 `my_role`）；不存在/已删 404 | 否 |
| `GET /api/session` | `backend/api/session_routes.py:55` | 登录 | 无 | **裸数组**（非分页信封），上限 `SESSIONS_PAGE_MAX=100` | 否 |
| `DELETE /api/session/{session_id}` | `backend/api/session_routes.py:68` | 登录（owner） | 无 | `{status:"deleted", session_id}`；先取消活动 Run 再软删 | 否 |
| `POST /api/brainstorm/message` | `backend/api/brainstorm_routes.py:209` | 登录（owner/editor） | `{session_id: str, content: str, target_role:"cto"\|"designer"\|"ops"\|"user"\|"all"}` | **SSE**：`phase_change` → `role_start` → `token*` → `role_done` → `done`；`error{message}` | **SSE** |
| `POST /api/brainstorm/coach` | `backend/api/brainstorm_routes.py:226` | 登录 | `{session_id: str, content: str}` | 同上（action=clarify） | **SSE** |
| `POST /api/canvas/generate` | `backend/api/canvas_routes.py:64` | 登录 | `{session_id: str}` | 旧画布树 `{root, branches:[{name, children:[{name, source_role, type, source_text}]}]}`（派生，不再调模型） | 否 |
| `POST /api/canvas/incremental` | `backend/api/canvas_routes.py:72` | 登录 | `{session_id: str}` | 同 `generate`（语义已合并） | 否 |
| `GET /api/canvas/{session_id}` | `backend/api/canvas_routes.py:80` | 登录 | 无 | 同上 | 否 |
| `PUT /api/canvas/tree` | `backend/api/canvas_routes.py:88` | 登录 | 旧 `CanvasTree` 模型 | **409 `CANVAS_IS_DERIVED`** + `details.hint` | 否 |
| `PUT /api/canvas/{session_id}` | `backend/api/canvas_routes.py:94` | 登录 | 同上 | **409 `CANVAS_IS_DERIVED`**（先做归属校验，非本人 404） | 否 |
| `POST /api/interview/start` | `backend/api/interview_routes.py:193` | 登录（owner/editor） | `{session_id: str}` | **SSE**：`interview_start`（无 payload）→ `dimensions_update{covered,total}` → `token*`/`role_done` → `done`；已有审计 → **409 `AUDIT_ACTIVE` + details.audit_id** | **SSE** |
| `POST /api/interview/respond` | `backend/api/interview_routes.py:198` | 登录（owner/editor） | `{session_id: str, answer: str（min_length=1，strip 后不可空）}` | 同上 SSE；空回答 **400** `INVALID_REQUEST`；非审计阶段 409 `AUDIT_CLOSED`；无待答问题 409 `QUESTION_NOT_ACTIVE`；无审计 503 | **SSE** |
| `GET /api/voice/capabilities` | `backend/api/voice_routes.py:38` | 登录 | 无 | `{stt_enabled: bool, stt_model: str\|null, max_audio_bytes: int, max_recording_seconds: int}` | 否 |
| `POST /api/voice/tts` | `backend/api/voice_routes.py:48` | 登录 | `{text: str(1..3000), voice?: str(≤80)}` | 200 **`audio/mpeg` 二进制**（非 JSON）；空 400、不可用 503、上游错 502 | 二进制 |
| `POST /api/voice/stt` | `backend/api/voice_routes.py:63` | 登录 | `multipart/form-data`，字段名 **`file`** | `{text: str, engine:"server"}`；类型不支持 415、空 400、超 12MiB 413、不可用 503、上游 502 | 否 |

旧版 SSE 只发 `keepalive_seconds=0.0`（**不发心跳**），事件翻译见 `backend/api/brainstorm_routes.py:99-181`。

### 1.4 v2 端点（canonical，44 条，前缀 `/api/v2`）

> 全部要求登录（`common.require_user` → 401 `UNAUTHENTICATED`）。除特别标注外响应均为 JSON。

#### 会话

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `POST /sessions` | `backend/api/v2/sessions.py:37` | 登录 + **BYOK 前置**（`clarify`） | `{problem_statement: str 必填, request_id?: str}`（`extra=forbid`） | **201** `SessionView` + `reused: bool` | 否 |
| `GET /sessions` | `backend/api/v2/sessions.py:58` | 登录 | query `cursor?`, `limit?`（默认 20，上限 100） | `{items:[SessionView], next_cursor: str\|null}` | 否 |
| `GET /sessions/{session_id}` | `backend/api/v2/sessions.py:96` | 会话成员（owner/editor/viewer） | 无 | `SessionView` + `brief`（`ProductBrief`） | 否 |
| `DELETE /sessions/{session_id}` | `backend/api/v2/sessions.py:109` | **owner** + **`Idempotency-Key` 头必填** | `{request_id?: str, expected_session_version?: int}` | **202** `{session_id, deleted_at}`；版本不符 409 `VERSION_CONFLICT` | 否 |
| `GET /sessions/{session_id}/runs` | `backend/api/v2/sessions.py:75` | 会话成员 | query `status?`(逗号分隔)、`limit?`(默认 10，上限 50) | `{items:[RunView], next_cursor:null}` | 否 |
| `GET /sessions/{session_id}/messages` | `backend/api/v2/sessions.py:175` | 会话成员 | query `before_seq?`(≥1)、`limit?`(默认 50，上限 100)、`stage?`、`audit_id?` | `{items:[MessageView], next_before_seq: int\|null}` | 否 |
| `GET /sessions/{session_id}/product-state` | `backend/api/v2/sessions.py:206` | 会话成员 | query `version?`（<1 → 422；不存在 → 404 + `details{requested_version,latest_version}`） | `ProductState`：`{session_id, version, schema_version, brief, claims[], options[], decisions[], experiments[], unresolved_issues[], source_run_id, created_at}` | 否 |
| `GET /sessions/{session_id}/product-state/latest` | `backend/api/v2/sessions.py:216` | 同上 | 无 | 同上（`include_in_schema=False` 别名） | 否 |

#### 命令与任务（Run）

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `POST /sessions/{session_id}/commands` | `backend/api/v2/commands.py:73` | owner/editor（viewer 403）+ **`request_id` 必填**（header 或 body）+ BYOK（异步 action） | `{request_id?: str, action: str 必填, expected_session_version?: int, payload:{} }` | **202** `RunReceipt{run_id, session_id, action, status, session_version, base_product_version, events_url, reused, audit_id?, loop_id?}`；`start_audit` 恢复时 **200** `StartAuditRecovery{audit_id,reused:true,status,current_run_id?,latest_run_id?,session_version}` | 否 |
| `GET /runs/{run_id}` | `backend/api/v2/runs.py:78` | Run 属主（`require_owned_run`） | 无 | `RunView` + `latest_event_seq`、`steps[]`、`budget`、`warnings[]` | 否 |
| `GET /runs/{run_id}/snapshot` | `backend/api/v2/runs.py:92` | Run 属主 | 无 | `RunSnapshot{run_id, session_id, action, status, base_session_version, base_product_version, result_product_version, steps, messages, session_version, product_version, canvas, audit, loop, loop_id, snapshot_event_seq, latest_event_seq}` | 否 |
| `GET /runs/{run_id}/events` | `backend/api/v2/runs.py:149` | Run 属主 | query `after_seq?` / header `Last-Event-ID` | SSE 帧（见 §0.6） | **SSE** |
| `POST /runs/{run_id}/cancel` | `backend/api/v2/runs.py:175` | Run 属主 | `{request_id?: str}`（可选） | 未终结 **202** `RunView`；已终结 **200** `RunView`（幂等） | 否 |
| `POST /runs/{run_id}/retry-failed` | `backend/api/v2/runs.py:198` | Run 属主 + **`request_id` 必填** | `{request_id?: str, expected_session_version?: int}`（<1 → 422） | **202** `RunReceipt` | 否 |

#### 画布 / 审计 / 控制

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `GET /sessions/{session_id}/canvas` | `backend/api/v2/canvas.py:21` | 会话成员 | query `product_version?` | `CanvasProjection{session_id, product_version, schema_version, root:CanvasNode\|null, branches:[{key,title,nodes:[CanvasNode]}]}` | 否 |
| `GET /audits/{audit_id}` | `backend/api/v2/audits.py:18` | 审计属主（`require_audit(owner_email)`） | 无 | `AuditSnapshot`（见 §3.6） | 否 |
| `GET /controls/{control_id}` | `backend/api/v2/controls.py:12` | 控制意图属主 | 无 | `ControlReceipt{control_id, audit_id, status, session_version, related_run_id?, reused, action?}`；不存在 404、非本人 403 | 否 |

#### 消息 / 证据

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `GET /sessions/{session_id}/messages/{message_id}` | `backend/api/v2/messages.py:61` | 会话成员 | 无 | `MessageView{id, session_id, seq, sender_kind, role_code, stage, content, status, run_id, audit_id, created_at}`；不存在 404「消息不存在」 | 否 |
| `GET /messages/{message_id}` | `backend/api/v2/messages.py:66` | 同上（先查消息再查会话权限） | query `session_id?` | 同上 | 否 |
| `GET /evidence/{evidence_id}` | `backend/api/v2/evidence.py:34` | 证据所属会话成员 | 无 | `Evidence{id, session_id, kind, source_uri, title, excerpt, content_hash, source_date, retrieved_at, verification_status, limitations, created_by}` | 否 |
| `GET /sessions/{session_id}/evidence/{evidence_id}` | `backend/api/v2/evidence.py:39` | 会话成员 | 无 | 同上；证据不属于该会话 → 404 | 否 |

#### 共享 / 成员组 / 权限总览

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `GET /sessions/{session_id}/shares` | `backend/api/v2/shares.py:27` | 会话成员 | 无 | `{items:[{email, role, created_at}]}` | 否 |
| `POST /sessions/{session_id}/shares` | `backend/api/v2/shares.py:36` | **owner** | `{email: str(3..320), role?:"viewer"\|"editor"="viewer"}` | **201** 共享行视图 | 否 |
| `DELETE /sessions/{session_id}/shares/{email}` | `backend/api/v2/shares.py:52` | **owner** | 无 | `{removed:true}`；不在列表 404 | 否 |
| `GET /groups` | `backend/api/v2/groups.py:23` | 登录 | 无 | `{items:[MemberGroupView{id,name,owner_email,members:[{email,role,created_at}],created_at}]}` | 否 |
| `POST /groups` | `backend/api/v2/groups.py:32` | 登录 | `{name: str(1..80)}` | **201** `MemberGroupView` | 否 |
| `DELETE /groups/{group_id}` | `backend/api/v2/groups.py:42` | 组属主 | 无 | `{deleted:true}` | 否 |
| `POST /groups/{group_id}/members` | `backend/api/v2/groups.py:52` | 组属主 | `{email: str, role:"viewer"\|"editor"}` | **201** `{email, role, created_at}` | 否 |
| `DELETE /groups/{group_id}/members/{email}` | `backend/api/v2/groups.py:67` | 组属主 | 无 | `{removed:true}`；不在组 404 | 否 |
| `POST /sessions/{session_id}/shares/from-group` | `backend/api/v2/groups.py:78` | **owner** | `{group_id: str(8..64)}` | **201** `{group_id, added:int, already_shared:int, members_total:int}`（幂等：已在共享列表的跳过） | 否 |
| `GET /access` | `backend/api/v2/access.py:33` | 登录 | 无 | `{owned:[{session_id,title,phase,updated_at,shares[]}], incoming:[{session_id,title,phase,owner_email,role,updated_at}], groups:[MemberGroupView], totals:{owned,shared_out,incoming,groups}}`，每类硬上限 50 | 否 |
| `DELETE /sessions/{session_id}/share` | `backend/api/v2/access.py:90` | 会话成员（非 owner） | 无 | `{status:"left", session_id}`；owner 自己调 → 422；不在共享列表 → 404 | 否 |

#### 闭环（Loop v2）与沙箱

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `GET /sessions/{session_id}/loops` | `backend/api/v2/loops.py:66` | 会话成员 | query `limit?`（默认 20，上限 50） | `{items:[LoopSnapshot], next_cursor:null}`（最新在前） | 否 |
| `GET /loops/{loop_id}` | `backend/api/v2/loops.py:84` | 闭环属主 + 会话属主 | 无 | `LoopSnapshot`（见 §3.10） | 否 |
| `GET /loops/{loop_id}/rounds/{ordinal}` | `backend/api/v2/loops.py:195` | 同上 | 无 | `LoopRoundView`；越界 404「闭环轮次不存在」 | 否 |
| `GET /loops/{loop_id}/artifacts/{artifact_id}` | `backend/api/v2/loops.py:214` | 同上 | 无 | `{artifact: LoopArtifactView, payload: object}`；不属于该 loop → 404 | 否 |
| `GET /sandbox` | `backend/api/v2/loops.py:128` | 登录 | 无 | `SandboxStatusView{enabled, allowed_commands, timeout_seconds, max_output_bytes, note}` | 否 |
| `POST /loops/{loop_id}/sandbox-runs` | `backend/api/v2/loops.py:136` | 闭环属主 | `{command: [str]（1..12 项）, timeout_seconds?: int(1..60)}` | **201** `SandboxRunReceipt{id, loop_id, status, command_display, exit_code?, duration_ms, timeout_seconds, stdout_tail, stderr_tail, truncated, created_at}` | 否 |
| `GET /loops/{loop_id}/sandbox-runs` | `backend/api/v2/loops.py:170` | 闭环属主 | query `limit?`（默认 20，上限 50） | `{items:[SandboxRunReceipt], next_cursor}` | 否 |

#### LLM 配置 / 配额

| METHOD path | 文件:行号 | 鉴权 | 请求体关键字段 | 响应体关键字段 | 流 |
| --- | --- | --- | --- | --- | --- |
| `GET /llm-config` | `backend/api/v2/llm_config.py:20` | 登录 | 无 | `LlmConfigView{mode, configured, requires_config, base_url, model, key_hint, disable_reasoning, updated_at, last_verified_at, last_error, defaults:{base_url,model}, settings_path, key_present}` | 否 |
| `PUT /llm-config` | `backend/api/v2/llm_config.py:28` | 登录 | `{base_url: str(8..512, http/https), model: str(1..128), api_key: str(8..512), disable_reasoning: bool=true}` | 同上 `LlmConfigView`（落库加密，清空 last_error） | 否 |
| `DELETE /llm-config` | `backend/api/v2/llm_config.py:36` | 登录 | 无 | `LlmConfigView`（回落未配置态） | 否 |
| `POST /llm-config/test` | `backend/api/v2/llm_config.py:44` | 登录 | 无（用已存配置） | `{ok:bool, reply?(≤40), error?(≤500), code?, model, elapsed_ms, view}`；未配置 → 428 `LLM_CONFIG_REQUIRED` | 否 |
| `GET /quota` | `backend/api/v2/quota.py:17` | 登录 | 无 | `{enabled, window_seconds:86400, window_hours:24, reset_at, token_limit, call_limit, used_tokens, reserved_tokens, total_tokens, used_calls, reserved_calls, total_calls, scanned_runs, exceeded}` | 否 |

---

## 2. 认证与会话

### 2.1 Cookie

| 属性 | 值 | 证据 |
| --- | --- | --- |
| 名称 | `pm_brainstorm_session`（`settings.auth_cookie_name`） | `backend/core/config.py:133` |
| 内容 | `base64url(json).base64url(HMAC-SHA256(secret, payload))`，payload=`{"email","exp"}` | `backend/core/auth.py:606-621` |
| HttpOnly | `true` | `backend/api/auth_routes.py:42-55` |
| Secure | `settings.auth_cookie_secure`，默认 `False` | `backend/core/config.py:134` |
| SameSite | `lax`（默认） | `backend/core/config.py:135` |
| Domain | 空（默认同域） | `backend/core/config.py:136` |
| Path | `/` | `backend/api/auth_routes.py:53-54` |
| 生命周期 | `max_age = auth_session_days * 86400`，默认 **7 天**（滑动？否——服务端不续期，仅验证 exp） | `backend/api/auth_routes.py:52`、`backend/core/config.py:137`、`backend/core/auth.py:623-640` |
| 签名密钥 | `auth_secret_key`（`AUTH_SECRET_KEY` / `JWT_SECRET` 别名），长度 <32 视为未配置 | `backend/core/config.py:132`、`backend/core/auth.py:210-221` |
| 登出 | `delete_cookie` 用与设置时相同的 name/secure/samesite/domain/path | `backend/api/auth_routes.py:222-232` |

前端注意：Cookie 是 `HttpOnly`，**前端读不到**，判断登录态只能调 `GET /api/auth/me` 或依据 `POST /api/auth/*` 的 200（`backend/api/auth_routes.py:214-220`）。跨站部署时若 `auth_cookie_samesite=lax` + 前后端不同源，需要 `fetch(..., {credentials:"include"})` 且后端 CORS 已开启 `allow_credentials`（`backend/main.py:121`）。

### 2.2 两条登录路径

#### 2.2.1 邮箱验证码（主路径）

1. `GET /api/auth/methods` 决定 UI 显示哪些入口（`backend/api/auth_routes.py:110-133`）。
2. `POST /api/auth/email/code {email}`：
   - 邮箱非法 → **422**「请输入有效的邮箱地址」（`backend/core/auth.py:193-198`，路由 `backend/api/auth_routes.py:70-80`）。
   - 限流（IP 10 次/小时、邮箱 5 次/小时、全局 30 次/分钟）→ **429**，`detail={message, retry_after}`（`backend/api/auth_routes.py:73-80`、`backend/core/auth.py:41-45`）。
   - 重发窗口 `auth_code_resend_seconds=60` 内 → **429**「请等待 N 秒后重新发送」（`backend/core/auth.py:529-560`）。
   - SMTP 未配置且开启 `auth_code_log_fallback` → `delivery="logs"` + `hint`（`backend/core/auth.py:463-527`）。
   - 邮件通道异常：503（配置缺失）/ 504（连接超时）/ 502（其他 SMTP 失败）/ 422（收件人拒收）（`backend/api/auth_routes.py:81-98`）。
   - 成功 `{ok:true, retry_after: 60, delivery:"email"|"logs", message?, hint?}`（`backend/api/auth_routes.py:99-107`）。
3. `POST /api/auth/email/verify {email, code}`：
   - 验证码错误/过期/尝试超 5 次 → **401**「验证码错误或已过期」（`backend/api/auth_routes.py:205-211`、`backend/core/auth.py:36`、`:578-604`）。
   - 成功：`Set-Cookie` + `{authenticated:true, email, method:"email_code"}`（`backend/api/auth_routes.py:200-212`）。

验证码只接受 6 位数字（`backend/core/auth.py:578-590`），有效期 `auth_code_expire_minutes=10`（`backend/core/config.py:147`）。

#### 2.2.2 管理员密码（备用路径）

- 启用条件：`AUTH_PASSWORD_EMAIL` + `AUTH_PASSWORD_HASH` 同时配置；邮箱列表支持逗号/分号/空白分隔（`backend/core/auth.py:266-286`、`backend/core/config.py:144-145`）。
- 哈希格式 `pbkdf2_sha256$600000$salt$hash`（`backend/core/auth.py:235-264`、`:229`）。
- `POST /api/auth/password {password}`：
  - 未配置 → **503**「未启用管理员密码登录…」（`backend/api/auth_routes.py:170-176`）。
  - 限流（IP 20 次/小时、全局 60 次/分钟）→ **429**（`backend/api/auth_routes.py:177-185`、`backend/core/auth.py:231-232`、`:288-326`）。
  - 密码错 → **401**「密码不正确」（`backend/api/auth_routes.py:186-193`）。
  - 成功：`Set-Cookie` + `{authenticated:true, email, method:"password"}`（`backend/api/auth_routes.py:195-198`）。

### 2.3 失败状态码矩阵（认证域）

| 场景 | 状态码 | code | 证据 |
| --- | --- | --- | --- |
| 未带 Cookie / Cookie 过期 / 签名不符 | 401 | `UNAUTHENTICATED` | `backend/main.py:158-170`、`backend/core/auth.py:623-640` |
| `/api/auth/me` Cookie 失效 | 401 | `UNAUTHENTICATED`（detail「登录状态已失效」） | `backend/api/auth_routes.py:214-220` |
| 验证码错误/过期/次数超限 | 401 | `UNAUTHENTICATED` | `backend/api/auth_routes.py:205-211` |
| 密码错误 | 401 | `UNAUTHENTICATED` | `backend/api/auth_routes.py:186-193` |
| 邮箱格式非法 | 422 | `INVALID_REQUEST`（路由捕获 `ValueError` 抛 422，经 `HTTPException` handler 映射） | `backend/api/auth_routes.py:71-72`、`backend/api/errors.py:123-140` |
| 发送/登录限流 | 429 | `RATE_LIMITED`（`detail.retry_after` 秒） | `backend/api/auth_routes.py:73-80` |
| 登录服务未配置（无 secret / 无 SMTP） | 503 | `FEATURE_NOT_READY` | `backend/core/auth.py:214-221`、`backend/api/auth_routes.py:88-92` |
| 邮件通道超时/失败 | 504 / 502 | `INTERNAL` 映射 | `backend/api/auth_routes.py:93-98` |

---

## 3. 业务域分组与状态机

### 3.1 全局会话状态机（所有业务域共享）

`SessionPhase`（`backend/domain/contracts/enums.py:16-20`）：

| 值 | 旧版 v1 映射 | 中文标签 |
| --- | --- | --- |
| `clarifying` | `coach` | 澄清 |
| `brainstorming` | `brainstorm` | 共创 |
| `auditing` | `interview` | 审计中 |
| `audit_completed` | `interview` | 审计完成 |

映射证据：`backend/api/v2/common.py:39-44`（`V1_PHASE`）、`backend/domain/state_machine.py:59-64`（`PHASE_LABELS`）。

阶段跃迁：`clarifying → brainstorming`（confirm_brief / skip_clarification）、`brainstorming → auditing`（start_audit）、`auditing → audit_completed`（end_audit 正常结束）或 `auditing → brainstorming`（end_audit 以 cancelled/failed/legacy_unstructured 结束）、`audit_completed → brainstorming`（再次 brainstorm）（`backend/domain/state_machine.py:299-317`）。

**每个 action 的允许阶段**（`backend/domain/state_machine.py:26-53`）：

| action | 允许的 phase |
| --- | --- |
| `clarify` / `confirm_brief` / `skip_clarification` | `clarifying` |
| `revise_brief` | `clarifying` / `brainstorming` / `audit_completed` |
| `add_evidence` | 全部四个阶段 |
| `brainstorm` / `confirm_decision` / `start_audit` / `rebuild_legacy` / `start_loop` / `loop_decision` / `loop_round` | `brainstorming` / `audit_completed` |
| `answer_audit` | `auditing` |
| `correct_audit_assessment` | `auditing` / `audit_completed` |
| `end_audit` / `cancel_audit` | `auditing` |

违反时错误码选择（`backend/domain/state_machine.py:92-102`）：`revise_brief`+auditing → `AUDIT_ACTIVE`；`answer_audit`+audit_completed → `AUDIT_CLOSED`；`end_audit`/`cancel_audit`+audit_completed → `AUDIT_CLOSED`；`start_audit`+auditing → `AUDIT_ACTIVE`；其余 `INVALID_REQUEST`。文案「当前会话阶段「X」不允许执行「Y」（允许阶段：…）」+ `details{phase,action,allowed_phases}`（`backend/domain/state_machine.py:113-131`）。

`ACTION_LABELS` 中文名与 `ACTION_ADVANCES_PHASE = {confirm_brief, skip_clarification, start_audit, end_audit, cancel_audit}` 见 `backend/domain/state_machine.py:66-89`。

### 3.2 brainstorm（教练 / 多角色 / 消息）

**v2 主链路**：`POST /api/v2/sessions/{id}/commands`，`action ∈ {clarify, brainstorm, synthesis, confirm_brief, skip_clarification, revise_brief, add_evidence, confirm_decision}`。

- `brainstorm` payload：`{content: str, target?: auto|all|cto|designer|ops|target_user}`（`backend/domain/contracts/commands.py:62`）。
- 多角色并行：`ROLE_PARALLELISM=4`，`EXPERT_ROLES=(cto, designer, ops, target_user)`（`backend/domain/contracts/constants.py:16-34`、`:129-139`）。
- 消息写入：`MessageStage.brainstorm`、`SenderKind.agent` + `RoleCode`（`backend/domain/contracts/enums.py:57-73`）。
- 前端消费：Run 回执 `run_id` → `GET /api/v2/runs/{run_id}/events`（`events_url` 字段由 `backend/services/command_support.py:150-151` 生成，形如 `/api/v2/runs/{run_id}/events`）。

**旧版 SSE 事件翻译**（`backend/api/brainstorm_routes.py:99-181`）：
首帧固定 `phase_change{phase: <中文阶段标签>}`（`backend/api/brainstorm_routes.py:170`，`phase` 是 `legacy_phase()` 的中文标签值，不是枚举）；
随后按 `step.started` / `role.output.updated` / `role.completed` 翻译为 `role_start{role, role_name}` → `token{role, token}`（增量文本）→ `role_done{role, role_name, content}`；
`run.completed` / `run.cancelled` → `done`；`run.failed` → `error{message}` 再 `done`；`run.queued` / `run.started` / `product_state.updated` / `audit.updated` / `run.recovered` 在 v1 协议里没有对应事件，**直接丢弃**（`backend/api/brainstorm_routes.py:161-163`）。
`done` 恰好一次，订阅意外结束会补发（`:176-181`）。

**旧版 `target_role` 校验**：非法值 → 422 `INVALID_REQUEST`，`details.target_role`（`backend/api/brainstorm_routes.py:213-218`）。

生命周期：消息是**追加**的，`seq` 由服务端递增（唯一约束 `(session_id, seq)`，`backend/repositories/database_schema.py:82-108`）；前端不要自己算 seq，用 `GET .../messages?before_seq=` 反向翻页（§4.6）。

### 3.3 canvas（生成 / 增量 → 派生视图）

M1 起画布**不再由模型生成**，而是 `ProductState` 的确定性投影（`backend/api/v2/canvas.py:1-2`；旧端点注释 `backend/api/canvas_routes.py:1-20`）。

- 投影模型：`CanvasProjection{session_id, product_version, schema_version, root, branches}`（`backend/domain/contracts/models_product.py:418-423`）。
- 节点：`CanvasNode{id, kind, title, detail, status, claim_ids, option_ids, decision_ids, experiment_ids, source_message_ids, evidence_refs, model_speculation, unverified_numbers}`，`kind ∈ {problem,user,option,risk,assumption,question,experiment,decision,claim}`（`backend/domain/contracts/models_product.py:394-409`）。
- 写入接口全部 409 `CANVAS_IS_DERIVED`（`backend/api/canvas_routes.py:56-61`、`:88-99`）。
- 前端刷新时机：收到 `product_state.updated` 事件后重新拉 `GET /sessions/{id}/canvas?product_version=`（事件 payload 只有 `{product_version}`，见 §3.11）。

### 3.4 interview / audit（结构化面试）

**启动**：`action=start_audit`，`payload={expected_product_version?}`（`backend/domain/contracts/commands.py:74`）。
- 已存在未完成审计（created/opening/active/closing，以及 closing 失败需重生成报告）→ **200** `StartAuditRecovery{audit_id, reused:true, status, current_run_id?, latest_run_id?, session_version}`，不新建 Run（`backend/services/command_service.py:255-280`、`:408-431`）。
- 旧版 `POST /api/interview/start` 遇到恢复场景 → **409 `AUDIT_ACTIVE` + details.audit_id**（`backend/api/interview_routes.py:59-66`）。

**回答**：`action=answer_audit`，`payload={audit_id, question_id, answer(1..8000)}`（`backend/domain/contracts/commands.py:78`）。错误：审计不在 active → `AUDIT_CLOSED`；问题不是当前待答 → `QUESTION_NOT_ACTIVE`；已回答 → `QUESTION_ALREADY_ANSWERED`（`backend/domain/errors.py:43-46`、`backend/domain/state_machine.py:233-262`）。

**纠正评估**：`action=correct_audit_assessment`，`payload={audit_id, expected_audit_version(≥1), dimension?|question_id?(互斥), assessment, rationale, evidence_refs(≤8)}`（`backend/domain/contracts/commands.py:84-99`）。

**结束/取消**：`end_audit` / `cancel_audit`，`payload={audit_id}`，属**控制意图**（`CONTROL_ACTIONS`），返回 `ControlReceipt`，前端需轮询 `GET /api/v2/controls/{control_id}`（`backend/domain/contracts/enums.py:363`、`backend/api/v2/controls.py:12`）。控制状态 `ControlStatus ∈ {accepted, scheduled, applied, failed}`（`backend/domain/contracts/enums.py:366`）。

**审计状态机** `AuditStatus`（`backend/domain/contracts/enums.py:142-149`）：
`created → opening → active → closing → completed`，任意非终态可转 `failed` / `cancelled`；`failed → opening|closing`（允许重试）；`completed`/`cancelled` 为终态（`backend/domain/state_machine.py:233-243`）。`AUDIT_OPEN_STATUSES`（`:261`）、`AUDIT_ACCEPTS_ANSWERS={active}`（`:262`）。

**结束原因** `EndReason`：`completed` / `user_ended` / `cancelled` / `failed` / `legacy_unstructured`（`backend/domain/contracts/enums.py:161-166`）。

**评估结论** `Assessment`：`not_discussed` / `awaiting_answer` / `needs_clarification` / `supported` / `gap` / `not_applicable`（`backend/domain/contracts/enums.py:152-158`）。

**六维审计维度**（`backend/domain/contracts/constants.py:111-118`）：`problem_validity`（问题有效性）、`solution_effectiveness`（方案有效性）、`technical_risk`（技术风险）、`business_loop`（商业闭环）、`user_adoption`（用户采纳）、`execution_risk`（执行风险）。问题目标 12 个，硬上限 18（`:111-113`）。

**`GET /api/v2/audits/{audit_id}` 响应（`AuditSnapshot`，`backend/domain/contracts/models_product.py:484-504`）**：
`{id, session_id, product_version, audit_version, status, question_count, end_reason, active_question_id, pending_continuation, close_requested, closing_control_id, dimension_states[], questions[], report, last_error_code, last_error_message, created_at, updated_at}`。
其中 `questions[]` 为 `AuditQuestion{id, audit_id, ordinal, dimension, issue_refs, question_text, question_message_id, answer_message_id, assessment, rationale, evidence_refs}`（`:448-459`）；`report` 为 `AuditReport{audit_id, product_version, audit_version, end_reason, question_count, dimension_states, supported_points, unresolved_gaps, recommended_experiments, limitations, summary, unverified_numbers}`（`:462-478`）。

### 3.5 v2 sessions（会话 CRUD / 消息 / 产品状态）

生命周期：`POST /sessions` 一次事务内建 `session + 首条 user 消息 + 首个 clarify Run`（`backend/api/v2/common.py:460-515`、`backend/services/command_service.py:341-381`）。
- 首条 Run 也吃账户配额，超额 → 429 `ACCOUNT_QUOTA_EXCEEDED`，事务回滚，会话**不会**被创建（`backend/services/command_service.py:357-361`）。
- 创建前置 BYOK gate（`backend/api/v2/sessions.py:40-42`）。
- 幂等：`request_id` 可选；带则命中 `idempotency_records`（action=`create_session`, scope=`session:new`），返回 `reused=true`（`backend/api/v2/common.py:487-515`）。
- 软删：`deleted_at` 置位 + 取消活动 Run，返回 202；再次 `DELETE` 命中幂等记录直接回放 202（`backend/api/v2/sessions.py:109-172`）。
- `session_version` 单调递增，用于乐观锁；`current_product_version` 指向 `product_states` 最新版本（`backend/domain/contracts/views.py:139-157`）。

`SessionView` 字段（`backend/domain/contracts/views.py:139-157`）：`{id, owner_email, problem_statement, phase, session_version, current_product_version, current_audit_id, active_run_id, brief_status, current_loop_id, created_at, updated_at, deleted_at, message_count, my_role}`。
`my_role` 由 `session_role` 计算：`owner` / `editor` / `viewer`（`backend/repositories/session_common.py:32-43`）。

`brief_status` 枚举 `BriefStatus`：`draft` / `ready` / `confirmed` / `skipped`（`backend/domain/contracts/enums.py:135-139`）。

### 3.6 v2 access（权限总览与退出共享）

`GET /api/v2/access` 一次返回「我创建的 / 别人共享给我的 / 我的成员组 / 统计」四块，供权限页免多次请求（`backend/api/v2/access.py:21-87`）。
- 标题取问题陈述首行且 ≤60 字（`backend/api/v2/access.py:29-35`）。
- 每类上限 `ACCESS_PAGE_LIMIT=50`（`:27`）。
- `DELETE /sessions/{id}/share` 是「我主动退出别人共享给我的会话」，owner 调用 → 422；不在共享列表 → 404（`backend/api/v2/access.py:90-107`）。

### 3.7 v2 groups（成员组 + 批量共享）

- 组名唯一 `(owner_email, name)`（`backend/repositories/database_schema.py:509-523`）。
- 成员角色仅 `viewer` / `editor`（`backend/domain/contracts/share.py:20-33`、`backend/repositories/session_common.py:43`）。
- `POST /sessions/{id}/shares/from-group` 只允许 owner，且**幂等**：已在共享列表的账号计入 `already_shared`（`backend/api/v2/groups.py:78-99`）。
- 组是「共享模板」，不产生授权，只有 apply 到具体会话后才生效（同上）。

### 3.8 v2 llm-config（BYOK 模型配置）

- 默认 `llm_key_mode="byok"`：平台不提供模型额度，每个账号必须自带 Key（`backend/core/config.py:80`、`backend/services/llm_config_service.py:41-42`）。
- 未配置时，**耗模型**的 action 一律 **428 `LLM_CONFIG_REQUIRED`**，`details={settings_path:"模型 API 设置", mode:"byok"}`（`backend/services/llm_config_service.py:103-118`）。
- 免 gate 的同步 action（不调模型）：`confirm_brief`、`skip_clarification`、`revise_brief`、`add_evidence`、`confirm_decision`、`correct_audit_assessment`、`cancel_audit`（`backend/services/llm_config_service.py:45-55`）。
- 默认值与 UI 提示：`base_url="https://api.deepseek.com/v1"`、`model="deepseek-flash"`（`backend/domain/contracts/constants.py:55-56`）。
- `api_key` 只回显掩码 `key_hint`，写入后 `key_present=true`；`last_error` 记录上次调用失败（`backend/services/llm_config_service.py:121-212`）。
- `POST /llm-config/test` 会真实调一次模型，返回 `{ok, reply|error, elapsed_ms, view}`（`:174-212`）。

### 3.9 v2 quota（账户日配额）

- 窗口 24h（`ACCOUNT_QUOTA_WINDOW_SECONDS=86400`，`backend/domain/contracts/constants.py:51`）。
- `limits()` 为 0 表示不限（`account_daily_token_limit=0` / `account_daily_call_limit=0`，`backend/core/config.py:87-88`）。
- `used` 为已终结 Run 的实际 usage，`reserved` 为未终结 Run 的预算预留（`backend/services/quota_service.py:89-146`）。
- 超限 → 429 `ACCOUNT_QUOTA_EXCEEDED`，`details` 直接是 snapshot（`backend/services/quota_service.py:149-181`）。
- 前端用法：配额条直接渲染 `total_tokens / token_limit`、`total_calls / call_limit`、`reset_at`。

### 3.10 v2 loop（闭环 / 轮次 / 沙箱）

**闭环状态机** `LoopStatus`（`backend/domain/contracts/enums.py:183-188`）：`running` / `awaiting_decision` / `shipped` / `stopped` / `failed`。
**阶段** `LoopStage`：`ideate` → `validate` → `develop` → `test` → `evaluate`（`backend/domain/contracts/enums.py:196-204`）。
**阶段状态** `LoopStageStatus`：`pending` / `running` / `done` / `failed` / `skipped`（`:213）。
**轮次状态** `LoopRoundStatus`：`running` / `done` / `failed`（`:221）。
**判定** `LoopVerdict`：`pending` / `pass_` / `iterate` / `blocked`（`:227）。
**决策** `LoopDecisionKind`：`iterate` / `ship` / `stop`（`:234）。
**产物** `LoopArtifactKind`：`mvp_spec` / `validation` / `prototype` / `test_report` / `scorecard` / `sandbox_run`（`:240-248`）。
**评分** `LoopScoreKey`：`functionality`(25) / `feasibility`(15) / `user_value`(20) / `risk`(15) / `delivery`(10) / `testability`(10) / `docs`(5)，总分 100（`:276-296` + `backend/domain/contracts/loop.py`）。
**限额**：轮次 1..5（默认 3）、目标分 60..100（默认 85）、`MAX_LOOP_FEATURES=12`、`MAX_LOOP_ASSUMPTIONS=8`、`MAX_LOOP_FILES=12`、`MAX_LOOP_FILE_CHARS=6000`、`MAX_LOOP_CHECKS=12`、`MAX_LOOP_CASES=20`（`backend/domain/contracts/enums.py:306-319`）。
**沙箱** `SandboxStatus`：`passed` / `failed` / `timeout`（`backend/domain/contracts/loop.py:148`）；`GET /sandbox` 的 `enabled = loop_sandbox_enabled && allowed_commands 非空`（`backend/services/loop_sandbox.py:90-110`）。

`LoopSnapshot` 关键字段（`backend/domain/contracts/loop.py:204-227`）：`{loop_id, session_id, owner_email, status, scope, current_round, max_rounds, target_score, loop_version, focus, rounds[], mvp_spec, validation, prototype, test_report, scorecard, latest_run_id, decision, decision_note, closed_at, created_at, updated_at}`。

生命周期：`start_loop`（payload `{scope: mvp|optimize, max_rounds 1..5, target_score 60..100, focus≤2000, expected_product_version?}`，`backend/domain/contracts/loop.py:253-259`）→ 轮次 Run（`loop_round`）→ `awaiting_decision` → `loop_decision`（payload `{loop_id, expected_loop_version≥1, decision, note≤2000}`，`:261-266`）→ `iterate` 继续 / `ship` 交付 / `stop` 停止。错误：`LOOP_ACTIVE` / `LOOP_NOT_AWAITING_DECISION` / `LOOP_ROUNDS_EXHAUSTED` / `LOOP_CLAIMED` / `LOOP_VERSION_CONFLICT`（`backend/domain/errors.py:50-54`）。

### 3.11 Run 与事件负载（前端合并契约）

`RunStatus`（`backend/domain/contracts/enums.py:23-31`）：`queued` / `running` / `interrupted` / `cancel_requested` / `succeeded` / `partial_succeeded` / `failed` / `cancelled`。
- 终态集合 `{succeeded, partial_succeeded, failed, cancelled}`（`:34`）；活动集合 `{queued, running, interrupted, cancel_requested}`（`:37`）。
- `StepStatus`：`pending` / `running` / `interrupted` / `succeeded` / `failed` / `cancelled` / `skipped`（`:40-47`）。
- `RunView`（`backend/domain/contracts/views.py:174-199`）：`{id, session_id, action, status, request_id, base_session_version, base_product_version, result_product_version, lease_owner, lease_epoch, lease_expires_at, parent_run_id, audit_id, error_code, error_message, created_at, started_at, finished_at, deadline_at}`。

**关键事件 payload**：

| 事件 | payload | 证据 |
| --- | --- | --- |
| `product_state.updated` | `{product_version}`（**只给版本号**，内容要重新 GET） | `backend/workflows/coach.py:531-536`、`backend/workflows/brainstorm.py:363`、`backend/workflows/synthesis.py:630`、`backend/workflows/loop.py:400` |
| `audit.updated`（开场） | `{audit_id, status:"active", question_count:1, ordinal:1, dimension}` | `backend/workflows/audit.py:402-413` |
| `audit.updated`（答题后） | `{audit_id, status:"active", question_count, ordinal, dimension, assessed_ordinal, assessment}` | `backend/workflows/audit.py:596-605` |
| `audit.updated`（收尾） | `{audit_id, status:"completed", question_count, end_reason, generated_by}` | `backend/workflows/audit.py:588-595` |
| `loop.updated` | `LoopUpdatedPayload{loop_id, status, current_round, loop_version, stage, stage_status, round_status, score, verdict, artifact_ids[]}` | `backend/workflows/loop_state.py:46-71`、`backend/domain/contracts/loop.py:229-241` |
| 终结事件 | `{status, error_code, message, recovery:"force_terminal"}` | `backend/workflows/runner_outcome.py:289-303` |

### 3.12 shares（共享）与 voice（语音）

**共享**（详见 §1.4 表格）：`POST/DELETE /sessions/{id}/shares` 都是 owner-only；被共享者通过 `GET /api/v2/access` 的 `incoming` 发现会话，通过 `GET /api/v2/sessions` 也能列出（共享加入查询，`backend/repositories/session_share.py:94-127`）。角色继承：`viewer` 只读，`editor` 可提交命令但 Run/幂等/模型 Key 一律记在 owner 名下（`backend/api/v2/commands.py:45-53`）。

**语音**：
- `GET /api/voice/capabilities` 决定是否显示录音按钮；`stt_enabled=false` 时 `stt_model=null`（`backend/api/voice_routes.py:38-46`）。
- `POST /api/voice/stt` 必须 `multipart/form-data` 且字段名恰为 `file`；上限 12MiB、时长 300s（`backend/core/config.py:95-96`）。
- `POST /api/voice/tts` 返回 `audio/mpeg`，`text` 上限 3000 字符（`backend/core/config.py:99`）。
- 错误码：415（类型）/400（空）/413（过大）/503（未配置）/502（上游）/504? 见 `backend/api/voice_routes.py:48-92`。

### 3.13 ops（健康检查与运维）

- `/health` 只看配置是否齐全，缺 Key 时 `degraded` 并给 `warnings`（`backend/main.py:664-741`）。
- `/health/ready` 检查阻塞项，非 ok 返回 503（`backend/main.py:751-761`、`:664-680`）。
- `/health/detail` 登录返回完整诊断（worker 心跳、队列、存储、沙箱、budget profile、report_quality 等）；`worker` 状态有 15s 缓存（`backend/main.py:386-465`、`_WORKER_STATUS_TTL_SECONDS=15.0`：`:209`），`WORKER_STALL_SECONDS=120.0`（`:209-210`）。
- `report_quality.verdict ∈ {no_data, insufficient, frequent, occasional, clean, unknown}`（`backend/main.py:253-270`）。
- 匿名脱敏视图 `redacted` 字段列表见 `backend/main.py:835-843`。

---

## 4. 前端必须遵守的约束

### 4.1 幂等键（最容易被漏掉）

| 端点 | 要求 | 证据 |
| --- | --- | --- |
| `POST /api/v2/sessions/{id}/commands` | **必须**提供 `Idempotency-Key` 头或 `body.request_id`；两者都给且不一致 → 422 `IDEMPOTENCY_KEY_MISMATCH`；都没有 → 422「缺少 request_id 或 Idempotency-Key 头」 | `backend/api/v2/common.py:133-147`、`backend/api/v2/commands.py:33` |
| `DELETE /api/v2/sessions/{id}` | **必须** `Idempotency-Key` 头（body 里的 `request_id` 不生效） | `backend/api/v2/sessions.py:118`、`backend/api/v2/common.py:163-167` |
| `POST /api/v2/runs/{id}/retry-failed` | **必须** `request_id`（header 或 body） | `backend/api/v2/runs.py:201`、`backend/api/v2/common.py:133-147` |
| `POST /api/v2/sessions` | 可选；带则重复提交返回同一会话 + `reused:true` | `backend/api/v2/sessions.py:43`、`backend/api/v2/common.py:487-515` |
| `POST /api/v2/runs/{id}/cancel` | 可选；带了就校验长度 | `backend/api/v2/runs.py:180-183` |
| 共享 / 成员组 / llm-config / quota | 无需幂等键 | `backend/api/v2/{shares,groups,llm_config,quota}.py` 未调用 `resolve_request_id` |

格式约束：`request_id` 长度必须 **8..64**（`backend/api/v2/common.py:127-130`）。同一 `request_id` 复用到不同 action/scope → 409 `IDEMPOTENCY_KEY_REUSED`（`backend/api/v2/common.py:403-424`）。幂等记录保留 7 天（`backend/domain/contracts/constants.py:41`）。

**前端做法**：用户点击「提交」时生成一个 UUIDv4 存进组件状态，请求重试沿用同一个；成功后再清空。不要用时间戳或自增数。

### 4.2 乐观更新与版本号

- 所有写命令可带 `expected_session_version`；与当前不符 → 409 `VERSION_CONFLICT`，`details={expected_session_version, current_session_version}`（`backend/services/command_support.py:275-286`）。
- 前端收到 409 必须：拉最新 `GET /sessions/{id}` → 提示「内容已更新，已为你刷新」→ 让用户重试，**不要静默重放**。
- `session_version` 由命令结果推进；`current_product_version` 由 `product_state.updated` 推进（`backend/domain/contracts/views.py:139-157`）。
- 闭环另有 `loop_version`（`LoopDecisionPayload.expected_loop_version`，`backend/domain/contracts/loop.py:261-266`），冲突码 `LOOP_VERSION_CONFLICT`。
- 审计有 `audit_version`（`CorrectAssessmentPayload.expected_audit_version`，`backend/domain/contracts/commands.py:84-99`）。

### 4.3 轮询 / SSE 契约

1. **提交命令 → 拿 `run_id` → 立刻订阅 SSE**：`GET /api/v2/runs/{run_id}/events`（`events_url` 直接可用，`backend/services/command_support.py:150-151`）。
2. 断线重连必须带 `Last-Event-ID`（浏览器 EventSource 自动带；`fetch` 手写流需自己保存最后一个 `id:`）。服务端取 `max(Last-Event-ID, after_seq)`（`backend/api/sse.py:101-134`）。
3. 收到终结事件后**不要**继续重连；重连会得到历史回放后立刻关闭（`backend/api/sse.py:153-192`）。
4. 心跳 15s，客户端 45s 无任何帧可判死（`backend/api/sse.py:35`）。
5. 事件乱序保护：用 `event_seq` 单调递增去重（`backend/domain/contracts/views.py:117-131`）。
6. `product_state.updated` / `audit.updated` / `loop.updated` 是**增量提示**不是全量数据：必须补一次 GET（`/canvas`、`/product-state`、`/audits/{id}`、`/loops/{id}`）。
7. 旧版端点（`/api/brainstorm/*`、`/api/interview/*`）**不发心跳**（`keepalive_seconds=0.0`，`backend/api/brainstorm_routes.py:170-181`），前端需自行超时判死。
8. 客户端断开**不会**取消 Run（`backend/api/sse.py:14-18`），要取消得显式 `POST /runs/{id}/cancel`。

### 4.4 限流与配额

| 限制 | 数值 | 触发响应 | 证据 |
| --- | --- | --- | --- |
| 命令频率 | **20 次/分钟/用户** | 429 `RATE_LIMITED`「操作过于频繁，请稍后再试」 | `backend/domain/contracts/constants.py:16-34`、`backend/services/command_support.py:257-272`、`backend/services/command_service.py:223` |
| 单会话并发 Run | **1 个**（有活动 Run 就拒） | 409 `SESSION_BUSY` + `details.active_run_id` | `backend/services/command_support.py:289-296` |
| 每用户排队 Run | **3 个** | 429 `QUEUE_LIMIT_EXCEEDED` + `details{queued,limit}` | `backend/services/command_support.py:299-306`、`constants.py:16-34` |
| 账户日配额 | 默认关闭（limit=0） | 429 `ACCOUNT_QUOTA_EXCEEDED` + quota snapshot | `backend/services/quota_service.py:149-181` |
| 邮件验证码 | IP 10/h、邮箱 5/h、全局 30/min | 429 + `retry_after` | `backend/core/auth.py:41-45` |
| 密码登录 | IP 20/h、全局 60/min | 429 | `backend/core/auth.py:231-232` |
| BYOK 未配置 | — | **428** `LLM_CONFIG_REQUIRED` | `backend/services/llm_config_service.py:103-118` |

前端处置：429 时读 `details.retry_after`（认证域在 `detail.retry_after`，见 `backend/api/auth_routes.py:73-80`）做倒计时，**不要**立即重试。

### 4.5 超时

| 超时 | 值 | 证据 |
| --- | --- | --- |
| 单个 Run 总时长 | 300s | `backend/domain/contracts/constants.py:16-34`（`RUN_TIMEOUT_SECONDS`） |
| 单个 step | 90s | 同上 |
| 排队上限 | 600s | 同上 |
| Worker 租约 | 30s（每 10s 续租） | 同上 |
| SSE 心跳 | 15s | `backend/api/sse.py:35` |
| LLM 单次调用 | 60s | `backend/core/config.py:74` |
| 沙箱命令 | 20s（默认，可 1..60 覆盖） | `backend/core/config.py:160-163`、`backend/domain/contracts/loop.py:154-159` |

前端 HTTP 客户端对普通请求建议 30s，对 SSE 不设总时长上限（只在 45s 无帧时判死）。

### 4.6 分页与排序

| 端点 | 机制 | 约束 |
| --- | --- | --- |
| `GET /api/v2/sessions` | 游标 `cursor` = 上一页最后一条 `session_id`；排序 `(updated_at DESC, id DESC)` | 默认 20，上限 100（`backend/api/v2/common.py:175-184`、`backend/repositories/session_share.py:94-127`） |
| `GET /sessions/{id}/messages` | `before_seq` 反向翻页；`next_before_seq` 仅在整页时返回 | `before_seq<1` → 422；默认 50，上限 100（`backend/api/v2/sessions.py:175-203`、`constants.py:103-106`） |
| `GET /sessions/{id}/runs` | `limit`，`next_cursor` 恒 `null`（暂不全量分页） | 默认 10，上限 50（`backend/api/v2/sessions.py:75-93`） |
| `GET /sessions/{id}/loops` | `limit`，`next_cursor` 预留 | 默认 20，上限 50（`backend/api/v2/loops.py:66-82`） |
| `GET /loops/{id}/sandbox-runs` | `limit` + `next_cursor` | 默认 20，上限 50（`backend/api/v2/loops.py:30-31`、`:170-192`） |
| `GET /access` | 无分页，硬上限 50/类 | `backend/api/v2/access.py:21-87` |

超出上限不会报错，**静默截断为上限**（`backend/api/v2/common.py:175-184`）。`limit<1` 才 422。

### 4.7 软删除

- 只有 `sessions` 有软删（`deleted_at`，`backend/repositories/database_schema.py:56-80`）。
- 删除后：列表不返回（`session_share.py:111-112`）；按 id 访问 404；共享关系随之失效。
- `DELETE` 是幂等的 202，重复调用回放第一次结果（`backend/api/v2/sessions.py:118-129`）。
- 删除时顺带取消活动 Run（`backend/api/v2/sessions.py:145-160`）。

### 4.8 owner 校验与「403/404 等价」陷阱

- 存在但无权 → **403** `FORBIDDEN`「无权访问该会话」；不存在或已软删 → **404** `NOT_FOUND`「会话不存在」（`backend/api/v2/common.py:314-330`）。
- 共享会话：`viewer` 读 OK，写命令 403「该会话对你只读，不能提交命令」；`editor` 可写但**不能**改共享列表/删除会话（`require_session_owner`，403「只有会话所有者可以执行该操作」）（`backend/api/v2/common.py:333-359`）。
- 闭环相关：`GET /loops/{id}` 同时校验闭环归属与会话归属（`backend/api/v2/loops.py:57-63`）。
- Run 相关：`require_owned_run` 只按 `owner_email` 判定，**共享成员看不到别人 Run 的详情/事件**（`backend/api/v2/common.py:362-363`、`backend/api/v2/runs.py:83`）。这是当前设计，前端在协作文档里不要给 viewer/editor 展示「查看 Run 详情」入口。

### 4.9 多租户 / 身份透传

- 所有租户隔离以 Cookie 解出的 `email` 为准，**不接受** body 或 query 里的 email 参数（`backend/api/v2/common.py:116-120`）。
- `editor` 提交命令时以 **owner 的 email** 落账（Run 归属、幂等键、模型 Key 都是 owner 的）（`backend/api/v2/commands.py:45-53`）——前端不要用当前登录人去拼 Run 查询。
- 成员组名在 owner 内唯一（`backend/repositories/database_schema.py:509-523`）。

### 4.10 其他硬约束

- 请求模型全部 `extra="forbid"`：多传字段 → 422（`backend/domain/contracts/constants.py:212-215`）。
- `problem_statement` 上限 8000 字符（`MAX_USER_INPUT_CHARS`，`constants.py:18`），超限 422 `INPUT_TOO_LONG` + `details{length,limit}`（`backend/api/v2/common.py:460-515`）。
- 所有 ID 用小写 32 位 hex；传 12 位旧 ID 服务端会做别名解析（`session_id_aliases`），但响应里只返回新 ID（`backend/api/v2/common.py:297-311`）。
- 画布只读：任何 PUT 画布请求都 409（§3.3）。
- `GET /health` 系列不走 `/api/` 鉴权，可用于登录页探活（`backend/main.py:140-178`）。

---

## 5. 不可丢失清单（前端漏接即丢功能）

### P0（核心链路，漏接 = 产品不可用）

| # | 端点 / 机制 | 漏接后果 | 证据 |
| --- | --- | --- | --- |
| P0-1 | `GET /api/v2/runs/{run_id}/events`（SSE）+ 断线重连带 `Last-Event-ID` | 所有 AI 输出都看不到；刷新后丢失进行中的流 | `backend/api/v2/runs.py:149-172`、`backend/api/sse.py:101-192` |
| P0-2 | 命令提交必须带 `request_id`/`Idempotency-Key` | 弱网重试产生重复 Run（重复扣配额/重复消息） | `backend/api/v2/commands.py:33`、`backend/api/v2/common.py:133-147` |
| P0-3 | `GET /api/v2/llm-config` + 428 `LLM_CONFIG_REQUIRED` 引导 | 新用户第一次建会话就 428，界面白屏或报「未知错误」 | `backend/services/llm_config_service.py:103-118`、`backend/api/v2/sessions.py:40-42` |
| P0-4 | `GET /api/v2/sessions/{id}` 的 `session_version` 用于乐观锁 | 多标签页/协作时相互覆盖状态，冲突不可恢复 | `backend/services/command_support.py:275-286` |
| P0-5 | `start_audit` 的 **200** `StartAuditRecovery` 分支 | 审计中断后无法恢复，用户看到 409 后再也开不了审计 | `backend/services/command_service.py:255-280`、`:408-431` |
| P0-6 | `product_state.updated` 后重新拉 `/product-state` 与 `/canvas` | 画布/简报/决策区永远停在旧版本 | `backend/workflows/coach.py:531-536`、`backend/api/v2/canvas.py:21-27` |
| P0-7 | `audit.updated` 驱动问题区刷新（含 `ordinal`/`assessment`/`end_reason`） | 「第 N 问 / 历史问答 / 报告收尾」不更新 | `backend/workflows/audit.py:402-413`、`:588-605` |
| P0-8 | 共享会话的 `my_role`（`owner/editor/viewer`）驱动按钮可见性 | viewer 看到可编辑按钮，点了必 403 | `backend/domain/contracts/views.py:139-157`、`backend/api/v2/common.py:342-348` |

### P1（重要功能，漏接 = 功能降级）

| # | 端点 / 机制 | 漏接后果 | 证据 |
| --- | --- | --- | --- |
| P1-1 | `GET /api/v2/access` | 权限页无法展示「共享给我的会话」与成员组 | `backend/api/v2/access.py:21-87` |
| P1-2 | `GET /api/v2/quota` | 配额条空白，用户不理解 429 | `backend/api/v2/quota.py:17`、`backend/services/quota_service.py:119-146` |
| P1-3 | `GET /api/v2/audits/{audit_id}` | 刷新后审计区无法重建（问题列表/报告/失败原因都在快照里） | `backend/api/v2/audits.py:18`、`backend/domain/contracts/models_product.py:484-504` |
| P1-4 | `POST /runs/{id}/cancel` + 202/200 双语义 | 无法中断长任务；重复点击会拿到 200 而非报错 | `backend/api/v2/runs.py:175-195` |
| P1-5 | `POST /runs/{id}/retry-failed` | 失败 Run 只能重开新会话 | `backend/api/v2/runs.py:198-216` |
| P1-6 | `GET /api/v2/sessions/{id}/runs` | 刷新后无法恢复「最近任务」列表 | `backend/api/v2/sessions.py:75-93` |
| P1-7 | `GET /api/v2/sessions/{id}/messages?before_seq=` | 长会话只能看到首页，向上滚动加载不出来 | `backend/api/v2/sessions.py:175-203` |
| P1-8 | `GET /api/v2/controls/{control_id}` | `end_audit`/`cancel_audit` 提交后没有收口反馈 | `backend/api/v2/controls.py:12`、`backend/domain/contracts/enums.py:363-366` |
| P1-9 | `GET /api/v2/sessions/{id}/loops` 与 `GET /loops/{id}` | 闭环页刷新后空白，决策按钮无 `loop_version` | `backend/api/v2/loops.py:66-113` |
| P1-10 | `GET /api/v2/sandbox` 的 `enabled` | 沙箱关停时仍显示「运行」按钮 | `backend/api/v2/loops.py:128`、`backend/services/loop_sandbox.py:90-110` |
| P1-11 | `DELETE /sessions/{id}/share`（退出共享） | 被共享者无法自助移除 | `backend/api/v2/access.py:90-107` |
| P1-12 | `POST /sessions/{id}/shares/from-group` | 成员组共享能力整个不可用 | `backend/api/v2/groups.py:78-99` |
| P1-13 | `GET /api/voice/capabilities` | 未配置 STT 时仍显示录音，点了必然 503 | `backend/api/voice_routes.py:38-46` |
| P1-14 | 旧版适配端点（`/api/session`、`/api/brainstorm/*`、`/api/canvas/*`、`/api/interview/*`） | 若前端仍有旧页面，不迁到 v2 会与新数据（画布派生、审计恢复、共享）状态不一致 | `backend/main.py:181-189` |
| P1-15 | `/health` 探活与 `degraded` 警告 | 配置缺失时用户只看到「发送失败」而非具体原因 | `backend/main.py:728-741` |

### 明确「不存在的功能」（前端不要做）

- 画布编辑/拖拽保存：**已移除**，写接口固定 409（`backend/api/canvas_routes.py:56-61`）。
- 消息编辑/删除：**未在代码中找到**任何 `PUT/PATCH/DELETE /messages` 路由。
- 会话名称自定义：**未在代码中找到**，标题由 `problem_statement` 首行派生（`backend/api/v2/access.py:29-35`）。
- v2 的语音端点：**未在代码中找到**，语音只有 `/api/voice/*`。
- v2 的 `GET /sessions/{id}/brief` 独立端点：**未在代码中找到**，简报在 `GET /sessions/{id}` 的 `brief` 字段或 `product-state.brief` 内。

---

## Open questions

1. `GET /api/v2/sessions/{id}/runs`、`/loops`、`/sandbox-runs` 的 `next_cursor` 目前恒为 `null`（`backend/api/v2/sessions.py:93`、`backend/api/v2/loops.py:68`），是否意味着 M1 之后不做深分页、前端一律只取前 N 条？
2. 旧版 `/api/brainstorm/*`、`/api/interview/*` 的 SSE 不发心跳（`backend/api/brainstorm_routes.py:170-181`），前端是继续维护这两套流，还是 v14 直接下线旧页面？
3. `viewer`/`editor` 无法读别人 Run 的详情与事件（`backend/api/v2/common.py:362-363`），协作场景下「谁在跑什么」的可见性是否计划补齐？
4. `POST /api/v2/sessions` 的 `problem_statement` 没有 `min_length` 校验，只靠 `create_session_core` 的 strip 后非空判断（`backend/api/v2/common.py:460-515`），前端是否需要先做空值拦截？
5. `GET /api/v2/sessions` 的 `cursor` 只接受 session id（`backend/repositories/session_share.py:113-123`），若上一次数据被删，游标会退化为「从头开始」——是否需要后端改成不透明游标？
6. `LLM_CONFIG_REQUIRED` 用 428 状态码（`backend/domain/errors.py:33`），部分前端 HTTP 库不把 428 当业务错误处理，是否要同时兼容 `code` 判断？