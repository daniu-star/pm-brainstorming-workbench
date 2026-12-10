# 04 · 后端实现质量审计（seminar-v2）

后端 33979 行（不含测试），FastAPI + SQLite/Postgres 双方言 + 自建 worker 进程。27 个 API 模块 / 76 个路由装饰器、23 个 workflow 模块、19 个 service、24 个 repository、93 个测试文件 / 1067 个 `def test_`。以下结论均来自本机只读核实。

## 1 分层图与依赖方向

```
api/ (27 文件 3682 行，含 v2/ 18 个)          HTTP 边界：路由、鉴权中间件、SSE、错误体
 └ services/ (19 文件 7264 行)   用例编排：命令入口、幂等、配额、取消/重试、投影
    └ workflows/ (23 文件 8093 行) 长任务执行：brainstorm / audit / loop / runner
       └ repositories/ (24 文件 5948 行) 持久化：各 repo + schema + 领取租约 + 事件
          └ domain/ (11 文件 2463 行) 纯契约：枚举、状态机、模型，零上层依赖 ✅
workers/ (2 文件 420 行)  独立进程，只经 repositories + workflows.runner 落地
core/ (11 文件 3634 行)   横切：auth / config / llm_client / db_snapshot / crypto
rag/ (4 文件 652 行)      Chroma 检索；migrations/ 仅 2 个 JSON 导入脚本
```

实测依赖方向（`grep "from <layer>"`）：`domain/` 不 import 任何上层 ✅；`repositories/` 与 `workflows/`、`services/` 都不 import `api/` ✅。

**反向依赖 / 职责泄漏（4 处）**

- `repositories/audit_report.py:90-92` 仓储层在读取时 `from services import number_guard` 重算数字校验 —— 读模型里塞了服务层判定逻辑，仓储不再是纯存取。
- `services/command_sync.py:405` `from workflows import audit as audit_workflow`，而 `workflows/audit.py:45,76` 又 `from services import ...` —— services 与 workflows 构成导入环，`import` 顺序敏感。
- `workflows/` 下 13 个文件直接 `from repositories import ...` 写库（audit.py / audit_apply.py / brainstorm.py / loop.py / runner_outcome.py 等），绕过 service 层，导致「唯一写路径」只对命令层成立，workflow 侧另有一条写路径。
- `api/v2/access.py:16`、`api/v2/public_reports.py:27` API 层直连 `member_group_repo` / `SessionRow`，跳过了 service；`api/v2/common.py:103-108` 的 `open_db()` 只是 `session_scope()` 的空转发壳。

## 2 评分（0–100）

| 维度 | 分 | 判据 |
| --- | --- | --- |
| 数据模型 | 70 | 表、枚举、状态机、唯一键齐全（`uq_events_run_seq`/`uq_steps_run_logical`/`uq_control_intents_request`），`ProductStateRow` 按版本只插不改方向正确；扣分在 `RunRow` 缺「一会话一活跃 run」约束与 `(owner,request_id)` 唯一键、`heartbeat_at` 用 `String(32)` 存时间戳（`database_schema.py:165`）。 |
| 事务与一致性 | 58 | 有 `session_scope` 短事务、`begin_nested` 抢占幂等键、事件 seq 唯一键重试；但租约恢复、活跃 run 判定、session 版本推进三处都是 Python 读改写，无 CAS。 |
| 任务可靠性 | 74 | 租约 + `lease_epoch` + 续约线程 + 超时/排队截止 + `reconcile_control_intents` 补回执，是本仓最强的一环；缺口在崩溃补偿路径本身不幂等。 |
| 可观测性 | 45 | 结构化 `event=` 日志 + request_id 贯穿 + 四级健康检查（含 persistence 是否 durable）设计得很好；但全仓 grep `prometheus|statsd|/metrics` 零命中，没有一条时间序列指标、没有访问日志、没有 run 耗时直方图。 |
| 安全 | 60 | 中间件单点鉴权、`compare_digest`、分享页字段白名单脱敏、沙箱禁元字符与敏感 env，做得比一般项目细；扣分在验证码明文落日志、分享令牌与 Cookie 同密钥且有空密钥兜底、editor 以 owner 身份落账。 |
| **综合** | **63** | 长任务可靠性接近可用产品，一致性与可运维性是硬短板。 |

## 3 问题清单

### P0（会造成数据错乱或越权，上线前必修）

