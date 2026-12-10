# 08 开发组评审（工程 / 部署 / 数据）

- 评审对象：`feat/prd-v4-m1` HEAD `639cbbc`（= origin/main），线上 https://www.brainstorming.top（Vercel）+ HF Space `123chenjunliang/pm-brainstorm-workbench`
- 评审方式：只读代码与库文件；`pytest` 实跑一次；`curl` 打线上 `/backend/health`、`/backend/health/detail`、`/api/v2/public/reports/*`；`git show space-main`、`git rev-list` 对比部署产物
- 规模：git 跟踪 639 文件｜backend 233 个 py（其中 tests 90 个 `test_*.py`、28202 行）｜backend 合计 61283 行｜frontend ts/tsx 26245 行｜`backend/main.py` 898 行

## 1. 现状体检（实测数字）

**路由与端点**：`main.app.openapi()` 实测 **63 paths / 75 operations**。`api/v2` 49 个（sessions/shares/groups/access/messages/evidence/commands/runs/canvas/audits/controls/loops/public_reports/quota/llm_config/accounts），v1 遗留 22 个（auth 6、canvas 5、session 4、voice 3、brainstorm 2、interview 2），health 4 个。注册点 `backend/main.py:186-194`（v2 主路由 + 6 个 v1 适配器），即存在两套写路径。

**测试**：`cd backend && python -m pytest tests -q` → **4 failed, 1061 passed, 2 skipped, 128.93s**，非全绿。4 例全在 `backend/tests/test_email_proxy.py`，报 `TypeError: _fake_smtp_class.<locals>.FakeSmtp.__init__() got an unexpected keyword argument 'local_hostname'`，根因是 `core/auth.py:572,582` 新增 `local_hostname="localhost"` 后测试替身未同步。

**数据库**（`backend/data/local_ui_review.db`，1,126,400 B，`journal_mode=wal`）：29 张表。有数据：step_candidates 173、events 125、messages 91、rate_limits 79、steps 69、product_states 63、runs 50、sessions 45、idempotency_records 31、loop_artifacts 12、loops 11、audits 7、session_shares 6、loop_stage_results 5、audit_questions 3、control_intents 3、loop_rounds 3、llm_configs 2、login_accounts 2。**0 行：evidence、member_groups、member_group_members、auth_codes、migration_records、legacy_artifacts、session_id_aliases**（`sqlite3 count(*)` 逐表实测）。

**迁移机制**：**无版本化迁移**。`README` 明写「项目没有 Alembic 版本目录」，`backend/repositories/database.py:324` 的 docstring 却写「生产迁移由 Alembic 负责」，与事实自相矛盾。实际 = `initialize_database()`（`repositories/database.py:323-334`）= `create_all` + 仅 SQLite 的加列探测（`repositories/database_schema.py:708-717`，只补 `runs.failed_steps_json`）+ 跨方言 `add_missing_columns`（只加「可空列」或「带 server_default 的 NOT NULL 列」，否则拒绝启动）。`migrations/` 下只有两个一次性 JSON 导入器；`migration_records` 表 0 行。改列类型、删列、改约束、数据回填全靠人工 DDL。

**并发与持久化**：`repositories/database.py:156-166` 每连接设 `WAL` / `foreign_keys=ON` / `busy_timeout=5000` / `synchronous=NORMAL`，`connect_args={"check_same_thread": False, "timeout": 30}`（`:179`）；API 与 Worker 双进程同写；`synchronous=NORMAL` 下断电可丢最后若干已提交事务。线上 `/health/detail` 返回 `persistence.kind="external", durable=true`、`storage.db_bytes=11091968`，说明当前生产已挂外部 Postgres（`backend/main.py:688-712`），SQLite 是默认与回滚路径。

