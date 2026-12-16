# 算法组 · 提前审 v11 评审（编排 / 出题策略 / 报告合成）

## 一句话结论与评分

- 总分 **44 / 100**：编排状态机 60、出题策略 38、六维覆盖与证据链 34、报告合成 46、可复现与可观测 40。
- 一句话：这套审计能「正常走完」，但用户一点提前结束，系统就取消正在进行的评估并把它从报告里抹掉；更根本的是审计期间没有任何证据写入入口，六维结论在结构上不可能成立。
- 实测基线：`cd backend && PYTHONPATH=. python -m pytest tests -q -k "audit or control or brainstorm"` → 161 passed（exit 0），下列问题全部在绿灯下存在。
- 数据核对（只读）：`audits` 12 行、`audit_report_revisions` 4 份、`evidence` 0 行；4 份报告 end_reason 全为 completed，其中 3 份含 awaiting_answer 维度。
- 覆盖缺口：测试里没有「评估进行中点结束审计」的端到端用例，`end_audit` 只被状态机与 end_reason 单测覆盖，因此 P0-1/P0-2 不可能被现有 161 条测试拦住。

## P0（6 条）

1. **提前结束会取消正在评估的回答，用户已答的题永久丢失。** `services/control_intents.py:249-251` 只要有 active_run 就 `_request_cancel(...)`，连正在评估刚提交回答的 answer_audit Run 一起取消；`services/command_outcome.py:134-137` 把已成功的结果按 cancelled 丢弃；`workflows/audit_apply.py:302` 的 `_guarded_audit(expected=(active,))` 让迟到的 apply 静默返回。DB 只读证据：主演示 audit `bbaa46b5aa254b0c91476ee5213d649a` 的 Q6 answer run `5cbd828e8e8042738e5dabbe85ac669f` 17:27:43Z 启动 → 17:28:03Z 收到 `audit.updated{"status":"cancelled"}` → 17:29:04Z run.cancelled，无任何 assessment；Q6 仍保留 `answer_message_id`、assessment=`awaiting_answer`，报告该维也是 `awaiting_answer`。`e9af3276...`（Q2）、`3fb3ef5c...`（Q1）同构。影响：用户答了、系统说没答，`services/loop_commands.py:478-479` 又禁止重答，`retry_run` 拒绝 cancelled，用户无路可走。建议：结束审计不取消在途评估，置 closing 后等该 Run 落库；等不到就把该题标 `answered_not_assessed` 并在报告中显式说明。

2. **结束原因按「已提交回答数」而不是「已评估数」判定，8bb450b 的修复仍有洞。** `services/control_intents.py:235-248` 的 answered_count 用 `answer_message_id` 计数，会把刚提交、评估仍在跑的那题算进去：已答 2 题、第 3 题在途时点结束 → `end_reason=completed`，报告却只有 2 维有结论。建议统一为「assessment 不在 awaiting_answer/not_discussed」的计数，并与 `_generate_report` 的 answered 定义共用一处。

3. **审计期间没有任何证据写入入口，六维结论结构上不可能为 supported。** `backend/data/local_ui_review.db` 的 `evidence` 表 0 行；后端只有 `api/v2/evidence.py:34,39` 的 GET，没有创建接口，唯一写入是通用命令 `add_evidence`（`services/command_sync.py:99-113`），前端唯一入口是报告页「补充来源」表单（`frontend/components/audit/AuditViews.tsx:317-324`）。因此 `services/context_builder.py:648-790` 的 `evidence_refs` 恒空，`workflows/audit_pure.py:286-302` 的 `allowed` 恒空，任何 supported 都被降级。主演示报告 `supported_points=[]`、六维无一条 supported，是这条结构性结果，不是模型发挥不好。建议：审计页每题给出「来源/引用」入口，否则「可举证的六维审计」在数据结构上不成立。

4. **报告 summary 计数自相矛盾：6 个维度 ≠ 0+5+0。** 主演示 revision v8 的 summary：「本轮审计共提出 6 个问题，覆盖 6 个维度：0 个已支撑、5 个存在缺口或需澄清、0 个未讨论。」（`workflows/audit_pure.py:363-374`）。根因：`awaiting_answer` 不进 supported/gap/undiscussed 任何桶，「覆盖维度数」却按六维总数算；第 6 维明明未被评估，仍被计入已覆盖。建议 summary 打印四类计数（supported / gap / needs_clarification / 未评估）且 total 等于各类之和。

5. **兜底文案里的确定性数字被数字守卫当成模型幻觉。** `workflows/audit.py:196-199` 把 `[*supported, *gaps, *experiments, limitations, summary]` 送 `number_guard.audit_report_texts`，source_text 只有用户消息与证据原文；兜底 summary 中由代码算出的「0」必然不在 source_text → 主演示报告 `unverified_numbers=["0"]`、`verification_suggestion` 要求用户为「0」补来源。纯兜底路径（`workflows/audit.py:373`）又完全不跑 guard，行为不一致。建议只对模型撰写段落做数字校验，代码生成的统计数字打 source 标记跳过。

