# 06 算法组评审：审计出题、六维判定与结项报告的可信度

评审范围：`backend/workflows/audit{,_pure,_apply,_support,_prompts}.py`、`backend/services/{context_builder,evidence_guard,control_intents,command_outcome,command_sync}.py`、`backend/repositories/{run_claim,audit_report,audit_scoring}.py`、`backend/domain/{state_machine,contracts/*}.py`、`backend/core/{role_prompts,llm_client}.py`、`frontend/{lib,components/audit}/*`、原型 `design-audit/prototype/v21-04-report.png`。
只读评审，未改动业务代码。全部结论附 file:line。评审口径是「这份报告能不能被当真」，不是代码风格。

---

## 1 现状

### 1.1 审计怎么出题

| 项 | 事实 | 证据 |
| --- | --- | --- |
| 目标题量 | 6 问，语义是「六维各至少一问」 | `constants.py:110-111` |
| 硬上限 | 12 问，第 12 问的作答被接收后必收尾 | `constants.py:112`、`audit_pure.py:263` |
| 建议下限 | 报告至少 3 个已答问题 | `constants.py:113`（**无任何逻辑执行**，见 P0-3） |
| 第 1 问维度 | 状态表为空 → `AUDIT_DIMENSIONS[0]`＝问题真实性 | `audit.py:346` |
| 第 N 问维度 | 后端按固定序轮转，先补「未讨论」再补「有缺口」 | `audit_pure.py:232-248` |
| 何时收尾 | `ordinal>=12` 或「六维都有结论」或 `question_count>=6` | `audit_pure.py:251-267` |
| 收尾判据的输入 | **把当前问按 supported 预演之后的状态** | `audit.py:494-495` |
| 问题正文 | 模型 `draft.next_question.question_text`，维度标签由后端写死 | `audit.py:563-569`、`audit.py:661-680` |
| 用户提前结束 | 直接 active→closing，`end_reason` 记 completed | `control_intents.py:236-241` |

实际行为：`_preview_states(..., assessment=Assessment.supported)`（`audit.py:494`）把当前维度直接当成「已支撑」，于是每作答一次计划就前移一维；正常路径正好 6 问、6 维各一问，第 6 问一进来 `question_count>=6` 立刻收尾（`audit_pure.py:267`）。「六维都有结论即收尾」分支（`audit_pure.py:265`）与 12 问硬上限在正常路径上都不可达，`gap` 维度没有第二次追问机会。

### 1.2 六维怎么判定

- 取值六态：`not_discussed` / `awaiting_answer` / `needs_clarification` / `supported` / `gap` / `not_applicable`（`enums.py:156-162`）。`AuditQuestion.assessment` 默认 `awaiting_answer`（`models_product.py:457`），`DimensionState.assessment` 默认 `not_discussed`（`models_product.py:435`）。
- 没有 Assessment 级别的状态机，只有一次模型判断 + 三道收敛（`audit_pure.py:270-302`）：①证据只能取上下文里现存 id，越权丢弃并记 warning；②`not_discussed`/`awaiting_answer` 被强制改为 `needs_clarification`；③`supported` 必须同时有非空 rationale 与至少一条有效证据，否则降级 `needs_clarification`。
- 维度状态是「问题行的折叠」：按 `_DIMENSION_PRIORITY`（supported 40 > gap 30 > needs_clarification 20 > not_applicable 10 > awaiting_answer 5 > not_discussed 0）取最高分那条，同分取 ordinal 更大的（`audit_pure.py:45-52`、`audit_pure.py:197-213`）。
- 判定门槛只有一句自然语言：「只有回答给出了具体理由且引用了上下文里真实存在的证据时才可判 supported」（`audit_prompts.py:70-71`）。六维本身没有任何判据：`AUDIT_PROMPT` 只列维度名（`role_prompts.py:368-391`），出题指令也只给维度名（`audit_prompts.py:42-43`、`audit_prompts.py:63-66`）。结论由 temperature=0.3、无 seed 的单次采样决定（`llm_client.py:361`、`llm_client.py:477`）。

