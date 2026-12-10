# 04 前端组评审：类型、样式系统与渲染性能

评审范围：`frontend/`，Next.js 14 App Router + Tailwind 3.4 + zustand，67 个 `.tsx` / 13,133 行。重点 `app/theme.css`、`app/page.tsx`、`app/session/[id]/{page,audit/page,loop/page}.tsx`、`components/{chat,audit,canvas,brief,loop,motion,auth}/**`。
只读评审，未改动业务代码。全部结论附 file:line 与实测数字。

---

## 0 体检实测

| 项 | 命令 / 方法 | 结果 |
| --- | --- | --- |
| 类型检查 | `npx tsc --noEmit` | **0 error**（但 `"strict": false`，`tsconfig.json:6`） |
| 严格模式差距 | `npx tsc --noEmit --strict` | **2 error**（`components/chat/MessageList.tsx:115`、`store/sessionStore.ts:275`） |
| 单测 | `npm test` | **358 passed / 0 failed**，24.2s |
| 任意值字号 | `text-[...]` | **1,474 处** |
| 任意值总量 | 全部任意值工具类 | **2,734 处**，其中 **70 处**内嵌原始 hex |
| `rounded-full` | grep tsx | **87 处** |
| `backdrop-blur` | grep tsx / CSS | **13 处 / 0 处** |
| 内联 `style={{` | grep tsx | **25 处** |
| `"use client"` 占比 | grep | **60 / 67 = 89.6%** |
| ESLint | 配置 / 依赖 / CI 步骤 | **0 / 0 / 无 lint** |
| 类型豁免 | `: any` / `as any` / `@ts-ignore` | **0 / 0 / 0** |
| 字体体积 | `public/fonts/` | 147,688 + 193,132 = **340,820 B** |
| 组件规模 | 300 行以上 | **12 个**，最大 `app/session/[id]/audit/page.tsx` **874 行** |
| 重渲染防护 | `React.memo` / 虚拟化 | **0 / 0** |

---

## 1 现状

### 1.1 样式系统：三套并行，级联反转

| 事实 | 证据 |
| --- | --- |
| `@import "./theme.css"` 排在 `@tailwind base` **之前**，Preflight 反而后置覆盖主题 | `app/globals.css:1` vs `app/globals.css:3`；构建产物中 theme 的 `h1,h2{font-size:var(--fs-h1)}` 在字节 **2,499**，Preflight 的 `h1..h6{font-size:inherit}` 在 **15,216** |
| 因此 `--fs-h1`(34px)/`--fs-h3`(24px) 从未生效 | `app/theme.css:52-53,151-161` |
| body 透明底被后置规则改成实底 | `theme.css:106`（字节 1,508）vs `globals.css:34`（字节 57,401）；`theme.css:78` 的设计意图「实底只留 html」落空 |
| 两套 token 并存 | `globals.css:8-11` 的 `--bg-primary/--text-primary` 与 `theme.css:10-56` 的 `--v-*` 各说一套，前者的「最暗底」`#06090e` 与 `--v-bg-lo` `rgba(6,10,14,0.98)` 不等价 |
| 字号 token 失效后由手工任意值兜底 | `text-[15px]`×338、`text-[13px]`×91，恰好等于 `tailwind.config.ts` 已定义的 `sm`(15px)/`xs`(13px)；458 处任意字号只有 7 个不同值 |
| 同角色按钮两套色值 | `AuditUiKit.tsx:45-46` 与 `LoopUiKit.tsx:55-56` 都叫 `BTN_DANGER`，边框分别是 `rgba(196,87,74,0.50)` 与 `rgba(140,58,49,0.60)` |

### 1.2 渲染链路

