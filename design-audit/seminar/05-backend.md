# 后端评审 · sem-backend

## 结论

主链路（幂等命令、租约领取、BYOK、审计重放）设计密度不低，1060 条用例（实测 `pytest --collect-only`）覆盖了状态机。但存在必现的数据灾难：`core/db_snapshot.py:312` 的 `restore_snapshot` 全仓无调用点（grep 仅命中定义与 `tests/test_db_snapshot.py:175`），而 `main.py:62-85` 先 `initialize_database()` 建空库、再 `uploader.start()`，重启后空库快照会推上去覆盖唯一历史备份。次生风险是 SQLite 写路径的 DEFERRED 事务竞态：实测 0.00s 直接 `database is locked`，`busy_timeout=5000` 不生效。

最该修的一个问题：**恢复必须前移到建库之前，并在首次恢复成功前禁止快照上传**。

## 数据模型问题

`backend/repositories/database_schema.py`，29 张表（`ALL_TABLES` :659-683 列 23 张 + 未注册的 llm_configs :537、loops :559、loop_rounds :591、loop_stage_results :611、loop_artifacts :639、login_accounts :687）。

| 表:行号 | 缺陷 | 后果 |
| --- | --- | --- |
| runs:143-193 | `created_at` 无索引，`status` 无独立索引；仅有 :187 `(status,lease_expires_at)` | `claim_next_run` 用 `order_by(RunRow.created_at.asc())`（run_claim.py:103）→ 全表扫+排序，发生在写锁内 |
| sessions:69-70、runs:180-182、events:250 | 时间戳为 `String(32)` ISO 文本，仅 deadline_at 等是 epoch（runs:160,166-167） | 无法 SQL 侧做时间窗聚合，TTL 清理被迫回 Python 解析 |
| sessions:63-65、messages:92-93、runs:168-174、audits:271-274、control_intents:368-372、loops:574 | 纯字符串引用且无 ForeignKey（对比 messages:85、runs:147、steps:199 有 FK+CASCADE） | 父行删除后悬垂，`_settle_expired_run`（run_claim.py:306-362）只能手工清 active_run_id |
| evidence:125,132、messages:88、steps:201、runs:150、audits:268、audit_questions:297、sessions:67 | TEXT 枚举无 CheckConstraint（有 CHECK 的仅 :74,:185,:217 等一部分） | 脏值可落库，跨版本无法校验 |
| 全库仅 sessions:71 有 deleted_at | 软删只覆盖会话，audits 等靠 `purge_session_content`（session_repo.py:252-336）物理改写 | 审计结论被改写后无法举证 |

## 调度与并发

worker 是单线程：`run_worker.py:194-275` 在一个 `session_scope` 里串起租约回收→中断重排→队列过期→每小时 compact_events→每 6h prune（删除型）→控制意图对账→claim；`:186-188` 执行完一个 Run 立刻下一个。`:266` 硬编码 `local_active = 0`（注释 :265 自认「0 或 1」），真实并发只靠全局 `MAX_RUNNING_RUNS=2`（constants.py:28）。故一个 Run 最长 300s（constants.py:26）期间不做过期回收，挂掉的 worker 的 Run 要等下一个 tick。

幂等与恢复是有设计的：`command_service.py:190` 占位后冲突则 `_await_idempotent`（command_support.py:404-420）；`claim_next_run` 条件 UPDATE + `lease_epoch=coalesce(lease_epoch,0)+1`（run_claim.py:133），`requeue_uncommitted_step`（runner_drive.py:490-497）兜未提交步；租约 30s/续约 10s（constants.py:31-32，续约线程 runner_drive.py:221-233），掉线走 :253-303 的 interrupted→queued 回收。缺口是 worker 不随 API 起（`autostart_from_env` 需 `WORKER_AUTOSTART=1`，run_worker.py:335-349 且文件内不调用），靠 container_start.py:129-130 双进程托管，而 `/health/ready`（main.py:751+）不校验 worker 存活。

## 事务与一致性

非测试代码仅 6 处 `.commit()`（login_account_repo.py 5、database.py 1），业务写统一走 `session_scope()`（database.py:303-315）。所以「一请求多次提交」的形态是**一次请求多个事务**：`api/v2/commands.py:47-50` 归属校验、`:54-56` BYOK gate、`:58-64` submit_command，三段之间无锁，前段已提交的占位不回滚。worker 侧 tick 的维护分支与 claim 同事务，长事务持有 SQLite 单写锁（busy_timeout 5s，database.py:156-166）。

竞态已实测：复刻项目 pragma 后做「A 读→B 写提交→A 写升级」→ `RESULT: upgrade FAILED after 0.00s -> OperationalError: database is locked`，即 SQLITE_BUSY_SNAPSHOT 语义下 busy_timeout 无效。全库无 `isolation_level`、无 `BEGIN IMMEDIATE`，所有写请求都是这个形状；唯一补偿是 command_support.py:372-401 对 locked/busy 重试 3 次（耗尽抛 503），同事务后续写入无补偿。