### 1.3 证据怎么关联

- 评估 `evidence_refs` 的允许集合＝上下文 evidence 段里被预算保留下来的 unit（`audit.py:537-543` 传入 `bundle.evidence_refs`；生产于 `context_builder.py:751`、`:762`，超预算整段丢弃见 `context_builder.py:713-715`）。
- 用户当轮回答的文本不是 evidence 行，进不了允许集合，所以「答得再具体」也升不到 `supported`，必须先 `add_evidence`。
- 维度状态只继承 `evidence_refs`（`audit_pure.py:222-228`）；`DimensionState.open_issue_ids` 声明了却从不赋值（`models_product.py:438`），前端「待补项」恒为 0（`DimensionRail.tsx:79-81`、`reportExport.ts:44-48`）。
- 报告只在数字层做追溯：`number_guard.audit_report_texts` 标出在消息/证据原文里找不到的数字（`audit.py:193-205`、来源取法 `audit_support.py:201-215`）。原型同样不带引用编号，`判据` 列只有叙述，18%/40%/12 位用户都没有来源指向（`v21-04-report.png`）。

### 1.4 报告怎么生成：模型为主，模板兜底

| 路径 | 触发条件 | 证据 |
| --- | --- | --- |
| 模型 | 有 ≥1 个已答或已评估维度，且 `allow_model` | `audit.py:237-249` |
| 确定性兜底 | 无任何结构化评估，或模型两次输出都不合协议 | `audit.py:241-249`、`audit.py:271-277` |
| 人工更正重建 | `correct_audit_assessment` 后从 states 重拼报告 | `command_sync.py:404-462` |

模型稿要与结构化记录对齐（`audit.py:160-222`）：没有任何 `supported` 维度时丢弃模型给的 supported_points（`:172-176`）；但 `gaps = 模型的 unresolved_gaps or fallback.unresolved_gaps`（`:179`）是**二选一、不合并**——模型只要写了一条缺口，兜底里「X：本次审计未覆盖」就整批消失，`experiments` 同理（`:180-183`）。反倒是人工更正路径写对了：「未讨论 → 本次审计未覆盖」（`command_sync.py:459-460`）。前端会显示「模型生成／规则兜底生成」（`AuditViews.tsx:186`）。

---

## 2 评分

| 维度 | 分数 | 依据 |
| --- | --- | --- |
| 结论可信度 | **38** | 六维结论＝6 次单轮模型采样，判据只有一句话，无 rubric、无 seed、无复核；报告正文会丢掉「未覆盖」项；1 个回答也能出模型报告（`audit.py:237-249`）。 |
| 出题质量 | **45** | 计划确定性好，不会 6 问全问同一维（`audit_pure.py:232-248`）；但一维只有一问、`gap` 不可追补、正文是否切题无人校验（`audit.py:661-680`）。 |
| 状态机严谨性 | **62** | `AuditStatus` 迁移表完备且终态不可出（`state_machine.py:233-258`），写入有 audit_version＋lease_epoch 双守卫（`audit_apply.py:146-173`、`command_outcome.py:118-121`）；扣分在 Assessment 不是状态机（折叠取最高分 `audit_pure.py:197-213`）、收尾用乐观预演（`audit.py:494`）、`recover_expired_leases` 无谓词覆盖（`run_claim.py:258-274`）。 |
| 可解释性 | **68** | 有逐维 rationale、生成方式标注、未验证数字徽标、导出含六维表与局限（`AuditViews.tsx:186`、`reportExport.ts:40-51`）；但没有 question/answer/evidence 级溯源，原型判据列也没有引用。 |

---

## 3 问题清单

格式：`问题`｜`证据(file:line)`｜`为什么错`｜`改成什么`

