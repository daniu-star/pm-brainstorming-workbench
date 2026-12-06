# 08 文案评审（sem-copy）

## 结论

最该重写的屏是 `app/session/[id]/loop/page.tsx`：同一屏并存「循环工作室」（:438）与「闭环工作室」（:477、:479），又叠「五阶段 × 多轮」（`LoopBars.tsx:57`）与「阶段时间线」（`LoopViews.tsx:259`），是全站术语冲突的汇合点。全站「审计」227 处已收敛，「剧场」「推演台」grep 0。

## 术语统一表

| 概念 | 现存叫法 | 唯一叫法 |
| --- | --- | --- |
| 整站 | 工作台 37／决策空间（`app/product/page.tsx:90`「进入决策空间」）／作战室（:82「产品作战室」） | 工作台 |
| 闭环 | 闭环工作室（`loop/page.tsx:477`）／循环工作室（:438）／Loop 工作室（`audit/page.tsx:529`）／闭环 99 | 闭环工作室 |
| 单位 | 阶段 83／轮次 23（`LoopViews.tsx:120`「查看轮次」）／步骤 11（`AuditViews.tsx:696`「审计步骤执行失败」）／回合（`LoopViews.tsx:4` 注释） | 阶段／轮次／问题 |
| 审计 | 审计 227／评审 3（`product/page.tsx:270`「重要评审之前」）／维度评估（`AuditViews.tsx:254`） | 审计 |
| 六维 | `lib/contracts.enums.generated.ts:227-233` 六名；`app/page.tsx:135`、`login/page.tsx:260` 写「证据、用户接受、落地成本」；`product/page.tsx:244` 写「商业可行性」 | contracts 六名 |
| 角色 | `app/page.tsx:36-39` CTO／产品设计／商业运营／目标用户；`session/[id]/page.tsx:90`「技术负责人 · 设计师 · 运营负责人」 | 前者 |
| 共享 | 共享 53／分享 0 | 共享 |

## 废话与问句

问句 6 处，全在确认框与占位符：`HistoryDrawer.tsx:47`「确定删除该会话吗」、`NavButtons.tsx:28`「离开将丢弃，确定吗」、`LlmConfigForm.tsx:127`「清除后需要重新填写才能继续使用，确定吗」、`loop/page.tsx:386`「确定中止本轮」、`briefDraft.ts:71`「是否覆盖或丢弃本地草稿」、`LoopBars.tsx:117`「这一轮想重点解决什么」。改法：陈述动作与后果，按钮写动词，删掉「吗／是否」。「不是 X 而是 Y」1 处：`product/page.tsx:82`「它不是另一个聊天机器人，而是一间随时待命的产品作战室」。自夸：`product/page.tsx:37`「更专注、更具仪式感」。把用户当外人：`login/page.tsx:282`「适合容器平台封掉 SMTP 的部署」、`chatNotices.ts:101`「请运行 start.bat，或在 backend 目录执行 python -m workers.run_worker」。感叹号 0 处。

| 原句 | 改句 |
| --- | --- |
| `HistoryDrawer.tsx:47`「删除后不可恢复。」 | 删除后聊天与简报一起清空。［删除］［取消］ |
| `LoopBars.tsx:117` 占位符 | 本轮要验证的假设，一句话即可 |
| `product/page.tsx:82` 作战室长句 | 四角色互相挑错，审计逐题追问，结论回到原话 |
| `chatNotices.ts:101`「Worker 可能未启动」 | 排队超 45 秒，服务可能没启动。点［重试］，仍失败找管理员 |

## 空话与不可判定

判定标准：能被证据反驳。「提升效率／更精准／深度洞察／强大的／一站式」0 命中，空话改藏在体验形容词里。

`product/page.tsx:37`「更专注、更具仪式感」→「每题只问 1 个问题，答完出缺口清单」。`product/page.tsx:273`「用更低的成本暴露错误假设」→「上线前先暴露 3 个最可能错的假设，每条附来源原话」。`product/page.tsx:238`「让你专注于判断本身」→「四步走，每步 1 个动作按钮」。

## 长度

- 按钮超 6 字：`AuditViews.tsx:674`「返回工作台调整方案」（9）→「返回工作台」；`login/page.tsx:420`「验证并进入工作台」（7）→「进入」；`audit/page.tsx:529`「进入 Loop 工作室 →」→「查看闭环」。
- 标题超 16 字：`product/page.tsx:270`「下一次重要评审之前，先让 AI 审计一遍。」（18）→「评审前先过审」；`session/[id]/page.tsx:90`（18）→「四位专家已就位」；`login/page.tsx:263`「闭环阶段：从澄清到上线判定，每轮产物标注落地状态」（23）→「闭环：澄清到上线，5 阶段」。
- 单句超 40 字：`settings/access/page.tsx:99-100`（75 字）→拆权限三行；`:236-238`（70 字）→「可操作＝能替你发命令，额度记在所有者名下」；`product/page.tsx:82-83`（57 字）→见上表。

## 语气规则

判定：工程师语气混政策文件语气。工程师痕迹：`chatNotices.ts:101`（Worker、start.bat）、`LoopBars.tsx:81`「最大轮次（1-5）」、`AuditViews.tsx:101`「规则兜底生成」。政策文件痕迹：`settings/access/page.tsx:236`「额度与模型 Key 仍记在会话所有者名下」。像人话的少数：`LoopBars.tsx:249`「闭环已交付：规格、检验、原型、测试与评分卡均已归档。」

1. 先结果与后果，后动作；一句只说一件事。
2. 界面不出现 Worker、start.bat、SMTP、兜底、幂等与英文裸码。
3. 每条提示答齐：发生了什么、现在什么状态、点哪个按钮。

## 错误与空态

`lib/auditViewErrors.ts:71`「后端不支持该操作」：没说什么事、没说能否重试，用户无从下手 →「该操作在当前版本不可用，刷新后再试；仍失败找管理员」。`lib/auditViewErrors.ts:120` 控制回执只有「处理失败」→「审计收尾没成功，报告未生成。点［重试生成报告］」。空态无下一步：`SharePanel.tsx:209`「还没有共享给任何人。」→「还没有共享。填同事邮箱、选角色，点［添加］」。同类 `settings/access/page.tsx:145`、`LoopViews.tsx:138` 只描述现状、不给动作。达标样板是 `AuditViews.tsx:666`「审计执行失败，报告未生成」+ 三个动作。

## 验收断言

1. grep「剧场｜推演台｜分享｜循环工作室｜Loop 工作室」= 0。
2. 六维名只出现在 `lib/contracts.enums.generated.ts`。
3. 界面疑问句 = 0，确认框为陈述 + 两个动词按钮。
4. 按钮 ≤6 字、标题 ≤16 字、单句 ≤40 字，样本已改。
5. 每个空态含 1 个可点动作。
6. grep「Worker｜start.bat｜SMTP｜兜底｜幂等」= 0。
