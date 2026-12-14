# 07 · 模型组审查：提示词、角色区分度、成本与韧性

范围：`backend/core/role_prompts.py`、`backend/workflows/runner_drive.py`、`backend/core/config.py`、`backend/services/llm_config_service.py`；旁证 `brainstorm.py`、`brainstorm_role.py`、`reducer.py`、`constants.py`、`llm_client.py`、`budget_tracker.py`。token 数为 tiktoken cl100k_base 实测。

## 一、四维评分

| 维度 | 分数 | 判据 |
| --- | --- | --- |
| 角色区分度 | **40** | 单席 system 1,708–1,960 tok，其中 1,419 tok 八席逐字相同（79.3%）；真正属于角色的 289–541 tok、均值 370；八席同一句身份、同一 temperature 0.2、同一份 JSON 骨架。 |
| 发言质量约束 | **65** | 引用纪律、confidence 自评、注入防护、边界四句都写对了；但两套互斥长度上限（`:132` 允许 6000 字，`:461-472` 只许 320 字）让协议自废，`display_text` 没有最小长度。 |
| 成本控制 | **42** | 单轮固定开销 28,635 tok，其中 25,672 tok（89.7%）逐字重复；schema 每席重发 1,550 tok；全仓无前缀缓存；中文 token 估算 len//3 低估约 3 倍。 |
| 失败韧性 | **72** | 角色级降级、修复轮、事后预算比对齐全；但升档模型改共享 client 且不回退、BYOK 下兜底模型永不生效、角色层吞掉可重试错误、修复轮实际只剩 30s。 |
| 综合 | **55** | 四维简单平均，失分集中在「共享文本过重」与「兜底链路断裂」两个根因。 |

## 二、提示词怎么拼装、共享多少

单一来源 `role_prompts.py:396-410`（`PROMPTS["v1"]`），八席按 `:399-406` 拼成 `TONE_PREAMBLE + 角色边界 + ROLE_RESULT_PROTOCOL`，不做任何按角色重排。

注入链路：`brainstorm_prompts.py:_role_messages` → `build_role_messages`（`role_prompts.py:475-496`）。system 用拼装全文（`:486`），bundle 里的 `system` 分节在 `:488-489` 被显式丢弃，末尾再追加 `SCHEMA_REMINDER` 当最后一条 user 消息（`:495`）。

调用参数（`brainstorm_role.py:166-173`）：`json_schema=RoleResult.model_json_schema()`、`max_output_tokens=1500`、`temperature=0.2`。八席串行（`brainstorm.py:247-253`），只有 `target=all` 才全跑（`reducer.py:376-377`），默认 auto 只有 1–3 席（`reducer.py:262`）。

共享文本：TONE_PREAMBLE（`:60-76`）355 tok + ROLE_RESULT_PROTOCOL（`:127-196`）1,064 tok = **1,419 tok/席**，占单席 system 的 72.4%–83.1%。角色独有段 289–541 tok；设计师席因 `:216-237` 里塞了两组「职责范围 / 职责边界」（220/225 与 229/234），最长 1,960 tok。

## 三、量化：8 席 × 每轮的重复 token

| 项 | 单次 | 8 席合计 | 说明 |
| --- | --- | --- | --- |
| system 里逐字共享段 | 1,419 tok | **11,352** | TONE 355 + PROTO 1,064，占八席 system 总量 14,315 的 79.3% |
| 各席独有的角色段 | 289–541 tok | 2,963 | 仅占 20.7%，八席真正的差异只在这一块 |
| `RoleResult` JSON Schema | 1,550 tok | **12,400** | 与 `:127-196` 文字协议描述同一份契约，等于同一件事说两遍 |
| `SCHEMA_REMINDER` | 240 tok | 1,920 | `:461-472` 逐字相同，还带另一套长度上限 |
| 单轮固定开销 | 3,539 tok | **28,635** | 其中 25,672 tok（89.7%）逐字重复，可缓存、可去重 |
| 上下文材料（定义/状态/对话/证据） | ≤12,000 tok | 同一批材料八席各读一遍 | 上限只卡单次调用（`constants.py:20`），不卡八席总量 |

八席逐字共享的原句（改一处即可改八席，这是同腔的真正源头）：

