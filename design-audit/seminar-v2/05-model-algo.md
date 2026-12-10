# 05 · 模型 / 算法层审计（seminar-v2）

审计对象：`backend/core/`（`llm_client.py`、`role_prompts.py`、`config.py`）、`backend/workflows/`（`brainstorm*`、`synthesis.py`、`audit.py`、`runner_drive.py`）、`backend/services/`（`context_builder.py`、`budget_tracker.py`、`reducer.py`、`number_guard.py`、`evidence_guard.py`）、`backend/domain/contracts/constants.py` 全量模型相关常量。
审计方式：只读通读 + 常量算术推演，未调用真实模型、未修改任何文件。

---

## 1 一次脑暴 run 的调用链

### 1.1 编排骨架

一条 Run 对应一个 workflow 步骤，预算**按 Run 独立计量**（`budget_tracker.py:60-92`），不是按会话累计。因此一次完整会话的费用没有全局上限，只有 `account_daily_token_limit / account_daily_call_limit`（`config.py:87-88`，默认 0 即不限）。

```
Run#1 brainstorm（预算 14 调用 / 60k in / 14k out / 300s）
 ├ 0 call  select_roles        reducer.py:360        target=all → reducer.ROLE_ORDER 8 角色
 ├ 0 call  ensure_required_calls brainstorm.py:227
 ├ 0 call  _reference_sets     brainstorm.py:240     一次查库，供证据白名单与数字校验
 └ for role in 8 角色 —— 串行（brainstorm.py:247-266）
    ├ 0 call  _begin_role_step  brainstorm_role.py:34   ensure_step 幂等 + start_step 累加 attempt
    ├ 1 call  _generate_role_result brainstorm_role.py:176-235
    │   ├ build_context       context_builder.py:657  6 段注入，≤12_000 token
    │   ├ build_role_messages role_prompts.py:473     system=8 段提示词，末尾追加 SCHEMA_REMINDER
    │   ├ BudgetedLLM.complete_json budget_tracker.py:370 → begin_call 预留 → 上游 → finish_call 结算
    │   ├ json.loads          llm_client.py:513       失败抛 MODEL_OUTPUT_INVALID(retryable)
    │   └ Pydantic 校验 + evidence_guard.assert_role_result_refs evidence_guard.py:84-104
    ├ 0~1 call 修复轮          brainstorm_role.py:194-220  回喂 assistant 原文[:4000] + 校验错误
    ├ 0 call  number_guard.audit_role_result number_guard.py:73-127  只标注 unverified_numbers
    └ 0 call  _finish_role_step → 候选 ID 由 reserve_candidate_id 幂等分配 run_steps.py:184
 └ 0 call  merge_role_results  reducer.py:474  → ProductState 版本 +1 → 排 TaskKind.synthesis
```

后续 Run 依次为：`synthesis`（`synthesis.py:553`，1 次 moderate + 最多 2 次 review）、`audit_open`（`audit.py:319`）、`audit_answer`（`audit.py:458`，每个问题一次）、`audit_report`（`audit.py:748`）。

### 1.2 逐次调用表

| # | 入口 | 输入 | 输出与校验 | 重试 | 预算扣减 |
|---|---|---|---|---|---|
| 1 | `brainstorm` 角色调用 | system 提示词（`role_prompts.py:394-404`）+ 6 段上下文，`temperature=0.2`（`brainstorm_role.py:172`），`max_output_tokens=1500` | `RoleResult` Pydantic 严格校验 + 引用白名单校验 | 修复轮 1 次（`MAX_REPAIR_ROUNDS=1`，`brainstorm_prompts.py:28`）；retryable 失败记角色失败不重试（`brainstorm_role.py:317-325`） | `begin_call` 预留 input/output 上限，`finish_call` 按真实 usage 或预留上限结算（`budget_tracker.py:225-305`） |
| 2 | `synthesis._moderate` | 全部 claim 的压缩摘要（`_claims_digest`，`synthesis.py:193`），`max_output_tokens=2200`（`MAX_SYNTHESIS_OUTPUT_TOKENS`，`constants.py:21`） | `SynthesisResult` 校验 + 引用过滤 | 修复轮 1 次（`synthesis.py:270`） | 同上；`REQUIRED_CALLS=1+1+2=4` 预检（`synthesis.py:71`） |
| 3 | `synthesis._review` | 合成草案 + 两份角色视角，`MAX_REVIEWERS=2`（`synthesis.py:70`） | 同 2 | 无独立修复 | 同上 |
| 4 | `audit_open` 出题 | 六维计划态（`plan_next_dimension`，`audit.py:346`），`max_output_tokens=1500`（`audit_pure.py:34`） | `QuestionDraft` 校验，dimension 必须在 `AUDIT_DIMENSIONS` 内（`audit.py:382`） | 修复轮 1 次 | 同上 |
| 5 | `audit_answer` 评估 | 问题 + 用户答复 + 预览态（`audit.py:629`） | 结构化 assessment + 引用 valid issue refs（`audit.py:715`） | 修复轮 1 次 | 同上 |
| 6 | `audit_report` 报告 | 全部维度态 + 产品态，`max_output_tokens=2200`（`audit_pure.py:36`） | `ReportDraft` 校验；失败回落确定性 `build_fallback_report`（`audit.py:283-296`） | 修复轮 1 次；仍失败即 fallback | 同上 |