### P0

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 六维没有判据，结论＝单次模型打分 | `audit_prompts.py:70-71`、`role_prompts.py:368-391`、`llm_client.py:361` | 「问题真实」与「方案有效」的区别、supported 的最低证据强度全由模型自由裁量；temperature=0.3 无 seed，同一份回答两次评估可以不同，而报告以确定语气呈现 | 每维写 2–3 条可判定判据＋supported 最低证据条件，塞进 `_answer_instruction`；判定温度设 0，关键维跑两次取一致，不一致落 needs_clarification |
| 「未讨论」在模型报告里被抹掉 | `audit.py:179`、`audit_pure.py:343-352`、`command_sync.py:459-460` | `gaps` 是 or 不是并集：模型随便写一条缺口，就把「本次审计未覆盖」整批替换；只读结论段的读者会把「没问过」读成「没问题」 | 改为 `fallback.unresolved_gaps ∪ 模型 gaps` 去重合并；not_discussed 维度强制补「未覆盖」一条，复用 `command_sync.py:447-462` 的拼装 |
| 「至少 3 个已答问题」是死常量 | `constants.py:110-113`、`audit.py:237-249`、`audit_pure.py:260-261` | 注释与 docstring 都写「报告至少需要 3 个已答问题才有判定基础」，代码只在 0 个已答时兜底；答 1 问即可产出模型报告 | `_generate_report` 加 `answered_count < AUDIT_MIN_ANSWERED_FOR_REPORT → allow_model=False`，报告头写出「覆盖 N/6」 |
| 收尾按题数不按覆盖度 | `audit_pure.py:251-267`、`audit.py:494-496` | 第 6 问一进来就收尾，`gap`/`needs_clarification` 维度再没有追问机会；「六维都有结论」分支实际不可达 | 收尾改成「无 not_discussed 维度 AND 题数≥6」；或题数预算按「6 维×最多 2 问」提到 12，允许对 gap 追一问 |
| 结束原因恒为「正常结束」 | `control_intents.py:236-241`、`auditViewLabels.ts:40-46` | 第 2 问点结束也记 `completed`，页头与报告元信息都显示「正常结束」，不完整报告被盖上完整戳 | 中途结束记 `EndReason.user_ended`，报告加 `coverage: n/6` 与 `complete: false` |

### P1

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 六维名不副实 | `constants.py:114-121`、`PRD:1583-1591` | PRD 写「问题有效性／商业可行性」，代码标签是「问题真实性／商业闭环」，key 叫 `problem_validity` 而 label 写「真实性」：一维两义，出题人无法判断该问「命题真假」还是「值不值得做」 | 统一名字与定义，label 与 PRD 对齐，key 与 label 语义一致 |
| 出题正文不受维度约束 | `audit.py:661-680`、`audit_prompts.py:63-66` | 维度标签由后端写死，正文由模型自由生成，只靠一句「不要改用其他维度」；跑题不会被发现，六维覆盖只在标签层面成立 | 出题后加一次轻量维度一致性校验（分类或关键词命中），不一致重出一次 |
| 同一回答的结论随 token 预算漂移 | `audit.py:537-543`、`context_builder.py:713-715`、`context_builder.py:751` | 证据允许集来自被预算保留的 evidence 段：证据多时能判 supported，预算裁掉就降级 needs_clarification，结论取决于上下文长度 | 允许集改为「会话内全部证据 id」，裁剪只影响提示词、不影响判定资格 |
| 采样不确定＋租约回收带来二次评估 | `llm_client.py:361`、`run_claim.py:258-274`、`audit_apply.py:170-172` | 无 seed；`recover_expired_leases` 的 UPDATE 没有 status/epoch 谓词、不校验 rowcount，可把刚续约的存活 Run 打成 interrupted 并重排队，同一份回答被评估两次，先提交者胜，另一份结论无痕消失且重复计费 | recover 加 `status='running' AND lease_epoch=:expected AND lease_expires_at<now` 并校验 rowcount；提交链路按 run 幂等 |
| supported 一旦成立不可翻案 | `audit_pure.py:45-52`、`audit_pure.py:197-213` | 优先级把 supported 设成最高，后出现的反对证据无法覆盖；折叠语义是「最乐观」而非「最新／最全」 | 改为取最新一次评估；或 supported 需二次确认，出现冲突证据时落 needs_clarification |
| 守卫放弃写入，但消息已落库 | `command_outcome.py:165-179`、`command_outcome.py:260`、`audit_apply.py:168-172` | 消息与事件在 `outcome.apply(db)` 之前写入，`apply` 失败是静默 return：用户看到「下一问」消息，审计里没有对应问题行，作答会绑回旧问题 | `apply` 返回是否写入，失败时整笔回滚并回一条系统提示 |
| 报告不可逐条回溯 | `models_product.py:462-481`、`audit_pure.py:222-228`、`reportExport.ts:40-51` | 报告只有 rationale 一句话，不带 question_id／answer_message_id／evidence_refs；`open_issue_ids` 恒空，导出也没有「来源」列，结论无法点回原话 | `AuditReport` 加 `citations[{dimension,question_id,answer_message_id,evidence_refs}]`，导出加来源列 |

