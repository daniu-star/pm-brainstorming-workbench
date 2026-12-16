# 03 · 知识库组评审（「提前审」v11）

## 1. 一句话结论 + 五维评分

一句话结论：**「提前审」没有证据系统，只有证据的展示面**——证据表四个库 0 行、4 份报告 0 条 supported 与 0 条 evidence_refs、16 个问题 0 条证据引用，报告里没有任何一处能点回原始消息；唯一能把材料写成证据的「补充来源」入口藏在「数字未验证」徽标旁，写完不重审、只改数字徽标；真正跑得最欢的守卫，把「0 个已支撑」的 0 标成未验证、把「第 5 问」的 5 当来源；公开链接则把内部 32 位 ID 与访谈原话一起交给外部访客。

| 维度 | 得分 | 判据（实测 / 代码） |
| --- | --- | --- |
| 证据闭环 | 10/100 | 4 个库 `evidence`=0 行；4 份报告 24 个维度态：11 个被提问、10 个有回答、0 个有 evidence_refs、0 个 supported |
| 引用可回溯 | 15/100 | 报告无 claim 级引用字段；`auditViewNormalize.ts:136-150` 不映射 `evidence_refs`；未验证数字只能页内滚动（`AuditViews.tsx:151-175`） |
| 守卫可信度 | 30/100 | 0 与 30 误报、5 靠「第5问」放行；来源池含模型自己的输出（`session_message.py:304-332`） |
| 知识库可信度 | 28/100 | 10 篇手写 md 无来源与日期；`retriever.py:61-69` 七席偏好中 designer、interviewer 命中 0 类，art/client_dev/algo/qa 不在表内 |
| 素材合规与资产卫生 | 35/100 | 在用的 v24 五图无清单/授权；5.76MB 素材中 4.78MB（83%）零引用；CC BY 图无署名 |

综合 **25/100**。

实测口径（只读 `backend/data/local_ui_review.db`）：`sessions` 59、`messages` 145、`evidence` 0、`legacy_artifacts` 0、`audits` 12、`audit_questions` 16、`audit_report_revisions` 4。4 份报告（`3fb3ef5c`、`9631078a`、`bbaa46b5`、`e9af3276`）全部 `generated_by=model`、`supported_points=[]`、全维度 `evidence_refs=[]`、`open_issue_ids=[]`；16 个问题 `evidence_refs_json` 全为 `[]`；15 个问题挂有 `question_message_id`/`answer_message_id` 且 100% 能在 `messages` 解析，其中 12 个有回答。**报告摘要自称「0 个已支撑」，营销页自称「两维有证据」；数据库里是 0 支撑、0 证据引用，10 个被回答的维度全部没有证据落点——不是声称与引用不一致，是引用这一层根本不存在。**

## 2. P0（必须修，5 条）

**P0-1 证据链断路：用户回答永远变不成证据，`supported` 永不可达。**
- 证据：`supported` 要求至少 1 个有效 `evidence_ref`（`audit_pure.py:286-300`），可用集合只有上下文保留的 `bundle.evidence_refs`（`audit.py:537-543`），其来源是 `evidence` 表（`context_builder.py:241-243,742-751`）；`evidence` 唯一写入路径是报告页手动「补充来源」（`command_sync.py:99-114`、`AuditViews.tsx:284-318`）。用户回答只把 `answer_message_id` 挂到消息上（`audit_pure.py:202-206` 据此计 answered），从不写 `evidence`。实测 `evidence` 0 行、4/4 报告 0 supported、16/16 问题 0 证据引用。
- 影响：正常走完审计的用户只能拿到 gap / needs_clarification / awaiting_answer；「六维结论（带证据）」在现有数据路径上不可兑现，落地页「两维有证据，一维是缺口」（`frontend/app/page.tsx:231`、`frontend/app/product/page.tsx:100`）是虚标。
- 改法：把 `answer_message_id` 对应的回答消息自动登记为 `user_statement` 证据（`user_confirmed`），或让 `normalize_assessment` 接受「已答问题 + 回答消息」作为最小证据；补证据时触发该维度重评与报告重生成。

