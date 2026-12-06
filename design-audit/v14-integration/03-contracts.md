# 03 · 前后端契约与数据模型核对（只读审计）

> 范围：前端 6 个契约文件 + 视图归一化层，与后端 `domain/contracts` 真源、`api/v2` 端点逐一比对。
> 本文件只记录**已核到的事实**，每条结论都带 `文件:行号`；未逐值展开的地方已显式标注。

## 0. 真源位置与生成方式（先纠正三个常见误判）

| 假设 | 实际 | 证据 |
| --- | --- | --- |
| 存在 `backend/contracts/` | **不存在**。契约真源是 `backend/domain/contracts/`，按域切片 | `backend/domain/contracts/enums.py:1`（"自原 contracts.py 按行切片，勿手改结构"） |
| 存在 `backend/models/` | **不存在**。数据模型在 `backend/domain/contracts/models_product.py`、`loop.py` | `backend/domain/contracts/models_product.py:484`、`backend/domain/contracts/loop.py:222` |
| 契约由脚本生成 | **不生成**。前端 6 个 `*.generated.ts` 是手写镜像，须手动同步 | `docs/v4-m1-interfaces.md:327`（"M1 不做自动 codegen"）；`frontend/lib/contracts.generated.ts:1-25`（仅 `export *` barrel） |

前端 6 文件均为 `export *` 的镜像副本站：`frontend/lib/contracts.generated.ts:20-24`（enums / product / loop / commands / views），本体分别在 `contracts.enums.generated.ts`、`contracts.product.generated.ts`、`contracts.loop.generated.ts`、`contracts.commands.generated.ts`、`contracts.views.generated.ts`。

后端端点共 15 个路由模块（`backend/api/v2/`）：`access.py`、`audits.py`、`canvas.py`、`commands.py`、`common.py`、`controls.py`、`evidence.py`、`groups.py`、`llm_config.py`、`loops.py`、`messages.py`、`quota.py`、`runs.py`、`sessions.py`、`shares.py`。

---

## 1. 枚举总表

### 1.1 会话 / 运行 / 消息

| 枚举 | 前端值与位置 | 后端值与位置 | 结论 |
| --- | --- | --- | --- |
| `SessionPhase`（phase） | `clarifying,brainstorming,auditing,audit_completed` — `contracts.enums.generated.ts:15` | 同 4 值 — `enums.py:16-20` | **一致** |
| 旧版 phase（UI 直读） | `define,coach,brainstorm,interview` — `frontend/lib/types.ts:3` | 无对应枚举 | **⚠️ 不一致**：遗留模型仍在被页面读取（`frontend/app/session/[id]/page.tsx:12` import `ROLES`） |
| `RunStatus` | 8 值 `queued…cancelled` — `contracts.enums.generated.ts:18-27` | 8 值 — `enums.py:23-31` | **一致** |
| `TERMINAL_RUN_STATUSES` | 4 值 — `contracts.enums.generated.ts:29-34` | 4 值 — `enums.py:34-36` | **一致** |
| `ACTIVE_RUN_STATUSES` | 4 值 — `contracts.enums.generated.ts:35-40` | 4 值 — `enums.py:37` | **一致** |
| `StepStatus` | 7 值 — `contracts.enums.generated.ts:42-50` | 7 值 — `enums.py:40-47` | **一致** |
| `MessageStatus` | 4 值 — `contracts.enums.generated.ts:53` | 4 值 — `enums.py:50-55` | **一致** |
| `SenderKind` | `human,agent,system` — `contracts.enums.generated.ts:56` | 同 — `enums.py:57-60` | **一致** |
| `MessageStage` | 4 值 `clarify,brainstorm,audit,system` — `contracts.enums.generated.ts:62` | 同 4 值 — `enums.py:73-77` | **一致** |
| `TaskKind` | 9 值 — `contracts.enums.generated.ts:188-198` | 9 值 — `enums.py:391-400` | **一致** |

### 1.2 角色

| 枚举 | 前端 | 后端 | 结论 |
| --- | --- | --- | --- |
| `RoleCode`（role） | `coach,cto,designer,ops,target_user,moderator,interviewer` — `contracts.enums.generated.ts:59` | 同 7 值 — `enums.py:63-70` | **一致** |
| `EXPERT_ROLES` | `cto,designer,ops,target_user` — `contracts.enums.generated.ts:236` | 无同名常量（由 `RoleCode` 派生使用） | 前端派生常量，非契约 |
| 旧版 `Role` | `cto,designer,ops,user,coach,interviewer` — `frontend/lib/types.ts:1` | 无 `"user"`，有 `target_user`/`moderator` | **⚠️ 不一致**：`user` 在后端不存在（风险见 §4.1） |

### 1.3 审计（audit）

| 枚举 | 前端 | 后端 | 结论 |
| --- | --- | --- | --- |
| `AuditStatus`（audit_status） | 7 值 `created,opening,active,closing,completed,failed,cancelled` — `contracts.enums.generated.ts:99-108` | 同 7 值 — `enums.py:142-149` | **一致** |
| `Assessment` | 6 值 — `contracts.enums.generated.ts:110-118` | 同 6 值 — `enums.py:152-158` | **一致** |
| `EndReason`（end_reason） | 5 值 `completed,user_ended,cancelled,failed,legacy_unstructured` — `contracts.enums.generated.ts:120` | 同 5 值 — `enums.py:161-166` | **一致** |
| `ControlStatus` | 4 值 `accepted,scheduled,applied,failed` — `contracts.enums.generated.ts:168` | 同 4 值 — `enums.py:366-370` | **一致** |
| `AUDIT_DIMENSIONS` | 6 值 + 中文标签 — `contracts.enums.generated.ts:218-234` | 6 值 — `constants.py:111-118`；标签 — `constants.py:119-126` | **一致**（后端 `DimensionState.key` 用白名单强校验 `models_product.py:440-445`，前端 `normalizeDimensionState` 不校验只兜底） |

### 1.4 闭环（loop）