一次完整会话（8 角色 + 6 问）上游调用数约 8~16（角色）+ 3~4（合成）+ 1~2（开场）+ 6~12（作答）+ 1~2（报告）= **19~36 次**，分布在 9 个以上独立 Run 中，每次 Run 预算重置。

### 1.3 失败路径

- **上游瞬时错误**：`LLMRateLimitedError` / `LLMUnavailableError`（`llm_client.py:223-263`）→ 角色级标记失败并继续（`brainstorm_role.py:317-325`）→ 全失败才上抛 → runner 步骤级重试，`MAX_STEP_ATTEMPTS=2`（`runner_drive.py:47`）。
- **输出不合协议**：`json.loads` 失败或 Pydantic 校验失败 → 回喂修复 1 次 → 仍失败则该角色 `result=None`。
- **预算超限**：`BudgetExceededError` 在 `begin_call` 抛（`budget_tracker.py:243`）→ `brainstorm.py:266-280` 直接 `RunOutcome(failed)`，**本轮已成功的角色只在 step 表里，不进 ProductState**，必须靠用户手动重试派生子 Run 才能用 `retry_scope` 复用（`brainstorm.py:141-172`、`runner_drive.py:254`）。
- **上下文超限**：受保护区超预算抛 `CONTEXT_TOO_LARGE`（422，`context_builder.py:580-640`），不做静默截断。

---

## 2 评分

| 维度 | 分数 | 判据 |
|---|---|---|
| 提示词质量 | **74** | 结构完整（语气基线 + 角色边界 + 输出协议 + 末尾 schema 复述），引用纪律与注入防护到位（`role_prompts.py:126-194`）；扣分：8 角色共用同一段 `TONE_PREAMBLE`、无差异化种子、`DESIGNER_ROLE_BOUNDARY` 两块「职责范围/职责边界」重复拼接（`role_prompts.py:214-235`）、`SCHEMA_REMINDER` 的 320 字/3~5 条与协议常量 6000 字/12 条不一致（`role_prompts.py:459-470` vs `126-194`）。 |
| 结构化输出可靠性 | **78** | schema→json_object 降级（`llm_client.py:389-430`）、严格校验、修复轮、确定性 fallback 四层；扣分：JSON 文本零清洗、不看 `finish_reason`、降级状态只存在进程内存。 |
| 编排与预算 | **66** | 预留-结算记账、崩溃后按预留上限记账、步骤幂等、重试复用都是加分项；扣分：8 角色场景与 14 调用/60k 输入/300s 三组常量直接冲突（见 P0-01/P0-02）。 |
| 评测能力 | **38** | 60+ 单测全部 mock LLM，无离线评测集、无金标准、无 prompt 回归基线、无真实模型打分脚本。 |
| 成本可控性 | **72** | 预算档位 + 账户日配额 + `usage_source` 估算标记齐全；扣分：`runs` 表不落模型名与 prompt 版本（`database_schema.py:143-186`），replay 重发完整对话无缓存。 |
| **综合** | **66** | 工程骨架明显强于模型质量，当前上限由「预算常量 × 角色数」和「无评测」两件事锁死。 |

---

## 3 问题清单

### P0