**P0-2 报告没有任何可回溯引用，用户无法核验审计凭什么这么说。**
- 证据：`supported_points`/`unresolved_gaps`/`recommended_experiments` 是纯字符串列表，维度只有整块 `evidence_refs`（`audit_pure.py:219-227`）；前端 `NormalizedDimensionState` 无 `evidenceRefs`（`auditViewNormalize.ts:62-70`），`normalizeDimensionState` 只取 asked/answered/open_issue 计数（`auditViewNormalize.ts:136-150`）；报告只渲染 summary 与 rationale（`AuditViews.tsx:277-283,343` 起），`QuestionHistory`（`AuditViews.tsx:402-436`）不出现 question/answer 消息 ID；点未验证数字只在报告内滚动（`AuditViews.tsx:151-175`），找不到时提示「只出现在来源消息里，报告正文没有引用」（166 行），没有跳转入口。
- 影响：证据引用即使存在也到不了用户眼前；用户无法判断一条 gap 基于哪句回答、哪份材料，「可复核」沦为装饰。
- 改法：报告增加 claim 级 `refs: [{kind: message|evidence, id}]`；normalizer 保留并渲染可点击 chip，跳到带消息锚点的会话页或证据卡；`QuestionHistory` 加「查看原问答」；未验证数字提示加「查看来源消息」。

**P0-3 公开报告把内部 32 位 ID 与用户回答内容一起交给外部访客，且发出去无法撤回。**
- 证据：实测（本地 8001，`qa.realkey@example.com`）`POST /api/v2/sessions/5b10a7aece474014a5b0bddff4d68469/report-link` → 201；`GET /api/v2/public/reports/<token>` 返回 4,375 字节：`dimension_states[0]` 带 `asked_question_ids=["b6e61dd5…"]`、`answered_question_ids` 同值、`report.audit_id` 为内部 ID；`report.summary` 含 3 个完整 32 位 hex（`a3b5c071…`、`98134d24…`、`8e65d744…`），`unresolved_gaps` 5 处含 32 位 hex。根因：公开白名单整带 `dimension_states` 与 `report`（`public_reports.py:35-46,117-120`）；`strip_internal_ids` 只挂在消息落库（`session_message.py:105`），问题文本/rationale（963 的 q1、q2 含 3 处 32 位 hex）与报告生成链路未清洗；token 为 `base64url(session_id:audit_id:expires).HMAC`（`public_reports.py:72-85`），实测解出 `5b10a7ae…:9631078a…:1799995030`；`create_report_link`（124-146 行）只签名不落库，无撤销接口，仅 30 天过期。公开页注释称「不接触会话消息与问答原文」（`frontend/app/r/[token]/page.tsx:13-15`），但 demo 报告复述「12 位财务访谈、4 家门店、2→3.5 小时」，963 摘要复述「用户给出的是灰度环境的并发、延迟与成本数据」；导出也带完整 ID（`reportExport.ts:67-68,131-135,149`）。
- 影响：分享链接同时泄漏内部审计/会话/问题 ID 与访谈内容，链接无状态、不可撤销，泄漏后只能等 30 天；`/r/<token>` 页面直接渲染 hex 串。
- 改法：生成层统一 `strip_internal_ids`（问题、rationale、报告全字段）；公开快照改字段级白名单（只留 key/label/assessment/rationale/证据摘录），删掉所有内部 ID 与 asked/answered/evidence/open_issue 数组；token 改随机不可解析 ID + 服务端映射并支持撤销；公开页文案改为「不展示问答原文，摘要可能引用回答要点」。

