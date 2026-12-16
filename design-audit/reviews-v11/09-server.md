# 09 · 服务端开发组评审（2026-12-16）

## 一句话结论
命令、租约、快照、公开报告都有清晰的设计意图，但决定生死的三条链路——故障恢复、并发互斥、租约提交——目前只在注释和单测里成立；真实故障下会丢数据、越权或重复执行，当前只算「单容器低并发内测」，不具备对外多用户生产条件。

## 五维评分（满分 100）

| 维度 | 分数 | 说明 |
|---|---|---|
| 对象级权限与数据边界 | 66 | 会话、共享、审计有基本归属校验；evidence 与公开 token 存在绕行面 |
| 幂等与并发正确性 | 55 | 同 request_id 幂等扎实；跨 request_id 与租约提交缺原子性 |
| 持久化与灾难恢复 | 43 | 恢复失败会反向覆盖远端备份，恢复与迁移无兜底 |
| 部署与运行时可靠性 | 54 | 双进程共享 SQLite、无迁移、锁竞争靠重试；XFF 默认全信任 |
| 安全与可观测性 | 58 | 邮件代理与 token 有基本收敛；缺 lease_lost、claim 重试等关键指标 |

**综合：56 / 100。**

## P0（必须修，6 条）

- **P0-1 快照恢复失败后，新空库会覆盖唯一远端备份**
  - 证据：`backend/core/db_snapshot.py:326-346` 只在本地库不存在或 0 字节时恢复，异常仅返回字符串；`backend/core/db_snapshot.py:588-616` 的 flush 在 `_last_digest is None` 时无条件上传当前库；`scripts/container_start.py:45-53` 恢复失败仍继续 `initialize_database()`。
  - 影响与改法：HF 重启遇网络抖动，旧库没拉回来，120 秒后空库覆盖远端，用户、会话、密钥永久丢失；应让恢复失败进入「禁止上传」态，首次恢复成功前禁用 SnapshotUploader，上传前校验哨兵行。
- **P0-2 租约校验是「读内存 ORM 再写」，不是条件更新，且 30 秒租约短于 90 秒单步超时**
  - 证据：`backend/services/command_outcome.py:118-124`、`backend/repositories/run_claim.py:219-224`、`backend/repositories/run_claim.py:195-199` 均用 `run.lease_owner/lease_epoch` 内存值判断后普通 flush；只有 `backend/repositories/run_claim.py:165-178` 的 `renew_lease` 是带条件 UPDATE；`backend/domain/contracts/constants.py:46` `LEASE_SECONDS = 30`，续租点在 `backend/workflows/runner_drive.py:265`，而生产 `STEP_TIMEOUT_SECONDS` 保持 90（简报第 17 行）。
  - 影响与改法：Postgres/多 Worker 下旧 Worker 可越过接管者提交结果，慢步骤租约过期后同一步被重复执行、重复计费；所有终结与 usage 写入应改为 `UPDATE … WHERE id=? AND lease_owner=? AND lease_epoch=?` 并校验 rowcount，租约取单步超时的 2 倍并并发心跳。
- **P0-3 Worker tick 单事务里 claim 失败重试会 rollback 掉整轮恢复与控制意图**
  - 证据：`backend/workers/run_worker.py:202-275` 把 recover、requeue、expire、compact、reconcile、claim 放在同一 `session_scope`；`backend/repositories/run_claim.py:62-79` 遇 `locked/busy` 执行 `db.rollback()` 再重试。
  - 影响与改法：Web 与 Worker 两进程共享 SQLite（`Dockerfile:28`、`backend/repositories/database.py:160-163`），并发写锁下 claim 触发回滚，已执行的控制意图推进与租约回收被静默回滚，而 `backend/workers/run_worker.py:277-295` 仍按返回值写日志，审计永久停在 closing；应把 reconcile/recover 拆独立事务先提交，claim 单独事务。