| 枚举 | 前端 | 后端 | 结论 |
| --- | --- | --- | --- |
| `LoopStatus`（loop_status） | 5 值 `running,awaiting_decision,shipped,stopped,failed` — `contracts.loop.generated.ts:12` | 同 5 值 — `enums.py:183-189` | **一致** |
| `LoopScope` | `mvp,optimize` — `contracts.loop.generated.ts:15` | 同 — `enums.py:191-194` | **一致** |
| `LoopStage` | `ideate,validate,develop,test,evaluate` — `contracts.loop.generated.ts:19` | 同 5 值 — `enums.py:197-203` | **一致**（`enums.py:205-211` 另有顺序常量，前端时间线顺序即此顺序，见 `contracts.loop.generated.ts:18` 注释） |
| `LoopStageStatus` | 5 值 — `contracts.loop.generated.ts:22` | 同 — `enums.py:217-222` | **一致** |
| `LoopRoundStatus` | 3 值 — `contracts.loop.generated.ts:25` | 同 — `enums.py:224-228` | **一致** |
| `LoopVerdict` | `pending,pass,iterate,blocked` — `contracts.loop.generated.ts:29` | 字面量同 4 值，但 Python 成员名为 `pass_` — `enums.py:227-231` | **字面量一致 / 成员名不一致**：前端注释已声明 `contracts.loop.generated.ts:28`；任何按成员名反射的代码（如 `Enum("pass")`）会 KeyError |
| `LoopDecisionKind`（decision 类型） | `iterate,ship,stop` — `contracts.loop.generated.ts:32` | 同 3 值 — `enums.py:234-237` | **一致** |
| `LoopArtifactKind`（artifact 类型） | 6 值 `mvp_spec,validation,prototype,test_report,scorecard,sandbox_run` — `contracts.loop.generated.ts:35-42` | 同 6 值 — `enums.py:240-248` | **一致**（`sandbox_run` 为后加产物，`enums.py:245-247`） |
| `CheckResult` | `unknown,pass,fail` — `contracts.loop.generated.ts:45` | 字面量同，成员名 `pass_` — `enums.py:251-254` | 同 `LoopVerdict` 的成员名差异 |
| `TestCaseStatus` | 4 值 — `contracts.loop.generated.ts:48` | 同 — `enums.py:257-261` | **一致** |
| `FeaturePriority` | 3 值 `must,should,could` — `contracts.loop.generated.ts:51` | 同 — `enums.py:264-267` | **一致** |
| `EffortSize` | `S,M,L`（大写）— `contracts.loop.generated.ts:54` | 成员名 `s/m/l`，值 `S/M/L` — `enums.py:270-273` | **一致**（仅成员名小写） |
| `LoopScoreKey` + `LOOP_SCORE_MAX` | 7 key；满分 25/15/20/15/10/10/5 — `contracts.loop.generated.ts:57-69` | 7 key；同一组分值 — `enums.py:276-304` | **一致** |
| 轮次/目标分/长度常量 | `MIN/MAX=1/5`、默认 3、目标 60/100/85、focus ≤2000 — `contracts.loop.generated.ts:79-86` | `enums.py:306-311` | **一致** |
| 后端独有上限 | **前端无** | 功能≤12/假设≤8/文件≤12/单文件 6000 字/校验≤12/用例≤20/维度≤7/阻塞≤8、阶段 1500 token、终评 2200 — `enums.py:312-321` | **⚠️ 前端无镜像**：前端表单不预校验这些上限，只能靠 422（风险 §4.2） |

### 1.5 产品定义 / 证据 / 决策 / 画布

| 枚举 | 前端 | 后端 | 结论 |
| --- | --- | --- | --- |
| `ClaimKind` | 6 值 — `contracts.enums.generated.ts:65` | 同 — `enums.py:80-86` | **一致** |
| `ClaimStatus` | 4 值 — `contracts.enums.generated.ts:68` | 同 — `enums.py:89-93` | **一致** |
| `EvidenceKind` | 6 值 — `contracts.enums.generated.ts:71-78` | 同 — `enums.py:96-102` | **一致** |
| `VerificationStatus` | 3 值 — `contracts.enums.generated.ts:81` | 同 — `enums.py:105-108` | **一致** |
| `DecisionStatus` | 4 值 — `contracts.enums.generated.ts:84` | 同 — `enums.py:111-115` | **一致** |
| `ExperimentStatus` | 3 值 — `contracts.enums.generated.ts:87` | 同 — `enums.py:118-121` | **一致** |
| `IssueStatus` | 2 值 — `contracts.enums.generated.ts:90` | 同 — `enums.py:124-126` | **一致** |
| `BriefFieldStatus` | 3 值 — `contracts.enums.generated.ts:93` | 同 — `enums.py:129-132` | **一致** |
| `BriefStatus` | 4 值 — `contracts.enums.generated.ts:96` | 同 — `enums.py:135-139` | **一致** |
| `BRIEF_FIELDS` | 7 字段 + 必填 4 + 中文标签 — `contracts.enums.generated.ts:251-278` | 后端 `constants.py` 无同名常量（字段形态定义在 `models_product.py:10-14` 的 `BriefField`） | 前端派生清单，非后端枚举（不构成冲突） |
| `CANVAS_NODE_KINDS` | `contracts.product.generated.ts:128` | 后端 `CanvasNode` 定义 `models_product.py:407-422` | 值未逐项展开核对（§4.7 标注） |
| `TargetRole` | `auto,all,cto,designer,ops,target_user` — `contracts.enums.generated.ts:123` | 同 6 值 — `enums.py:169-175` | **一致** |
| `ContextSection` | 7 值 — `contracts.enums.generated.ts:201-209` | 同 7 值 — `enums.py:403-411` | **一致** |
| `OriginKind` | `model,human,system,legacy` — `contracts.enums.generated.ts:212` | 同 — `enums.py:414-418` | **一致** |
| `ConfidenceLevel` | `low,medium,high` — `contracts.enums.generated.ts:215` | `enums.py` 内无同名类 | **⚠️ 前端独有**（后端用 float/字面量字段表达，见 §4.3） |
| `EventType` | 12 值 — `contracts.enums.generated.ts:171-184` | 同 12 字面量 — `enums.py:373-385` | **一致**（后端成员名带下划线，字面量带点） |

### 1.6 动作（16 值，命令白名单）