**P0-4 数字守卫误报「0」与「30」，却让「第 5 问」给数字 5 作证。**
- 证据：`number_is_traceable` 只比归一化数值、不看单位与语境（`number_guard.py:55-60`）；来源是会话全部消息+证据全文（`audit_report.py:107`、`session_message.py:304-332`），含 assistant/agent/system 文本。实测：demo 报告 `unverified_numbers=["0"]`，提示「未验证数字：0。请补充这些数字的来源（对应消息/证据里的实测值）与统计日期」，0 来自兜底摘要「0 个已支撑」；`3fb3ef5c` `unverified_numbers=["30"]`，30 来自建议实验「抽样统计近 30 天对账任务失败日志」；demo 的 5 能通过只因 seq13 消息「第5问作答：12 位财务访谈…」；12/4/2/3.5 有回答出处。生成与读取各算一次（`audit.py:196-205`、`audit_report.py:79-122`），结果可能漂移。
- 影响：用户被要求给结构计数与实验窗口「补来源」，真正无出处的数字只要碰巧等于题号/序号就能洗白；守卫越严格，报告越像坏掉的温度计。
- 改法：数字分「主张性」与「结构性」（计数、序号、题号、日期、实验窗口不审）；source 限定 `sender_kind=human` 的消息 + 已验证证据，排除 agent/system/报告自身；按「数字+单位+上下文窗口」匹配；未验证项记 `{number, where}` 并给来源入口。

**P0-5 「补充来源」是假闭环：写完不重审、不改结论，toast 却说「报告里的数字现在都有来源了」。**
- 证据：`AuditViews.tsx:322-340` 提交后只调 `addEvidence` 与 `hydrateAuditById`，toast 仅凭 `report.unverifiedNumbers.length === 0` 判定；`command_sync.py:99-114` 只插一行 evidence 与一条 system 消息；`audit_report.py:79-122` 的读取重算只更新 `unverified_numbers`/`verification_suggestion`；`add_evidence` 未传 `verification_status`，永久落 `unverified`（`session_message.py:212`）；`evidence` 表无 `audit_id`/`product_version` 列，旧证据照样进新审计（`context_builder.py:241-243`）；`context_builder.py:355` 的「按核验等级排序」与 `VERIFICATION_WEIGHT` 永远只用到权重 1。
- 影响：按代码路径，补一条含未验证数字的证据后徽标会消失、toast 报「都有来源了」，但 `supported_points` 仍为 `[]`、6 个维度结论不变；「有来源的数字」被偷换成「有证据的结论」，是对「闭环」概念的直接误导。
- 改法：补证据后重评受影响维度（至少重判引用该证据的 gap），或把 toast 改为「仅补充数字来源，结论需重新审计」；入口从数字徽标旁扩展到 gap/rationale；`add_evidence` 增 `verification_status`、去重与审计/产品版本域。

## 3. P1（应该修，6 条）

**P1-1 最后一题已答却停在 awaiting_answer，报告仍以 completed 收尾，摘要合计少一维。**
- 证据：demo q6 有 `answer_message_id=7e68eed1f87e41f0afc9b1ec604d9250`、被计入 `answered_question_ids`，但 `assessment=awaiting_answer`（实测 `audit_questions`）；报告 `execution_risk=awaiting_answer`，audit 为 `status=completed,end_reason=completed,question_count=6`；`normalize_assessment` 已禁止模型返回 awaiting_answer（`audit_pure.py:293-295`），该值只能是回答后评估未执行/未落库；`build_dimension_states` 按优先级回退到 awaiting_answer（`audit_pure.py:208-227`）；兜底摘要只统计 supported / gap+needs_clarification / not_discussed（`audit_pure.py:363-374`），6 个维度只合计出 5 个。
- 影响：用户答完最后一题，报告却写「等待回答」，摘要「0 个已支撑、5 个存在缺口或需澄清、0 个未讨论」与 6 个维度对不上。
- 改法：收尾前强制评估已答未评题目；`build_dimension_states` 与兜底摘要把「已答但未评」单列并计入合计；加不变量测试（answered ⇒ assessment ≠ awaiting_answer）。

**P1-2 兜底摘要被标成 `generated_by=model`，前端显示「模型生成」，并因此触发对结构计数的数字重算。**
- 证据：`audit.py:189-190` 模型漏写 summary 时用 `fallback.summary`，`audit.py:221` 却固定 `generated_by="model"`；demo 摘要末句是「本摘要由结构化审计记录生成，未使用模型撰写。」（`audit_pure.py:373`），实测报告 `generated_by=model`，前端按非 fallback 显示「模型生成」（`AuditViews.tsx:196`）；`audit_report.py:93` 只因 `generated_by=="model"` 才重算（注释第 87 行写「兜底报告不参与」），于是把兜底摘要的「0 个已支撑」审成 `unverified_numbers=["0"]`；同时 `supported_points=[]`、`recommended_experiments=[]` 也可能来自 fallback（`audit.py:178-183`），报告实际是模型+兜底的混合体。
- 影响：来源标注与正文自述相反，P0-4 的「0」误报由此触发。
- 改法：按字段记录 `summary_source`/`gaps_source`，兜底字段不参与数字审计；`generated_by` 改 `model|fallback|mixed`，前端对应显示。