- **P0-01 预算常量与 8 角色场景算术冲突（输入侧）** — `constants.py:22` `MAX_RUN_INPUT_TOKENS=60_000`，`constants.py:19` `MAX_CONTEXT_INPUT_TOKENS=12_000`，`brainstorm.py:247` 串行 8 角色。单角色上下文平均超过 60_000/8 = **7_500 token 即必然 `BUDGET_EXCEEDED`**；`lean` 档位下 `max_run_input_tokens=24_000`（`constants.py:64-70`），均摊 3_000，必然触发。后果：满员场景跑不完，且失败时已生成的角色结论不进 ProductState。
- **P0-02 上游调用数与修复轮冲突** — `constants.py:25` `MAX_UPSTREAM_CALLS_PER_RUN=14`，8 角色 + 每角色 1 次修复 = 16（`brainstorm_prompts.py:28`）。任一角色触发 json_schema→json_object 降级会额外计 1 次上游调用（`budget_tracker.py:288-289` 与 `:476` 的 `extra_calls=attempts-1`），把余量再压掉 1。后果：只要 7 个角色需要修复，本轮挂掉。
- **P0-03 角色同质化在提示词层是结构性的** — 8 个角色提示词 = `TONE_PREAMBLE` + 角色边界 + `ROLE_RESULT_PROTOCOL`（`role_prompts.py:394-404`），三段里前两段只有最后一段逐角色不同；`TONE_PREAMBLE` 甚至把「同意就说『这点成立。』然后继续指出缺失」写成统一话术（`role_prompts.py:73`）。后果：8 个输出共享同一语体与同一批评框架，用户读到的差异是内容而非视角。
- **P0-04 归并层无法识别近义重复** — `_claim_key = (str(kind), _norm_text(text))`（`reducer.py:656-657`），只有 kind 与归一化原文**完全相等**才合并，无相似度阈值、无 embedding。后果：8 个角色用不同措辞说同一件事时，报告里会出现 8 条独立 claim，且每条都被当作独立证据支撑同一结论，放大而非收敛噪声。
- **P0-05 无离线评测集** — `backend/tests/` 60+ 文件全部 mock `ctx.llm`（如 `test_brainstorm_runner.py`、`test_llm_client.py`），仓库内不存在固定议题集、金标准标注、prompt 回归基线或真实模型打分脚本。后果：改一句提示词无法回答「变好还是变坏」，`PROMPT_VERSION="v1"`（`role_prompts.py:36`）至今没有 v2 的客观依据。

### P1

- **P1-06 JSON 兜底只做 `json.loads`** — `llm_client.py:513` 直接 `json.loads(result.text)`，不剥 markdown 代码围栏、不修尾逗号/缺右括号、不看 `finish_reason`。后果：模型加一行围栏就判 `MODEL_OUTPUT_INVALID`，白烧一次修复调用。
- **P1-07 `finish_reason` 是死元数据** — `llm_client.py:153-159` 采集、`:439-465` 填充，全仓无任何调用方读取（仅 `llm_client.py` 自身引用）。后果：输出被 `max_output_tokens` 截断时，上层只看到「JSON 非法」，按语法错误去修复，重发同样的长度上限，必然二次截断。
- **P1-08 长上下文截断策略对模型不可见** — `context_builder.py:580-640` 受保护区超预算抛 422 不截断（这点是对的），但可丢弃区的 `_clip` 只加「…（已截断）」（`context_builder.py:504-516`），且 `MAX_CONVERSATION_MESSAGES=20`（`context_builder.py:97`）静默丢弃更早对话。后果：模型不知道历史被删，会把「没看到」当成「不存在」，直接产出幻觉性缺口判断。
- **P1-09 幻觉数字只标注不拦截** — `number_guard.audit_report_texts`（`number_guard.py:83-96`）只产出 `unverified` 列表并追加 warning（`audit.py:196-203`），模型原文不改写。后果：报告正文仍出现「转化率提升 37%」这类未经任何来源支撑的数字，只在页顶挂一条提示。
- **P1-10 重试与预算的交互是「整轮丢弃」** — 预算耗尽在 `begin_call` 抛错（`budget_tracker.py:243`），`brainstorm.py:266-280` 直接返回 failed，已成功角色的产物只留在 step 表。用户必须手动重试才走 `retry_scope`（`runner_drive.py:254`）。后果：一次预算触顶 = 一次完整用户可见失败 + 一次手动补跑。
- **P1-11 步骤幂等不校验输入变化** — `ensure_step` 命中 `(run_id, logical_key)` 就直接返回旧行（`run_steps.py:46-64`），不比对 `input_hash`；`_begin_role_step` 又把 `base_product_version` 写进 snapshot（`brainstorm_role.py:41-49`）却从不复核。后果：产物定义在重试前后被改过时，步骤会带着旧版本依据继续跑。
- **P1-12 可复现性缺三件套** — 无 `seed`、无 `top_p`、无 `llm_temperature` 配置键（`config.py:70-88` 无对应字段）；temperature 硬编码 `0.2`（`brainstorm_role.py:172`、`synthesis.py:259`、`audit_support.py:375`）；`runs` 表无 `llm_model` / `prompt_version` 列（`database_schema.py:143-186`）。后果：三个月前的报告无法回答「用哪个模型、哪版提示词、什么采样参数」生成的。
- **P1-13 配置键装饰性** — `config.py:75` `llm_max_retries=3` 对外暴露（`main.py:891`），实际客户端硬编码 `max_retries=0`（`llm_client.py:206`）。后果：运维按配置键调参完全无效。

### P2

