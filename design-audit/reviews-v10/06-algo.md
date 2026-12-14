# 06 · 算法组评审：审计出题、覆盖判定与收尾

## 1. 四维评分（0-100）

| 维度 | 分 | 判据 |
| --- | --- | --- |
| 出题质量 | 62 | 六维枚举存在、强制按优先级轮转，但提示词只写"尽量覆盖"，无维度定义、无判据、无正反例；重问无上限。 |
| 结论可复现性 | 38 | `temperature=0.2` 硬编码且无 `seed`；报告不落 `model/prompt_version/temperature`，同一输入两次跑必有差异且事后无法归因。 |
| 状态机正确性 | 78 | `AuditStatus` 转移与乐观并发守卫严格（`_guarded_audit` 校验 `base_audit_version`），但收尾判定发生在真实结论之前，`end_reason` 语义被题数污染。 |
| 可解释性 | 55 | 问题行存 `rationale/evidence_refs`，但 `evidence_refs` 只校验"是已知消息 ID"，不校验与结论语义相关；报告层无逐维回溯链。 |

## 2. 当前实现：怎么出题、怎么判「已覆盖」、怎么结束

**出题**：`backend/workflows/audit_pure.py:232-248 plan_next_dimension` 依次扫 `not_discussed`（240-243）、再扫 `gap/needs_clarification`（244-247），返回首个命中维度；`backend/workflows/audit.py:345-346` 拿到后取 `or AUDIT_DIMENSIONS[0]` 兜底。问题文本取模型 `draft.next_question.question_text`（`audit.py:563-577`）。

**判「已覆盖」**：`audit_pure.py:177-229 build_dimension_states` 按 `ordinal` 排序、同维取"信息量最高"的结论（`_DIMENSION_PRIORITY` 45-52，supported 40 > gap 30 > needs_clarification 20 > not_applicable 10 > awaiting_answer 5 > not_discussed 0，同分取后者）。归一化在 `audit_pure.py:270-302 normalize_assessment`：supported 必须有 `rationale` + 有效 `evidence`，否则降级 needs_clarification。**只有 supported 计为覆盖**，`gap` 仍算未覆盖。

**判结束**：`audit_pure.py:251-267 should_close` 三条并行：`ordinal >= AUDIT_QUESTION_HARD_LIMIT(12)`（263）、`plan_next_dimension(states) is None`（265）、`question_count >= AUDIT_QUESTION_TARGET(6)`（267）。常量在 `backend/domain/contracts/constants.py:124-126`（TARGET 6 / HARD_LIMIT 12 / MIN_ANSWERED_FOR_REPORT 3）。

关键缺陷链：`audit.py:493-496` 在**拿到模型结论之前**用 `_preview_states(..., assessment=Assessment.supported)` 预演一次 `should_close`，命中即收尾（550-560 出报告）；真实 `assessment` 到 `audit.py:514` 才产出。同时 `backend/workflows/audit_apply.py:361` 把 `question_count` 写成 `max(question_count, row.ordinal)`——记的是"问到第几题"，不是"答了几题"。于是第 6 题一提交，`question_count>=6` 立刻成立，收尾。而 `AuditRow`（`backend/repositories/database_schema.py:259-283`）没有 `answered_count` 列，`AUDIT_MIN_ANSWERED_FOR_REPORT=3` 在审计链路上根本没有被读取（`audit.py:748-816 _report` 无该校验），该常量只在 `backend/services/control_intents.py:277-280` 出现，且注释误称其为"已答题目数"。

## 3. 问题清单

### P0

1. `backend/workflows/audit.py:493-496` —— 收尾用"预演为 supported"判定，真实结论尚未产出。后果：第 6 题即锁死收尾，报告可建立在 1 个有效回答上。改法：删除 `_preview_states(assessment=supported)` 预演，先 `_complete_json` + `normalize_assessment` 落库，再由落库后的 `build_dimension_states` 调 `should_close`。

2. `backend/workflows/audit_apply.py:361` —— `question_count = max(question_count, row.ordinal)` 把"已问"记成"已答"。后果：`should_close` 的题数门槛（`audit_pure.py:267`）失真，`MIN_ANSWERED_FOR_REPORT` 形同虚设。改法：新增 `AuditRow.answered_count` 列，仅在 `record_assessment` 成功且 `assessment != awaiting_answer` 时自增，`should_close` 改读该列。

3. `backend/workflows/audit_pure.py:330-388 build_fallback_report` —— 只处理 `supported`、`gap/needs_clarification`、`not_discussed`，`not_applicable` 与 `awaiting_answer` 两边都不落。后果：fallback 报告六维不闭合、summary 计数与维度表对不上，"未讨论"与"没问题"在同一份报告里被抹平。改法：按 `AUDIT_DIMENSIONS` 全量遍历，未命中分支显式写入 `not_discussed` 并附 `missing_dimensions` 列表。

4. `backend/workflows/audit.py:174-179 _apply_report_draft` —— 仅在"无任何 supported 维"时丢弃模型 `supported_points`，`gaps = 模型 gaps or fallback` 无逐维完整性校验。后果：模型可整维缺失或凭空补齐，报告无告警。改法：以 `build_dimension_states` 的六维集合为契约，逐维比对取并集，缺失维强制取 fallback 值并写 `warnings`。

5. `backend/workflows/audit_support.py:358-376 _complete_json` —— `temperature=0.2` 硬编码，无 `seed`、无 `top_p`；`AuditReport`（`backend/domain/contracts/models_product.py:462-481`）无 `model/prompt_version/temperature/seed` 字段。后果：同一输入结论不可复现，且报告无法回溯到生成参数。改法：`_complete_json` 增加 `seed` 入参，`AuditReport` 增 `report_meta` 字段并回填 `PROMPT_VERSION`（`backend/core/role_prompts.py:36`）。

