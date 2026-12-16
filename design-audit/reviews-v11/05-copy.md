# 05 · 文案设计组评审（「提前审」v11）

## 1. 一句话结论 + 五维评分

一句话结论：文案的病不是「不够漂亮」，而是**同一件事有三到五种叫法、同一个门槛有两套说法、同一个报错有三套措辞**；用户逐页读下来会得出「这产品自己还没想清楚」的结论——而它卖的正是「有没有被想清楚」。

| 维度 | 得分 | 判据 |
| --- | --- | --- |
| 术语一致性 | 38/100 | 六维 3 套名、八席 5 种叫法、「闭环」既是功能名又是比喻 |
| 进度与下一步可见性 | 55/100 | 「第 N / 18 问」把硬上限当进度；多处「请重试」不给原因 |
| 精简度 | 62/100 | 单句偏长，提示语后置解释、括号补充过多 |
| 错误文案可执行性 | 45/100 | 全站 178 行「请」、44 个文件；三套错误表并存 |
| 语气合规（问句/请/抱歉） | 28/100 | 3 处原生 confirm 是问句，1 处把运维命令甩给终端用户 |

综合 46/100。

统计（`frontend/app/**/*.tsx`、`components/**/*.tsx`、`lib/*.ts`）：含「请」178 行 / 44 个文件；带「吗」字的问句 3 处（均为原生 confirm）、带「是否…」的 1 处；连续问号 0 处；「闭环/沉淀/方法论/对齐/链路」等词合计命中 109 处；「赋能」「心智」「抓手」「颗粒度」0 处。

## 2. P0（必须修，8 条）

- **P0-1 六维名站内两套，用户在报告里找不到落地页承诺的那一维。** `frontend/app/page.tsx:23`「问题有效性」、`frontend/app/product/page.tsx:38`「问题有效性」/`:41`「商业可行性」/`:167` 六维列表；而 `frontend/lib/contracts.enums.generated.ts:228` 与后端 `backend/domain/contracts/constants.py:136` 用「问题真实性」/「商业闭环」，`frontend/components/interview/InterviewView.tsx:19` 也用「商业闭环」。影响：落地页→审计页换词，报告「已支撑」清单与用户预期对不上。改法：枚举即唯一来源，落地页/product/面试页改读 `AUDIT_DIMENSION_LABELS`，文案取「问题真实性、方案有效性、技术风险、商业闭环、用户采用、执行风险」。
- **P0-2 「六维全部覆盖才允许结束」是产品做不到的承诺。** `frontend/app/page.tsx:311`「六维全部覆盖，才允许结束审计」、`frontend/app/session/[id]/report/page.tsx:138`「六维全部覆盖，才允许标记为已审计」；实际门槛是 `backend/domain/contracts/constants.py:126 AUDIT_MIN_ANSWERED_FOR_REPORT = 3`，审计页自己写「至少回答 3 题」(`frontend/app/session/[id]/audit/page.tsx:815`)、报告页 `:202` 又写「答完至少 3 题并覆盖六维」。影响：用户为凑满六维多答 5–10 题，或以为带「未讨论」维度的报告不被允许。改法：全站统一「答满 3 题即可生成报告；未覆盖的维度标为未讨论」，删掉两处「六维全部覆盖」。
- **P0-3 「闭环」横跨功能名、流程名与报告入口，同一页两个名字。** `frontend/app/session/[id]/loop/page.tsx:437` 标题「闭环工作台」vs 同页 `:619` 页脚「闭环工作室」，`:7` 注释、`frontend/components/NavButtons.tsx:128` aria-label 也叫「闭环工作室」；`frontend/app/session/[id]/report/page.tsx:181` 链接「闭环工作台」；`frontend/app/product/page.tsx:159` 又出现抽象词「决策闭环」。影响：用户不知道「闭环」是页面、阶段还是口号。改法：功能名只留「闭环工作室」；product/StageTrack 的流程义改「评审流程」，`frontend/components/layout/StageTrack.tsx:11` 第 5 段「闭环」改「交付」。
- **P0-4 八位角色有 5 种叫法，且把「用户/测试」叫「专家」不准确。** 八席：`frontend/app/page.tsx:31`、`frontend/components/layout/Chrome.tsx:18`；八位角色：`page.tsx:152`、`frontend/components/chat/MessageList.tsx:190`；八位专家：`frontend/app/product/page.tsx:33`/`:69`、`frontend/app/login/page.tsx:53`「八个人」；八个席位：`login/page.tsx:12`；常驻席位：`page.tsx:156`。影响：同一批人 5 个名字，用户无法把「席」和「专家」对应起来。改法：统一「八席评审官」，首次出现展开「产品 / 设计 / 美术 / 服务端 / 客户端 / 算法 / 测试 / 用户」，之后只写「八席」。
- **P0-5 三套错误文案表并存，同一错误码三种措辞。** `frontend/lib/apiTransport.ts:20-56`、`frontend/lib/auditViewErrors.ts:67-102`、`frontend/lib/loopViewDecisions.ts:118-135`。例：`SESSION_BUSY` 一处「请稍后再试」一处「请稍候再试」；`TIMEOUT` 三处各写一遍；兜底语「操作失败，请稍后重试」出现三次。影响：同故障在不同页面说法不同，用户/客服无法复述，改一处漏两处。改法：保留 `apiTransport.ts` 一张表，另两处改成薄封装，只补场景句。
- **P0-6 面向 PM 的提示泄露运维命令，等于把内部故障甩给用户。** `frontend/lib/chatNotices.ts:101`「任务已排队 N 秒，Worker 可能未启动：请运行 start.bat，或在 backend 目录执行 python -m workers.run_worker」。影响：目标用户是产品经理，看到 `start.bat` 会直接判定产品不可用。改法：用户侧改「后台处理暂时没有启动，已记录；稍后重试或联系管理员」，命令只留在 `frontend/app/ops/page.tsx`。
- **P0-7 「重试未成功，请查看错误提示后重试」是自指循环，用户拿不到原因。** `frontend/app/session/[id]/audit/page.tsx:323`/`:352`/`:403`/`:418`/`:474` 五处；`:196` 让用户点「重新加载会话」，页面只有 aria-label「刷新审计状态」(`:602`) 与另一处「请点『刷新』」(`:338`)。影响：用户找不到按钮、看不到第二层错误，只能退出。改法：直接给原因与唯一动作，如「报告生成中断，点『重新生成报告』再试一次」；`:196`/`:338` 统一成实际按钮名「刷新审计状态」。
- **P0-8 「返回工作台」名不副实，同一目的地多个名字。** `frontend/app/settings/llm/page.tsx:28` 链接文字「返回工作台」实际 `href="/"`（落地页）；`frontend/app/session/[id]/report/page.tsx:82` 与 `frontend/app/session/[id]/audit/page.tsx:570` 也叫「返回工作台」（会话工作台）；同一流程还叫「专家审计」(`audit/page.tsx:574`)、「审计现场」(`report/page.tsx:94`)、「审计报告」(`report/page.tsx:117`)。影响：三个不同目的地同名、一个流程三个名，用户不知道回到哪、在哪一页。改法：按目的地命名——「回落地页」`/`、「回会话工作台」、「回审计页」、「审计报告」。