| 前端 `ACTIONS` — `contracts.enums.generated.ts:126-143` | 后端 `Action` — `enums.py:324-343` | 结论 |
| --- | --- | --- |
| `clarify,confirm_brief,skip_clarification,revise_brief,add_evidence,brainstorm,synthesis,confirm_decision,start_audit,answer_audit,correct_audit_assessment,rebuild_legacy,end_audit,cancel_audit,start_loop,loop_decision,loop_round`（17 项含 2 个内部动作） | 同 17 项（`synthesis`、`loop_round` 标注为内部动作） | **一致** |
| `NORMAL_ACTIONS`（202）— `contracts.enums.generated.ts:150-164`；`CONTROL_ACTIONS=["end_audit","cancel_audit"]` — `:166` | `NORMAL_ACTIONS` — `enums.py:346`；`CONTROL_ACTIONS` — `enums.py:363` | **一致** |
| 前端「可提交」白名单 | 后端 `PAYLOAD_MODELS` 不含 `synthesis` / `loop_round` — `backend/domain/contracts/loop.py:268-284` | **一致**（两内部动作提交即 ValueError） |

### 1.7 错误码与 quota 维度

**后端错误码全表（40 个，`backend/domain/errors.py:15-70`）**：`UNAUTHENTICATED/FORBIDDEN/NOT_FOUND`（:15-17）、`INVALID_REQUEST/UNKNOWN_ACTION/INPUT_TOO_LONG/IDEMPOTENCY_KEY_MISMATCH/IDEMPOTENCY_KEY_REUSED`（:22-24）、`VERSION_CONFLICT/SESSION_BUSY/RATE_LIMITED/QUEUE_LIMIT_EXCEEDED/CANVAS_IS_DERIVED`（:27-31）、`BUDGET_EXCEEDED/ACCOUNT_QUOTA_EXCEEDED/LLM_CONFIG_REQUIRED/RUN_DEADLINE_EXCEEDED/QUEUE_WAIT_EXCEEDED/RETRY_CONTEXT_CHANGED/RETRY_AUDIT_CONTEXT_CHANGED/CONTEXT_TOO_LARGE/MODEL_OUTPUT_INVALID/LEASE_LOST`（:34-44）、`AUDIT_CLOSED/AUDIT_ACTIVE/QUESTION_ALREADY_ANSWERED/QUESTION_NOT_ACTIVE/CONTROL_SUPERSEDED`（:47-51）、`LOOP_ACTIVE/LOOP_NOT_AWAITING_DECISION/LOOP_ROUNDS_EXHAUSTED/LOOP_CLAIMED/LOOP_VERSION_CONFLICT/SANDBOX_DISABLED/SANDBOX_COMMAND_NOT_ALLOWED/SANDBOX_TIMEOUT`（:54-62）、`EVENT_CURSOR_EXPIRED/INVALID_EVENT_CURSOR`（:65-66）、`FEATURE_NOT_READY/INTERNAL`（:69-70）。

| 项 | 前端 | 后端 | 结论 |
| --- | --- | --- | --- |
| HTTP 状态映射 | 无（只按 code 映射文案） | `_DEFAULT_STATUS` — `errors.py:74-116`（422/409/429/428/410/502/503/504） | 前端不感知状态码分层，仅文案 |
| 错误体形状 | `ApiErrorBody` = `{error:{code,message,retryable,request_id,details}}` — `contracts.views.generated.ts:104-112` | 同 — `errors.py:140-149`、`api/errors.py:43-59` | **一致**（`details` 缺省 `{}`） |
| 422 校验失败体 | 前端只读 `code` | `details={"fields":[{field,type,message}]}` — `api/errors.py:99-120` | **⚠️ 前端未消费 `details.fields`**（表单无法定位到具体字段） |
| 审计页文案表 | 21 个码 — `auditViewErrors.ts:66-88` | 40 个码 | **⚠️ 覆盖 21/40**，缺 `BUDGET_EXCEEDED/ACCOUNT_QUOTA_EXCEEDED/LLM_CONFIG_REQUIRED/RUN_DEADLINE_EXCEEDED/QUEUE_LIMIT_EXCEEDED/QUEUE_WAIT_EXCEEDED/RETRY_CONTEXT_CHANGED/RETRY_AUDIT_CONTEXT_CHANGED/CONTEXT_TOO_LARGE/MODEL_OUTPUT_INVALID/LEASE_LOST/CANVAS_IS_DERIVED/EVENT_CURSOR_EXPIRED/INVALID_EVENT_CURSOR/SANDBOX_*` |
| 前端独有码 | `AUDIT_NOT_READY` — `auditViewErrors.ts:84`；`NETWORK_ERROR`/`TIMEOUT` — `:86-87` | 后端全库无 `AUDIT_NOT_READY`（`grep` 零命中） | **⚠️ 前端有后端无**（`AUDIT_NOT_READY` 是前端自造码，只在 `auditViewErrors.ts:161` 文案常量复用） |
| 闭环页文案表 | 11 个码 — `loopViewDecisions.ts:117-129` | 40 个码 | **⚠️ 覆盖 11/40**，缺配额/预算/沙箱类码 |
| quota 维度 | 14 字段 `enabled/window_seconds/window_hours/reset_at/token_limit/call_limit/used_tokens/reserved_tokens/total_tokens/used_calls/reserved_calls/total_calls/scanned_runs/exceeded` — `quota.ts:12-27` | 同 14 字段逐字段同名 — `quota_service.py:131-146` | **完全一致**；`enabled = tokens>0 or calls>0`（`quota_service.py:132`），0 表示不限（`:51-55`） |
| quota 豁免动作 | 无前端镜像 | `EXEMPT_ACTION_VALUES` 8 项 — `quota_service.py:34-46` | **⚠️ 前端不知道哪些动作在额度耗尽后仍可用**（文案只能给通用提示） |
| 沙箱状态/命令约束 | 前端 `MAX_COMMAND_ARGS=12`、`MAX_COMMAND_ARG_LEN=200`、`TIMEOUT=60` — `loopSandbox.ts:43-45`；元字符/空串预校验 — `:124-141` | 后端白名单与超时在 `loops.py:136-160`、`services/loop_sandbox.py` | 常量一致（注释 `loopSandbox.ts:123` 声明"与服务端长度/元字符规则保持一致"） |

---

## 2. 命令协议

### 2.1 统一信封

