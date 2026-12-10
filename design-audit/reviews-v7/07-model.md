# 07 模型组评审：提示词、角色行为与成本

评审范围：`backend/core/role_prompts.py`、`backend/workflows/*`、`backend/services/{reducer,context_builder,budget_tracker}.py`、`backend/domain/contracts/{constants,enums}.py`、`frontend/lib/*`。
只读评审，未改动业务代码。全部结论附 file:line。

---

## 1 现状

### 1.1 八位角色的提示词边界

| 角色 | 能说 | 不能说 | 证据 |
| --- | --- | --- | --- |
| ops 产品经理 | 问题定义、用户价值、取舍、方案方向 | 不评判具体实现难度（那是开发职责） | `role_prompts.py:237-250` |
| designer 前端设计师 | 界面可用性、信息架构、交互路径 | 不评判后端实现与数据模型 | `role_prompts.py:214-235` |
| art 美术组 | 视觉风格、氛围、识别度 | 不得用「高级感」「科技感」这类空词 | `role_prompts.py:267-280` |
| cto 服务端开发 | 接口、数据模型、性能、可行性 | 不评判商业模式（那是产品经理职责） | `role_prompts.py:200-212` |
| client_dev 客户端开发 | 端侧实现、兼容性、落地成本 | 不评判视觉风格与产品方向 | `role_prompts.py:282-294` |
| algo 算法组 | 模型能力、数据依赖、效果边界 | 不评判排期与商业价值 | `role_prompts.py:296-308` |
| qa 测试组 | 验收标准、边界条件、回归风险 | 不评判产品方向 | `role_prompts.py:310-322` |
| target_user 目标用户代表 | 第一人称体验反馈、真实困惑 | 不得扮演专家给方案、不得声称已确认事实 | `role_prompts.py:252-265` |

结构事实：8 个角色的 system 消息 = `TONE_PREAMBLE + 角色边界 + ROLE_RESULT_PROTOCOL`（`role_prompts.py:394-408`）。TONE 约 350 字、PROTOCOL 约 1400 字被逐字复制 8 份，角色专属段落仅 250–400 字，即**单角色提示词约 2100 tokens，其中约 85% 与其他七个角色完全相同**。

### 1.2 每轮发言长度

- 协议上限：`display_text` ≤ 6000 字（`constants.py:93`、`models_product.py:303`）。协议正文亦按此写（`role_prompts.py:131`）。
- 同一份提示词末尾追加的 `SCHEMA_REMINDER` 又要求 `display_text` ≤ 320 字（`role_prompts.py:459-470`）。**同一角色被同时要求 6000 与 320，两者相差 18 倍。**
- 结构化配额：claims ≤12、option_proposals ≤3、critical_issues ≤4、uncertainties ≤4、experiments ≤3、refs ≤8（`role_prompts.py:176-192`）。
- token 侧：单角色输出 1500（`constants.py:20`、`brainstorm_prompts.py:24`）；合成 2200（`constants.py:21`）；教练 900（`coach.py:58`）。

### 1.3 上游调用预算

- 单 run 上限：调用 14 次、输入 60000 tokens、输出 14000 tokens（`constants.py:22-25`）。
- 一轮 `target=all` 的正常开销：8 角色 + 合成 1 + 复核 2 = 11 次（`brainstorm.py:246-266`、`synthesis.py:588-598`、`synthesis.py:70`）。
- 设计出的修复路径：每角色至多 2 次（`brainstorm_prompts.py:28`），合成侧 1 次修复 + 2 次复核，最坏 **8×2+4 = 20 次 > 14**。
- 档位：lean 上游 6 次、frugal 4 次（`constants.py:59-83`），**均小于 8 位角色的下限**。
- 输入侧账：8 × 12000 上下文上限 = 96000 > 单 run 60000（`constants.py:19,22`）。
- 输出侧账：8 × 1500 + 2200 = 14200 > 单 run 14000（`constants.py:20-23`）。
- 执行方式：**串行** `for role_code in roles: await _run_role(...)`（`brainstorm.py:246-266`）；`ROLE_PARALLELISM = 4` 全仓仅定义、无使用点（`constants.py:28`）。

### 1.4 失败重试与降级

