# 07 文案审计（seminar-v2 · copy）

抽样 9 个文件、3542 行、297 段面向用户的中文文案：`frontend/app/page.tsx`、`frontend/app/product/page.tsx`、`frontend/app/login/page.tsx`、`frontend/components/brief/BriefCard.tsx`、`frontend/components/auth/*.tsx`、`frontend/app/session/[id]/audit/page.tsx`、`frontend/components/audit/AuditViews.tsx`。只读，未改一行产品代码。

## 0. 结论

综合 65 / 100。骨架成立：「先过审，再上线。」准确、有重量，编辑部腔站得住。
拖分的不是文采，是三件可定位的事：同一个东西四个叫法；六维审计在两页给了两套维度名；内部术语（回执、兜底、收尾）直接漏到界面。
前两件是硬伤，改文案即可修，不动产品结构。

## 1. 计数

| 项目 | 数量 | 说明 |
|---|---|---|
| 问句 | 0 处标点 / 1 处句式 | 9 个文件里问号出现 0 次；疑问句式 1 处：`frontend/app/page.tsx:277`「你在决定什么」。抽样范围外另有 6 处问句（会话中止、删除会话、离开确认、清除配置、闭环输入占位、简报冲突），其中 `frontend/lib/briefDraft.ts:71` 整句为「服务端已更新，是否覆盖或丢弃本地草稿？」（逐字，违规例证），经 `frontend/components/brief/BriefCard.tsx:94` 进入界面。 |
| 感叹号 | 0 处 | 感叹号在抽样文件 0 次，frontend 目录扫描 0 次。这条约束守得干净。 |
| 超 40 字长句 | 23 处 | 自动切分检出 19 处，跨行拼接补 4 处。前 13 处见 1.1，其余 10 处是模板插值撑起的标签行，不是句子。 |
| 术语不一致 | 8 组 | 见 1.2。最重的一组：六维审计有两套完全不同的维度名。 |
| 空话 | 11 处 | 见 1.3。分布高度集中：审计页 5 处、简报卡 2 处。 |

### 1.1 超 40 字长句（前 13）

| 位置 | 字数 | 病灶 |
|---|---|---|
| `frontend/app/session/[id]/audit/page.tsx:812` | 135 | 元信息行并列产品版本与审计版本，没有一条能支撑判断。 |
| `frontend/components/audit/AuditViews.tsx:186` | 115 | 一行塞题数、结束原因、生成方式三种信息。 |
| `frontend/components/brief/BriefCard.tsx:202` | 86 | 报错句把「必填」「缺哪几项」「字段名」压进一句。 |
| `frontend/app/product/page.tsx:91-93` | 64 | 三个动作加一个结论，用冒号硬接。 |
| `frontend/app/session/[id]/audit/page.tsx:768` | 76 | 讲门槛却给分数，读者要自己算差值。 |
| `frontend/components/audit/AuditViews.tsx:691-693` | 74 | 两句都是内部实现（题数上限、版本绑定）。 |
| `frontend/components/audit/AuditViews.tsx:82` | 66 | 三个补救动作串在一句里。 |
| `frontend/components/audit/AuditViews.tsx:182` | 67 | 两个分句各带数量，要回看前半句才对位。 |
| `frontend/components/audit/AuditViews.tsx:370` | 62 | 把占位机制写进用户提示。 |
| `frontend/app/session/[id]/audit/page.tsx:846` | 58 | 两个版本概念并列，无一句解释。 |
| `frontend/components/audit/AuditViews.tsx:180` | 46 | 口语连接词「六维里」加四字公文，节奏散。 |
| `frontend/app/product/page.tsx:198-199` | 46 | 两句都在说「方法论很好用」，无一具体。 |
| `frontend/components/brief/BriefCard.tsx:425` | 45 | 占位符里重复字段名与用法说明。 |

### 1.2 术语不一致（8 组）