1. **租约恢复不是原子 CAS，会抢走活着的 Run**。`repositories/run_claim.py:257-272`：`SELECT status=running AND lease_expires_at<now` 后在 Python 里改 `status=interrupted; lease_owner=None` 再 `db.flush()`，flush 出的 UPDATE 只带 `WHERE id=:id`，不带 `lease_epoch`。触发：worker A 的续约在 SELECT 之后、flush 之前成功（续约是另一个线程，`runner_drive.py:213-251` 每 10s 一次），A 的行被 B 覆盖成 interrupted 并被重新领取 → 同一 Run 两个执行者。
2. **`_ensure_no_active_run` 是 check-then-act，且库层没有兜底约束**。`services/command_support.py:289-296` 先 `active_run_for_session` 再抛 `SESSION_BUSY`；`repositories/database_schema.py:143-192` 的 `RunRow` 既无「每 session 仅一个活跃 run」的部分唯一索引，也无 `(owner_email, request_id)` 唯一键（`__mapper_args__/version_id_col` 全文件无命中）。触发：同一会话两个不同 request_id 并发提交，两侧都读到无活跃 run，各建一条 queued Run，`session.active_run_id` 被后提交者覆盖，另一条成孤儿但仍可被 worker 领取。
3. **没有可回滚的迁移体系**。`repositories/database.py:323-334` 用 `create_all + _additive_schema_upgrade + add_missing_columns` 代替迁移；`database_schema.py:806-836` 遇到 NOT NULL 且无默认值的新列直接 `raise RuntimeError` 要求人工处理，`_additive_schema_upgrade`（`database_schema.py:708-738`）只在 SQLite 生效、列名硬编码。`docs/v4-release-checklist.md:49` 却让人「先跑 alembic upgrade head」，而 `backend/migrations/` 只有 `import_json_plan.py`、`import_json_sessions.py`，无 `alembic.ini`、无 `versions/`（`requirements.txt:8` 装了 alembic 但没用）。后果：HF Space 回滚到旧镜像 + 新库结构 = 直接 500，且没有 downgrade 路径。
4. **验证码以明文写进服务日志，且 Dockerfile 默认打开**。`Dockerfile:43-47` `ENV AUTH_CODE_LOG_FALLBACK="true"`，对应 `core/auth.py:520-533` `logger.warning("event=auth.code_log_fallback email=%s code=%s ...")`。线上 SMTP 一抖动，任意邮箱的登录码就进了平台日志；日志可被 HF Space 协作者与任何日志采集端读到，等于绕过密码登录。
5. **分享令牌与登录 Cookie 共用同一密钥，且有空密钥硬编码兜底**。`api/v2/public_reports.py:55-58` `_signing_key()` 返回 `settings.auth_secret_key or "pm-brainstorm-dev-secret"`，而 `core/auth.py:693` 的会话 token HMAC 用的就是同一个 `auth_secret_key`。后果三连：轮换 Cookie 密钥会静默作废所有已发分享链接；`AUTH_SECRET_KEY` 为空时（`core/config.py:141` 默认 `""`）任何人都能离线伪造 30 天公开报告链接；令牌无签发记录、无撤销、无一次性（`public_reports.py:113-155` 每次调用都发新 token）。

### P1（可靠性/一致性缺陷，一个迭代内修）