- **P0-4 evidence 归属校验可被 `session_id` 为 NULL 绕过**
  - 证据：`backend/api/v2/evidence.py:28-29` 只有 `if row.session_id:` 才调用 `require_session_read`；`backend/repositories/database_schema.py:124` `EvidenceRow.session_id` 为 `nullable=True`；会话端点 `backend/api/v2/evidence.py:47-48` 同样用 `if row.session_id and row.session_id != session.id`。
  - 影响与改法：任何登录用户凭 evidence_id 可读取所有未绑定会话（历史迁移、全局或孤儿）证据，直接击穿 owner/viewer 边界；`session_id` 为空应直接 NOT_FOUND，或引入独立 `owner_email` 并强制校验，去掉条件分支。
- **P0-5 Dockerfile 把本地 `backend/data` 整目录打进镜像，且仓库根没有 `.dockerignore`**
  - 证据：`Dockerfile:18` `COPY backend/ ./`；根目录无 `.dockerignore`；`backend/data/` 下确有 `browser-e2e-*/Default/Preferences`、`backups/*/manifest.json`、`models/` 等本地产物。
  - 影响与改法：镜像体积暴涨，并把本地测试会话、备份、浏览器 profile 一起发布；若本机存在 `backend/data/app.db`，还会形成「镜像自带旧库」污染；应补 `.dockerignore` 排除 `backend/data/**` 与 `backend/browser-e2e-*`，运行期数据只在启动时创建。
- **P0-6 结束审计兜底路径把「提前结束」硬编码成 completed**
  - 证据：`backend/services/control_intents.py:438-451` 在审计仍为 created/opening/active 时写死 `end_reason=C.EndReason.completed`；正常提交路径在 `backend/services/control_intents.py:235-248` 用 `end_reason_for_question_count` 保留 `user_ended`（`backend/services/control_intents.py:283-286`）。
  - 影响与改法：命令层写 control 后崩溃、由 Worker 扫描补跑时，已答不足 3 题的提前结束会被报告谎称「正常结束」，直接推翻最近修复；兜底分支必须复用 `end_reason_for_question_count` 统计答题记录。

## P1（应该修）