- 18 个组件走整店订阅 `useSessionStore()`（无 selector），如 `MessageList.tsx:86` 一次解构 10 个字段含 `streamingContent`；52 处用了 selector，两种写法并存。
- 流式每个 token 改动 `streamingContent` → 18 个整店订阅者全量重渲；`MessageBubble` 是无 memo 的普通函数（`components/chat/MessageBubble.tsx:14`），内部 `ReactMarkdown` 在 `:49` 与 `:98` 各调用一次，等于每个 token 重解析全部可见气泡的 Markdown。
- 13 个 `backdrop-filter` 中有 **6 个**挂在全宽 `sticky top-0` / `fixed top-0` 头部（`app/page.tsx:176`、`report/page.tsx:77`、`loop/page.tsx:432`、`audit/page.tsx:536`、`r/[token]/page.tsx:67`、`Header.tsx:30`），滚动时逐帧回读背景；`loop` 页另有吸底决策条 `LoopUiKit.tsx:91` 同时叠第二层。

### 1.3 工程化

- `next.config.js:19-21` 写死 `eslint.ignoreDuringBuilds: true`；`package.json` 无 eslint 依赖、仓库无 `.eslintrc*`/`eslint.config.*`；`.github/workflows/ci.yml:130-132` 只跑 `tsc --noEmit` 与 `npm test`，无 lint 步骤。
- 优势项：0 个 `any`、0 个 `@ts-ignore`、358 条测试、6 份 `contracts.*.generated.ts` 契约文件——类型纪律是自觉的，靠的是人而不是工具闸门。

---

## 2 评分

| 维度 | 分数 | 判据 |
| --- | --- | --- |
| 类型安全 | 72 | 0 个 `any`、0 豁免、strict 下仅 2 错、358 测试全绿；但 `strict:false` 关掉 `strictNullChecks`/`noImplicitAny`，那 2 个真实空值缺陷被放过 |
| 组件一致性 | 45 | 两套 UI kit 8 个同名导出已漂移；2,734 处任意值；4 个 sticky header 用了 3 种底色、2 种高度；`Section` 标题同角色一屏 `--v-t2` 一屏 `--v-t3` |
| 渲染性能 | 48 | 89.6% client、18 处整店订阅、0 memo、0 虚拟化、6 个滚动期 backdrop-filter、每帧重绘的 gaze overlay |
| 可维护性 | 55 | 平均 196 行/文件尚可，但 12 个 >300 行、audit 页 874 行塞 32 个 hook 调用；无 ESLint；10 处注释与类名不符 |

---

## 3 问题清单

格式：`问题`｜`证据(file:line)`｜`为什么错`｜`改成什么`

### P0

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 两套 UI kit 重复且已实质漂移 | `AuditUiKit.tsx:45` vs `LoopUiKit.tsx:55`；`AuditUiKit.tsx:127` vs `LoopUiKit.tsx:106`；`AuditUiKit.tsx:120` vs `LoopUiKit.tsx:98` | 8 个同名导出两套实现：`BTN_DANGER` 是两组不同 rgba；`EmptyHint` 一为 `<p>text-[15px]`、一为 `<div>text-sm`（元素与 token 都不同）；`Section` 标题色 `--v-t2` vs `--v-t3`。相邻两屏同角色观感不一致，改一处必漏另一处 | 抽 `components/ui/` 单一 kit，按 tone 出 8 个原子，删掉两份共 287 行 |
| `@import` 位置导致级联反转，字号 token 全废 | `app/globals.css:1` vs `:3`；构建产物字节 2,499 vs 15,216 | 同为元素选择器、Preflight 更晚 → `--fs-h1`/`--fs-h3` 从未生效，458 处 `text-[NNpx]` 的手工兜底就是它的后果 | `@import` 移到 `@tailwind` 之后，或在 `layout.tsx` 直接 import theme.css |
| body 实底覆盖三层主光 | `theme.css:106`（字节 1,508）vs `globals.css:34`（字节 57,401） | `theme.css:78` 明确要求 body 透明让 `body::before` 主光透上来；后置规则把它改成实底 `#06090e`，三层负 z-index 光层被压到实底之下，设计意图与产物相反 | 删掉 `globals.css:33-35` 的 `background`/`color`，只留 `margin:0` |
| 全站 89.6% 客户端渲染 | 60/67 文件带 `"use client"` | App Router 的 RSC 与流式首屏完全没用上，13,133 行 JSX 全进客户端 bundle；`settings/*`、`product`、`report` 这类静态壳也在其中 | 静态壳拆 server component，交互块下沉到叶子 |