| 行号 | 逐字原文（节选） |
| --- | --- |
| `role_prompts.py:62` | 你是客观、冷静、直白的产品评审者。职责是发现问题，而非赞美。 |
| `:75` | 语气是设计评审中严格但公正的资深评审者 |
| `:76` | 说中文。使用简洁专业的中文表达，不啰嗦不凑字 |
| `:129` | 只输出一个 JSON 对象，不要 markdown 代码块，不要任何解释文字 |
| `:183`、`:188`、`:189`、`:190` | 引用纪律、confidence 自评、「不要输出 API Key、内网地址或外部链接」、禁 32 位 ID |
| `:192-196` | 边界四句：你只提供本角色视角下的候选结论；不得声称已经确认产品事实 等 |
| `:461-472` | 再确认一次输出契约……（全文 240 tok，末尾单独一次 user 消息） |

同腔机制四条：

1. **先声夺人**：`:62` 把八种职业统一成「产品评审者」，目标用户席（`:254-267`）要求第一人称真人说话，一路被这句掰回第三人称评级腔。
2. **同构输出**：同一 JSON 骨架 + `temperature=0.2` + `:71-73` 指定句式（「这有个问题：」「这点成立。」），八席材料可直接互换粘贴。
3. **全员免责**：`:183-188` 与八个边界段里 15 处「不评判 X（那是 Y 的职责）」叠加，每席先把不确定写进 `uncertainties`，`claims` 空心化。
4. **身份相消**：15 处推诿在成本预算、合规安全、增长分发三块留下空洞——`designer`（`:225`、`:234`）与 `ops` 都把成本让给服务端与 CTO，安全只有 `qa` 一句沾边，增长只有 `ops` 一句。

## 四、问题清单

| 级别 | 位置 | 现象 | 后果 | 改法 |
| --- | --- | --- | --- | --- |
| P0 | `role_prompts.py:60-76` | 八席共用同一段「你是产品评审者」语气与禁止清单 | 八个声音变一个声音，用户席、销售席、艺术席全部评审官化 | 共享段只留 3 行硬约束（禁赞美、禁感叹、禁程度词）；「评审者」身份句删除，改由每个边界首句自报职业 |
| P0 | `role_prompts.py:461-472` vs `:127-196` | 两套互斥上限：6000/500/12 条 vs 320/100/5 条，且以最后一条 user 消息发送 | recency 生效，模型只听末尾那套，system 协议形同虚设，还按 8 次计费 | 删掉 REMINDER 里全部数字，只留字段名与「不要用别名」；长度上限统一写在 PROTO 一处 |
| P0 | `role_prompts.py:216-237` | 设计师席有两组「职责范围 / 职责边界」（220/225 与 229/234），成本归属两处措辞冲突 | 前端设计师在「界面可用性」与「用户体验」之间摇摆，输出两套标准 | 删 229-237 整段保留 220-227；`:226` 统一为「不评判实现成本与架构（那是服务端开发与算法组的职责）」 |
| P0 | `role_prompts.py:254-267` | 目标用户席要求第一人称 2–3 句真人话，但 `:62-76` 要求冷静评审腔 | 圆桌上最该有活人味的一席被压成第三人称摘要，八席彻底同质 | 该席单独一套语气：只说顾虑、现在怎么做、愿不愿换；`display_text` 硬下限 80 字 |
| P1 | `role_prompts.py:399-406` | 共享段夹在角色段中间，前缀只有 355 tok | 供应商 1024 tok 前缀缓存永远命不中，八次全价 prefill | 拼装顺序改为 TONE → PROTO → 角色边界，把 1,419 tok 共享前缀整体前置且字节一致 |
| P1 | `brainstorm_role.py:166-173` | 每席都发 `RoleResult.model_json_schema()`（1,550 tok），与文字协议重复 | 八次共 12,400 tok 只为重申同一契约 | schema 与文字协议二选一；留 schema，把 PROTO 压到 10 行以内 |
| P1 | `runner_drive.py:117-136`、`:198` | 兜底模型只在平台共享 Key 下启用，而 BYOK 下 `client_kwargs` 必非空（`llm_config_service.py:77-89`） | `llm_fallback_model` 永远不生效，配置是装饰品 | 判断改成「是否显式关闭」而非「是否有 kwargs」；BYOK 也允许同 base_url 内切第二模型 |
| P1 | `brainstorm_role.py:304-327` | 角色层吞掉全部可重试 `LLMError` 并返回 outcome 不抛 | `runner_drive.py:666-676` 的步骤重试与 `:668` 的模型升级在这条路径上永不执行 | 5xx/超时改为向上抛由 runner 重试并升档；只有 429 留在角色层做「本轮跳过」 |
| P1 | `runner_drive.py:131-132` | 升档直接改共享 `client.model`，且从不回退 | 一旦升档，本轮剩余每席都用慢/贵模型，恰在上游刚失败时放大成本 | 升档做成 per-call 参数只给失败那一席，或该席结束即恢复 `client.model` |
| P1 | `constants.py:39`、`:40`、`config.py:78` | 三层超时不对齐：单次 60s、步骤 90s、整轮 300s；一席最多两次调用（`brainstorm_role.py:176-235`） | 首轮吃满 60s 后修复轮只剩 30s，修复几乎必然超时并被判 `RUN_DEADLINE_EXCEEDED` | 单次调用降到 25s，修复轮独立 35s 预算；修复失败只降级该席（已有 partial 机制） |
| P1 | `constants.py:75-95` | 档位与八席互斥：lean 上限 6 次、frugal 4 次，`target=all` 需 8 次，standard 14 次而八席各修一次就是 16 次 | 收紧档位后全员圆桌在 `brainstorm.py:227` 预检直接 `BUDGET_EXCEEDED`，开不了跑 | 预算按「每席允许调用数 × 席位数」动态计算，或给 `target=all` 单独档位（≥12） |
| P1 | `role_prompts.py:495` | `SCHEMA_REMINDER` 作为最后一条 user 消息，同时携带长度指令 | 系统提示与末尾指令打架，模型几乎总听末尾 | REMINDER 只写字段名与「不要别名」，不写任何数字；强调顺序在 system 内重复而非新增消息 |
| P2 | `models_product.py:303` | `display_text` 只有 `max_length`、默认空串，无 `min_length`；校验（`brainstorm_role.py:108-136`）也不查空 | 七席可以交空串而整轮算成功，圆桌出现空卡 | 加 `min_length`（如 120），或对非目标用户席空文本直接触发一次修复 |
| P2 | `budget_tracker.py:499-509`、`llm_client.py:176-178` | 估算用 `len//3`，中文真实约 1.1 tok/字 | 低估约 3 倍，`12000` 输入闸门（`llm_client.py:225-252`）实际放行 3 倍量，成本闸门失效 | 按字符类别估算（ASCII/3、非 ASCII/1.1），或用 provider 返回的 `prompt_tokens` 回写下次预算 |
| P2 | `llm_client.py:381-430` | 不支持 `json_schema` 时先吃一次 400 再重发整段 prompt；`_json_schema_supported` 只缓存在 client 实例，每个 Run 新建 client | 每轮首个失败调用白付一次 3,500 tok | 把该标记落到账户配置（`llm_config_service` 已有 `disable_reasoning` 同表可加列），一次学习全局生效 |
| P2 | `config.py:79` | `llm_max_retries=3` 是死配置（SDK 实际 `max_retries=0`，`llm_client.py:200-207`；真正重试是 `MAX_STEP_ATTEMPTS=2`，`runner_drive.py:47`），只被 `main.py:905` 读来展示 | 运维以为有三层重试，实际只有一次立即重试、无退避无抖动 | 删除该配置，或改名 `step_retry_attempts` 接真实路径并加指数退避 |