- **P2-14 两份角色真相源** — `constants.py:132-133` 定义 4 角色 `EXPERT_ROLES` / `ROLE_ORDER`，而实际生效的是 `reducer.py:51-60` 的 8 角色 `ROLE_ORDER`。前者全仓无引用（仅 `constants.py` 内部自用），任何人 import 都会拿到错误顺序。
- **P2-15 schema 能力探测是进程级内存缓存** — `llm_client.py:389-430` 的 `_json_schema_supported` 存在实例属性上，多 worker 部署下每个进程各撞一次 400，多花 `worker 数 × 1` 次调用。
- **P2-16 `ROLE_PARALLELISM=4` 未被使用** — `constants.py:28` 声明四个角色并发，`brainstorm.py:247` 实际完全串行；8 角色 × `STEP_TIMEOUT_SECONDS=90`（`constants.py:26`）= 720s，远超 `RUN_TIMEOUT_SECONDS=300`（`constants.py:27`），任一角色慢就触 run 超时。

---

## 4 算法层可做的三件事（按投入产出排序）

**第一件：给 8 个角色装「互斥立场」，并在归并层加近重复检测**

- 改哪个文件：`backend/core/role_prompts.py:394-404` 的 `PROMPTS["v1"]` 拼接处，新增 `ROLE_STANCE` 字典（每角色三段：必答的 2 个问题、必须反对的一条默认假设、一句专属开场句），拼在角色边界之前；`backend/services/reducer.py:656-657` 的 `_claim_key` 增加 3-gram Jaccard 阈值 0.82 的近似键，命中时保留 `ROLE_ORDER` 最前者并给被合并者记 `corroborated_by`。
- 改什么：提示词侧让 8 个角色对同一议题给出**方向相反**的初步判断；归并侧把「同义不同词」合并成一条带多角色背书的 claim。
- 预期收益怎么量：固定 5 个议题 × `target=all` 跑 3 次，统计 `claim 的角色归属熵`（越接近均匀说明分工越真）与 `近重复率`（Jaccard>0.8 的 claim 对占比）；人工盲评 30 条 claim「遮住 role_code 能否猜出角色」。验收线：近重复率从当前精确去重下的实测基线降到 15% 以下，盲评识别率 ≥70%。

**第二件：把 JSON 兜底从「重发」改成「先修再判」**

- 改哪个文件：`backend/core/llm_client.py:488-518` 的 `complete_json`，在 `json.loads` 前插入三级修复（剥 markdown 代码围栏 → 截取首个 `{` 到末个 `}` → 补齐未闭合括号/去尾逗号），并在 `result.finish_reason == "length"` 时抛出带明确 code 的 `LLMOutputInvalidError`，让修复轮把 `max_output_tokens` 上调而不是原样重发；同时把 `_json_schema_supported` 落到 `settings` 或 DB（`config.py` 增键）。
- 改什么：不合协议时先本地修复再决定是否花一次调用。
- 预期收益怎么量：用历史失败输出做离线 replay（从 `runs.warnings_json` / step 输出里捞 `MODEL_OUTPUT_INVALID`），统计修复率与 `repair 调用数 / 角色数` 比值。验收线：围栏类失败 100% 本地修复，repair 调用占比从当前基线降到 10% 以下。

**第三件：建最小离线评测集，同时把 8 角色预算常量参数化**

- 改哪个文件：新增 `backend/tests/eval/`（12 个议题 × 六维金标准 + `runner` 脚本，走 mock 与真实网关两条线）；`backend/domain/contracts/constants.py:19-28` 把预算常量改为按角色数计算，`BUDGET_PROFILES` 增 `roundtable8` 档（`max_upstream_calls >= 2 × 角色数`、`max_run_input_tokens >= 角色数 × 8_000`），`budget_tracker.py:60-92` 支持从该档位取值。
- 改什么：让「提示词改动是否变好」有可复现的判据，同时消除 P0-01/P0-02 的算术冲突。
- 预期收益怎么量：每次 prompt 改动跑同一评测集，产出三个数——六维判定一致率（相对金标准）、未验证数字率、单会话成本（元/次）。验收线：一致率可跨版本对比，单会话成本方差收敛到 ±15% 以内。

---

## 5 一条最关键建议

**先按角色数重算预算常量，再谈提示词质量。** 依据是 P0-01 的算术：`60_000 / 8 = 7_500`，而单角色上下文上限是 12_000，`lean` 档位下均摊只有 3_000——这不是概率问题，是满员场景跑不完。改法是 `constants.py:19-28` 引入 `BUDGET_PROFILES["roundtable8"]` 并把 `MAX_UPSTREAM_CALLS_PER_RUN` 改成 `2 × len(roles) + 4`，`budget_tracker.py:60-92` 按档位读取。在这之前，任何提示词优化都无法在 `target=all` 场景被验证，因为验证跑本身就过不去。
