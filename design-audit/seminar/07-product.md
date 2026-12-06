# 07 · 产品评审：PM Brainstorm

> 评审范围：`frontend/app/` 全部 12 个 `page.tsx`、`backend/api/` 与 `backend/api/v2/` 全部路由、`design-audit/` 四份文档。证据均来自代码与线上 `https://www.brainstorming.top/backend/health/detail` 实探。

## 结论

产品把「第三方审计」唯一能收费的资产（有人替你背书）换成了用户自己的模型与自填证据，于是它从「审计机构」退化为「带状态机的 prompt 工作台」。叠加注册、配置、公开性三道墙，陌生人进不来，进来的人也拿不到真正的挑战。

三条硬证据：

1. 四个角色首轮**互不可见**：`backend/workflows/brainstorm_prompts.py:45` 注明「不含本轮其他角色产物 → 首轮互不可见」，而落地页写的是「交叉质询」（`frontend/app/page.tsx:45`）、「互相冲突的立场进行交叉推演」（`frontend/app/product/page.tsx:26`）。所谓挑战来自四个平行独白加一个事后合成器。
2. 证据不可核验：`VerificationStatus`（`backend/domain/contracts/enums.py:105`）在全后端只被读、无写入路径（仅 `backend/services/context_builder.py:353,360`），`supported` 判定不校验证据类型（`backend/workflows/audit_pure.py:277-303`），`user_statement` 自述即可支撑结论。
3. 陌生访客被挡在门外：`frontend/components/auth/AuthGate.tsx:10,54` 的公开路由只有 `/login`、`/product`，落地页 `/` 需登录；登录后未配 Key 又被全屏闸门替换（`frontend/lib/llmConfig.ts:69` 白名单不含 `/`）；自助注册不存在（`backend/api/v2/accounts.py` 顶部注释：站长手工开通）。

## 能力盘点

| 能力 | 判定 | 证据与缺口 | 一句话 |
| --- | --- | --- | --- |
| 多角色脑暴 | **半成品** | `POST /api/v2/sessions/{id}/commands`（action=brainstorm）；四角色定义 `backend/core/role_prompts.py:216-266` | 单轮并行独白，无角色间质询 |
| 六维审计 | **半成品** | `backend/api/v2/audits.py` 仅 GET；问题来自静态模板 `backend/core/role_prompts.py:296-315`；12/18 题收尾 `backend/workflows/audit_pure.py:251` | 流程完整，尖锐度无保障 |
| 证据 | **只有壳** | 表单只收手打摘录+链接（`frontend/components/evidence/EvidenceForm.tsx`、`backend/domain/contracts/commands.py:53-58`）；核验状态无写入 | 无抓取、无快照、无核验 |
| 闭环五阶段 | **半成品** | `backend/api/v2/loops.py` 全端点；`LoopStage`＝ideate…evaluate（`backend/domain/contracts/enums.py:196`）；评分卡 `backend/services/loop_harness.py:336-361` | 产物是纯 LLM 文本 |
| 沙盒 | **只有壳** | `backend/services/loop_sandbox.py:90` 默认关闭，自述「进程隔离而非安全边界」；线上 `sandbox.enabled=false` | 线上根本不可用 |
| 面试监考 | **只有壳** | `backend/api/interview_routes.py:193,198`；gaze 仅浏览器本地导出（`frontend/app/session/[id]/interview/page.tsx:110`），后端无 gaze 落库 | 平台无法评分或留证 |
| 共享 | **半成品** | `backend/api/v2/shares.py` 按 email 授予 viewer/editor；无公开链接、无批注 | 对方无账号即无法共享 |
| 额度 | **只有壳** | `backend/api/v2/quota.py` 仅 GET；`backend/core/config.py:87-88` 默认 0＝不限 | 只有仪表，无套餐无计费 |
| 团队 | **只有壳** | `frontend/app/settings/team/page.tsx:5-7` 自述「刻意不授予任何权限」 | 通讯录，不是组织 |
| 账号 | **半成品** | `backend/api/auth_routes.py:114` GET /methods；`backend/api/auth_routes.py:67` 无邮件通道时返回 `delivery=logs` | 无自助注册，靠站长开通 |
| 导出 | **半成品** | `frontend/lib/reportExport.ts:11,35` 仅 md/json 客户端生成；无 PDF、无服务端端点 | 无法作为交付物流转 |
| 语音 | **半成品** | `backend/api/voice_routes.py:41,55,70`；本地 faster-whisper/piper 可选，`stt_api_key` 默认空 | 审计主路径是文本 |

## 用户旅程断裂点

| # | 步骤 | 交互次数 | 卡点（劝退点） |
| --- | --- | --- | --- |
| 1 | 打开 `www.brainstorming.top` | 0 | `/` 需登录，直接跳 `/login`（带回跳参数）；整页 hero（`frontend/app/page.tsx:103-240`）陌生访客一生看不到 |
| 2 | 注册 | 3 | 无自助注册；验证码可能落 `logs`（服务日志仅站长可见）；默认落密码登录（`frontend/app/login/page.tsx:89-90`） |
| 3 | 配模型 | 4+外部付费 | 全屏 BYOK 闸门；需去模型厂商注册绑卡取 Key（`frontend/components/llm/LlmConfigForm.tsx:181-215`） |
| 4 | 建会话 | 2 | 一个 textarea 即可，这一步反而最顺（`backend/api/v2/sessions.py:42` 建会话前先校验 Key） |
| 5 | 澄清 | ≥12 | 上限 6 轮（`backend/workflows/coach.py:67`），每轮 1 主问+≤2 追问（`backend/core/role_prompts.py:90`） |
| 6 | 确认简报→圆桌→确认决策 | 3 | 决策确认埋在画布（`frontend/components/canvas/CanvasPanel.tsx:200`），与圆桌不同屏 |
| 7 | 开始审计并答题 | 1+12~18 | `frontend/components/audit/AuditViews.tsx:618` 起；逐题打字 |
| 8 | 结束与导出 | 2 | 报告同页，导出只有 md（`frontend/components/audit/AuditViews.tsx:158`） |
| 9 | 分享 | — | 必须先给对方开账号（`backend/api/v2/shares.py`），无链接可发 |