6. `backend/services/control_intents.py:442` —— `reconcile_control_intents` 补偿路径硬编码 `end_reason=completed`，覆盖 239 行按题数算出的诚实值。后果：`user_ended` 与 `completed` 不可区分，收尾质量指标被系统性污染。改法：补偿路径复用 `end_reason_for_question_count`，并把该函数改名为 `end_reason_for_answered_count` 且接真实已答数。

### P1

7. `backend/workflows/audit.py:345-346` —— `plan_next_dimension(states) or AUDIT_DIMENSIONS[0]`，把"无待问维度"回落成"重问第一维"。后果：`problem_validity` 可被反复问、其余维度被挤出额度。改法：`plan_next_dimension` 返回 None 时置 `end_reason=completed` 并走收尾，不回落。

8. `backend/workflows/audit_pure.py:244-247` —— `gap/needs_clarification` 循环重问无同维重试上限。后果：单维可吃掉 12 题全部额度，六维只覆盖两维。改法：新增 `MAX_RETRY_PER_DIMENSION = 2`，按 `dimension` 计数超限即跳过。

9. `backend/workflows/audit_pure.py:146-156 _assessment_value` —— 未知/`None` 静默降级为 `not_discussed`。后果：解析失败被记成"用户没讨论"，与"确实没问题"混同。改法：未知值抛 `AppError` 或落 `assessment_parse_error`，不得归入 `not_discussed`。

10. `backend/workflows/audit_pure.py:270-302 normalize_assessment` —— `not_applicable` 无 `rationale`/`evidence` 要求。后果：模型一句"不适用"即可跳过维度，六维可被合法跳过。改法：`not_applicable` 与 `supported` 同级，强制 `rationale` + `evidence_refs` 非空。

11. `backend/workflows/audit.py:563-577` —— 下一题文本只取 `draft.next_question`，与 `dimension=str(next_dimension)` 不做一致性校验。后果：维度标签与实际问题错位，`audit_questions.dimension` 失真。改法：校验 `draft.question.dimension == next_dimension`，不符则丢弃模型文本并按维度重生成。

12. `backend/core/role_prompts.py:379` —— 审计提示仅"六维尽量覆盖"，无维度定义、无覆盖判据、无正反例。后果：出题质量完全依赖模型自由发挥，六维深度不均。改法：注入 `AUDIT_DIMENSIONS` 定义表 + 每维必答要点，并要求 `dimension` 只能取枚举值。

### P2

13. `backend/repositories/database_schema.py:280,305` —— `question_count <= 18` / `ordinal <= 18` 与常量 `HARD_LIMIT=12` 不一致。后果：DB 可容纳超出硬上限的行，常量调整后约束不跟随。改法：约束值改由 `AUDIT_QUESTION_HARD_LIMIT` 插值生成。

14. `backend/services/command_sync.py:450-474` —— 人工更正路径复制了一份 fallback 报告映射，同样漏 `not_applicable`。后果：同一缺陷双份实现，修一处漏一处。改法：抽 `build_fallback_report` 为唯一入口，command_sync 只做 `human_revised=True` 覆盖。

15. `backend/services/reducer.py` —— 全文无 `audit` 归并，维度状态在读取时由 `build_dimension_states` 重算并整列覆盖缓存。后果：投影与事件流可能不一致，事件重放不保证同一结果。改法：为 `audit.*` 事件增加 reducer 分支，使 `dimension_states_json` 成为可重放投影。

## 4. 改进方案（字段/函数级）

**方案一 · 把结束门槛从"数题"改成"数维"**：`audit_pure.py:251-267` 改签名为 `should_close(ordinal, answered_count, states)`；新增常量 `AUDIT_MIN_DIMENSIONS_RESOLVED = 4`；条件改为 `(answered_count >= AUDIT_MIN_ANSWERED_FOR_REPORT and resolved_dimensions >= AUDIT_MIN_DIMENSIONS_RESOLVED) or ordinal >= AUDIT_QUESTION_HARD_LIMIT`。配套 `AuditRow` 增 `answered_count` 列（默认 0），`audit_apply.py:361` 改为逐题自增，`tests/test_audit_workflow.py:432-460` 同步改断言。

**方案二 · 收尾判定后移到结论落地之后**：删除 `audit.py:493-496` 的 `_preview_states(assessment=Assessment.supported)`；改为 `draft = _complete_json(...)` → `assessment = normalize_assessment(...)` → `record_assessment(...)` → `states = build_dimension_states(rows)` → `if should_close(...)`。`_preview_states`（629-658）整函数删除，避免"预告"与"实录"两套口径。

**方案三 · 让结论可复现可归因**：`audit_support.py:358-376` 增 `seed: int | None`，透传至 `chat/completions`；`AuditReport` 增 `report_meta: dict`（`model`、`prompt_version`、`temperature`、`seed`、`generated_at`）；`AuditRow` 增 `report_meta_json` 列；`render_report_message`（`audit_pure.py:391-410`）在报告尾注输出该元数据；`PROMPT_VERSION` 从 `core/role_prompts.py:36` 上提到 `domain/contracts/constants.py`，使审计与产品共用同一版本源。

## 5. 最狠的判断

这套审计的「覆盖」是标签覆盖（维度字符串被轮到过就算问过），「结束」是数题结束（第 6 题一提交即收尾，`MIN_ANSWERED_FOR_REPORT=3` 在链路上从未被读取），「结论」是单次 0.2 温度采样且无 seed、无 prompt 版本留痕——三者叠加后，系统可以合法地产出一份跳过 3 个维度、仅基于 1 个有效回答、且无法复现或归因的「审计结论」，而 UI 会把它当成六维已覆盖的正式判定呈现给用户。