## 五、三条可直接粘贴的提示词改造

1. **目标用户席独立语气**（替换 `TARGET_USER_ROLE_BOUNDARY` 首段，`role_prompts.py:254-256`）：你是一个真实使用者，不说评审话。只写三件事：我现在怎么凑合做、我为什么不肯为这个换一次手、什么条件下我愿意试。不写风险清单、不写建议、不写行业判断，80 字以上，第一人称。
2. **共享语气段瘦身**（整段替换 `role_prompts.py:60-76`）：不写赞美与感叹，不用「很」「非常」「特别」这类程度词；每个结论后面必须跟一个能被证伪的条件（如果某个前提不成立，这条结论就作废）。中文短句，不解释自己是谁；不要用「这有个问题：」「这点成立。」这类固定句式，换着说。
3. **统一输出上限**（整段替换 `role_prompts.py:461-472`）：再确认一次输出契约：字段名只能用 role_code/display_text/claims/option_proposals/critical_issues/uncertainties/suggested_experiments/simulated_perspective，claims 内只能用 local_id/kind/text/evidence_refs/source_message_ids/confidence_level/confidence_reason，不要用 claim_id/content/confidence 别名。数量与长度上限见 system 提示，此处不再重复。

## 六、最狠的一条判断

这套系统的「8 席」只是一个循环次数，不是一个组织：79.3% 的提示词逐字相同、同一 temperature、同一份 JSON 骨架、同一句「你是产品评审者」，真正属于角色的平均只有 370 tok，所以圆桌上的分歧不是立场分歧，而是同一模型在同一提示下的采样噪声；主持人把噪声当冲突去调和，用户看到的是八个「我」在互相复述，产品最贵的部分（多角色对抗）实际从未发生。最该重写的不是八个角色边界，而是共享段 `role_prompts.py:60-76` 与 `:127-196`——它决定了八席是八个职业，还是八个副本。
