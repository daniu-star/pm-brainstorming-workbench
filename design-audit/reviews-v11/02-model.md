# 02 · 模型组评审（LLM 层）

**一句话结论**：八席评审的模型层被配置成了一台「刚够跑完一次」的机器——一次成功 run 就吃掉 14 次上游调用预算的 86%、90 秒步骤预算的 90%，而唯一被设计来兜底的模型字符串是空的；因此失败不是偶发，而是算出来的。

## 五维评分

| 维度 | 得分 | 判据 |
|---|---|---|
| 路由与配置真实性 | 25/100 | 兜底模型默认空、重试配置无人读、/health 显示与实现不符 |
| 结构化输出契约 | 40/100 | strict 契约反而不合规；提示词与校验器差 18.75× |
| 超时与预算纪律 | 20/100 | 90 秒装 8 席串行；闸门与账本用两把尺子 |
| 提示词工程 | 45/100 | 74.8% 提示词是同一段样板；两份文档写着「四角色」 |
| 上下文与注入防护 | 50/100 | 围栏只在 11 份提示词里的 8 份被解释 |
| **加权总分** | **36/100** | |

## P0

1. **「pro 兜底」在默认配置里根本不存在。** `core/config.py:76` 的 `llm_fallback_model` 默认 `""`，`backend/.env` 只有 3 行（KEY/BASE_URL/MODEL=deepseek-flash）、没有 `LLM_FALLBACK_MODEL`；即便填了，BYOK 模式下 `workflows/runner_drive.py:198` 的 `allow_fallback = not client_kwargs` 恒为 `False`，`_escalate_model`（:117-135）永远返回 False。兜底链路 0 次生效，实际路由是 deepseek-flash 单点。

2. **调用次数上限小于工作量下界。** `domain/contracts/constants.py:26` 是 14 次，八席最坏 8×2=16 次（`workflows/brainstorm_role.py:193` 允许 1 轮修复 + `workflows/runner.py:47` 允许 2 次步骤尝试）。实测成功 run `b115d202` 的 `usage_json` 已用 `calls=12`，只剩 2 次余量；历史上 cap=10 时触发两次 `上游调用次数超限（11 > 10）`（run `84274b0c` / `59deed0e`），两次都是末位 `target_user` 陪葬（步骤备注「任务失败时该步骤仍在执行」）。

3. **90 秒步骤预算装不下 8 席串行。** `constants.py:39` 为 90 秒，`ROLE_PARALLELISM = 4`（`constants.py:41`）全仓 grep 只有定义、零使用点，实际 `workflows/brainstorm.py:247` 串行 for。实测成功 run 8 席单席 5–15 秒、总计 81 秒 = 预算的 90%；run `4430cfff` 恰好在 90.0 秒被杀，前 3 席各 24–26 秒且全部 `MODEL_OUTPUT_INVALID`，第 4 席停在 running。

4. **预算闸门和账本用两把尺子。** 闸门用 `len//3` 估算（`services/budget_tracker.py:499-510`）：实测 `role_cto` system 共 2262 字符、`len//3` 记 754 tok，真实 1428 tok，只有 0.53×；结算却用 provider 真实 usage（`:259-305`）。结果 12000 的单次上下文闸门实际放到约 22600 tok，而 60000 的 run 账本按真值扣——实测成功 run 输入 42776 = 71%，任何一次步骤级重试（×2=85552）必然冲爆 60000。

5. **结构化输出契约自相矛盾。** `core/llm_client.py:387` 发 `strict: True`，但 `role_result_schema()` 顶层 required 只有 `role_code`（9 个属性缺 8 个），6 个 object 节点全部违反「strict 要求 required 覆盖全部 properties」。上游按 strict 校验就 400，而代码把任意 `LLMRequestError` 一律判成「不支持 json_schema」并永久降级（`:412-430`）；该缓存挂在实例上，实例却每个 Run 新建（`workflows/runner_drive.py:199`），所以每个 Run 都要重付一次 400。

6. **提示词自述的字段与 schema 差一个量级。** `core/role_prompts.py:129-155` 要求 `display_text<=320 字`、`claims 3–5 条`；pydantic 实为 6000 字与 `maxItems=12`（`constants.py:106-107`、`models_product.py:303-304`），差 18.75× 与 4×。`SCHEMA_REMINDER`（`:412-421`）只点名 18/37 个属性槽，`fact`/`severity`/`dimension`/`unverified_numbers` 一次没提。

7. **空输出也算成功。** `RoleResult` 除 `role_code` 外全部有默认值（`models_product.py:299-308`），`display_text=""` 照样通过校验，只在落消息时记一条 warning（`brainstorm.py:331`）。付费 8 次调用可以产出 0 条评审正文而状态仍 `succeeded`。

## P1

1. **`LLM_TIMEOUT_SECONDS` 与 `llm_max_retries` 是死配置。** 11 处工作流调用全部走 `_remaining_timeout` 的 90 秒（`brainstorm_support.py:148-154` 等 5 份复制），`llm_timeout_seconds` 只在 `llm_config_service.py:191` 的 test_connection 生效；`llm_max_retries` 全仓只有 `core/config.py:79` 定义与 `main.py:910` 回显，SDK 侧写死 `max_retries=0`（`llm_client.py:205`）。运维在面板看到 `max_retries: 3`，实际是 0。

2. **同一常量被复制 5 份。** `MAX_STEP_ATTEMPTS=2` 在 `runner.py:47`、`runner_drive.py:47`、`runner_outcome.py:47`、`runner_top.py:47` 各写一遍；`_remaining_timeout` 在 brainstorm/coach/audit/synthesis/loop 各写一遍（`brainstorm_support.py:148-154`、`coach.py:219-226`、`audit_support.py:245-253`、`synthesis.py:112-115`、`loop_support.py:145-148`），改一处不会传导。