### P1

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 超长组件：audit 页 874 行 | `app/session/[id]/audit/page.tsx:1-874`，12 `useState` + 7 `useEffect` + 11 `useCallback` + 2 `useMemo` = **32 个 hook 调用**在一个组件内 | 任一状态位变动都触发整页重算；无法单测、无法按视图懒加载；改动风险与行数正相关 | 按 `idle/closing/done` 拆 3 个视图组件，状态机下沉到 `lib/auditView.ts` |
| 第二超长组件 AuditViews 823 行 9 个组件 | `components/audit/AuditViews.tsx:1-823` | 9 个视图挤在一个模块，任一视图的样式常量改动都要重编译整块 | 每视图一文件，共用原子留在 kit |
| 任意值与 token 混用：458 处任意字号只有 7 个值 | `text-[15px]`×338、`text-[13px]`×91、`text-[24px]`×14、`text-[34px]`×5、`text-[52px]`×3、`text-[17px]`×6、`text-[21px]`×1 | 429 处（338+91）与 `text-sm`/`text-xs` 完全等价，纯重复；token 改了这些不会跟 | 批量替换 429 处为 `text-sm`/`text-xs`，17px/21px 归一进 `fontSize` |
| 2,734 处任意值、70 处内嵌原始 hex | 如 `AuditUiKit.tsx:46` `bg-[rgba(48,107,127,0.20)]`、`MessageList.tsx:26` `text-[#e0a49c]` | 1,238 处虽引用 `var(--v-*)` 仍走任意值语法，绕开 Tailwind 的类型与排序；70 处 hex 无法随主题切换 | 把 `--v-*` 映射进 `tailwind.config.ts` 的 `colors`，`bg-ink-800` 取代 `bg-[...]` |
| 18 处整店订阅 + 0 memo + 0 虚拟化 | `MessageList.tsx:86`、`ChatPanel.tsx:30`、`InputBox.tsx:28` 等 18 处无 selector | 流式场景每个 token 触发 18 个组件重渲，且 `streamingContent` 一变连历史气泡一起重算 | 全部改 selector；长列表加 `memo` + 窗口化 |
| 每条消息重解析 Markdown | `components/chat/MessageBubble.tsx:14,49,98`，无 `React.memo` | 50 条气泡 × 每 token 重解析 = 交互期主线程被打满，输入框掉帧 | `memo(MessageBubble)` + 按 `message.id/content` 缓存解析结果 |
| 13 个 backdrop-filter，6 个在滚动容器上 | `app/page.tsx:176`、`report/page.tsx:77`、`loop/page.tsx:432`、`audit/page.tsx:536`、`r/[token]/page.tsx:67`、`Header.tsx:30`、`LoopUiKit.tsx:91` | 每个 sticky/fixed 模糊层都要逐帧回读背景；loop 页同时存活的模糊层为 **2** 层 | 吸顶/吸底栏改实底（`--v-card-solid` `#171f28`）去掉 blur，只留弹层用 |
| 首屏字体闪烁由设计写入 | `theme.css:89,97` 与 `globals.css:28` 三处 `font-display: swap`，`layout.tsx:22-35` 预加载两份共 **340,820 B** 字体，全仓无 `size-adjust`/`ascent-override` | swap 必然先渲染回退字体再换字，且无字体度量补偿 → `--fs-hero` 52px 与 `--fs-h1` 34px 标题在换字瞬间跳位（CLS） | 给回退字体补 `@font-face{size-adjust,ascent-override}`，或标题字体改 `optional` |
| 两套 token 各说一套 | `globals.css:8-11` `--bg-primary:#06090e` / `--text-primary:#f4f4f5` vs `theme.css:18-27` `--v-t1:#ffffff` / `--v-t2:#f0f4f9` | 同一个「最暗底」「主文字」有两个真值，改色时必有一半漏改；旧 token 仅 2 处引用 | 删旧 4 个 token，全量并入 `--v-*` |
| 4 个「同款」sticky header 3 种底色 2 种高度 | `report/page.tsx:77`、`loop/page.tsx:432` 用 `bg-[var(--v-bg)]`（alpha 0.72）；`audit/page.tsx:536` `rgba(10,15,21,0.92)`；`r/[token]/page.tsx:67` `rgba(12,17,22,0.92)`；高度 52px×2 / 56px×2 | 同一角色组件在不同页有 4px 与 0.2 alpha 的差异，视觉上能看出页面间「不属于同一套壳」 | 提一个 `PageBar` 组件，单一底色与高度 |