6. **幂等键占位先于权限与归属校验**。`services/command_service.py:189-210` 的 ① 步先 `_claim_idempotency_with_retry`，`:212-216` 才做 `_require_session` / FORBIDDEN。触发：他人用别人 session_id + 同一 request_id 反复请求，会先把幂等键烧掉并把 409「正在处理中」返回给真正的所有者，语义上 409 遮蔽了 403，越权探测也能留下脏键。
7. **两套幂等写法并存，非原子那套仍在生产路径**。`repositories/run_idempotency.py:33-68` `save_idempotency` 是 `db.get` → `db.add`（无唯一键保护下的竞态），调用方为 `services/command_cancel.py:458`（retry_run 建子 Run）与 `api/v2/common.py:440`；而命令主路径走 `claim_idempotency`（`:71-114`，`begin_nested` + IntegrityError）+ `complete_idempotency`（`:117-137`）。重试路径因此在并发下仍可能双建子 Run。
8. **限流表只增不减**。`repositories/database_schema.py:403-417` `RateLimitRow` 每次命令 upsert 一行窗口计数，而 worker 维护只清理 `prune_idempotency` / `prune_expired_codes` / `prune_intermediate_payloads` 三类（`workers/run_worker.py:224-258`），没有 `prune_rate_limits`。触发：按 20 次/分钟/人的强度，单用户一天可产生上万行，SQLite 文件与快照体积单调上涨，快照上传时间随之变长。
9. **SSE 断线续传依赖「永不压缩」，但压缩任务其实在跑**。`api/sse.py:42` `RETENTION_WATERMARK = 0` 并注释「M1 不压缩历史事件」，但 `workers/run_worker.py:209-222` 每 3600s 调 `repositories/run_steps.py:287-320` `compact_events`，它会真删终结 Run 的旧事件（`created_at < cutoff AND seq < max_seq`，limit 5000）。水位实际由每个请求现算（`api/v2/runs.py:162` `watermark = max(RETENTION_WATERMARK, oldest or 0)`），于是同一个 `Last-Event-ID` 在压缩前后可能先续传成功、后变 410 `EVENT_CURSOR_EXPIRED`（`api/sse.py:124-130`），而 410 没有「返回快照」的兜底契约，只能靠前端自己重拉。
10. **没有任何指标出口**。全仓 grep `prometheus|statsd|/metrics|Histogram(` 零命中；能看的只有 `main.py:733-900` 的四个健康端点和 `event=` 日志。`/health/detail` 里的 `queues`/`storage` 是唯一近似仪表盘的东西，但它是快照值、无时间维度，无法回答「过去一小时 P95 排队时长」「失败率是否上升」。
11. **多个 `run_worker.py:196-290` tick 步骤与 API 共享一个 SQLite 写锁**。tick 在单个 `session_scope` 里串起 recover → requeue → expire → compact → 三种 prune → reconcile → count → claim，`compact_events` 一次最多删 5000 行。触发：压缩轮碰上用户提交，`busy_timeout=5000`（`database.py:160-163`）用尽后命令层直接 503「数据库繁忙，请稍后重试」（`command_support.py:372-401`），用户看到的是莫名失败。
12. **沙箱命令在请求线程同步跑最长 60s**。`api/v2/loops.py:136-160` 拿完 loop 信息就关库连接，然后 `sandbox.run_sandbox(...)`（`services/loop_sandbox.py:199-240`）同步阻塞到子进程退出。注释只论证了「不占数据库连接」，但占住的是 FastAPI 线程池 worker；几个并发沙箱就能把整站 API 打到排队，且该路径不经过 run/租约体系（没有超时补偿、没有事件流）。
13. **Worker 与 API 同容器、启动只靠固定 `sleep(1.5)`**。`scripts/container_start.py:129-131` 先 spawn `-m workers.run_worker` 再 `time.sleep(1.5)` 起 uvicorn，注释理由是「让 Worker 先完成恢复」。冷启动时 SQLite 恢复 + 快照回灌（`container_start.py:36-53`）可能远超 1.5s，首个请求会看到 `active_run_id` 指向一个没人领取的 Run，表现为「任务永远排队中」。
14. **editor 的命令以 owner 身份落账**。`api/v2/commands.py:48-49` 先 `require_session_write` 拿 role，紧接着 `acting_email = session.owner_email`，`:64` 再把这个 owner email 传给 `submit_command`。于是协作者发起的高成本操作消耗 owner 的 BYOK 密钥与日配额（`services/quota_service.py`），限流键也是 owner（`command_support.py:257`），事后无法从 `runs.owner_email` 区分是谁点的，越权/滥用不可追溯。
15. **CI 没有迁移闸门，也没有回滚动作**。`.github/workflows/ci.yml:30-40` 后端 job 只有 `python -m unittest discover -s tests` + `import main` + `verify_docs_refs.py`，没有 Postgres 集成 job、没有 `alembic`/schema 变更检查、没有版本标记；`scripts/` 里 `ac34_rollback_drill.py` 只是演练脚本，不是可用回滚流程。免费实例靠 `keep-warm.yml:13-40` 每小时 curl `/health` 续命，部署失败时没有自动退回上一版本的路径。

### P2（一致性/整洁度，可排期）

