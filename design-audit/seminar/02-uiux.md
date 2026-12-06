# 02 · UI/UX 评审

## 结论

审计页应当整页重做。它一个页面承载「审计」与「报告」两个产物，首屏却把两者都挡在折叠线以下：15px 标题（`frontend/app/session/[id]/audit/page.tsx:524`）、164px 装饰图（`:555`）、三条状态横幅（`:560` `:565` `:570`）依次排完，真正的主行动面板落在第 595 行，「开始审计」按钮还要再进一层（`frontend/components/audit/AuditViews.tsx:607`），报告导出在 `AuditViews.tsx:166`。

## 五秒测试表

| 页面 | 第一眼元素 | 五秒知道该做什么 | 失败原因 |
|---|---|---|---|
| 首页 | 52px「先过审，再上线。」与两个 52px 同权重按钮（`frontend/app/page.tsx:119` 锚点、`:126` 跳转） | 勉强 | 元素争抢：首屏这个「开始推演」只滚到锚点，真正的提交按钮在右栏且默认禁用（`:219`） |
| 工作台 | 阶段轨与三个同规格 36px 按钮：共享／审计／闭环（`frontend/app/session/[id]/page.tsx:161`、`:181`、`:192`） | 不能 | 主行动缺失：全页 0 个 h1（12 个 page.tsx 共 12 个 h1，工作台为空），阶段轨无当前态说明 |
| 审计页 | 164px 装饰图与 3 条状态横幅 | 不能 | 主行动缺失：面板在 595 行，首屏没有任何可执行入口 |
| 闭环页 | 168px 装饰图与 26px 标语（`frontend/app/session/[id]/loop/page.tsx:470-480`） | 不能 | 元素争抢：状态、刷新、5 项指标、产物卡片抢同一屏，无「下一步」 |
| 报告页 | 与审计页共用的 164px 头图，再叠自己的 228px 图（`frontend/components/audit/AuditViews.tsx:89`） | 不能 | 状态不明：无独立路由，报告是审计页的 finished 分支（`audit/page.tsx:620`），首屏无导出按钮 |

## 信息架构

实测 11 个内部 `href`、41 次引用：`/`×14、`/session/$ID`×7、`/settings/team`×4、`/product`×3、`/settings/llm`×2、`/session/$ID/audit`×2、`/session/$ID/loop`×2、`/settings/access`×1。

- 重复三处：审计入口 3 个（`frontend/components/NavButtons.tsx:69`、`session/[id]/page.tsx:181`、`frontend/components/chat/InputBox.tsx:102`）；闭环入口 2 个（`session/[id]/page.tsx:192`、`audit/page.tsx:531`）；「开始推演」2 个（`page.tsx:119`、`:219`）。
- 缺失三处：`/session/[id]/interview` 零 `href` 入口；`/settings/accounts` 与 `/ops` 零顶栏入口。
- 藏在一次点击后：报告（finished 分支）、共享（内联 panel）、六维轨（`lg` 以上才出现，`audit/page.tsx:768`）、历史会话（抽屉）。

建议五个一级入口：会话、工作台、审计与报告、闭环、设置。理由是现有 7 项顶栏把「产物」与「配置」混排，审计与报告本就共用一条路由，合成一条入口才对得上事实，面试降为会话内的模式而非独立入口。

## 状态矩阵

| 页面 | 空态 | 加载态 | 错误态 | 部分数据态 |
|---|---|---|---|---|
| 工作台 | 「还没有消息」（`frontend/components/chat/MessageList.tsx:157`） | 固定 60% 假进度条（`session/[id]/page.tsx:107`） | 「加载失败」加重试（`:118`） | 无：简报、画布、消息各自空，无「部分就绪」 |
| 审计页 | 开始面板（`AuditViews.tsx:607`） | Spinner | 读取失败加重试（`AuditViews.tsx:537-651`） | 有 covered/6（`frontend/components/audit/DimensionRail.tsx:56`），但窄于 1024px 时整轨隐藏 |
| 闭环页 | 五分支齐全（`frontend/app/session/[id]/loop/page.tsx:512-547`） | 「加载中」 | 「闭环读取失败」加重试 | 「暂无记录」兼表未开始（`frontend/components/loop/LoopViews.tsx:137`） |

三处会被误解：60% 进度条永不前进，被读成卡死；「暂无记录」同时表示未开始与无数据；六维覆盖在窄屏消失后，部分数据被读成完整。

## 交互与可达性（含统计）

`:focus-visible` 实测 8 处、仅分布 2/59 个 tsx（`frontend/app/page.tsx` 6 处、`frontend/components/HistoryDrawer.tsx` 2 处）；全局环定义在 `frontend/app/theme.css:318`，但 14 行 `focus:outline-none` 中 7 行没有 ring 补偿。`aria-*` 共 108 处（`aria-label` 75、`aria-live` 6、`aria-busy` 1），`aria-invalid` 与 `aria-describedby` 均为 0。`<button>` 共 123 个，38 个缺 `type`。`disabled` JSX 属性 44 个标签、`disabled:` 类 124 处。`window.confirm` 4 处、`role="dialog"` 1 处、ESC 关闭仅 `HistoryDrawer.tsx:73`。账号删除零确认（`frontend/app/settings/accounts/page.tsx:312`）。校验时机分三档：首页靠禁用态、登录即时正则（`frontend/app/login/page.tsx:116-117`）、LLM 表单提交时（`frontend/components/llm/LlmConfigForm.tsx:83`）。时长令牌 120／180ms（`theme.css:69-70`），长任务无骨架屏。

## 改法

余下三处最影响阅读的问题：一为行宽三档相差三倍，报告列 768px 减 Section 的 `p-4` 后 736px、折 49 字／行（`audit/page.tsx:554` ＋ `frontend/components/audit/AuditUiKit.tsx:88`），闭环页 1080px 列折 67 字／行（`loop/page.tsx:469`），聊天气泡净宽 336px 折 22 字／行；二为段距，消息流 `space-y-1` 仅 4px（`MessageList.tsx:191`），报告列表 6px（`AuditUiKit.tsx:112`），与 1.7 倍行高（`theme.css:112`）不成比例；三为数字对齐，`tabular-nums` 全站 13 处、业务页仅 4 处，闭环五项指标缺等宽数字（`LoopViews.tsx:108`），刷新时列宽抖动。

审计页：h1 提升到 24px；三条横幅合成一条状态带；「开始审计／回答当前问题」吸顶；164px 装饰图移除；报告拆成 `/session/[id]/report`，导出升到 15px／44px；六维轨在 `<lg` 折叠为横向进度条。工作台补 h1 与当前阶段说明。闭环页删装饰图、五项指标加 `tabular-nums`。消息流段距由 4px 提至 12px。

## 验收断言

1. 五个页面各有且仅有一个 h1，审计页 h1 ≥ 24px。
2. 审计页 1440×900 首屏内出现主按钮，`getBoundingClientRect().top < 900`。
3. `/session/[id]/report` 直接访问返回 200，导出按钮 ≥ 44px 高。
4. 全站 `focus:outline-none` 处 focus-visible 覆盖率 100%。
5. 报告正文 ≤ 40 字／行，消息段距 ≥ 12px，闭环指标列宽刷新不抖动。
6. `/session/[id]/interview` 可从顶栏一键到达。