**P1-3 证据不去重、不失效、无核验升级路径，「按核验等级排序」是空话。**
- 证据：`add_evidence` 计算 `content_hash=sha256(kind:source_uri:excerpt)`（`session_message.py:216`），但 `ix_evidence_hash` 非唯一（只读 `pragma index_list(evidence)`：unique=0），函数内无查重/upsert（201-235 行直接 insert）；`evidence` 表无 `audit_id`/`product_version`/`superseded_by`，`_list_evidence` 只按 session 取（`context_builder.py:241-243`）；`add_evidence` 默认 `unverified`（`session_message.py:212`），仓储无更新/删除证据函数（仅 add/get/list/list_referenceable/load）；`context_builder.py:352-355` 的权重排序因此在现网只有权重 1。
- 影响：同一材料可重复登记并挤占 50 条上限与上下文预算；产品定义修订后旧证据继续进新审计；无法回答「这条结论基于哪个版本的材料」；user_confirmed / source_checked 无写入路径。
- 改法：`(session_id, content_hash)` 唯一约束 + upsert；增加核验状态更新（user_confirmed 需用户显式确认）；证据绑定 `product_version`/`audit_id` 或加 `superseded_by`，修订产品定义时标旧证据待复核。

**P1-4 RAG 角色加权大半落空，八席检索退化为同一套 56 片。**
- 证据：`retriever.py:61-69` 七席偏好类别为 architecture/security/ux/process/user-research/business/pricing 等；实测 `knowledge_base.json` 56 片只有 4 类：methodologies 22、case_studies 18、frameworks 10、benchmarks 6；仅 `category in preferences` 才乘 1.35（`retriever.py:267-268`）。交集：cto 仅 frameworks、ops 仅 benchmarks、target_user 仅 case_studies（各 1/3），designer 与 interviewer 为 0；art、client_dev、algo、qa 不在偏好表（`enums.py:63-74`）；coach、moderator 3/3。
- 影响：八席里 4 席（art/client_dev/algo/qa）与 designer/interviewer 完全吃不到角色加权，检索层没有「设计/用户/技术」差异，差异只剩 prompt。
- 改法：补 ux/process/user-research/business/pricing/architecture/security 文档，或先把偏好映射到现有 4 类；单测断言每个 `RoleCode` 至少命中 1 个偏好类，且偏好类 ⊆ 索引类。

**P1-5 知识库 10 篇 md 无任何出处，仍被无条件注入审计上下文。**
- 证据：`backend/rag/knowledge/` 10 篇、56 切片；`knowledge_base.json` 元数据仅 `category/heading/source`，无 URL/作者/日期/样本；`grep -rniE 'http|来源|source|参考'` 只命中 `lean_canvas.md:14` 的「收入来源」；`benchmarks/saas_metrics.md:5-7,14` 的「SaaS 行业平均 2-5%」「注册到激活 20-40%」「B2B 平均 15-25%」「月活留存 85-95%」均无出处与日期；`retriever.py:364-378` 只能造 `kb://benchmarks/saas_metrics.md` 伪来源；`context_builder.py:683-689` 对审计任务也检索并拼进证据区，渲染为「背景知识·不可引用」「未标注日期」「未验证」（`context_builder.py:420-439`）；963 报告 `limitations` 却写「未引入外部数据」。
- 影响：「不可引用」只约束 evidence_id，不约束模型把无源基准当行业事实抄进 gap/建议；数字守卫只查会话消息，追不到 kb；用户看到的是没有出处的「行业平均」。
- 改法：每篇 md 加 frontmatter（publisher/url/date/sample/confidence）；删除无出处基准或改成「常见区间（无统一来源）」；审计任务默认不注入 kb，或在报告单列「外部基准（未验证，不作为证据）」；`kb://` 改真实 URL。