16. `repository`/`service` 各有一份 `_set_run_fields`：`services/command_outcome.py:34` 与 `services/command_support.py:444-452`，后者 `sa_update(...).where(RunRow.id==run.id)` 无租约、无版本守卫，被 cancel/retry 路径使用，绕开了 `release_run` 的租约校验（`run_claim.py:202-250`）。
17. `session_repo.py:362-392` `touch_session` 与 `:395-398` `bump_session_version` 都是 ORM 读改写 + flush，无 `version_id_col`；`session_message.py:163-192` `save_product_state` 也只做 Python 侧 `<=` 比较。并发同步命令（如 confirm_brief 与 correct_audit_assessment）可能都写成同一个 `session_version+1`，`expected_session_version` 的 CAS 只在入口检查一次。
18. `heartbeat_at = String(32)`（`database_schema.py:165`，注释记载曾因误声明 Integer 让 Postgres 报 `invalid input syntax for type integer`）——时间戳用字符串存，跨方言比较与排序都脆弱。
19. `core/config.py:182` `health_detail_anonymous: bool = True`：匿名可读 `/health/detail`，虽已脱敏（`main.py:811-850`），但仍暴露队列深度、worker 心跳、库字节数，足以让外部推断流量与负载。
20. `services/command_service.py:251-276` 的审计恢复分支在 `:268 SM.validate_action_for_phase` 前后各写了一次（注释解释「必须放在 phase 校验之前」），同一判断两处维护，后续改状态机时极易只改一处。

## 4 两个并发/一致性风险（真实代码）

**风险 A：过期租约恢复覆盖活 Run（双执行）**

```python
# repositories/run_claim.py:257-272
rows = list(db.execute(
    select(RunRow).where(
        RunRow.status == RunStatus.running.value,
        RunRow.lease_expires_at.is_not(None),
        RunRow.lease_expires_at < int(now_epoch),
    )).scalars().all())
for run in rows:
    previous_epoch = run.lease_epoch
    run.status = RunStatus.interrupted.value
    run.lease_owner = None
    run.lease_expires_at = None
    db.flush()          # UPDATE runs SET status=:status, lease_owner=NULL WHERE id=:id  ← 无 lease_epoch 条件
```

触发条件：Run 的真实执行者在 worker A 上，续约线程 `runner_drive.py:233` 每 `LEASE_RENEW_SECONDS=10` 续一次 `lease_expires_at = now+30`。worker B（或 A 自己的下一轮 tick）在租约刚好过期的那一瞬读到行，随后 A 的续约成功提交，B 的 `flush` 仍按 `id` 覆盖 → A 的 Run 变 `interrupted`、租约被清空，下一轮 `requeue_interrupted`（`run_claim.py:285-303`，同样无守卫：`SELECT interrupted` 后 Python 改 `queued`）把它重新排队并递增 `lease_epoch`，A 执行到下一轮 `_lease_owned`（`runner_drive.py:419-430`）才发现租约丢了并 `return`，但**副作用（模型调用、LLM 计费、消息写入）已经发生**，同一 Run 被 B 再执行一遍。恢复路径与领取路径用了两套语义：`_claim_once`（`run_claim.py:82-162`）是条件 UPDATE + `rowcount==1` 的正例，recover/requeue 却是读改写 —— 这正是「同一不变量两处实现、只守了一处」。

**风险 B：会话活跃 Run 的 check-then-act（一会话双 Run）**

```python
# services/command_support.py:289-296
def _ensure_no_active_run(db, session: SessionRow) -> None:
    active = run_repo.active_run_for_session(db, session.id)   # 只读
    if active is not None:
        raise AppError(ErrorCode.SESSION_BUSY, ...)            # 检查完就返回，不做任何占位
```

```python
# repositories/run_repo.py:118-176（create_run 之后才写 active_run_id）
# services/command_sync.py:142-143 / command_service.py:301-318 各分支
run = run_repo.create_run(...)                 # INSERT，无唯一约束
session_repo.touch_session(db, session, active_run_id=run.id)   # 覆盖式写入
```

触发条件：同一 `session_id` 两个不同 `request_id` 几乎同时提交（前端重试、双击、双标签页）。两次请求在各自事务里都读到「无活跃 run」，都通过 `_ensure_no_active_run` 与 `_ensure_queue_budget`（`command_support.py:299-306`，同样是先数再插），各 INSERT 一条 queued Run。库层没有任何约束能拦住第二次：`RunRow` 无 `(owner_email, request_id)` 唯一键、无「每 session 一活跃」部分唯一索引（`database_schema.py:143-192`）。结果 `session.active_run_id` 指向最后提交者，另一条成为无人认领却可被 `claim_next_run` 领取的孤儿 Run，worker 于是对同一会话并发蒸馏/审计，`ProductStateRow` 版本号在两条链路上各推一次，出现版本跳号（`session_message.py:163-192` 的前置校验只能保证递增，不能保证连续、也不能保证只有一个写者）。