- 前端唯一出口：`sendCommand` → `POST /api/v2/sessions/{sid}/commands`，body `{request_id, action, expected_session_version, payload}` — `frontend/lib/api.ts:234-253`。
- 后端同路径入口 — `backend/api/v2/commands.py:73-75`；`CommandBody` `extra="forbid"` — `:22-28`；非法 action → `UNKNOWN_ACTION` `:35-41`；`expected_session_version<1` → `INVALID_REQUEST` `:42-43`；BYOK 闸门 `:51-53`；**200 = `StartAuditRecovery`，202 = 其余** `:69`。
- 幂等键 `request_id` 后端要求 `min_length=8` — `backend/domain/contracts/views.py:25`；前端 `CommandRequest.request_id` 无长度约束 — `contracts.commands.generated.ts:90`。

### 2.2 动作逐条（名称 / Payload / 前端触发入口 / 后端端点与证据）

| # | Action | Payload 类型（前端） | 前端触发入口 `文件:行号` | 后端 Payload / 校验 | 返回 |
| --- | --- | --- | --- | --- | --- |
| 1 | `clarify` | `ClarifyPayload` — `contracts.commands.generated.ts:16` | `sessionCommands.ts:261-290` `sendToCoach`（→ `components/chat/InputBox.tsx:43`）；`sendMessage` 分支（v2Phase 非已知时按 `coach`/`define` 走 clarify）`sessionCommands.ts:246-250` ← `ChatPanel.tsx:52` | `ClarifyPayload` — `domain/contracts/commands.py`（`Payload` 基类 clamp `MAX_USER_INPUT_CHARS`，`constants.py:18`） | 202 `RunReceipt` |
| 2 | `skip_clarification` | `SkipClarificationPayload` — `:25` | `sessionCommands.ts:292-301` `skipCoach` ← `InputBox.tsx:80`；`BriefCard.tsx:167` 白名单 | 同步 | 202 `RunReceipt` |
| 3 | `confirm_brief` | `ConfirmBriefPayload`（`fields?`）— `:20` | `BriefCard.tsx:166,173` | 同步 | 202 `RunReceipt` |
| 4 | `revise_brief` | `ReviseBriefPayload`（`fields` min_length=1 后端）— `:34`；后端 `commands.py:41` | `BriefCard.tsx:166,173` | 后端要求至少 1 字段 | 202 `RunReceipt` |
| 5 | `add_evidence` | `AddEvidencePayload`（`title?` 前端可选）— `:40` | `sessionCommands.ts:415-441` `addEvidence` ← `components/audit/AuditViews.tsx:67,151` | 后端 `title` 默认 `""` — `commands.py:55` | 202 `RunReceipt` |
| 6 | `brainstorm` | `BrainstormPayload` — `:49` | `sessionCommands.ts:211-259` `sendMessage` ← `ChatPanel.tsx:52`（"开始讨论" `:123`） | 202 `RunReceipt` | 202 |
| 7 | `synthesis` | 无 Payload 类型（内部动作） | **无前端入口**（仅 `RunView.action` 回显，`contracts.enums.generated.ts:129-131`） | 由 brainstorm 成功后排入 | 不接收用户提交 |
| 8 | `confirm_decision` | `ConfirmDecisionPayload` — `:54` | `components/canvas/CanvasPanel.tsx:134-140`（`decision_id` + `option_id`） | 版本冲突 → `VERSION_CONFLICT`（`CanvasPanel.tsx:142`） | 202 |
| 9 | `start_audit` | `StartAuditPayload`（`expected_product_version?: number \| null`）— `:61` | `sessionCommands.ts:303-320` `startInterview` ← `app/session/[id]/interview/page.tsx:80`、`InterviewBanner.tsx:26`；另直发两处 `app/session/[id]/audit/page.tsx:186`、`:323` | 后端 `commands.py:42-43` 校验 | **200 `StartAuditRecovery`** 或 202 |
| 10 | `answer_audit` | `AnswerAuditPayload`（`audit_id,question_id,answer`）— `:65` | `sessionCommands.ts:322-364` `answerInterview` ← `InterviewInput.tsx:33,41`、`InputBox.tsx:38`；`audit/page.tsx:221` 直发 | 长度 `MAX_ANSWER_CHARS=8000`（`auditViewLabels.ts:13` ↔ `constants.py:18`） | 202 |
| 11 | `correct_audit_assessment` | `CorrectAssessmentPayload` — `:71` | **无前端入口**（前端全库 grep 零命中） | 后端校验 `dimension` 或 `question_id` 至少一个 — `commands.py:93-99` | 202 |
| 12 | `rebuild_legacy` | 无 Payload 类型（`RebuildLegacyPayload` 仅后端）— `commands.py:102` | **无前端入口** | 同步 | 202 |
| 13 | `end_audit` | `EndAuditPayload` — `:81` | `app/session/[id]/audit/page.tsx:251-275`（`sendCommand(action,…)`，`action ∈ CONTROL_ACTIONS`，可用性由 `canEndAudit` 决定 `auditViewErrors.ts:151`） | 返回 `ControlReceipt`（`related_run_id` 可空） | 202 `ControlReceipt` |
| 14 | `cancel_audit` | `CancelAuditPayload` — `:85` | 同上 `audit/page.tsx:251` | 同上 | 202 `ControlReceipt` |
| 15 | `start_loop` | `StartLoopPayload` — `contracts.loop.generated.ts:257-263` | `store/sessionLoop.ts:83` `startLoop` ← `app/session/[id]/loop/page.tsx:96,264`；`lib/api.ts:338` | `expected_product_version` 后端可选 — `loop.py:258` | 202 `LoopAck` |
| 16 | `loop_decision` | `LoopDecisionPayload` — `contracts.loop.generated.ts:265` | `store/sessionLoop.ts:118` `decideLoop` ← `loop/page.tsx:97,329`；`lib/api.ts:347` | `note` 后端默认 `""` — `loop.py:265` | 202 `LoopAck` |
| 17 | `loop_round` | 无 Payload 类型（内部动作） | **无前端入口** | 由 `start_loop` / `iterate` 自动排入 — `enums.py:342-343` | 内部 |

命令之外的辅助端点（非 command 协议，供 §4 分页/时区比对）：`POST /runs/{id}/cancel` — `sessionCommands.ts:374-395` ↔ `lib/api.ts:265`；`POST /runs/{id}/retry-failed` — `sessionCommands.ts:397-413` ↔ `lib/api.ts:274`；`GET /sessions/{sid}/runs` — `lib/api.ts:200`。

---