### P2

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 「六维覆盖」三处口径不同 | `audit_pure.py:243-246`、`auditViewProgress.ts:52-54`、`audit_pure.py:267` | 后端把 needs_clarification 当「还要问」，前端把 not_applicable 算「已覆盖」且 needs_clarification 不算，收尾只看题数：三个数字讲三个故事 | 由后端下发 `coverage` 单一真源，前端只渲染 |
| not_applicable 被算进「未讨论」 | `AuditViews.tsx:134-137` | `notDiscussedCount = 六维长度 - supported - gap - pending`，把「不适用」并入未讨论，四个计数之和与六维表对不上 | 单列 notApplicable 计数 |
| 人工更正覆盖模型结论 | `command_sync.py:447-462` | 改一个维度就把 supported_points 全量替换成「维度：理由」模板句，人工修订反而降低信息量 | 只替换受影响维度那一条，其余保留原结论 |
| 前端上限 18／后端 12 | `auditViewLabels.ts:11`、`constants.py:112` | 页头写「上限 18 问」，后端第 12 问必收尾，用户预期错位 | 由后端常量生成，禁止手写字面量 |
| 未知评估值静默变「未讨论」 | `audit_pure.py:146-156` | `_assessment_value` 把未知值降为 not_discussed，与「真的没问过」不可区分，脏数据被洗成正常状态 | 保留原值并打 degraded 标，报告显式提示 |

---

## 4 可信度最小改造（按投入产出排序）

1. 接上 `AUDIT_MIN_ANSWERED_FOR_REPORT`：不足 3 个已答只允许兜底报告，并在报告头写「覆盖 N/6」——半天，直接堵住「1 问出全报告」。
2. `gaps` 改成并集：`fallback.unresolved_gaps ∪ 模型 gaps`，not_discussed 维度强制补「本次审计未覆盖」——一天，代码已存在于 `command_sync.py:447-462`，照抄即可。
3. 判定温度设 0，`supported` 连续两次一致才成立，不一致落 `needs_clarification`——一天，把结论从「一次抽样」变成「可复现」。
4. 六维补 rubric：每维 2–3 条判据＋最低证据条件进提示词，并要求输出命中的 `criteria` 字段——三天，让六维名与实测语义对齐。
5. 收尾改覆盖优先：未覆盖维度仍在时只在 `ordinal>=12` 收尾，并把题数预算提到 12 以允许 `gap` 追一问——三到五天。
6. 报告加 `citations` 数组：每条结论带 question/answer/evidence 引用，前端与导出可点回原话——五天，补上可信度链条的最后一环。

---

## 5 结论

这份报告目前只能当「一次有结构的访谈纪要」用，不能当「可复现的评审结论」：六维判定是不可复现的单次模型打分，而报告的外观（六维表、缺口、生成方式、数字标注）比它背后的证据强度高出一档。