| 组 | 同一个东西 | 现有叫法 | 收敛为 |
|---|---|---|---|
| 1 | 工作台 | 工作台 `frontend/app/session/[id]/audit/page.tsx:541`、决策台 `frontend/components/auth/LoginForm.tsx:256`、决策空间 `frontend/app/page.tsx:312` 与 `frontend/app/product/page.tsx:99` | 工作台 |
| 2 | 一次使用行为 | 会话 `frontend/app/page.tsx:162`、推演 `frontend/app/page.tsx:252`、脑暴 `frontend/components/brief/BriefCard.tsx:351`、决策空间 `frontend/app/product/page.tsx:99` | 会话（名词）/ 推演（过程）/ 脑暴（阶段名） |
| 3 | 八个角色 | 专家 `frontend/app/page.tsx:50`、席位 `frontend/app/page.tsx:233`；人名两套：`frontend/app/page.tsx:38-45` 与 `frontend/app/login/page.tsx:45` | 席位，人名以 `frontend/app/page.tsx:38-45` 为准 |
| 4 | 六维名称 | 第一套 `frontend/app/product/page.tsx:204`；第二套 `frontend/app/page.tsx:234` 与 `frontend/app/login/page.tsx:49` | 第一套六名 |
| 5 | 审计之后 | 闭环工作室 `frontend/app/session/[id]/audit/page.tsx:555`、闭环 `frontend/app/page.tsx:53`、收尾 `frontend/components/audit/AuditViews.tsx:520` | 闭环工作室（页面）/ 闭环（流程） |
| 6 | 审计产出 | 报告 `frontend/components/audit/AuditViews.tsx:251`、评估报告 `frontend/components/audit/AuditViews.tsx:692` | 报告 |
| 7 | 结论依据 | 证据 `frontend/app/page.tsx:333`、论据 `frontend/components/audit/AuditViews.tsx:352`、来源 `frontend/components/audit/AuditViews.tsx:289`、出处 `frontend/components/audit/AuditViews.tsx:268` | 证据 / 来源（文件链接）/ 论据（推理） |
| 8 | 状态标签 | 简报与字段共用「待确认」「已确认」`frontend/components/brief/BriefCard.tsx:23-28` 与 `:37-41`；维度判定「已支撑」`frontend/app/product/page.tsx:142` 对「支撑」`frontend/components/audit/AuditViews.tsx:321`，「存在缺口」`frontend/app/product/page.tsx:144` 对「缺口」`frontend/components/audit/AuditViews.tsx:195` | 简报级与字段级加前缀；维度判定全站只留一套字面 |

### 1.3 空话（11 处）

| 位置 | 原文（逐字） | 为什么是空话 |
|---|---|---|
| `frontend/app/page.tsx:351` | 每一步都留下可判定的产物：问题定义、角色提问、结构化画布、六维审计、闭环落地。 | 上方 01–05 已逐条列过，此处重复目录。 |
| `frontend/app/product/page.tsx:198` | 无需学习复杂框架，方法论已经嵌进对话、审计与闭环三段流程。 | 删掉后读者不丢失信息。 |
| `frontend/components/audit/AuditViews.tsx:235` | 导出内容与下方报告同源，未做二次改写 | 描述实现细节，导出时不需要。 |
| `frontend/components/audit/AuditViews.tsx:245` | 基于当前产品版本重新发起一轮审计 | 按钮已写「重新审计」，这句把动作再说一次。 |
| `frontend/components/brief/BriefCard.tsx:273` | 七个字段还都是空的。填完必填项就能开始推演。 | 空态本身在说「空」，前半句是重复；「七个」是内部结构。 |
| `frontend/components/brief/BriefCard.tsx:425` | 填写${BRIEF_FIELD_LABELS[field] ?? field}，一句话即可 | 字段名已在标签处，占位符再写一次「填写 X」是同义重复。 |
| `frontend/app/session/[id]/audit/page.tsx:325` | 重试未成功，请查看错误提示后重试。 | 前半句宣布失败，后半句让用户再失败一次。 |
| `frontend/app/session/[id]/audit/page.tsx:806` | 结束 / 取消是控制动作：若当前仍有生成任务在跑，回执状态为「{controlStatusHint("scheduled")}」。 | 「控制动作」「回执」是后端词，拿不到可执行信息。 |
| `frontend/components/auth/AuthGate.tsx:70` | 登录状态校验超时（网络不稳），已先按已登录继续；若提示未登录请重新登录。 | 前后半句互相取消。 |
| `frontend/components/audit/AuditViews.tsx:97` | 技术详情（给开发看） | 给读者贴标签，等于说这段你读不懂。 |
| `frontend/app/session/[id]/audit/page.tsx:768` | 至少回答 ${MIN_ANSWERS_TO_END} 题后才能生成报告（当前 ${answeredNow}/${MIN_ANSWERS_TO_END}） | 按钮已置灰，括号分数是给自己看的。 |