## 3. 视图模型（后端原始 JSON → UI）

### 3.1 审计：`normalizeAudit` 链路

入口 `normalizeAudit(raw: unknown): NormalizedAudit | null` — `frontend/lib/auditViewNormalize.ts:230-267`；页面直取 — `app/session/[id]/audit/page.tsx:9-33`（`normalizeAudit` 在第 24 行导入清单内）。

| 原始字段（后端） | 视图字段 | 处理规则 | 证据 |
| --- | --- | --- | --- |
| `id` / `session_id` | `id` / `sessionId` | 无 `id` → 返回 `null`（不 `as`） | `auditViewNormalize.ts:232-233,250` |
| `status` | `status` + `statusLabel` | `asKnown(AUDIT_STATUSES, …, "created")` | `:235,252` |
| `product_version` / `audit_version` | 同名 + 类型修饰 | 兜底 `0` / `1` | `:253-254` |
| `end_reason` | `endReason`（可 null）+ `endReasonRaw` + `endReasonLabel` | 未知值→`null`，**失败码不折叠成 completed** | `:246,257-258`、`:56-60`（`asKnownOrNull`） |
| `close_requested` / `pending_continuation` | 同名 boolean | `asBoolean` 兜底 `false` | `:259-260` |
| `dimension_states[]` | `dimensionStates[]` | `key→dimensionLabel`；`asked/answered_question_ids` **转为计数** `askedCount/answeredCount` | `:136-151`（计数在 `:145-148`） |
| `questions[]` | `questions[]` | 逐条 `normalizeQuestion` 后按 `ordinal` 升序；无 `id` 的丢弃 | `:236-241`、`:153-173` |
| `questions[].question_text` | `questionText` + `hasText` | 空文本 → `hasText=false`，页面显示占位而非编内容 | `:158,166` |
| `questions[].question_message_id` / `answer_message_id` | `questionMessageId` / `answerMessageId` | 空串→`null` | `:29-31,170-171` |
| `report` | `report: NormalizedReport \| null` | 见 3.2 | `:263` |
| `created_at` / `updated_at` | 同名 string | 原样保留（不做本地化，展示层另做） | `:264-265` |

### 3.2 审计报告：`normalizeReport`

`normalizeReport(raw: unknown): NormalizedReport | null` — `auditViewNormalize.ts:179-227`。

| 原始字段 | 视图字段 | 处理规则 | 证据 |
| --- | --- | --- | --- |
| `supported_points` / `unresolved_gaps` / `recommended_experiments` | 同名 `string[]` | 非数组→`[]`，过滤非字符串 | `:181-183,210-212` |
| `limitations` / `summary` | `limitations` / `summary` | `trim()`；**空即"未生成"**，不算缺字段 | `:184-186` |
| `unverified_numbers` | `unverifiedNumbers` | 旧报告缺 → `[]` | `:187,215` |
| `verification_suggestion` | `verificationSuggestion` | 空→`null` | `:188,216` |
| `human_revised` / `generated_by` | 同名 / `generatedBy` | `generatedBy` = `模型名或 fallback`（空→`null`） | `:217-218` |
| `end_reason` | `endReason` + `endReasonLabel` | `asKnown(END_REASONS, …, "completed")`；原始值另存 `endReasonRaw` | `:200-208` |
| 结构完整性 | `missingFields: string[]` | 中文文案「支持论据/未解决缺口/建议实验/局限性说明/维度评估」 | `:193-199` |
| 是否有报告 | `hasReports: boolean` | 五个结构化块任一非空 | `:220-225` |
| （无） | `questionCount` | `asNumber(raw.question_count, 0)` | `:204` |

### 3.3 闭环：`normalizeLoopSnapshot` 链路

入口 `normalizeLoopSnapshot(raw: unknown): LoopSnapshot | null` — `frontend/lib/loopViewNormalize.ts:263-301`（`null` = 没有闭环，页面渲染 `StartLoopBar`，见 `:259-262` 注释）。

| 原始字段 | 视图字段 | 处理规则 | 证据 |
| --- | --- | --- | --- |
| `loop_id` | `loop_id` | 无 → `null`（不构造空对象） | `:265-266` |
| `status` | 同名 | 未知→`"running"` | `:280` |
| `scope` | 同名 | 只认 `mvp/optimize`，否则 `"mvp"` | `:281` |
| `current_round` / `max_rounds` / `target_score` / `loop_version` | 同名 | `clampInt` 到 1..5 / 60..100 / ≥1 | `:282-289` |
| `rounds[]` | `rounds[]` | 丢弃无 `id`、`ordinal<1`、**重复 ordinal**，再按 ordinal 升序 | `:267-275`、`:227-231` |
| `rounds[].stages[]` | 规范化后的 `stages[]` | 先建 map 再按 **`LOOP_STAGES` 固定顺序**重排（未知 stage 丢弃，缺的也丢弃） | `:232-239` |
| `rounds[].stages[].status` | 同名 | 未知→`"pending"` | `:207` |
| `rounds[].artifacts[]` | `artifacts[]` | 未知 `kind` 丢弃；`title` 缺失用 `artifactTitle(kind)` | `:214-225`、`loopViewLabels.ts:249` |
| `rounds[].score` / `verdict` / `status` | 同名 | `score` 仅接受有限数（否则 `null`）；`status` 只认 `running/done/failed` | `:245,249-251` |
| `mvp_spec` | `mvp_spec` | `title` 兜底「MVP 规格」；`features/assumptions` 逐条过滤 | `:48-63,292` |
| `validation` | 同名 | `checks[].feature_id` 空→`null`；`result` 未知→`unknown` | `:80-90,293` |
| `prototype` | 同名 | `requires_human_build` 缺省 **true**（保守） | `:104-118,294` |
| `test_report` | 同名 | **有 cases 时用 cases 重算 total/passed/failed/skipped**（不信后端的统计字段） | `:136-154`、`:141-152` |
| `scorecard` | 同名 | `dimensions` 按 `LOOP_SCORE_KEYS` 去重；`generated_by` 只认 `harness` | `:180-200,296` |
| `latest_run_id` | 同名 | 空→`null` | `:297` |
| `decision` / `decision_note` / `closed_at` | **不出现在 `LoopSnapshot` 类型中** | 后端有、前端类型无（§4.1-5） | `backend/domain/contracts/loop.py:222-224` vs `contracts.loop.generated.ts:211-231` |