3. **八席 74.8% 的提示词是同一段样板。** TONE 355 tok + PROTOCOL 743 tok = 1098 tok/席，八席合计 8784 / 11747 tok；每席独有 boundary 只有 293–529 字符（8-gram 独有比例 0.86–0.95）。按实测成功 run 42776 输入 tok 算，约 39% 是可复用的固定样板。设计席 boundary 里还塞了两组重复段落：`## 职责范围` 129 字符出现两次、`## 职责边界` 84/107 字符各一次（`role_prompts.py:167-188`），即 529 字符中约 236 字符是同一套话术的换视角复述。

4. **协议上限与业务上限不一致。** `COACH_SCHEMA` 的 `follow_ups maxItems=8`（`role_prompts.py:370`）vs `MAX_COACH_FOLLOW_UPS=2`（`:56`），靠 `workflows/coach.py:261-266` 事后截断补救。

5. **配额默认关闭且按周窗口。** `account_daily_token_limit` / `call_limit` 均为 0（`core/config.py:91-92`），`end_audit` 在免计名单（`quota_service.py:34-46`），`usage_since` 只扫最近 2000 条 Run（`:88-113`）——实测 `end_audit` 跑了 6 次、0 次计入。

## 用户想不到的 bug

1. **注入防护只覆盖 8/11 份提示词。** 围栏 `<<<USER_INPUT` 只在 `ROLE_RESULT_PROTOCOL`（`role_prompts.py:147`）里被解释；实测 `COACH_CLARIFY_PROMPT` / `SYNTHESIS_PROMPT` / `AUDIT_PROMPT` 中 `USER_INPUT` 出现次数均为 **0**，而这三条链路同样把用户文本包进围栏（`context_builder.py:485-499`）。库里 clarify 38 次、audit 相关 30 次、synthesis 1 次——围栏对模型只是噪声。

2. **`SCHEMA_REMINDER` 被当成最后一条 user 消息追加**（`role_prompts.py:471`）。recency 最贵的位置被一份字段名清单占据，而不是用户的问题；八席各调一次即多付 1640 tok。

3. **收紧 step_timeout 收不到单次调用。** runner 用 `budget.step_timeout_seconds` 算 `workflow_timeout`（`runner_drive.py:589-590`），工作流却用模块常量 `STEP_TIMEOUT_SECONDS=90` 算单次超时（`brainstorm_support.py:153-154`）。`3bfca2b0` 的 `usage_json` 记录 `step_timeout_seconds=240`，而代码路径上的硬上限仍是 90——单次调用分到的预算与预算快照可以相差 2.7×。

4. **上下文预算「丢小保大」。** droppable 填充遇到一条放不下就 `break`（`context_builder.py:625-634`），后面更小的单元一条都不再尝试。预算紧张时，明明能塞进去的短证据被一并丢弃。

## 优化空间

1. **共用样板只拼一次、前缀保持一致以命中缓存。** 现在 1098 tok/席重复 8 次、八席固定开销 13387 tok，占实测真实 run 输入的 39%。改法：入参只传 `boundary`，样板由 system 统一注入并保证八席前缀逐字节相同。

2. **三处 token 估算统一到一套。** 同一份 cto 提示词被算成 752（`llm_client.py:176-178`）、1293（`context_builder.py:138-144`，CJK≈1 的实现已经更准）、1428（真实）三个数，最大差 1.9×。改法：全仓只保留 `context_builder.estimate_tokens`。

3. **八席并行。** `ROLE_PARALLELISM=4` 已定义未用（`constants.py:41`），实测串行 81 秒、单席 5–15 秒；4 并发理论 30–40 秒，可把 90 秒步骤预算占用从 90% 降到 45%，同时给修复轮留出余量。

4. **fallback 改成按错误码切换且可回滚。** 现在只在整步失败后切（`runner_drive.py:117-135`）且切了不回滚，一次失败让后续 7 席全部按高成本模型计费；应改为「按错误码 + 按席位」决策并支持切回。

## 最狠的一条判断

这套八席评审不是「偶发失败」，而是**安全边际被算成了负数**：一次成功 run 就吃掉 14 次调用预算的 86%（12/14）和 90 秒步骤预算的 90%（81/90），任何一席多修一次、任何一步重试一次都会同时撞穿「上游调用数」和「run 输入 token」两条上限（42776×2 = 85552 > 60000），而唯一被设计用来兜底的模型在默认配置里是空字符串。所以本地库里 brainstorm 8 次只有 1 次干净成功（75% 不成功）不是模型能力问题，是**预算、超时、schema 三处契约各自比真实需求小一档，且没有任何一处做过端到端对账**。

## 量化附录

- 八席 system token：cto 1428 / designer 1639 / ops 1469 / target_user 1470 / art 1501 / client_dev 1433 / algo 1420 / qa 1387，合计 11747；加 `SCHEMA_REMINDER` 205 后八席固定开销 13387。
- `role_result_schema()`：37 个属性槽、878 tok、6 个 object 节点违反 strict 契约。
- 实测命令：`cd backend && PYTHONPATH=. python -m pytest tests -q -k "prompt or llm or model"` → 77 passed, 1016 deselected, 8.73s。
- DB 样本：`data/local_ui_review.db` 仅读；brainstorm 成功 1 / partial 1 / 失败 6，clarify 成功 18 / 失败 20。