- 角色级：首轮 + 至多一次修复，修复时回喂错误（`brainstorm_role.py:176-235`、`brainstorm_prompts.py:32-37`）。
- 错误分级：429/超时/5xx 为可重试，400/401/403/404 不可重试（`llm_client.py:11-13`）；可重试的 LLMError 只让该角色本轮失败并继续（`brainstorm_role.py:304-327`），不可重试直接抛出。
- 步骤级：每步至多 2 次尝试（`runner_drive.py:47`），耗尽后标记 step failed（`runner_drive.py:499-505`）。
- 主持人：首轮 + 1 次修复，仍失败则确定性降级 `_fallback_synthesis` 并置 degraded（`synthesis.py:263-305`、`synthesis.py:154-184`），对外消息加「【降级】主持人不可用」（`synthesis.py:467-468`）。
- 复核：任何失败只记 warning，不影响归并结论（`synthesis.py:307-330`）。
- 教练：两次不可用则走确定性提问模板（`coach.py:279-295`）。
- 预算：超限在 `begin_call` 即拒绝、不发请求（`budget_tracker.py:225-257`）。

### 1.5 教练 / 面试官 / 主持人职责

- 教练：一次只推一个主题、1 主问 + 最多 2 追问、单条 ≤200 字、brief 四字段齐才置 `brief_ready`（`role_prompts.py:82-120`），最多 6 轮（`coach.py:61`）。
- 面试官：六维度、每次只问一个问题、2–3 句、最终输出 JSON 报告（`role_prompts.py:368-388`、`audit_prompts.py`）。
- 主持人：归并冲突最多保留 2 个，degraded 时不得声称已综合（`role_prompts.py:328-366`）。

---

## 2 评分

| 维度 | 分数 | 判据 |
| --- | --- | --- |
| 角色区分度 | 42 | 85% 文本共用、同一 TONE、同一协议、temperature=0.2、前端八角色同色（`types.ts:49-59`） |
| 发言质量约束 | 58 | 禁吹捧、引用纪律、number_guard 都在；但 6000/320 自相矛盾、无实际长度校验 |
| 成本控制 | 35 | 中文 token 低估 3 倍、预算上限覆盖不了重试路径、lean 档必然失败、并发未启用 |
| 失败韧性 | 62 | 角色级隔离、主持人确定性降级、教练兜底齐全；但部分成功不归并、用户侧无细分提示 |

---

## 3 问题清单

格式：`问题`｜`证据(file:line)`｜`为什么错`｜`改成什么`

### P0

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 八角色共用 85% 提示词，实质是同一段文本换皮 | `role_prompts.py:394-408` | 角色差异仅 250–400 tokens，temperature=0.2 进一步压平，八人说得出差异靠运气 | 共用协议只发一次，每角色压缩为「立场一句 + 禁区三条 + 必答一问」≤5 行 |
| display_text 上限 6000 与 320 并存 | `constants.py:93` vs `role_prompts.py:459-470` | 模型只能二选一，输出长度不可控，直接打穿输出预算 | 收敛为单一真源 600 字，删除 SCHEMA_REMINDER 中的重复约束 |
| 修复轮预算不足 | `constants.py:24-25` vs `brainstorm_prompts.py:28` | 最坏 20 次 > 14，越重试越早触顶，修复机制形同虚设 | 上限改 24 或把修复并回首轮（一次调用要求自检） |
| lean/frugal 档跑不完 8 角色 | `constants.py:59-83`、`brainstorm_support.py:157-163` | `ensure_required_calls` 直接拒，`target=all` 在 lean 档 100% BUDGET_EXCEEDED | 档位绑定角色数：lean 只允许 ≤3 角色 |
| 单 run 输入账 96000 > 60000 | `constants.py:19,22`、`brainstorm.py:246-266` | 第 5–6 个角色开始撞 CONTEXT_TOO_LARGE，轮次越大越早死 | 单角色上下文降到 6000，或用剩余预算动态裁剪 |
| 中文 token 被 `//3` 严重低估 | `budget_tracker.py:505-515` vs `context_builder.py:138-144` | 中文一字≈1 token，此处三字算一个，预算形同虚设 | 统一调用 `estimate_tokens` |