合计 **39–45 次交互**，其中直接产出产品判断的仅约 9–10 次；前 3 步与「决策」零相关，是流失主区。

Worker 在线：线上 `/backend/health/detail` 返回 `worker.stalled:false`、`queued:0`、`running:0`；真正断在账号与 Key。

## 价值主张检验

**问题生成逻辑**：单次 LLM 调用 + 固定六维清单（`backend/core/role_prompts.py:296-315`），无 few-shot、无行业基准、无第二模型对抗；每次一问、限 2–3 句；模型给不出可用问题时回落到固定句「关于「{label}」，目前还有哪个关键假设没有被验证」（`backend/workflows/audit.py:661`）。尖锐度上限由同一个模型决定，且首轮角色互不可见，挑战无法从立场冲突中生长。

**强度不受约束**：答案 `min_length=1`（`backend/domain/contracts/commands.py:81`）；`end_audit` 无最小题数，直接建 closing run（`backend/services/control_intents.py:240-270`）。答一个字即可收尾出报告，审计可被跳过。

**证据可自证**：证据只是 `excerpt` 文本与可选 URL，无抓取、无文件、无时间戳核验；`supported` 只要求「有理由 + 至少一个存在的 evidence_id」，不区分证据类型。代码注释写「口头声称不能自动升 supported」，实现并未兑现。

**结论**：它产出的是结构化的自我复盘，不是外部质疑。最需要被挑战的两件事（需求是否真实、指标是否成立）都依赖外部事实，而产品没有外部事实通道。价值主张在文案上成立，实现上没有。

## 该删与该加

**该删（三条）**

1. 删面试监考：本地测量、手动导出、后端零落库，无法评分也无法举证。影响面：`frontend/app/session/[id]/interview/`、`frontend/lib/proctor-gaze/`、`backend/api/interview_routes.py`。
2. 删沙盒：线上 `enabled=false`，作者自述非安全边界，产出只是 artifact。影响面：`backend/api/v2/loops.py` 三个 sandbox 端点、闭环页对应 UI。
3. 删团队「组」：自述不授予任何权限（`frontend/app/settings/team/page.tsx:5-7`），却与 `session_shares` 双写，一致性成本高。影响面：`frontend/app/settings/team/`、`backend/api/v2/groups.py`。

**该加（三条）**

1. 加公开可体验的真实审计样例：`/product` 已公开（`frontend/components/auth/AuthGate.tsx:10`），挂一份脱敏的完整六维报告只读页，让「挑战」先被看见，再谈注册。影响面：新增公开只读路由与报告脱敏字段。
2. 加证据核验写入：为 `add_evidence` 增加服务端 URL 抓取与快照哈希，把 `verification_status` 从 `unverified` 升到 `source_checked` 的写入路径补上（当前只有读方）。影响面：`backend/services/context_builder.py`、证据仓储、审计结论判定。这是唯一能把「审计」变可信的工程。
3. 加审计强度门禁：严格模式下答案低于阈值不收、六维未全有结论不允许 `end_audit`。影响面：`backend/domain/contracts/commands.py` 校验、`backend/services/control_intents.py` 收尾条件、审计页交互。直接修补「挑战不足」。

## 商业化

三块全是玩具形态。额度默认 0＝不限（`backend/core/config.py:87-88`），前端只有 `QuotaMeter` 展示，无套餐、无账单、无支付端点；且在 BYOK 下平台不承担推理成本，额度只是防滥用，不产生收入。团队组不授权、共享按邮箱且对方须先有账号，没有席位、组织、SSO，卖不出 team plan。导出是客户端 md/json（`frontend/lib/reportExport.ts:35`），无服务端 PDF、无公开链接、无署名与水印，报告无法成为交付物。

于是当前唯一可收费的东西被定价为 0：`frontend/app/settings/llm/page.tsx` 明写「平台不代付模型费用」。能收费的形态只有两种——按席位卖团队审计工作流（先补组织与公开报告链接），或按份卖带署名的审计报告（先补证据核验）。

## 验收断言

- A1 未登录访问 `/`：`frontend/components/auth/AuthGate.tsx:10,54` 使其跳转 `/login` 并带回跳参数，落地页对陌生人不可见。
- A2 已登录未配 Key 访问 `/`：渲染「先配置你自己的模型 API」面板（`frontend/components/llm/LlmConfigGate.tsx:23-80` + `frontend/lib/llmConfig.ts:69` 白名单无 `/`）。
- A3 只答 1 题即可 `end_audit` 并出报告（`backend/domain/contracts/commands.py:81` + `backend/services/control_intents.py:240-270`）。
- A4 任意证据 `verification_status` 恒为 `unverified`（全仓无写入，只读于 `backend/services/context_builder.py:353,360`）。
- A5 线上 `sandbox.enabled=false`、`worker.stalled=false`、`smtp=true`（`/backend/health/detail` 实测）。
- A6 导出产物仅 md/json，后端无 PDF 路由（`frontend/lib/reportExport.ts:11`）。
- A7 无自助注册：`POST /api/v2/accounts` 仅站长可用；无邮件通道时 `/api/auth/email/code` 返回 `delivery=logs`。
- A8 四角色首轮互不可见（`backend/workflows/brainstorm_prompts.py:45`），「交叉质询」文案无对应实现。