## 3. P1（应该修）

- **同一状态出现两个并不存在的按钮名。** `frontend/app/session/[id]/audit/page.tsx:196`「重新加载会话」、`:338`「刷新」、`:602` 实际「刷新审计状态」。改法：文案直接引用可见按钮文字，不做同义改写。
- **确认弹窗三处问句，违反公司硬规则。** `frontend/components/HistoryDrawer.tsx:47` 原文「确定删除该会话吗？删除后不可恢复。」；`frontend/components/NavButtons.tsx:50` 原文「当前回复尚未完成，离开将丢弃，确定吗？」；`frontend/components/llm/LlmConfigForm.tsx:127` 原文「清除后需要重新填写才能继续使用，确定吗？」；`frontend/lib/briefDraft.ts:71`「是否覆盖或丢弃本地草稿？」。改法：全改陈述句 + 动词按钮——「删除后不可恢复，会话与报告一起消失。」「离开将丢弃正在生成的回复。」「清除后需重新填写」「覆盖本地草稿」「丢弃本地草稿」。
- **「五阶段」有 4 套流程名，用户在任何一屏都对不上「现在第几步」。** `frontend/components/loop/LoopBars.tsx:61`「创意发散 → 假设验证 → 方案开发 → 测试验证 → 评分复盘」；`frontend/components/layout/StageTrack.tsx:11`「澄清 / 提问 / 推演 / 审计 / 闭环」；`frontend/components/layout/Chrome.tsx:16-20`「写下 / 澄清 / 八席讨论 / 六维审计 / 报告」；`frontend/app/product/page.tsx:30-35` 四步、`:159`「四步走完一次决策闭环」。改法：全站只留一套五段名（建议工作台那套：澄清→提问→推演→审计→闭环），product 的「四步」改「五步」。
- **「3–5 个问题」与「1–3 个关键问题」冲突。** `frontend/app/product/page.tsx:32` 写「3–5 个问题把决策上下文补齐」，产品说明为 1–3 个。改法：改成「几个关键问题」，不写死数量。
- **「七字段」与「五要素」数量打架。** `frontend/components/brief/BriefCard.tsx:134`/`:286` 与 `frontend/app/page.tsx:30` 都写「七个字段」；`frontend/app/product/page.tsx:10-11` 列的是目标用户、核心问题、现有替代、产品形态、成功标准共 5 项。影响：用户填完 5 项以为漏了 2 项。改法：以 BriefCard 实际 7 字段为准，product 补齐后两项（范围、验收）或改「5 个核心字段 + 2 个验收字段」。
- **「真实审计摘录」与自造的维度名互斥。** `frontend/app/page.tsx:227` 写「真实审计摘录」，`frontend/app/product/page.tsx:133` 写「取自一次真实审计会话，未做美化。」，但摘录里的「问题有效性」「商业可行性」不是审计系统会输出的名字（见 P0-1）。影响：懂行的用户会认定这是手写样例，整页可信度归零。改法：要么换成真实枚举名，要么删「真实」「未做美化」，改写「一次示例审计」。
- **自嗨抽象词出现在核心卖点句里。** `frontend/app/product/page.tsx:69`「八位专家轮流出招，澄清、冲突、沉淀，最后用六维审计逐题判定你的方案」、`:162`「方法论已经嵌进对话、审计与闭环三段流程，你只需要判断」。「沉淀」「方法论」是内部黑话，用户不知道具体得到什么。改法：「八席轮流质询，把分歧留在台面上，再由六维审计逐题判定」「每一步都按固定流程走，你只需要判断」。
- **模型设置页字段名与说明对不上。** `frontend/app/settings/llm/page.tsx:57` 写「接口地址填…」，`:61-62` 写「base_url 少了 /v1」；表单字段叫「接口地址」(`frontend/components/llm/LlmConfigForm.tsx:87`)。改法：说明统一「接口地址（即 base_url）」，首次出现给一次对应。
- **「设定 · 03 · 这份报告现在谁能看」术语错位。** `frontend/app/settings/access/page.tsx:88` 写「报告」，页面实际列会话与共享成员（`:102`「共享是会话级授权」）。改法：「设定 · 03 · 会话可见范围」。
- **登录页两处收益清单不一致。** `frontend/app/login/page.tsx:43`「登录后可保存会话与报告」；`:82`「登录后会保存你的会话、审计报告与闭环记录。未登录也可以先把问题写下来。」改法：合并为「登录后会话、报告与闭环记录会跟着账户走；未登录也能先写下问题。」
- **错误提示把内部实现讲给用户听。** `frontend/lib/apiTransport.ts:109`「服务端可能正在唤醒或网络抖动，已自动重试，请稍后再试一次」——「可能正在唤醒」是猜测、「请稍后再试一次」与「已自动重试」重复；`:118` 括号「（这类操作不会自动重放，避免重复提交或重复计费）」解释后端机制。改法：「网络不稳定，已自动重试一次，仍未成功，稍后再点一次。」`:118` 改为「网络中断，这次没有提交成功，重试即可」。
- **「未生成」占位在报告里出现 3 次且无下一步。** `frontend/components/audit/AuditViews.tsx:273`/`:281`/`:345`、`frontend/lib/auditViewLabels.ts:15`。改法：「未生成」改「本轮未涉及，补充审计后出现」。
- **「请」密度过高，非阻断提示也该去掉。** `frontend/lib/apiTransport.ts` 34 处、`frontend/lib/auditViewErrors.ts` 24 处、`frontend/lib/loopViewDecisions.ts` 12 处；`frontend/components/auth/AuthGate.tsx:90` 一句两个「请」且逻辑反转：「已先按已登录继续；若提示未登录请重新登录」。改法：非阻断提示去掉「请」，只留动作动词（「重试」「刷新后重试」「重新登录」）。