### P1

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| designer 边界整段重复两遍且口径不同 | `role_prompts.py:218-235` | 同一「职责范围/边界」写两次，一次讲可用性一次讲体验，模型收到互相竞争的两套优先级 | 删重复段，只留「界面可用性 + 交互路径」一套 |
| TONE 写死两句口头禅，八角色同一开场腔 | `role_prompts.py:60-76` | 「这有个问题：」「这点成立。」被硬编码，所有人用同一句式发言，是抢话与复读的结构性来源 | 口头禅移出 TONE，改为「禁止以下开场」的黑名单 |
| SCHEMA_REMINDER 每次调用都追加 | `role_prompts.py:473-494` | 每轮多付 8×约 300 tokens，且与协议正文冲突 | 并入 PROTOCOL，一次给全 |
| TARGET_USER 边界只靠自称约束 | `role_prompts.py:252-265`、`brainstorm_role.py:139-150` | 校验只补 `simulated_perspective=true`，不校验是否第一人称、是否给出专家方案 | 加内容级校验：必须含第一人称、不得出现方案句 |
| 非结构化返回兜底只有一层且先白付一次 400 | `llm_client.py:378-440` | 供应商拒绝 json_schema 时先失败一次再降级 json_object，schema 已丢 | 直接 json_object + 本地 pydantic 校验 |
| 部分成功不自动归并 | `brainstorm.py:374-376` | 用户拿到半轮结论后没有下一步，只能手动再发 | 部分成功也排 synthesis，并标 degraded |
| 失败后用户只见通用文案 | `chatNotices.ts:66-77` | 角色级失败被兜底句吞掉「上一次任务执行失败，可重试上一步」 | 展示「哪几位角色失败 + 原因」清单 |
| follow_ups schema 允许 8 个，提示词只允许 2 个 | `role_prompts.py:411-425` vs `:54` | 模型可合法绕过「最多 2 追问」 | `maxItems` 改 2 |
| EXPERT_ROLES 后端 4 个、前端 8 个 | `constants.py:132` vs `contracts.enums.generated.ts:236` | 复核人候选永远是 (cto, designer, ops, target_user)，后加入四角色永不复核 | 统一为 8 个，`_reviewer_roles` 同步 |
| 成本随轮数单调增长且只截断不摘要 | `context_builder.py:97-107` | 20 条 × 2000 字远超 12000，越聊越砍，砍掉的是最早的决策依据 | 超阈值走滚动摘要，保住决策与未决问题 |

### P2

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| ROLE_PARALLELISM=4 是死常量 | `constants.py:28` | 声明并发、实际串行，墙钟时间是设计值的 4 倍 | 实现并发或删常量 |
| 八角色前端同一个颜色 | `types.ts:49-59` | 区分度只靠文字标签，扫读困难 | 给八角色分配色板 |
| 「不 X（那是 Y 的职责）」八个边界同一修辞模板 | `role_prompts.py:200-322` | 8/8 复刻同一句式，是提示词层面的 AI 腔 | 换成每角色一条具体、可判定的禁令 |
| 输出满配 14200 > 单 run 14000 | `constants.py:23` | 满输出必撞线，且撞线发生在最后一个角色 | 见 P0-2，压低单角色输出 |

> 关于「不是 X 而是 Y」：`role_prompts.py` 全文 grep 无该句式匹配。等价对偶结构出现在 `role_prompts.py:229`（「并不是同一个问题」）；更普遍的 AI 腔是上面最后一条的「不 X（那是 Y 的职责）」模板与 TONE 里写死的两句口头禅。

---

## 4 三条最省成本的改动

1. **共用 TONE + PROTOCOL 提为可缓存前缀，删掉重复 SCHEMA_REMINDER**：预计省输入 **25%–30%**。依据：8 角色共用段约 13.6K tokens 加 reminder 约 2.4K，占单轮输入约三分之一，前缀缓存命中按一折计价。
2. **display_text 上限 6000 改 600、单角色输出 1500 改 700**：预计省输出 **45%–50%**。依据：`MAX_RUN_OUTPUT_TOKENS=14000` 当前被 8×1500+2200=14200 打满，改成 700 后降到 7800。
3. **lean/frugal 档按 `MAX_AUTO_ROLES=3` 限角色**：预计省调用 **50%–60%**。依据：11 次降到 4–5 次；现有 `select_roles` 的 auto 分支已能把 3 角色选准（`reducer.py:360-400`）。

---

## 5 结论

**不值这个价**——钱主要花在八份重复文本、一份没人读的长协议和一次会被预算拦下的重试上，而不是花在让八个角色真的说出不同的话。