**限流与预算**：限流表 `rate_limits` 79 行，接入点只有验证码发送（`core/auth.py:137-175`，ip/email/global 三层）、密码登录（`core/auth.py:310-334`）、命令提交（`services/command_support.py:257-271`，20 次/分/用户）。预算唯一定义 `services/command_support.py:119-139`（写入 `runs.budget_json`），Worker 侧 `services/budget_tracker.py:93-140` 再解析；常量在 `domain/contracts/constants.py`：单 run 输出 14000 token、上游 14 次、排队 3 个。

**日志与可观测性**：健康端点 4 个（`/health`、`/health/live`、`/health/ready`、`/health/detail`），`/health` 实测 `{"status":"ok"}` 200（0.97s），`/health/detail` 200（**5.95s**）。日志 = `main.py:47` 的 `logging.basicConfig` 直出 stdout 文本行；无 Prometheus / OpenTelemetry / Sentry；错误响应体带 `request_id`（`api/errors.py` `request_id_of`），但日志行不打印该 `request_id`，用户报错无法回检索日志。生产响应中 `sandbox.note` 为乱码（`\u5a0c\u6b11\udcae…`），同响应其他中文字段正常。

**错误码一致性**：`domain/errors.py` 定义 40+ 稳定 code，`api/errors.py` 把 AppError / 422 / StarletteHTTPException / 未捕获异常统一成 `{"error":{code,message,retryable,request_id,details}}`；但 `api/auth_routes.py:76,86,89,92,95,98,101,179,190,210` 直接 `raise HTTPException(status_code=…, detail=…)`，其中 502/504 在 `api/errors.py:129` 的 `code_by_status` 映射表里没有对应项，落到 `ErrorCode.INTERNAL`，且 handler 末尾把原始 `detail` 双写回包。

**部署与回滚**：`scripts/deploy_hf_space.py` 硬编码 `SUBSET = ("Dockerfile",".dockerignore","README.md","backend","scripts/container_start.py")`（`:31`），用独立 `GIT_INDEX_FILE` + `read-tree` + `update-index --force-remove` 建子集树（`:88-115`），再 `push --force space space-main:main`。`--dry-run` 实测「237 个文件」，等于 backend 全部 233 个跟踪文件（含 90 个 test 文件与 `backend/.env.example`）。`space-main` = `480af52`（deploy: Space backend subset at ceaa4db），落后 HEAD **43 个提交**。回滚方式文档化为「删掉 Space 的 `DATABASE_URL` secret 并重启，回到 SQLite + 私有 dataset 快照」（README:180、251-256），另有 `scripts/backup_restore.py`、`scripts/ac34_rollback_drill.py`，但这两个脚本不在部署子集内。前端构建固定 `frontend/vercel.json` 的 `env.NEXT_PUBLIC_API_URL="/backend"`，经 `frontend/next.config.js` rewrite 到 HF Space。

## 2. 评分（0–100）

| 维度 | 分数 | 依据 |
| --- | --- | --- |
| 可部署性 | **64** | 子集脚本机械可跑、产物不缺 import 依赖、回滚路径写在 README；但 `space-main` 落后 43 个提交、无 schema 变更通道、测试 4 红、线上响应出现乱码 |
| 可观测性 | **56** | 4 个健康端点 + 队列/Worker 心跳/快照状态齐全；但只有 stdout 文本日志、无指标与告警、无结构化字段、`request_id` 不入日志、匿名探测 5.9s |
| 数据一致性 | **55** | WAL + 外键 + `busy_timeout` 到位，幂等表在用（31 行）；但无版本化迁移、双进程共写 SQLite、回滚即降级到 SQLite、预算与业务表存在两套定义 |
| 安全与限流 | **42** | 验证码明文可落公开 Space 日志、HMAC 有硬编码兜底密钥且不可撤销、公开接口与健康详情无限流、日志含邮箱 |

## 3. 问题清单（15 条）