## 2. 评分

| 准则 | 分数 | 判据（实测） |
|---|---|---|
| 准确性 | 72 | 六维名称两套、席位名两套、流程步数 4 与 5 并存；无错字，无与功能相反的事实描述。 |
| 简洁度 | 66 | 297 段文案里 23 处超 40 字；同一卖点两页各写一版：`frontend/app/page.tsx:52` 与 `frontend/app/product/page.tsx:38` 前半句逐字相同、后半句各写一处。 |
| 术语一致性 | 48 | 工作台有 4 个叫法；证据、论据、来源、出处四词交叉；简报与字段两层共用「待确认」「已确认」。 |
| 语气 | 70 | 短句有力（`frontend/app/page.tsx:205-207`「先过审，再上线。」）；但 `frontend/app/page.tsx:372`「结构化，不是聊天记录」用了被明令禁止的否定式对照，`frontend/app/session/[id]/audit/page.tsx:806` 把状态机语言写进正文。 |
| 可操作性 | 74 | 按钮多为动词开头、对象明确；但同页三处「重试生成报告」，`frontend/components/audit/AuditViews.tsx:749`「返回工作台调整方案」与 `:779`「返回工作台」写法不一，`:582`「没答完，先看结论」与实际动作（重试继续）不符。 |
| 综合 | 65 | 加权：准确 25%、术语 25%、可操作 20%、简洁 15%、语气 15%。 |

## 3. 问题清单（30 条）

| 级别 | 原文（逐字，带位置） | 改为 |
|---|---|---|
| P0 | `frontend/app/page.tsx:372`「结构化，不是聊天记录」 | 「对话沉淀成结构化产物」 |
| P0 | `frontend/app/page.tsx:234`「证据、用户接受、落地成本逐项判定」 | 「问题有效性、方案有效性、技术风险、商业可行性、用户采用、执行风险」 |
| P0 | `frontend/app/login/page.tsx:49`「审计维度：证据、用户接受、落地成本逐项判定」 | 「审计维度：问题有效性、方案有效性、技术风险、商业可行性、用户采用、执行风险」 |
| P0 | `frontend/app/login/page.tsx:45`「常驻席位：产品经理、前端设计、美术、服务端、客户端、算法、测试、用户」 | 「常驻席位：产品经理、前端设计师、美术组、服务端开发、客户端开发、算法组、测试组、用户」 |
| P0 | `frontend/app/page.tsx:312`「正在建立决策空间」 | 「正在创建会话」 |
| P0 | `frontend/app/product/page.tsx:99`「进入决策空间」 | 「进入工作台」 |
| P0 | `frontend/components/auth/LoginForm.tsx:256`「登录决策台」 | 「登录工作台」 |
| P0 | `frontend/app/product/page.tsx:196`「四步完成一次产品闭环」 | 「四步走到审计入口」（该页只展示四步，闭环为第五阶段） |
| P0 | `frontend/components/audit/AuditViews.tsx:97`「技术详情（给开发看）」 | 「技术详情」 |
| P0 | `frontend/components/auth/AuthGate.tsx:70`「登录状态校验超时（网络不稳），已先按已登录继续；若提示未登录请重新登录。」 | 「网络不稳，登录状态未校验，本次按已登录继续。」 |
| P0 | `frontend/app/page.tsx:277`「你在决定什么」 | 「要决定的事」（去疑问句式） |
| P0 | `frontend/app/session/[id]/audit/page.tsx:325`「重试未成功，请查看错误提示后重试。」 | 「重试失败，原因见上方提示」（同文另见 `:354`、`:397`、`:412`） |
| P1 | `frontend/app/session/[id]/audit/page.tsx:545`「专家审计」 | 「六维审计」 |
| P1 | `frontend/components/brief/BriefCard.tsx:351`「确认简报，进入脑暴」 | 「确认简报，开始推演」 |
| P1 | `frontend/components/brief/BriefCard.tsx:362`「带假设进入脑暴」 | 「带假设开始推演」 |
| P1 | `frontend/components/brief/BriefCard.tsx:456`「确认并进入脑暴」 | 「确认并开始推演」 |
| P1 | `frontend/components/audit/AuditViews.tsx:582`「没答完，先看结论」 | 「先看当前结论」 |
| P1 | `frontend/components/audit/AuditViews.tsx:268`「报告里的这些数字在来源消息/证据中找不到，请补充出处与统计日期」 | 「这些数字没有来源，补一条出处与统计日期」 |
| P1 | `frontend/components/audit/AuditViews.tsx:370`「报告缺字段（显示为「${NOT_GENERATED}」）：${report.missingFields.join("、")}」 | 「报告缺 ${n} 项：${字段名}」 |
| P1 | `frontend/app/session/[id]/audit/page.tsx:198`「会话状态尚未加载，请点击「重新加载会话」后再试」 | 「会话尚未加载，点「刷新」后重试」 |
| P1 | `frontend/app/session/[id]/audit/page.tsx:340`「会话状态尚未加载，请点「刷新」后重试。」 | 与上条合并为一句，全站只留一种说法 |
| P1 | `frontend/app/product/page.tsx:38`「六个维度逐题判定，缺口与待补分开记，每问都留证据。」 | 「六个维度逐题判定，缺口与待补分列，每问留证据」（与 `frontend/app/page.tsx:52` 同源，只留一处） |
| P1 | `frontend/components/audit/AuditViews.tsx:414`「已回答（回答正文未加载）」 | 「已回答，内容暂未加载」 |
| P1 | `frontend/components/audit/AuditViews.tsx:749`「返回工作台调整方案」 | 「返回工作台」（与 `:779` 统一） |
| P2 | `frontend/components/audit/AuditViews.tsx:235`「导出内容与下方报告同源，未做二次改写」 | 「与页面内容一致」 |
| P2 | `frontend/app/page.tsx:351`「每一步都留下可判定的产物：问题定义、角色提问、结构化画布、六维审计、闭环落地。」 | 「五步，每步都有可判定的产物。」 |
| P2 | `frontend/components/brief/BriefCard.tsx:130`「与产品教练聊完，七个字段会自动汇总到这里。」 | 「澄清结束后，字段会汇总到这里。」 |
| P2 | `frontend/app/product/page.tsx:44`「产品教练通过 3–5 个问题建立完整的决策上下文。」 | 「产品教练用几轮澄清建立决策上下文。」 |
| P2 | `frontend/components/audit/AuditViews.tsx:552`「用你自己的话回答这个问题（1–8000 字）」 | 「写下你的回答」（字数已有计数器，不必写在占位符） |
| P2 | `frontend/app/session/[id]/audit/page.tsx:555`「进入闭环工作室 →」 | 「进入闭环工作室」（`:563` 同改，箭头与 `:541`「← 返回工作台」冲突） |