局部事件合并：`mergeLoopUpdate(snapshot: LoopSnapshot, rawPayload: unknown): LoopSnapshot` — `frontend/lib/loopViewProgress.ts:20-71`：`loop_id` 不一致直接原样返回（防串会话 `:22`）；`loop_version` 取 `max`（防乱序回退 `:32-36`）；只覆盖 `status/current_round/rounds[].status/score/verdict/stages[].status`。

### 3.4 视图层其余映射函数（会话/消息/Run 与 quota）

| 场景 | 前端 | 后端原始形状 | 说明 |
| --- | --- | --- | --- |
| 会话列表 | `SessionListPage{items,next_cursor}` — `contracts.views.generated.ts:88-91` | `{"items":…,"next_cursor":…}` — `sessions.py:72` | 字段名一致 |
| 消息分页 | `MessageListPage{items,next_before_seq}` — `:93-96` | `{"items":…,"next_before_seq":…}` — `sessions.py:202-203` | **字段名不同**（`next_before_seq` vs `next_cursor`），且方向相反（向前翻） |
| 会话视图 | `SessionView` 15 字段 — `:30-45` | 后端 16 字段（多 `my_role`）— `views.py:150-157` | 见 §4.1-1 |
| 消息视图 | `MessageView` 12 字段 — `:47-60` | 同 12 字段 — `views.py:160-171` | 一致（`role_code` 两侧均可空） |
| Run 视图 | `RunView` 19 字段 — `:62-82`（`lease_expires_at: number\|null`） | 同 19 字段 — `views.py:174-193`（`lease_expires_at: int\|None`） | 一致（时间型字段用 epoch int，非 ISO） |
| 运行事件 | `RunEvent{schema_version,session_id,run_id,event_seq,type,occurred_at,payload}` — `:15-24` | SSE 端点 `/api/v2/runs/{id}/events?after_seq=` — `frontend/lib/api.ts:138-141` | `event_seq` 为去重键（`:19` 注释） |
| quota | `QuotaView` 14 字段 — `quota.ts:12-27`；派生 `quotaSummary` — `:68-106` | `snapshot()` 14 字段 — `quota_service.py:131-146` | **1:1 同名**，无归一化层（直接 `apiV2<QuotaView>` `quota.ts:29`） |
| 沙箱 | `loopSandbox.ts:16,24,38`（自定 `SandboxStatusView/SandboxRunReceipt/SandboxRunListPage`）；`getSandboxStatus:185`、`listSandboxRuns:189-198`、`runSandbox:200-211` | `GET /sandbox` `loops.py:128`；`POST /loops/{id}/sandbox-runs` **201** `:136`；`GET …/sandbox-runs` `:170-192` | 前端类型不在 6 个 generated 文件内（§4.1-9） |

---

## 4. 不一致与风险

### 4.1 字段级（前端有/后端无，或反之）

1. **`SessionView.my_role` 前端缺**：后端 `my_role: Literal["owner","editor","viewer"] ="owner"` — `backend/domain/contracts/views.py:154-157`；前端 `SessionView`（`contracts.views.generated.ts:30-45`）无此字段，但遗留 `SessionSummary.my_role?` 有 — `frontend/lib/types.ts:64,71`。**后果**：契约层的权限按钮开关必须读遗留类型。
2. **`Claim.unverified_numbers` 前端缺**：后端 `list[str]` — `models_product.py:107`；前端 `Claim`（`contracts.product.generated.ts:32-44`）无。
3. **`DecisionItem.source_run_id` 前端缺**：后端 — `models_product.py:135`；前端 `DecisionItem`（`:59-70`）无。
4. **`AuditSnapshot.last_error_code` / `last_error_message` 前端缺**：后端 — `models_product.py:500-502`；前端 `AuditSnapshot`（`contracts.product.generated.ts:223-241`）无。**后果**：审计失败原因只能从 Run 的 `error_code` 猜。
5. **`LoopSnapshot.decision` / `decision_note` / `closed_at` 前端缺**：后端 — `loop.py:222-224`；前端 `LoopSnapshot`（`contracts.loop.generated.ts:211-231`）无。**后果**：`shipped/stopped` 后的决策理由无处渲染（前端仅从 `LoopDecisionKind` 推断）。
6. **`ConfidenceLevel` 前端独有**：`contracts.enums.generated.ts:215`；后端 `enums.py` 无同名枚举（§1.5）。
7. **`AUDIT_NOT_READY` 前端独有**：`auditViewErrors.ts:84`；后端 `errors.py:15-70` 无此码。
8. **`AuditSnapshot.questions` 两侧都有**（纠正旧印象）：后端模型 `models_product.py:497-498`、前端 `contracts.product.generated.ts:236-237`；`backend/api/v2/audits.py:25-27` 仍用 `model_copy(update={"questions": …})` 注入——属于兼容残留，改模型时不要重复注入。
9. **沙箱返回类型前端未进契约**：`SandboxRunListPage` 只有 `items` — `frontend/lib/loopSandbox.ts:38-40`；后端同端点多出 `next_cursor`（恒 `None`）— `backend/api/v2/loops.py:192`。
10. **`CANVAS_NODE_KINDS` 未逐值核对**：前端 `contracts.product.generated.ts:128` 与后端 `models_product.py:405-422` 的结构体字段已核对一致（`root/branches/product_version/schema_version`），节点 kind 字面量对照本轮未展开。

### 4.2 可选性与默认值差异