6. **出题策略是「六维各一问、第 6 题必收尾」，HARD_LIMIT=12 与 gap 追问是死代码。** 复现：按 `workflows/audit.py:494-496` 的真实算法（preview 用 `Assessment.supported`、`closing=should_close`、next=`plan_next_dimension`）迭代，全 gap / 全 supported / 全 needs_clarification 三种实际评估输出完全一致：`seq=[problem_validity, solution_effectiveness, technical_risk, business_loop, user_adoption, execution_risk] closing_q=6 n=6 hard12_reachable=False`。原因：`workflows/audit_pure.py:232-248` 第二轮的 gap 追问只在六维均已「讨论」后才可能选中被追问维度，而那时 `question_count>=6` 已被 `should_close` 第三条（`audit_pure.py:251-267`）短路。同一条里 `AUDIT_MIN_ANSWERED_FOR_REPORT=3` 也空转：`workflows/audit.py:237-241` 只要 1 个 answered 就调模型出报告，`run_audit_report`（`workflows/audit.py:729-783`）也不检查已答数；该常量只被 `end_reason_for_question_count`（`control_intents.py:283-286`）使用。建议收尾改为「每维 assessment 不再是 awaiting_answer 且 gap 已追问过一次」，删掉 TARGET 魔法数，answered<3 直接走 fallback 并标「样本不足」。

## P1

1. **reconcile 补推进时把 end_reason 写死 completed。** `services/control_intents.py:448` 在审计仍 active 时无条件写 `C.EndReason.completed`，绕过 8bb450b 的按已答数判定；命令层崩溃或扫描器补跑的提前结束会被记成正常完成。
2. **报告不可复现。** 全库 grep：`seed` 只命中 `core/crypto.py`，`report_meta` 零命中；报告无模型/提示词版本/seed/输入摘要，LLM 温度 0.2 非确定性；`repositories/audit_report.py:79-122` 又在**读取时**按当前消息与证据重算 `unverified_numbers`，DB 里存的 JSON 与 API 返回会随时间漂移。建议 AuditReport 增加 `report_meta`（model、prompt_version、seed、temperature、input_digest、audit_version），读取改为返回快照。
3. **被取消的 answer run 的 step 永不收尾。** DB 实测：`5cbd828e...` 的 `audit.assess` step 至今 `status=running`、`finished_at=NULL`；`cancel_run`/`_request_cancel` 只改 run 不碰 steps，`retry_run` 的 failed_steps（`services/command_cancel.py:397-401`）对 cancelled 父 run 又拒绝重试。诊断与进度口径因此失真。
4. **awaiting_answer 维度会被永久空洞化。** `plan_next_dimension` 第二轮只挑 gap/needs_clarification（`audit_pure.py:244-248`），而已有问题的维度不会再进第一轮；评估失败或取消留下的 `awaiting_answer` 维既不会被追问，也不会被报告当作「未覆盖」。
5. **失败恢复后的报告会自称 completed。** `_apply_closing_failure` 把错误码字符串写进 end_reason（`workflows/audit_apply.py:258-284`），`_end_reason_of` 对非枚举字符串返回 completed（`workflows/audit_pure.py:309-316`），`_apply_report` 用它落库（`audit_apply.py:426-479`）→ 失败审计的报告 end_reason=completed。
6. **收尾预演与落库用两套合并规则。** `_preview_states` 直接覆盖该维 assessment（`workflows/audit.py:629-658`），`build_dimension_states` 取优先级最高（`audit_pure.py:177-229`）。今天「一维一问」掩盖了它；一旦启用 gap 追问，收尾判定与报告结论会分叉。同时 `audit.py:551-560` 用 preview 现算报告、`audit_apply.py:372-380` 又用 build_dimension_states 重算覆盖，草稿与落库字段不同源。
7. **synthesis 复核失败时仍判 needs_review=False。** `workflows/synthesis.py:582-604` 复核失败只 warning 返回 None，`verdicts` 为空 → `needs_review=False`，决策照常标 proposed；复核人还可能由 `_reviewer_roles`（`synthesis.py:336-351`）从本轮从未产出的角色补位，等于让缺席者复核在场者。
8. **brainstorm 部分成功照常推进产品版本却不记录缺席角色。** `workflows/brainstorm.py:350-376`：`partial_succeeded` 仍 `product_version=state.version+1`、`follow_up=synthesis`，只写一条 warning；产品状态里没有任何字段标记「本轮只有 3 席产出」，后续审计与报告都基于残缺状态。
9. **模型写的逐维理由进不了报告。** `ReportDraft` 只有 supported_points/unresolved_gaps/recommended_experiments/limitations/summary 五个字段（`workflows/audit_pure.py:94-119`），而报告指令要求逐维打印 assessment 与 rationale（`workflows/audit_prompts.py:80-110`）；逐维解释被丢弃，报告 rationale 只能来自 question 行，合成产物与报告不同源。
10. **引用校验只覆盖四席观点，不覆盖决策与报告。** `services/evidence_guard.py:84-104` 仅校验 claims 的 evidence_refs/source_message_ids；`workflows/synthesis.py:456-500` 的 `decision.open_issue_ids` 不校验 issue 是否存在，审计报告 `open_issue_ids` 也为空，引用链在合成与审计两层都没有兜底。

