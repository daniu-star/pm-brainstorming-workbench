# 06 算法/模型评审

## 结论

1. 六维审计没有分数。`AuditReport` 字段只有 dimension_states / supported_points / unresolved_gaps / recommended_experiments / limitations / summary / unverified_numbers（`backend/domain/contracts/models_product.py:462-482`），无 score、无 total；全库唯一 0–100 分是闭环 `LoopScoreCard.total`（`backend/domain/contracts/loop.py:120-127`）。产品叙事「六维审计出 0–100 分报告」在后端不存在，六维只有 `Assessment` 枚举。
2. 唯一的分数不可复算。`clamp_score` 只做维度求和与上界截断，七个维度分全部是模型自评，没有任何产物到分数的映射。
3. 证据链在报告层断裂。逐题评估有硬门槛，报告结论却是自由文本，不绑定 evidence_id。

## 提示词

- 硬结构约束在供应商手里。brainstorm 与 loop 都传 `json_schema=Model.model_json_schema()`；`backend/core/llm_client.py:381-430` 遇 400 降级为 `{"type":"json_object"}` 并缓存，此后只剩 `backend/core/role_prompts.py:383-394` 的 `SCHEMA_REMINDER` 文本提醒。
- 数字自相矛盾。`ROLE_RESULT_PROTOCOL` 写 display_text ≤ `MAX_DISPLAY_TEXT_CHARS`=6000（`role_prompts.py:127`）、claims ≤ `MAX_CLAIMS_PER_ROLE_RESULT`=12（:172）；`SCHEMA_REMINDER` 写 display_text ≤320 字、claims 3–5 条、summary ≤80 字（`role_prompts.py:390-392`），两处口径相差 18 倍。
- 角色边界与通用协议冲突。`role_prompts.py:153-155` 允许任意角色输出 `critical_issues` 并带 dimension，而 CTO 边界（:204-207）、DESIGNER（:218-220）、OPS（:232-234）都声明不评判他人领域；越界结论无角色—维度匹配校验。
- 目标用户角色要求 `simulated_perspective=true`（:247），协议默认 false（:168），无校验器强制。
- 上下文裁剪是确定性的：required 段超预算直接 422，droppable 按证据优先、对话 newest_first 逆序填充，最多 20 条 ×2000 字（`backend/services/context_builder.py:580-640`）。缺陷是截断只写进 notes，不回写进 system，模型不知道上下文被剪。
- 注入防御只覆盖人类消息。`_message_unit` 仅对 sender_kind=human 加 `<<<USER_INPUT` 围栏并 `_neutralize_fence`（:492-517）；AI 消息（:515）、证据 excerpt（:346-384）、检索背景知识（:436-440）原样入上下文，构成二阶注入面。

## 评分算法

| 对象 | 值域 | 给分者 | 可复算性 |
| --- | --- | --- | --- |
| 审计六维 | 5 个枚举值 | 模型文本 | 状态归并确定，结论不确定 |
| 闭环七维 | 0-25/15/20…合计 100 | 模型自评 | 求和与截断确定，维度分不确定 |

- 审计侧确定性部分：`build_dimension_states` 同维取信息量最高、同分取大 ordinal（`backend/workflows/audit_pure.py:177-230`）；`should_close` 硬上限 18 问、目标 12 问、六维齐即收尾（:255-271）；`plan_next_dimension` 固定维度顺序。同输入必同输出。
- 闭环侧：`clamp_score` 把 total 重算为七维之和，未知/重复维度丢弃并记 blocker，每维 clamp 到 `SCORE_MAX`，blockers 或 p0≥1 压到 70，p1≥3 压到 85，`generated_by` 强制 harness（`backend/services/loop_harness.py:313-379`）。`feature_coverage` 只算覆盖矩阵，不参与打分（:413-467）。
- 一致性无保证：`temperature=0.2` 非 0、无 seed（`backend/workflows/loop_round.py:66-70`、`llm_client.py:488-511`），同一输入两次分数必然可能不同；只有 clamp 之后的运算是确定的。
- 可解释性弱：`LoopScoreDimension.reason` 是 ≤600 字自由文本（`loop.py:118`），不挂 claim/evidence id；审计 `supported_points` 是字符串列表（`models_product.py:469-471`），逐条回溯不可能。

## 证据链

| 断裂点 | 位置 | 后果 |
| --- | --- | --- |
| 报告文本免检 | `audit.py:160-222` | 只守「无 supported 时清空」，gaps/summary 直接采信模型 |
| 证据段可整段丢弃 | `context_builder.py:382-386` + `audit.py:537-543` | allowed_evidence 为空，全维 supported 被降级 |
| 背景知识只标不拦 | `context_builder.py:436-440` | ref_id=None 不可引用，内容仍可抄进结论 |
| 数字追溯不覆盖审计 | `backend/services/number_guard.py:73-96` | 只标 claims，审计 rationale 与报告不过检 |