1. `StartLoopPayload.expected_product_version`：前端**必填** — `contracts.loop.generated.ts:257-263`；后端可选默认 `None` — `loop.py:258`。→ 前端比后端更严（不会出错，但会挡住合法调用）。
2. `LoopDecisionPayload.note`：前端必填 — `contracts.loop.generated.ts:265`；后端默认 `""` — `loop.py:265`。同上。
3. `AuditReport.summary` / `unverified_numbers` / `verification_suggestion`：前端 `?`（可 `null`）— `contracts.product.generated.ts:214,216,218`；后端恒为 `str`（默认 `""`）/ `list`（默认 `[]`）/ `str|None` — `models_product.py:475,478-479`。→ 归一化层已做兜底（`auditViewNormalize.ts:186-188`），但**任何绕过归一化直接读 `report.summary` 的新代码会拿到 `undefined` 而不是 `""`**。
4. `CanvasNode.unverified_numbers`：前端 `?` — `contracts.product.generated.ts`（`CanvasNode` 定义段内，`:141-158`）；后端恒为数组 — `models_product.py:408`。
5. `AddEvidencePayload.title`：前端可选 — `contracts.commands.generated.ts:40`；后端默认 `""` — `commands.py:55`。前端发送时 `title: trim || undefined` — `sessionCommands.ts:428`（`title: input.title?.trim() || undefined`）。
6. 后端上限常量未镜像前端（§1.4 末行）：功能/假设/文件/校验/用例/维度的 12/8/12/12/20/7 只在 `enums.py:312-321`，前端表单只校验轮次与目标分（`loopViewDecisions.ts:245-267`）。→ 超限只能等 422，且 422 的 `details.fields` 前端不读（§1.7）。

### 4.3 命名与类型

1. Python 成员名 vs 线上字面量：`LoopVerdict.pass_ = "pass"` — `enums.py:227-231`；`CheckResult.pass_ = "pass"` — `enums.py:251-254`；`EffortSize.s = "S"` — `enums.py:270-273`。前端统一用字面量（`contracts.loop.generated.ts:29,45,54`）。
2. 时间字段两种编码并存：**ISO 秒级 UTC 字符串** `"%Y-%m-%dT%H:%M:%SZ"` — `backend/domain/contracts/constants.py:169-179`（`utc_now_iso`/`to_iso`），用于 `AuditSnapshot.created_at/updated_at`（`models_product.py:503-504`）、`MessageView.created_at`（`views.py:171`）；**epoch 整数**用于 `RunView.lease_expires_at/deadline_at`（`views.py:185,193`）。前端把 epoch 也声明成 `number`（`contracts.views.generated.ts:73,81`），ISO 声明成 `string`。
3. 展示层已做时区处理：`formatTimestamp` 用 `Intl.DateTimeFormat("zh-CN", {dateStyle:"medium",timeStyle:"short",hour12:false})` — `frontend/lib/loopViewDecisions.ts:204-213`；`quota.resetInText` 用 `Date.parse` 做倒计时 — `quota.ts:109-122`。任何新页面必须复用 `formatTimestamp`，不得直接打印 ISO。
4. 遗留模型冲突（最需要盯的一处）：`frontend/lib/types.ts:1` 的 `Role` 含 `"user"`、`:3` 的 `SessionPhase` 为 `define/coach/brainstorm/interview`；而契约是 7 个 role code（无 `user`）与 4 个 phase（`clarifying…audit_completed`）。`app/session/[id]/page.tsx:12` 仍从 `@/lib/types` 取 `ROLES` 渲染角色选择器。

### 4.4 分页参数差异

| 端点 | 前端参数 | 后端参数/默认 | 证据 | 结论 |
| --- | --- | --- | --- | --- |
| 会话列表 | `cursor`,`limit`（默认未设） | `cursor`、`limit` 默认 20/上限 100 | `lib/api.ts:158` ↔ `sessions.py:59-72`、`constants.py:18-106`（`SESSIONS_PAGE_DEFAULT/MAX`） | 一致 |
| 会话下 Runs | `status`,`limit`（默认 10/50 由后端定） | `limit` 默认 10/上限 50，`next_cursor` 恒 `None` | `lib/api.ts:200` ↔ `sessions.py:80-93` | 一致（但前端类型 `RunListPage` 是本地定义 `apiTypes.ts:39`，非契约文件） |
| 消息列表 | `before_seq`,`limit`,`stage`,`audit_id` | 同 4 参数；`before_seq<1` → `INVALID_REQUEST` | `lib/api.ts:186` ↔ `sessions.py:179-203` | 一致；**返回键是 `next_before_seq` 不是 `next_cursor`** |
| Loop 列表 | `limit` 默认 20/上限 50 | `limit` 同上，`next_cursor` 恒 `None` | `lib/api.ts:302` ↔ `loops.py:67-81` | 一致（不分页，注释 `loops.py:68`） |
| 沙箱运行列表 | 只有 `limit`（默认 20） | `limit` 默认 20/上限（`SANDBOX_RUNS_PAGE_*`），返回 `next_cursor` | `loopSandbox.ts:189-198` ↔ `loops.py:171-192` | **前端类型缺 `next_cursor`** |

### 4.5 触发面缺口（契约有、UI 无）

`correct_audit_assessment`（`contracts.commands.generated.ts:71`、`commands.py:93-99`）与 `rebuild_legacy`（`commands.py:102`）在前端**零触发点**（`grep correct_audit_assessment|rebuild_legacy` 在 `frontend/**/*.ts(x)` 仅命中契约文件）。审计结论纠错链路目前只能靠 `end_audit` + 人工改稿绕行。

### 4.6 命令返回形态三态（最容易写错的地方）

`sessionCommands.ts:91-168` `applyReceipt` 必须按三个判别式分支：`StartAuditRecovery`（`current_run_id ?? latest_run_id`，`:92-110`）、`ControlReceipt`（`related_run_id`，`:112-131`）、`RunReceipt`（`:132-164`）。类型定义 `StartAuditRecovery` — `contracts.commands.generated.ts:146`、`ControlReceipt` — `:135`、`RunReceipt` — `:121-133`。新增 action 若复用了这三类之一，前端必须同步 `CommandReceipt`（`:156`）。

---

## 5. 重构红线（被页面/组件直接消费，签名不可破坏）

### 5.1 契约类型（类型身份本身即契约）

| 符号 | 精确签名/定义 | 被谁直接消费 |
| --- | --- | --- |
| `LoopSnapshot` | `contracts.loop.generated.ts:211-231` | `app/session/[id]/loop/page.tsx:24-30`、`components/loop/LoopViews.tsx:21-25` |
| `LoopRoundView` / `LoopScoreCard` / `LoopDecisionKind` / `SessionPhase` | `contracts.loop.generated.ts:199,172,32`；`contracts.enums.generated.ts:15` | `loop/page.tsx:24-30` |
| `CommandReceipt` / `StartAuditRecovery` | `contracts.commands.generated.ts:156,146` | `app/session/[id]/audit/page.tsx:8`（`isStartAuditRecovery` 判别依赖此联合） |
| `RunEvent` / 终态判定 | `contracts.views.generated.ts:15-24,118-128` | SSE 消费（`lib/sse.ts`）与 run 流 |