### P2

| 问题 | 证据 | 为什么错 | 改成什么 |
| --- | --- | --- | --- |
| 20 个 `<img>`、0 个 `next/image`、9 个无 `loading` | `app/login/page.tsx:24`、`HistoryDrawer.tsx:187`、`MessageList.tsx:199` 等 | 无响应式 `srcset`、无自动尺寸推导，弱网首屏多下全尺寸图 | 至少给列表/头像类换 `next/image` |
| gaze 叠加层每帧重绘 | `InterviewCamera.tsx:166,169` 的 `render` 无条件续帧，而检测侧已按 `activeStride` 降采样（`lib/proctor-gaze/createProctorSession.ts:175-178,250`） | 采样 8–15Hz，绘制却按 60–120Hz 跑，约 4–8 倍无效 draw | 只在 `getLastResult()` 变化时重绘 |
| 2 处 fire-and-forget 定时器 | `AuditViews.tsx:157`、`:165` 的 `window.setTimeout` 不存句柄 | 组件卸载后仍会 `setNumberHint`/改 class，留下悬挂回调 | 存 ref 并在 cleanup 里清 |
| 10 处注释与类名不符 | `AuditUiKit.tsx:20,24,28,32,36,40,44,48,52,56` 写「36px/40px」，实际 11 个按钮全是 `min-h-[44px]` | 后人按注释选按钮会选错尺寸档 | 注释改成 44px 或删掉尺寸描述 |
| `Inter` 字体三处声明冗余 | `layout.tsx:11` `next/font` + `globals.css:24-28` 仅 `local()` 的 `@font-face` + `theme.css:110` 回退链 | 一个拉丁字体三条来源，真实收益被自托管 `V Sans` 覆盖 | 删 `globals.css:24-28` 的 `@font-face` |
| 2 处静态值走内联 style | `app/session/[id]/page.tsx:130`、`app/session/[id]/interview/page.tsx:144` 的 `style={{width:"60%"}}` | 静态值走内联无法被 Tailwind 扫描，也绕开 review 的样式一致性检查 | 改 `w-[60%]` |

---

## 4 三条最高性价比的前端重构

1. **合并两套 UI kit 为 `components/ui/`**：8 个同名原子按 tone 归一，删 287 行重复，同角色按钮全站一色。半天可完成，风险仅在 import 路径。
2. **`@import` 挪到 `@tailwind` 之后并删旧 4 个 token**：一行位置调整恢复 `--fs-h1/--fs-h3` 与 body 透明主光，顺带消掉两套配色真值。
3. **批量把 429 处 `text-[15px]/text-[13px]` 换成 `text-sm`/`text-xs` 并给 `MessageBubble` 加 `memo`**：样式可搜可改，流式重渲从全量气泡降到单条。

---

## 5 结论

**类型与测试是这支前端的强项（0 个 any、358 条测试全绿），但样式层有两套 kit、两套 token 和一次反转的级联——真正决定观感与帧率的不是设计能力，而是 `globals.css:1` 那一行 `@import` 的位置。**