## 4. 术语表

| 术语 | 定义一句话 | 允许的同义词 | 禁止的说法 |
|---|---|---|---|
| 工作台 | 单个会话的全部操作界面 | 会话页 | 决策台、决策空间、控制台 |
| 会话 | 从问题到交付的一次完整记录 | 本次会话 | 项目、case、推演（作名词时） |
| 推演 | 八位专家围绕同一议题的交叉质询过程 | 圆桌（营销位一次性） | 脑暴（指过程）、模拟、仿真 |
| 脑暴 | 澄清之后、审计之前的讨论阶段名 | 无 | 用脑暴指产品名或整次会话 |
| 澄清 | 产品教练建立决策上下文的阶段 | 澄清阶段 | briefing、Discovery |
| 澄清简报 | 澄清阶段产出的七字段结构化记录 | 简报（同页再次提及） | 需求文档、PRD、字段卡 |
| 字段 | 简报中的单个条目 | 项 | 槽位、slot |
| 六维审计 | 六个固定维度逐题提问并留证的评估 | 审计（上下文明确时） | 专家审计、面试、评估 |
| 审计维度 | 问题有效性、方案有效性、技术风险、商业可行性、用户采用、执行风险 | 维度（同句内） | 证据、用户接受、落地成本（作维度名） |
| 审计问题 | 审计中逐条提问的最小单位 | 问题（审计页内） | 考题、题目 |
| 报告 | 审计结束后生成的结构化结论 | 审计报告 | 评估报告、审计结论（作标题时） |
| 证据 | 可回溯到原话或外部来源的事实材料 | 来源（指文件或链接） | 论据、出处（与证据混用） |
| 论据 | 支撑一个维度判定的推理加证据 | 支持论据 | 与证据互换 |
| 缺口 | 维度缺少证据支撑的判定结果 | 存在缺口 | 待补（指缺口时） |
| 待补 | 维度尚未判定、需要补材料的状态 | 待补维度 | 缺口 |
| 闭环 | 审计之后的五阶段推进与落地判定 | 闭环工作室（指页面） | 收尾、收口 |
| 席位 | 八个固定专家位 | 角色（技术语境） | 人格、AI 员工 |
| 产品版本 / 审计版本 | 产品状态每次确认简报加一 / 每次审计加一 | v1、v2（带 v） | 混写「版本 1」与「v1」；只写 v1 不标名 |