## 安全与多租户

owner 校验覆盖良好：`require_owned_session`（common.py:297-311→session_repo.py:239-248 非 owner 403）、`require_owned_run`（common.py:362-363→run_repo.py:183-189）、`require_session_write`（:342-348）；逐条核验 controls.py:20、audits.py:23、messages.py:52-57、loops.py:58-63、commands.py:48-50、runs.py:198→command_cancel.py:284/313、interview_routes.py:167→45-58，canvas_routes.py:88/94 为 410 只读，**未发现可利用 IDOR**。

残留三点：`evidence.py:28` 仅当 `row.session_id` 非空才校验，schema 允许其为 NULL（database_schema.py:124，session_message.py:216 支持 `session=None`），一旦存在即任意登录用户可读；editor/viewer 提交命令时 `acting_email = session.owner_email`（commands.py:51），Run 记 owner 名下、烧 owner 的 BYOK Key 与配额（:44-46 注释明示），成本不可归因；`/api/voice` 三条（voice_routes.py:41/55/70）只查 `stt_max_audio_bytes`（:59-62），无 per-user 限流。

## 成本与限流

LLM 侧工程化到位：SDK `max_retries=0`（llm_client.py:206）、超时 60s（config.py:74）、429/5xx 可重试而 4xx 不可（llm_client.py:224 起）、单 Run 上游 10 次（constants.py:24）、输出上限 14000 token。失控点在预算闸门：`account_daily_token_limit=0`、`account_daily_call_limit=0`（config.py:87-88）→ `snapshot()["enabled"]=False`（quota_service.py:132），默认没有总闸，只靠 BYOK 不花平台钱；`llm_max_retries=3`（config.py:75）唯一消费点是 main.py:886 健康回显，真实上限是 `MAX_STEP_ATTEMPTS=2`（runner_drive.py:47,:633）；voice/STT/TTS 不过 budget_tracker 也不进 quota。

## 部署风险

快照恢复链路断裂（见结论），且即便补调用，db_snapshot.py:326-327「本地库已存在则不覆盖」仍会跳过，必须改成先恢复再建库。单实例双进程共享一个 SQLite（Dockerfile:3-5、container_start.py:129-139），写锁竞争直接打到用户请求。最坏丢窗 120s/去抖 5s（db_snapshot.py:62,79），健康页只报 `durable:true`（main.py:683-723 仅在 stale 时降级），**无「上次恢复成功时间」字段**；实测 `/health/ready` 返回 `{"persistent":true,"persistence":{"kind":"local-file","durable":true}}`，`/health/detail` 匿名视图含 worker、storage、queues，但 `probe_skipped:"idle"` 时 db 状态未探。HF Space 休眠时 SIGTERM 走容器宽限（container_start.py:113-116），worker 等当前 Run 跑完（run_worker.py:142-146），超宽限被强杀后靠 30s 租约过期在下次启动回收；`/app/data` 无持久卷即丢（Dockerfile:26-30 注释自认）。排障缺口：全程无 metrics 端点，request_id 仅进日志（main.py:47-51,:134-178），无跨进程 trace。

## 改法

1. 启动顺序改为 `restore_snapshot()` → `initialize_database()`，用「本地库不存在或为 0 字节」作恢复条件；上传器加 `restore_state=ok` 门禁，未恢复成功禁止 flush。
2. 连接层设 `isolation_level="IMMEDIATE"`，让写锁在事务开始即取得；为所有写接口包一层 locked/busy 重试（复用 command_support.py:372 策略）。
3. tick 拆成「维护事务」与「claim 事务」，`local_active` 改真实计数，租约回收独立成 10s 短循环。
4. 补 `runs(status, created_at)` 索引或改按 deadline_at 领取；为 runs/messages/audits 的字符串引用补 FK 或加孤儿清理任务。
5. 枚举列补 CHECK 或改整数码表；时间戳改 `Integer` epoch 或 `DateTime(timezone=True)`。
6. `evidence.session_id` 收紧为 NOT NULL；打开账户配额默认值；voice 接入同一 rate_limits 表；删除或真正落地 `llm_max_retries`。

## 验收断言

- 删本地 db 冷启动后 `/health/detail` 出现 `snapshot.restore_state=ok` 且 `restored_bytes>0`，首轮 flush 前上传计数为 0。
- 同 session 并发 50 个写请求，0 个 5xx，日志无 `database is locked`。
- `kill -9` worker 后 60s 内被中断 Run 回到 queued 并跑完。
- `PRAGMA index_list(runs)` 含 `(status, created_at)`；`PRAGMA foreign_key_check` 为空。
- `pytest -q` ≥1060 全绿；`grep -rn "restore_snapshot(" backend` 出现调用点。