## 4. P2（锦上添花）

- **数字写法与量词混排。** `frontend/app/page.tsx:156-158`「08 常驻席位 / 06 审计维度 / 01 份可带走的报告」、`frontend/app/product/page.tsx:82-84` 同款；「01 份」读作「一份」，与「08」「06」不在一个体系。改法：统一阿拉伯数字「8 / 6 / 1」或全中文。
- **摘录结论句只数了三维。** `frontend/app/product/page.tsx:100`「六维里两维有证据支撑，一维存在缺口。」而下方 `:38-43` 是两维已完成、一维缺口、两维待补、一维未讨论。改法：「六维里两维有证据，一维缺口，三维待补」。
- **「本轮」一词三义。** `frontend/app/session/[id]/page.tsx:272`「本轮 N 条发言」指讨论段；`frontend/app/session/[id]/loop/page.tsx:619` 的「轮」指闭环轮；审计又有自己的轮次。改法：会话页改「本段讨论 N 条发言」。
- **空态只报现状不给下一步。** `frontend/app/settings/access/page.tsx:148`「还没有创建任何会话。」、`:164`「暂时没有别人共享给你的会话。」改法：补动作——「还没有创建任何会话。」+「去工作台创建」。
- **全局错误页无可复制信息。** `frontend/app/error.tsx:27`「页面加载时发生异常，请重试；若持续失败请返回首页重新进入。」用户无法把错误交给管理员。改法：补错误码/时间 + 「复制错误信息」。
- **aria-label 与可见文字两套名。** `frontend/components/NavButtons.tsx:108` aria「进入专家审计」/ 可见「专家审计」；`:128` aria「闭环工作室」/ 可见「闭环」。改法：读屏名包含可见文字，如「闭环工作室（闭环）」。