**P1-6 素材授权与溯源断裂：在用的 v24 五图无清单，CC BY 图无署名。**
- 证据：`frontend/public/media/v24/` 9 图（1,457,243 字节）无 MANIFEST；根 `MANIFEST.json` 仅 11 项（generated 2026-12-08T23:54:18），不含 v24；commit `838a1f0`（2026-12-10 18:39）新增 v19 清单与 v19/v24 图、bg-a/b/c，未补 v24 清单；v19 清单含 city-bokeh CC BY-SA 2.0、forest-light CC BY-SA 4.0、wet-asphalt CC BY-SA 2.0（author 为原始 HTML），v22 无清单；v24 五张 plate 是五屏实际底图（landing/workbench/audit/report/login），PIL 仅 JFIF、无作者/来源；`doc-letterpress.webp`（CC BY 3.0，VIGNERON）由 `HistoryDrawer.tsx:188` 渲染为缩略图，全站 `grep VIGNERON|wikimedia|CC BY|署名|素材来源|版权` 只命中 `PLACEHOLDER.md`；v19 13 文件（2.87MB）未被引用却随 `public/` 可下载。
- 影响：在用素材无法自证授权与来源，AI 图连生成记录都没有；CC BY 3.0 使用未署名、CC BY-SA 素材公开可下载，存在合规瑕疵。
- 改法：补 v24 清单（模型/prompt/日期/许可）并入根清单；应用加「素材与授权」页署名；v19/v22 与未引用素材移出 `frontend/public`；CI 校验 `/media/` 引用 ⊆ MANIFEST 且每条有 license/author/source。

## 4. P2（锦上添花，3 条）

**P2-1 5.76MB 素材中 4.78MB（83%）未被代码引用，仍随 `frontend/public` 全量暴露。**
- 证据：实测总 5,760,899 字节、被引用 978,036 字节（v24 五图 + 根四图）；未引用 4,782,863 字节，其中 v19 14 文件 2.87MB、v22 5 文件 0.59MB、v24 的 `bg-a/b/c` 0.76MB、根未引用项 0.54MB。`frontend/public` 是静态全量公开目录，死资产既增部署体积，又扩大授权暴露面（v19 CC BY-SA 文件仍可下载）。
- 改法：按引用清单裁剪，只保留在用的 9 个文件；加 `check-media-refs` 脚本（未引用、缺清单、缺 license 直接 fail）。

**P2-2 导出 Markdown/JSON 带完整内部 ID 与 openIssueIds，与公开链接同源泄漏。**
- 证据：`reportExport.ts:67-68` 在 Markdown 表写完整「审计 ID / 会话 ID」；JSON 写 `id`/`sessionId`（132-133 行）与 `openIssueIds`（149 行）；分享导出文件即带出 32 位 hex。
- 改法：导出只留短码、日期、版本；JSON 去掉内部 ID 数组；导出前统一过一遍 `strip_internal_ids`。

**P2-3 RAG 索引构建与检索失败均为静默降级，无健康信号。**
- 证据：启动时 `build_if_stale` 失败只 `logger.exception`（`main.py:86-94`）；索引加载失败只告警并返回空（`retriever.py:135-136`）；`_knowledge_units` 捕获异常后按无命中返回 `[]`（`context_builder.py:427-429`）；`/health` 不暴露知识库切片数，报告也不显示「本次未检索到背景知识」。
- 改法：`/health` 增加 `knowledge_chunks`/`knowledge_index_mtime`，审计快照记录 `kb_hits` 数量；检索失败时在 bundle notes/warnings 留痕并显示在报告脚注。

## 5. 用户想不到的 bug / 边界（4 条）