| 级别 | 问题 | 证据（file:line / 命令输出） | 为什么错 | 改成什么 |
| --- | --- | --- | --- | --- |
| P0 | 公开 Space 容器日志里可能落明文登录验证码 | `Dockerfile:47` `ENV AUTH_CODE_LOG_FALLBACK="true"`；`core/auth.py:527` `logger.warning("event=auth.code_log_fallback email=%s code=%s …")`；`curl huggingface.co/api/spaces/…` 返回 `"private": false` | Space 公开 → 容器日志对任何登录用户可读；SMTP 任一次失败即把该用户真实验证码与邮箱写进公开日志，等于账号接管入口 | 生产镜像强制 `AUTH_CODE_LOG_FALLBACK="false"`，投递失败只记 `event=auth.code_delivery_failed` 与哈希后的邮箱；Space 设为 private 或日志脱敏中间层 |
| P0 | 无版本化迁移，schema 变更无通道 | `backend/repositories/database.py:324` docstring 称「生产迁移由 Alembic 负责」/README 称「没有 Alembic 目录」；`sqlite3 select count(*) from migration_records` → 0；`database_schema.py:708-717` 只补 `runs.failed_steps_json` | 改列类型、删列、改约束、回填全需人工 DDL；一旦线上先起新代码、库还是旧结构，`create_all` 不会改已有表，只能等 `add_missing_columns` 兜底并在 NOT NULL 无默认值时拒绝启动 | 引入 Alembic（`upgrade head` 进 `container_start.py`），每次 schema 变更带 revision；把 `schema_version` 写进 `/health/detail` |
| P0 | 公开报告链接的签名密钥有硬编码兜底，且不可撤销 | `api/v2/public_reports.py:58` `(settings.auth_secret_key or "pm-brainstorm-dev-secret")`；`:32` `LINK_TTL_SECONDS = 30*24*3600`；全文无 revoke 接口，失效只靠 `:150` 的 `session.deleted_at` | 未配 `AUTH_SECRET_KEY` 时任何人可用源码常量伪造任意 `(session, audit, exp)` 令牌；泄露后 30 天内无法单独吊销，只能删会话或轮换全局密钥（后者使全部链接同时失效） | 启动时强校验 `AUTH_SECRET_KEY` 非空否则拒绝启动；给报告加 `report_links` 表（token_id + revoked_at + created_by），提供撤销接口与短 TTL 续签 |
| P1 | SQLite 单文件 + API/Worker 双进程共写，回滚路径即降级路径 | `repositories/database.py:156-166`（WAL、`busy_timeout=5000`、`synchronous=NORMAL`）、`:179` `check_same_thread=False`；README:180/251 回滚 = 删 `DATABASE_URL` 回 SQLite | 双进程同写 + 5s 忙等，写高峰即 `database is locked`；`synchronous=NORMAL` 断电丢已提交事务；「回滚」动作会把线上从 Postgres 降级到单文件库 | 回滚只允许切只读/旧版本，不再退 SQLite；SQLite 模式显式标记 `degraded=true` 并拒收新写请求，提供 `migrate_sqlite_to_postgres.py` 前置校验 |
| P1 | Worker 与 API 对同一预算有第二套默认值 | `services/command_support.py:131` 写 `"max_step_output_tokens": output_tokens or C.MAX_OUTPUT_TOKENS`；`services/budget_tracker.py:75` 类默认 `max_step_output_tokens = C.MAX_SYNTHESIS_OUTPUT_TOKENS`；`:101-102` 解析失败仅 `logger.warning` 后回退类默认 | `budget_json` 缺失/被历史数据污染/解析失败时，执行侧静默换成另一档上限，账单与截断行为随进程而变，且无告警 | 只保留一处默认值来源；`from_budget_json` 遇到缺失键或解析失败直接 fail-fast（把 run 置 failed + 明确 error code），并把生效预算回写 `/health/detail` 供比对 |
| P1 | 错误码在 auth 路由上不成体系 | `api/auth_routes.py:76,86,89,92,95,98,101,179,190,210` 直接 `HTTPException(status_code=…, detail=str(exc))`；`api/errors.py:129` 的 `code_by_status` 只含 401/403/404/405/409/422/429/503 | 502/504 落成 `ErrorCode.INTERNAL`，前端按 code 分支必然失配；`str(exc)` 把 SMTP 原始错误（含主机、认证信息）回显给客户端；handler 还在末尾双写 `detail` 与统一体 | auth 路由统一抛 `AppError` 并挂稳定 code（如 `EMAIL_DELIVERY_FAILED`/`EMAIL_TIMEOUT`），上游原始异常只进日志；补齐 `code_by_status` 并停止双写 `detail` |
| P1 | 关键公开接口无限流 | `api/v2/public_reports.py:139` 的 `GET /api/v2/public/reports/{token}` 与 `main.py` 的 `/health/detail` 都没调 `hit_rate_limit`；限流只覆盖 `core/auth.py:137-175,310-334` 与 `services/command_support.py:257-271` | 公开报告可被无限枚举/拖库（token 校验与 DB 查询都是实开销），健康详情匿名探测可放大成本（实测 5.95s/次） | 给公开报告按 IP+token 前缀、健康详情按 IP 统一加限流；把 `rate_limits` 提升为中间件而非散点调用 |
| P1 | 日志中含邮箱等 PII | `api/auth_routes.py:200` `logger.info("event=auth.password_login_succeeded email=%s", email)`；`:91` 记录 `exc.recipients`；`core/auth.py:527` 记 email+code | 公开 Space 日志可读 → 用户邮箱与登录行为可被枚举；与隐私承诺冲突且无法撤回已写出的日志 | 统一日志脱敏器（邮箱掩码 / 只留 `user_id` 与哈希），禁止 f-string 拼业务 PII；对 `logger` 加 code review 检查项 |
| P1 | `evidence`、`member_groups` 表 0 行，接口齐全但无人用 | `sqlite3 count(*)` → evidence 0、member_groups 0、member_group_members 0；表定义 `repositories/database_schema.py:121,509,525`；`evidence` 只有读接口（`api/v2/evidence.py:34,39`），写函数 `repositories/session_message.py:199 add_evidence` 的调用方全部在 tests（`tests/test_api_v2.py:505`、`tests/test_audit_workflow.py:229` 等），生产代码零调用；groups 有 6 个接口（`api/v2/groups.py:23-78`）却仍 0 行 | 45 个会话、50 个 run 之后仍是 0 行；evidence 的写函数只有测试在调，说明它没有生产入口，groups 有入口无人用。对外宣称的能力是空壳，schema 与索引白付维护成本 | 二选一：接入真实写路径并补 e2e 用例（写入后能在报告里被引用），或直接下线表与接口；上线前用「零写入表清单」做发布门禁 |
| P1 | 部署产物落后本地 43 个提交，线上已出现乱码 | `git rev-parse space-main` → `480af52`，HEAD → `639cbbc`，`git rev-list --count space-main ^HEAD` → 43；线上 `/backend/health/detail` 的 `sandbox.note` 为 `\u5a0c\u6b11\udcae…`，而 `services/loop_sandbox.py:96` 源文件与 `git show space-main:…` 字节均正常 | 线上跑的不是评审过的代码，评审结论不可直接迁移；响应链路已出现编码损坏，说明运行环境与本地不一致且无校验 | 部署脚本把「HEAD 与 space-main 的 commit 距离」写进 `/health/detail` 并在非 0 时告警；CI 里做一次部署后 smoke（比对 build id + 抓含中文字段断言） |
| P1 | 本地与线上前端构建产物无交集，chunk 无法用于核对版本 | 线上 `_next/static/chunks/654-5e65809ef30c01dd.js`、`955-585cfc358b18ca6a.js`、`main-app-d9698065e639e345.js`；本地 `.next` 为 `654-33699dddc25b8656.js`、`386.6fea…`、`551-…`；两边 CSS 哈希一致、`frontend/tsconfig.tsbuildinfo` 为陈旧未跟踪文件 | chunk 名不一致意味着构建输入（node/next 版本、lockfile、env）或提交不一致，线上产物不可复现；出问题时无法用 chunk 名确认「用户看到的是哪一版」 | 把 `NEXT_PUBLIC_BUILD_ID`/commit sha 注入前端并在页面与 `/health/detail` 双端展示；Vercel 固定 node 版本与 lockfile，删除陈旧 `tsbuildinfo` 并纳入清理脚本 |
| P1 | 测试未全绿且无 CI 门禁 | `pytest tests -q` → `4 failed, 1061 passed, 2 skipped`；`test_email_proxy.py` 因 `core/auth.py:572` 新增 `local_hostname` 与替身签名不符 | 一个改动就能让 4 例红而无人发现，说明合入前没有必过门禁；红测试会训练团队忽略失败信号 | 修 `FakeSmtp.__init__` 兼容 `**kwargs`；把 `pytest -q` 设为合入与部署前强制步骤，`deploy_hf_space.py` 拒绝在红的状态下推送 |
| P2 | 部署子集把测试与示例配置打进生产镜像，却漏掉运维脚本 | `scripts/deploy_hf_space.py:31` `SUBSET` 含整个 `backend`；`--dry-run` → 237 文件（含 90 个 test 文件、`backend/.env.example`）；`scripts/` 只白名单 `container_start.py` | 镜像变大、启动期 import 面变大、示例配置进产物；同时 `backup_restore.py`/`ac34_rollback_drill.py` 不在 Space 内，故障时无法就地执行备份与演练 | 子集显式排除 `backend/tests`、`*.env.example`；把运维脚本放进子集并提供 `--verify` 断言关键文件存在与排除项为空 |
| P2 | 匿名即可读 `/health/detail`，且响应耗时约 5.95s | `core/config.py:182` `health_detail_anonymous: bool = True`；`curl /backend/health/detail` 200 且返回队列长度、`storage.db_bytes=11091968`、sandbox/redacted 列表 | 默认开启等于把容量、队列、功能开关暴露给任何人；探测接口本身缓慢，易被当作成本放大器 | 默认改为 False，匿名只留 `/health` 与 `/health/live`；detail 走内部令牌，并把队列统计做 5s 缓存 |
| P2 | 验证码落库分支在本地与测试中从未被走到 | `sqlite3 count(*) from auth_codes` → 0；`core/auth.py:591` 起为 `auth_code_log_fallback` 分支 | 关键登录链路上的库表零使用记录，说明该分支只在生产第一次真实触发，回归风险全部留给线上 | 补一例端到端用例：发码 → 落库 → 校验 → 过期，并断言 `auth_codes` 行数与过期清理 |