## 5. 用户想不到的问题（从代码里挖出来的，5 条）

- **按落地页承诺去答题，会比设计意图多答一倍。** 门槛写「六维全部覆盖」(`frontend/app/page.tsx:311`)，后端 3 题即可出报告；提前结束只按已答数记 `EndReason.user_ended`(`backend/services/control_intents.py:286`)，报告对未覆盖维度标「未讨论」(`frontend/components/audit/AuditViews.tsx:300-301`)。用户少答 3 题就能拿到更诚实的报告，却会被文案拽着把上限 18 问打满。
- **「重新生成这一题」会静默清空已写回答。** `frontend/components/audit/AuditViews.tsx:635` 与「提交回答」并排；点击后 `question.id` 变化触发 `:527-531` 的 `setText("")`，不弹确认、不保留草稿；文案 `:635` 未说明会丢内容。用户误点一次，写了两段的回答就没了。
- **报错提示本身是第二层故障的来源。** `frontend/lib/chatNotices.ts:101` 的 Worker 文案只在排队超时路径出现，越是不懂技术的 PM 越会被引去本机执行命令；而 `frontend/app/session/[id]/audit/page.tsx:323` 这类「请查看错误提示后重试」在无第二个提示位时只会反复出现同一句。
- **「第 N / 18 问」把硬上限当成进度总数。** `frontend/components/audit/AuditViews.tsx:564`、`frontend/lib/auditViewLabels.ts:122-126` 用 `QUESTION_HARD_CAP` 当分母；实际每轮 3–6 问（`:762` 写「最多 18 问」）。用户看到「第 1 / 18 问」会按 18 问规划时间，答到第 3 题却突然提示「已答满 3 题，已经够生成报告了」(`:657-658`)。
- **登录页承诺「保存闭环记录」，报告页却把它叫「闭环工作台」。** `frontend/app/login/page.tsx:82` 承诺保存闭环记录，`frontend/app/session/[id]/report/page.tsx:181` 入口叫「闭环工作台」，`frontend/app/session/[id]/loop/page.tsx:437` 页内标题也是「闭环工作台」，页脚却是「闭环工作室」(`:619`)——用户从登录页记住的词，在三个页面里指向三个名字。

## 6. 优化空间（3 条）

- **落地页只给名词，没给「你要做什么、花多久」。** `frontend/app/page.tsx:29-33` 的 `FLOW` 五阶段在组件里从未渲染（死数组），页面能读到的只有「08 / 06 / 01」三个数字。改成三步行动条：「写下议题（约 2 分钟）→ 八席讨论（约 10 分钟）→ 逐题审计（3–6 题）」，并标明哪一步必须本人回答。
- **审计页的进度与下一动作应合成一句话。** 当前状态靠 `frontend/app/session/[id]/audit/page.tsx:594` 的 chip 与 `:860` 的一行版本号承载，用户要自己拼「已答 x/y → 能否结束」。改成常驻一句：「已答 3 / 6 题，现在可以结束并生成报告（未答维度会标为未讨论）」。
- **「带走报告」缺一个明确的下一步。** `frontend/app/session/[id]/report/page.tsx:133-138` 把「带走这份报告」与「链接 30 天有效」拆成两段，用户不知道还能导出 Markdown/JSON（`frontend/components/audit/AuditViews.tsx:248`）。改成「带走报告」下并排两个动作：导出文件 / 生成只读链接，各带一句结果说明。

## 7. 最狠的一条判断

这套文案不是「缺润色」，是**产品自己没定名**：六维三套名、八席五种叫法、「闭环」横跨功能与口号、门槛两套说法、错误码三张表，连「真实审计摘录」用的都是自造维度名。用户不会说「文案不一致」，他会说「这东西还没做完」——而一个卖「把决策审清楚」的产品，自己连词都没审清楚，是它最不能犯的错。改法不在文案层：先把六维名、八席名、五阶段名、错误表收敛成唯一枚举来源，再删掉落地页与报告页所有硬编码中文，最后把三处问句 confirm 全部换成陈述句。