### 5.2 归一化与图标（页面直调，参数类型不得改）

| 函数 | 精确签名 | 消费点 |
| --- | --- | --- |
| `normalizeAudit` | `(raw: unknown) => NormalizedAudit \| null` — `auditViewNormalize.ts:230` | `audit/page.tsx:24`（导入清单）、`hydrateAuditById` 链路 |
| `normalizeScoreCard` | `(raw: unknown) => LoopScoreCard \| null` — `loopViewNormalize.ts:180` | `loop/page.tsx:42`（导入清单） |
| `normalizeLoopSnapshot` | `(raw: unknown) => LoopSnapshot \| null` — `loopViewNormalize.ts:263` | `store/sessionLoop.ts`（会话级 hydrat） |
| `mergeLoopUpdate` | `(snapshot: LoopSnapshot, rawPayload: unknown) => LoopSnapshot` — `loopViewProgress.ts:20` | SSE `loop.updated` 消费 |
| `NormalizedAudit` / `NormalizedQuestion` / `NormalizedReport` / `NormalizedDimensionState` | `auditViewNormalize.ts:62,73,89,113` | `components/audit/AuditViews.tsx:32-39`（`import type`） |

### 5.3 审计页直接消费的纯函数（`app/session/[id]/audit/page.tsx:9-33`，21 个具名导入）

`AUDIT_LOAD_ERROR_TEXT`（`auditViewErrors.ts:157`）、`AUDIT_STATUS_CLASSES`（`auditViewLabels.ts:55`）、`answeredCount`（`auditViewProgress.ts:35`）、`auditErrorText`（`auditViewErrors.ts:94`）、`auditProgressLabel`（`auditViewProgress.ts:47`）、`auditStatusLabel`（`auditViewLabels.ts:97`）、`canControlAudit`（`auditViewErrors.ts:141`）、`canEndAudit`（`:151`）、`canRetryContinuation`（`auditViewProgress.ts:81`）、`canSubmitAnswer`（`:59`）、`CLOSING_POLL_DELAYS_MS`（`:93`）、`controlStatusHint`（`auditViewErrors.ts:111`）、`endReasonLabel`（`auditViewLabels.ts:109`）、`isAuditFinished`（`auditViewProgress.ts:66`）、`normalizeAudit`（`auditViewNormalize.ts:230`）、`pickCurrentQuestion`（`auditViewProgress.ts:25`）、`resolveAuditEntryState`（`auditViewErrors.ts:221`）、`resolveAuditFailureRecoveryState`（`auditViewRecovery.ts:35`）、`resolveAuditStaleness`（`auditViewRecovery.ts:140`）、`resolveAuditStepFailureState`（`auditViewRecovery.ts:94`）、`resolveClosingRecoveryState`（`auditViewProgress.ts:118`）、`resolveClosingRetryTarget`（`:134`）、`shouldResyncAuditAfterError`（`auditViewErrors.ts:172`）。

组件级复用同一批：`components/audit/AuditViews.tsx:14-31,32-39`、`components/audit/AuditUiKit.tsx`。

### 5.4 闭环页直接消费的纯函数（`app/session/[id]/loop/page.tsx:31-49`）

`SCOPE_LABELS`（`loopViewLabels.ts:71`）、`canRetryLoopRound`（`loopViewDecisions.ts:384`）、`compareRounds`（`loopViewProgress.ts:272`）、`decisionAvailability`（`loopViewDecisions.ts:44`，签名 `(snapshot: LoopSnapshot|null|undefined, phase?: SessionPhase|null) => DecisionAvailability`）、`formatRound`（`loopViewProgress.ts:147`）、`formatScore`（`:372`）、`loopErrorText`（`loopViewDecisions.ts:131`）、`loopStatusText`（`:374`）、`loopStatusTone`（`loopViewLabels.ts:132`）、`normalizeScoreCard`（`loopViewNormalize.ts:180`）、`resolveLoopEntryState`（`loopViewDecisions.ts:311`）、`roundSwitcherOptions`（`loopViewProgress.ts:192`）、`scoreVerdictText`（`loopViewDecisions.ts:408`）、`selectLoopChoices`（`loopViewProgress.ts:252`）、`selectRound`（`:166`）、`validateStartForm`（`loopViewDecisions.ts:245`，签名 `(input: StartLoopFormInput) => StartLoopFormResult`）、`verdictTone`（`loopViewLabels.ts:165`）。

其他被跨页直读的：`shouldShowLoopEntry`（`loopViewDecisions.ts:273`）被 `app/session/[id]/page.tsx:14` import；`formatTimestamp`（`loopViewDecisions.ts:204`）被 `app/ops/page.tsx:33` import。

### 5.5 store 层入口（UI 重构时不要绕开）

`sendMessage`（`sessionModel.ts:204`）、`sendToCoach`/`skipCoach`/`startInterview`/`answerInterview`（`:209-213`）、`sendCommand`（`:228`）、`addEvidence`（`:246`）、`startLoop`/`decideLoop`（`sessionLoop.ts:43,83,118`）、入参类型 `StartLoopInput`（`sessionModel.ts:116`）、`AddEvidenceInput`（`:117`）、`DecideLoopInput`（`:133`）。**这些函数内部负责补 `expected_session_version` / `expected_product_version` / `expected_loop_version`，页面不得自行拼装命令体**（`sessionCommands.ts:170-205` 为唯一分派点）。

---

## 附：核对方法与未覆盖面

- 枚举逐值比对：前端 `contracts.enums.generated.ts`、`contracts.loop.generated.ts:12-42` 全量读取，与 `backend/domain/contracts/enums.py:16-70,142-175,183-320,324-418` 逐值对照。
- 未覆盖（本轮未逐行核对，建议下一轮补）：`backend/domain/contracts/share.py`（共享/分组视图）、`backend/api/v2/{access,groups,shares,llm_config,canvas,evidence,controls}.py` 的查询参数与响应体、`CANVAS_NODE_KINDS` 字面量、`contracts.product.generated.ts` 中 `ProductState`/`Evidence`/`CanvasNode` 的逐字段差异、SSE `lib/sse.ts` 的重连与 `after_seq` 语义。
- 全文只读：本文件生成过程中未修改任何业务代码。