## 4. 上线前检查清单

- [ ] 生产镜像 `AUTH_CODE_LOG_FALLBACK` 为 `false`，HF Space 已设 private 或日志已脱敏
- [ ] `AUTH_SECRET_KEY` 非空强校验已上线，公开报告硬编码兜底密钥已删除
- [ ] 公开报告具备按 token 的撤销接口，且 TTL 从 30 天降到可接受区间
- [ ] `pytest tests -q` 全绿（当前 4 failed），且该命令是部署脚本的前置硬门禁
- [ ] `space-main` 与 HEAD 距离为 0，`/health/detail` 能显示当前部署 commit
- [ ] Alembic 已接管 schema，`upgrade head` 在 `container_start.py` 中先于起服务执行
- [ ] 回滚只切版本不退 SQLite；SQLite 模式下服务返回 `degraded=true` 并拒收新写
- [ ] 公开报告与 `/health/detail` 已加限流，健康详情默认匿名关闭
- [ ] 日志已接入脱敏器，`auth_routes.py`、`core/auth.py` 不再出现邮箱与验证码明文
- [ ] 前端产物注入 build id/commit 并在页面可见，本地与线上构建输入一致
- [ ] 零写入表（evidence、member_groups、member_group_members）已接入真实流程或已下线

## 5. 一句话结论

现状不敢让陌生用户注册：公开 Space 日志 + 默认开启的验证码明文回退，等于把账号接管能力挂在互联网上，其余迁移、限流、撤销与构建一致性问题都还是排在它后面的次级项。