- evidence 表结构：`Evidence(id, kind, excerpt, verification_status, limitations)`（`models_product.py:215-227`），按 `VERIFICATION_WEIGHT` 排序注入（`context_builder.py:350-353`）。
- 引用校验：`evidence_guard.check_role_result_refs` 只检 claims[].evidence_refs 与 source_message_ids 是否在 allowed（`backend/services/evidence_guard.py:93-104`），`#N` 先映射成 message_id（:48-81）。
- 评估硬门槛真实存在：supported 必须同时有非空理由与至少一个有效 evidence，否则降级（`audit_pure.py:267-305`）。
- 但报告生成不继承该门槛：`_apply_report_draft` 只拦一条，`unresolved_gaps`/`recommended_experiments`/`limitations`/`summary` 全部直接采用模型输出，报告无 per-point 证据字段。

## 幻觉与兜底

- 结构化：`_structured` 首轮加至多 1 次回喂错误（`backend/workflows/audit_support.py:379-`），`ReportDraft._tolerate_shape_drift` 做有界归一；闭环同构。
- 兜底齐备：`build_fallback_report` 只用结构化记录、`generated_by="fallback"`（`audit_pure.py:327-`）；主持人失败走 `_fallback_synthesis` 并标 degraded（`backend/workflows/synthesis.py:263-300`）。
- 二次校验只是标签：两位复核人 `agree=false` 仅置 `needs_review`，决策照常落库（`synthesis.py:598-601`、:403），不是闸门。
- 无自一致性投票、无多采样重判；`max_retries=0`，重试全交 runner 记账。

## 语音

- STT 走 `_transcribe_local`（`backend/core/voice.py:267-314`）：cpu/int8、`num_workers=1`、beam_size=5、best_of=5、temperature=0.0、`condition_on_previous_text=False`、领域词 initial_prompt（:294-304）。
- 准确率证据不足：注释的 base CER 0.137 / 0.95s 来自 3 句 piper 合成音（:236-237），不是真实麦克风录音。且 docstring 写「优先 small」（:242），`_LOCAL_STT_CANDIDATES` 实际优先 base（:238），注释与代码相反。
- 延迟缺陷：整段落临时文件、ffmpeg subprocess 转 16k（:201-227）、整段解码，无流式；模型在首个请求内懒加载（:276-285）；无时长与大小上限；STT 无降级路径，本地失败直接抛。
- TTS 三级降级 edge-tts → piper → SAPI（:317-330），但无缓存、无分句流式；piper 单音色 `zh_CN-huayan-medium`（:127）；piper 分支改写 `sys.stdout` 全局（:166-176），并发不安全；ffmpeg 路径硬编码 `D:/anaconda2023/.../ffmpeg.exe`（:197）。

## 成本

- brainstorm 一次 = 4 角色 + 1 主持人 + 2 复核 = 7 次上游调用（`synthesis.py:70-71` 的 `REQUIRED_CALLS` 按最坏 4 次主持人侧计）。`MAX_UPSTREAM_CALLS_PER_RUN=10` 是每 Run 上限，不是每任务上限（`backend/domain/contracts/constants.py:19-24`）。
- 审计 = 1 次开场 + N 次回答 + 1 次报告（收尾轮的 answer 与 report 同轮，最多 3 次）；默认目标 12 问，约 14 次调用。
- 闭环 = 每轮 5 阶段 ×（1 + ≤1 修复）= 5–10 次，默认 3 轮（`loop_support.py:126`、`database_schema.py:570`）即 15–30 次。
- token：单次上下文上限 12k 输入，输出 1.5k / 2.2k。一次 12 问审计约 14×8k≈112k 输入；三轮闭环约 15×10k≈150k。
- 压缩点：审计每问重发全量产品状态、证据与最近 20 条对话（`context_builder.py:519-558`），N 问重复 N 次，且未用 prompt caching，`llm_client.py` 无 cache_control；闭环 5 阶段各自重拼 brief 与前序摘要（`backend/core/loop_prompts.py:147-178`），合并为单次多步输出可省约六成。

## 改法

一句话结论：最该改的是六维结论的判定权，把 supported/gap 从模型自由裁量改成确定性规则（证据覆盖率 × 核验等级），模型只负责出题与解释。

1. 给 `AuditReport` 加 score 与 per-point evidence_refs，公式 = Σ（维度权重 × 覆盖率），覆盖率为 0 的维度不得进 supported。
2. `clamp_score` 打分前接入产物事实检查，让 `feature_coverage` 参与维度分，并固定 temperature=0。
3. 证据段改为 required 不可丢，裁剪结果以 system 声明回写。

## 验收断言

1. 同输入重放 `build_dimension_states` 与 `build_fallback_report`，输出逐字节一致。
2. 任一 loop 产物重算 `clamp_score`，total 等于七维之和且不超过 70/85/100 上限，缺失维度必产生 blocker。
3. 同一审计记录两次真实调用，报告分数差值 ≤5；固定 seed 后为 0。
4. 删除任一 evidence id 后，引用它的 supported 必须降级为 needs_clarification，报告层同样生效。
5. 证据段被预算丢弃时，审计不得产出任何 supported。
6. 人类消息、AI 消息、证据 excerpt 中的 `<<<USER_INPUT` 均被中和。
7. 真实中文录音集 ≥50 条下 CER ≤0.15、P95 首字延迟 ≤1.5s；TTS 缓存命中率 ≥30%。
8. 0–100 分只允许出现在闭环产物中，审计报告的接口契约里不存在 score 字段。