## P2

1. **重试的版本校验与死字段。** `retry_audit_version` 列（`backend/database_schema.py:171`）无代码使用；`pending_continuation`（`audit_apply.py:405-423`）只写不读（仅 `repositories/audit_report.py:179` 投影），失败后的「原题重评估」没有兑现路径。
2. **控制意图幂等返回缺少收尾契约。** `services/control_intents.py:218-220` 对重复 end 直接返回 existing，不告知前端「已在收尾」；`_guarded_audit`（`audit_apply.py:146-173`）版本不符时静默 return，报告丢失无日志无事件，只能靠人工查库。
3. **loop_round 的用量统计少计。** `workflows/loop_round.py:311-325` 在首次输出解析失败回喂修复一次后仍写 `run.calls=1`，实际可能已两次 LLM 调用，预算与 token 统计偏低。
4. **「答了但模型没给结论」被折叠成「有缺口」。** `workflows/audit_pure.py:283-302` 的 normalize_assessment 把已回答问题的 not_discussed/awaiting_answer 一律改成 needs_clarification，报告里的 gap 数被系统性放大，用户的「没答清」与「答了但判不明」无法区分。

## 用户想不到的 bug / 边界（证据）

1. **「结束审计」发出的取消事件前端收不到。** `services/control_intents.py:276-279` 的 `cancel_audit_event` 返回 `{"audit_id": ..., "status": "cancelled"}`，缺 `id` 键；`frontend/store/runStream.ts:227-238` 只认 `payload.audit?.id` 为 string，事件被静默忽略，点击结束后的 1–2 分钟界面没有审计状态变化。
2. **同一份报告每次读到的「未验证数字」可能不同。** `repositories/audit_report.py:79-122` 在读取时重算，而非使用 revision 快照；补一条证据后历史报告的数字告警会凭空消失，修订表无法复现当时视图。
3. **主演示的「已完成」报告里混着 awaiting_answer 维度，且 end_reason=completed。** 实测 `bbaa46b5...` v8、`e9af3276...` v4、`9631078a...` v4、`3fb3ef5c...` v3 四份报告都如此；历史数据产生于 8bb450b 之前，但当前代码只修了正常路径（P1-1 仍在）。
4. **兜底路径产出的报告没有跑数字守卫，模型路径却跑。** 同一套合成逻辑里两条分支的安全检查不对称（`workflows/audit.py:373` 与 `:196-199`），兜底报告可能带着未核对的数字直接发布给公开只读链接。

## 优化空间

1. **收尾策略从「题数驱动」改成「结论闭环驱动」。** 现在六维各一问即收尾，gap 追问是死代码；应改为「每维 assessment 已落定（非 awaiting_answer）且 gap/needs_clarification 至少追问过一次」才 closing，题数只做硬上限兜底。
2. **证据入口前移到审计进行中。** 每题附带可选来源（消息引用/链接/文件），写入 evidence 并把 evidence_refs 写进 question 行与报告；否则 supported 永远是 0，「六维报告」只剩问卷骨架。
3. **报告落盘改为可复现快照。** 存 `report_meta`（model/prompt_version/seed/input_digest）+ 当时的 `unverified_numbers`，读取不回算；LLM 调用支持 seed，合成与审计报告统一。
4. **结束/取消路径语义分开。** 「用户结束但保留在途评估」与「取消审计」应走两条状态机分支：前者等答案评估落库再生成报告，后者才丢弃；同时把 running step 随 run 终结置为 cancelled，避免永久 running。

## 最狠的一条判断

这套审计最贵的部分（六维结论与证据）在结构上产不出来：审计期间零证据入口、evidence 表 0 行，supported 恒为 0；它又用「预演 supported」决定收尾、用「已提交回答数」决定结束原因、用兜底文案加数字守卫来凑报告。于是主演示给用户看的是一份「6 维、0 条已支撑、5 条缺口、0 个未讨论、1 个 awaiting_answer，且『0』被当成未验证数字」的报告；用户点一次提前结束，系统顺手把他刚答的第 6 题取消评估并从报告里抹掉，还把 6 题审计记成正常完成。先修「答了不算、评了才收」这一条，再谈六维。