- **幂等只保护同 request_id，跨请求的并发提交可建出两个 Run**：`expected_session_version` 可缺省（`backend/api/v2/commands.py:27`、`42-43`），`_ensure_expected_version` 仅在提供时校验（`backend/services/command_support.py:275`），`_ensure_no_active_run` 是检查后建行（`backend/services/command_service.py:282-283`），`sessions.active_run_id` 与 `runs.session_id` 只有普通索引（`backend/repositories/database_schema.py:75-77`、`186-191`），没有「每会话至多一个活动 Run」的唯一约束；改法：加部分唯一索引或对会话行做条件 UPDATE 占位，并把版本号改为必填。
- **控制意图 reconcile 无原子认领，多 Worker 可重复建 closing Run**：`backend/services/control_intents.py:373-379` 扫描后读 active 再建 run（`391-393`、`452-467`），`control_intents` 唯一约束只保护 `(owner_email, request_id)`（`backend/repositories/database_schema.py:380`）；两 Worker 同时 tick 可各建一个结束 Run，后写覆盖 `sessions.active_run_id`，两个 end_audit 都执行；改法：对 control 做带状态条件的 UPDATE 抢占（rowcount 判定）并加审计级唯一约束。
- **公开报告链接不可撤销，且密钥回退到登录签名密钥**：`backend/api/v2/public_reports.py:32` 固定 30 天 TTL，无撤销、无版本；`backend/api/v2/public_reports.py:61-68` 在 `PUBLIC_REPORT_SECRET` 未配时回退 `AUTH_SECRET_KEY`，与「域分离」注释矛盾；token 走 URL（`140-146`、`149-165`）会进访问日志与 Referer。改法：强制独立密钥、token 加 purpose/jti、提供撤销表或短 TTL，报告页加 `Referrer-Policy`。
- **共享成员能读会话却读不了审计**：`backend/api/v2/audits.py:23` 用 `require_audit(db, audit_id, owner_email=owner_email)`，只认审计归属；而 `backend/api/v2/common.py:333-339` 允许 owner、editor、viewer 读会话；共享协作者打开审计/报告视图会被 403，权限语义自相矛盾；改法：先取 audit 再 `require_session_read(db, audit.session_id, user_email)`。
- **邮件代理在未配代理侧凭据时接受调用方 SMTP 主机与口令，且仅靠静态 key**：`frontend/app/api/email-proxy/route.ts:235-242` 回退到 body 的 `smtp_host/smtp_user/smtp_password`；`frontend/app/api/email-proxy/route.ts:212-223` 只校验 `x-api-key`，无速率与 body 大小限制；除 25/587 外任意端口直接 `net.connect`/`tls.connect`（`frontend/app/api/email-proxy/route.ts:242-269`）；key 一旦泄露即可内网探测并冒用发信域名；改法：强制代理侧凭据与 host 白名单，加限流和请求体上限。
- **容器启动器默认信任任意 `X-Forwarded-For`**：`scripts/container_start.py:97-99` 默认 `FORWARDED_ALLOW_IPS=*` 并传给 uvicorn（`scripts/container_start.py:133-148`）；端口若可直连，伪造 XFF 即可绕过登录 10 次/小时限流并污染审计日志；改法：默认只信任平台代理 CIDR，并关闭公网直连。
- **schema 只 `create_all`，没有迁移**：`backend/repositories/database.py:328` 仅 `Base.metadata.create_all(target)`，`backend/migrations/__init__.py:3-5` 只有旧 JSON 导入器；从旧快照恢复的库不会补新增列，`create_all` 也不改已有表，升级后首个查询即报列不存在；改法：引入 `schema_migrations`/`user_version` 轻量迁移，恢复后、建表后、Worker 启动前统一执行。
- **观测缺关键失败指标**：claim 重试耗尽只记 error 并返回 None（`backend/repositories/run_claim.py:78-79`、`backend/workers/run_worker.py:78`），`LEASE_LOST` 被 `run.execute_failed` 通用异常吞掉（`backend/workers/run_worker.py:317-327`），健康检查只看心跳（`backend/main.py:447-451`）；改法：在 `/health` 暴露 `claim_retry`、`lease_lost`、`restore_failed`、`discarded_tx` 计数并告警。

## P2（锦上添花）

- claim 只看最早 8 条候选（`backend/repositories/run_claim.py:86-105`），高竞争下其余排队任务要等下一轮；应失败后继续翻页，Postgres 下用 `SKIP LOCKED`。
- 退出落盘窗口过窄：`scripts/container_start.py:33` 宽限 15 秒，而单次上传超时 60 秒、重试 3 次（`backend/core/db_snapshot.py:65-70`、`618-653`），SIGTERM 时 shutdown flush 易被强杀；且启动即把当前 dirty 标记记为已处理（`backend/core/db_snapshot.py:484-485`），旧未落盘写入只能等 120 秒周期；应延长宽限并把 flush 提到杀进程之前。
- 邮件主题与发件人未做 CRLF 清洗：`frontend/app/api/email-proxy/route.ts:41-45` 的 `encodeWord` 对可打印 ASCII 原样返回，`51-65` 直接拼头；当前模板固定，属信任边界缺口；应统一剥离 CR/LF。
- `backend/api/v2/evidence.py:24,42` 两次 `open_db` 之间无一致性快照，读取 evidence 与鉴权归属可能看到不同事务视图；应把鉴权与读取放进同一事务。

## 用户没测出来、也想不到的 bug / 边界