1. **证据在库，却因上下文预算被裁而「引用越权」，`supported` 被静默降级。** 预算不足时证据与对话都可被丢弃，低分证据最先被裁（`context_builder.py:610-638`）；`bundle.evidence_refs` 只收保留 unit（`context_builder.py:742-751`）；模型若引用了被裁证据，`normalize_assessment` 把它算进 `dropped` 并因 `not kept` 把 supported 降为 needs_clarification（`audit_pure.py:286-300`），warning 只进审计内部（`audit.py:537-543`），报告页不展示。现在因 evidence 恒为 0 尚未触发，证据链一修好就会撞上：证据越多、预算越紧，正确引用越容易被判越权。
2. **内部 ID 清洗只覆盖消息，清理脚本只扫消息，dry-run 还返回 0 命中，制造「已清理」假象。** `strip_internal_ids` 唯一调用点在消息落库（`session_message.py:105`）；`scripts/assets/clean_message_ids.py` 只统计 `messages.content`（干跑 145 条命中 0）；但 963 的 `audit_questions.question_text/rationale` 有 3 处 32 位 hex、报告 summary 3 处、gaps 5 处，公开页与导出各再显示一次。用户看到 hex，运维跑清理脚本得到 0，问题被「验证为不存在」。
3. **报告数字可以自证：来源池包含模型自己写过的消息。** `load_reference_texts` 取会话全部消息、不限 sender/stage（`session_message.py:314-320`），`audit_report.py:107` 拼成 source；实测 demo seq16 是 agent 的「审计已完成，共 6 个问题。」总结消息，本身就包含「共 6 个问题」与全部 gap 文本。模型在讨论/总结里说过的数字，报告再写一遍就自动「可追溯」；同时 evidence 全文并入 source，证据里出现的任意同值数字都会为报告里的数字作证，与语义、单位无关（`number_guard.py:55-60`）。
4. **`audit` 收尾、回答落库、单题评估三步没有事务边界，导致「已答未评 + completed + 摘要合计 5/6」。** 实测 demo q6 的 `answer_message_id` 已存在且计入 answered，评估却停在 awaiting_answer，审计以 `completed` 结束（`build_dimension_states` 见 `audit_pure.py:208-227`）；兜底摘要的计数公式把 awaiting_answer 排除在外（`audit_pure.py:363-374`），6 个维度只报 5 个。用户以为系统漏收回答，排查者却看到「已回答」标记。

## 6. 优化空间（4 条）

1. **把「引用」做成产品一等公民，而不是只在数字上做存在性检查。** 现在整条链路只对数字跑 `number_guard`，结论、缺口、建议都没有引用模型；应让每条 gap/supported 带 `refs`，报告里的引用 chip 可跳到原消息或证据卡，证据面板能反查「哪条证据支撑了哪条结论」。这是「提前审」相对聊天记录的核心差异点，也是目前唯一完全缺失的部分。
2. **把证据采集前置到审计问答，而不是报告后补来源。** 审计官每问一题时同时问「判断依据/数字来源」，回答旁提供「登记为证据」（摘录 + 来源 + 日期），按 `user_statement`/`document`/`data` 区分并给 `user_confirmed`/`source_checked`；回答消息即候选证据，评估时直接进 `evidence_refs`，不再等报告出来在数字徽标旁补。
3. **让知识库从「手写模板」变成「有出处的基准」，或者不要注入审计。** 当前 10 篇 md、56 片、无 provenance、角色加权 7 席中 2 席全空、4 席不在表；先补 frontmatter 来源与日期、删掉无出处的百分比基准，再把 kb 定位成「带出处的行业基准」单列在报告里；审计任务默认不注入，避免与「未引入外部数据」自相矛盾。
4. **素材发布与 RAG 可观测性一起纳入 CI。** 素材侧只发布被引用文件（可省约 4.7MB、消除 CC BY-SA 死文件暴露）、v24 生成记录入 MANIFEST、加署名页与 `check-media-refs`；知识库侧把 `knowledge_chunks`、命中数、角色偏好覆盖率纳入 `/health` 与测试，避免检索/索引失败无声无息。

## 7. 最狠的一条判断

**「提前审」把「带证据」印在每一页，但证据链从头到尾是断的：证据表 4 个库 0 行、4 份报告 0 条 supported、16 个问题 0 条证据引用、报告里 0 个可点回的引用。现在真正跑通的只有两件事——把没有证据的结论排成六维报告的版式，以及在公开链接里把内部 32 位 ID 和访谈原话一起送出去。别急着修文案和版式：先让一条用户回答走完「登记为证据 → 被结论引用 → 报告里可点击 → 补证据后结论重评」。这条线不通，六维报告越精致，越像给无证据的判断盖章。**