## 5 功能增删

**该加的 3 项能力**

1. **Run 执行尝试表 + 步骤级 checkpoint**（新增 `run_attempts(run_id, lease_epoch, worker_id, started_at, ended_at, outcome)` 与 `step_checkpoints(run_id, logical_key, attempt, output_ref)`）。现在崩溃恢复只能整 Run 重跑：`runner_drive.py:324-403` 每轮从当前 step 继续，但已消耗的模型调用的产出只在内存里，重跑即重复付费；也无法回答「这条 Run 被谁执行过几次」。有了 attempt 表，`recover_expired_leases` 才能区分「真崩」与「只是慢」，也才能把「双执行」变成可检测的告警而不是静默事故。
2. **指标端点 `/metrics`（Prometheus 文本格式）**。现在可观测性完全靠日志与健康快照，`/health/detail` 只给瞬时值。需要的最小集合：`run_queue_wait_seconds`（histogram）、`run_duration_seconds{status}`、`worker_lease_recover_total`、`sse_active_streams`、`command_total{action,outcome}`、`db_write_busy_total`。这三类正是当前所有 P0/P1 的早期信号（恢复次数、410 次数、503 次数），没有它们，第 1/11 条只能靠用户投诉发现。
3. **分享令牌签发记录表 + 撤销接口**（`report_links(token_hash, session_id, audit_id, created_by, expires_at, revoked_at)`）。现在 `public_reports.py:69-110` 是纯无状态 HMAC，令牌一旦泄露只能等 30 天过期（`LINK_TTL_SECONDS`），且无法审计「谁在什么时候生成过公开链接」。加表后同时解决三件事：可撤销、可统计、密钥轮换时可选择性迁移；并把签名密钥从 `auth_secret_key` 拆成独立 `SHARE_TOKEN_SECRET`（`public_reports.py:55-58` 与 `core/auth.py:693` 同源是当前最脆的一环）。

**该删/合并的 2 处冗余**

1. **删掉 `repositories/run_idempotency.py:33-68` 的 `save_idempotency`，统一走 claim + complete**。现在命令主路径用原子抢占，retry/兼容路径用非原子 get→add（调用方 `services/command_cancel.py:458`、`api/v2/common.py:440`），两套语义让「幂等」这件事在教学与测试上都要解释两遍，而且非原子那套在并发下不成立。合并方式：把 `save_idempotency` 的实现改成 `claim_idempotency` 失败时覆盖回执，调用方签名不变。
2. **合并 `services/command_outcome.py:34` 与 `services/command_support.py:444-452` 两份 `_set_run_fields`，删除 `api/v2/common.py:103-108` 的 `open_db()` 转发壳**。前者是同一个「直接 UPDATE runs 行」的动作写了两遍（一份带租约校验语境、一份裸 UPDATE），是 P2-16 的直接来源；后者让 api 层看起来有一层自己的连接管理，实际只是 `session_scope()` 的别名，反而鼓励 API 直连数据库（`api/v2/access.py:16`、`public_reports.py:27` 已经这么干了）。

## 6 一条最关键建议

**把「Run 状态迁移」全部收口成一条带 `lease_epoch` 条件的 UPDATE，替换掉 `run_claim.py:257-303` 里 recover/requeue 的 Python 读改写，并同步给 `runs` 表加「每 session 仅一个活跃 run」的部分唯一索引。**

理由很直接：本仓 63 分里失分最重的两项（一致性 58、任务可靠性 74 的缺口）都来自同一个模式——`_claim_once` 用的是「条件 UPDATE + rowcount 判定」这套正确写法，而 recover / requeue / `_ensure_no_active_run` / `touch_session` 用的却是「SELECT 后改 Python 对象」这套旧写法。两套写法并存时，正确的那套守不住另一套绕过的不变量：风险 A 的活 Run 被抢、风险 B 的一会话双 Run，都是这一个根的两种表现。改完后 `WHERE id=:id AND status='running' AND lease_epoch=:epoch AND lease_expires_at<:now` 的 rowcount 天然就是「我是否真的接管了」的答案，不需要额外契约；再叠一条部分唯一索引（`WHERE status IN ('queued','running','cancel_requested')`）作为库层最后一道闸，P0-2 的孤儿 Run 会直接变成 INSERT 冲突而不是静默双跑。工作量可控（两个函数 + 一处建表 + `initialize_database` 加索引），收益是把这个仓从「正常路径很稳」推进到「异常路径也可证明」。