## 5. 改写样例（10 处）

| 原文（逐字，带位置） | 改写 | 为什么 |
|---|---|---|
| `frontend/components/audit/AuditViews.tsx:82`「服务端执行失败，进度已暂停。已提交的回答不会丢失，可先重试；若反复失败，返回工作台调整方案后重新开始审计。」（66 字） | 「执行失败，进度暂停。已回答的内容不会丢失。」 | 失败提示只回答两件事：发生了什么、什么没丢。重试与返回的入口就在下方按钮，句子里再教一遍是重复。 |
| `frontend/components/audit/AuditViews.tsx:691-693`「审计会围绕六个维度连续提问（最多 X 问），并在结束后生成带论据与缺口的评估报告。审计基于当前产品状态（vN）进行。」 | 「审计围绕六个维度连续提问，结束后生成带论据与缺口的报告。」 | 三句里两句是内部实现：题数上限、版本绑定。版本号头部已有。 |
| `frontend/app/session/[id]/audit/page.tsx:812`「审计 xxx · 产品版本 v1 · 审计版本 1 · 已答 3/6 题」 | 「审计 xxx · 已答 3/6 题 · 产品版本 v1」 | 一行塞两个版本概念，用户无法判断哪个影响结论；底部只需要定位 ID、进度、产品版本。 |
| `frontend/components/audit/AuditViews.tsx:180`「六维里 2 维有证据支撑，1 维存在缺口」 | 「2 个维度有证据，1 个维度是缺口」 | 结论句要能直接抄进周报。「六维里」是口语连接词，数量词应与名词紧邻。 |
| `frontend/app/session/[id]/audit/page.tsx:768`「至少回答 3 题后才能生成报告（当前 1/3）」 | 「还差 2 题可生成报告」 | 括号分数是给自己看的，用户只需要知道还差几步。 |
| `frontend/components/audit/AuditViews.tsx:597`「回答会作为审计证据写入报告；按下 Ctrl / ⌘ + Enter 也可以提交。」 | 「回答会写进报告，作为审计证据。」 | 快捷键属于操作提示，不混进证据说明；一句只承担一个意思。 |
| `frontend/components/brief/BriefCard.tsx:273`「七个字段还都是空的。填完必填项就能开始推演。」 | 「必填项填完即可开始推演。」 | 空态本身在说空，前半句在重复界面状态；「七个」是内部结构。 |
| `frontend/app/session/[id]/audit/page.tsx:707-709`「审计${auditStatusLabel(audit.status)}，暂无待回答的问题」 | 「审计进行中，当前没有待回答的问题」 | 状态标签拼进句子会产出「审计开场中」这类病句；「暂无」是公文词。 |
| `frontend/components/auth/AuthGate.tsx:70`「登录状态校验超时（网络不稳），已先按已登录继续；若提示未登录请重新登录。」 | 「网络不稳，登录状态未校验，本次按已登录继续。」 | 前后半句互相取消，删掉后半句才是可执行信息。 |
| `frontend/app/product/page.tsx:198-199`「无需学习复杂框架，方法论已经嵌进对话、审计与闭环三段流程。让你专注于判断本身。」 | 「方法论内置在对话、审计与闭环里。」 | 删掉后读者不丢失信息；「让你专注于判断本身」是同类产品共用的空话。 |

## 6. 一条最关键建议

把跨页文案收成单源，再加一道术语闸门。三步：本文第 4 节直接作为唯一词表落地；六维名与品牌句从常量出，不再在 `frontend/app/product/page.tsx:204` 与 `frontend/app/page.tsx:234` 各手写一份；CI 加禁词 grep（决策台、决策空间、评估报告、回执、兜底、专家审计、支撑/已支撑混用）。

为什么是这条：术语一致性 48 是五项最低，也是唯一会随页面增加而自动恶化的项。维度名两套已经让营销页与审计页对不上，每多一个页面，修复成本就多一份线性叠加。