- **简报说生产是 Postgres，但快照链路是 SQLite-only，切 Postgres 后恢复与备份静默失效**：`backend/core/db_snapshot.py:132-146`、`201-210` 对非 sqlite URL 返回空路径，`enabled=False`；`backend/core/db_snapshot.py:243-249` 只校验远端下载内容的 SQLite magic，`Dockerfile:28` 又把 `DATABASE_URL` 置空；两套口径必须二选一，否则换库当天所有持久化保障归零。
- **本地库存在但已损坏/半初始化时，恢复会被跳过，随后用坏库覆盖远端**：`backend/core/db_snapshot.py:326-327` 只看文件大小是否大于 0，从不校验本地 SQLite 完整性；首次 flush 又无条件上传（`588-616`）；应 `PRAGMA integrity_check` 失败即隔离本地库并强制恢复。
- **取消审计与 closing Run 收尾并发时，取消可覆盖已完成终态**：`backend/services/control_intents.py:156-163` 读 audit 状态后，在 `188-196` 无 `audit_version` 条件直接写 cancelled；若此时 closing Run 刚提交 completed，报告已生成却被改成 cancelled；reconcile 分支（`395-415`）还会把 completed 会话的 phase 设成 cancelled 结束态；所有审计状态写入应带版本条件。
- **公开链接指向最新审计且 failed 也算「已完成」**：`backend/api/v2/public_reports.py:130-134` 取 `latest_audit_for_session`，`48-52` 把 `failed`/`cancelled` 纳入可分享；用户报告完成后又发起一轮失败的新审计，再点「生成链接」分享到的是失败空报告，自己毫无感知；应只允许分享最新一份 completed 报告，或在链接里绑定具体 audit_id 并提示版本。
- **恢复失败在非容器启动路径完全不会发生**：`scripts/container_start.py:45-53` 是唯一调用 `restore_snapshot` 的地方，`Dockerfile:55` 之外若直接 `uvicorn main:app` 起服务，本地新库会直接由上传线程写回远端；应把 restore 纳入 `main.py` lifespan（在建表之前）并幂等。

## 优化空间（产品 / 体验层面）

- **单 Worker 串行让一个慢任务阻塞全站**：`backend/workers/run_worker.py:78-82` 同一 Worker 同时只跑 1 个 Run；用户提交后没有任何排队位置、当前步骤、预计耗时；建议在会话页展示「排队中/执行中/恢复中/失去租约」可读状态，并对长任务给独立并发档。
- **恢复与备份状态对管理员不可见**：`backend/core/db_snapshot.py:393-431` 已有 `last_ok_age`、`consecutive_failures`、`stale`，却没在 `/ops` 形成「最近成功落盘时间 / RPO 窗口 / 最近恢复结果」，也没有手动重试入口；管理员不该靠翻 stderr 才知道备份挂了。
- **公开报告缺少生命周期管理**：当前只有「生成」没有「撤销/重新生成即失效/访问记录」（`backend/api/v2/public_reports.py:79-85`、`149-165`）；建议加撤销、访问次数、到期前提醒，并在页面标注对应审计版本与生成时间。
- **共享与报告的权限语义不统一**：`backend/api/v2/audits.py:23` 的 owner-only 会让「共享给同事看」半路 403；建议统一为「会话读权限即可看审计与报告，分享与管理仍仅 owner」，并在设置页明确写清。
- **排障关联键缺失**：API 侧没有 request_id 贯穿，Worker 日志只有 run_id（`backend/workers/run_worker.py:311-316`）；建议统一 `request_id + run_id + lease_epoch` 三元组，并把 `event=` 日志接入可搜索结构化通道，同时确认日志不落用户输入与密钥。

## 最狠的判断

这套后端的可靠性叙事是「注释里成立」而不是「故障注入下成立」：恢复失败却继续写、单事务里回滚掉控制意图、租约靠内存比对，任何一条在线上触发一次，用户看到的不是 500，而是数据被自己的空库覆盖、审计永远停在 closing、同一步重复计费；在这些补上之前，「可对外」只是单实例低并发的幻觉。
