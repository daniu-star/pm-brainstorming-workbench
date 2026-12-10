# 03 · 前端实现质量审计（seminar-v2）

审计对象：`frontend/`（Next.js 14.2.35 App Router / React 18.3 / Tailwind 3.4 / zustand 5）
审计方式：只读代码 + 实跑三项检查，未修改任何文件。所有数字均为本机实测。

---

## 1. 三项检查实测结果

| 命令 | 退出码 | 耗时 | 结论 |
|---|---|---|---|
| `cd frontend && npx tsc --noEmit` | 0 | 18s | 0 错误、0 警告输出 |
| `cd frontend && npm test` | 0 | 37s（用例本体 23.8s） | 358 通过 / 0 失败 / 0 跳过 |
| `NEXT_PUBLIC_API_URL=/backend BACKEND_ORIGIN=http://127.0.0.1:8001 npx next build` | 0 | 48s | 11 个静态页 + 5 个动态页全部生成成功 |

`npm test` 实测尾部输出：`tests 358 / pass 358 / fail 0 / duration_ms 23834`。
`npm test` 由三段组成（`tsc -p tsconfig.test.json` + `tsc -p tsconfig.render.json` + `node --test tests/*.test.cjs`），37s 里约 13s 花在两遍类型检查上。
build 日志中有一行关键信息：`Skipping linting`——详细成因见 P1-07。

构建产物（First Load JS，实测自 build 输出）：

| 路由 | 页面 JS | First Load JS |
|---|---|---|
| `/session/[id]` | 19.4 kB | **195 kB** |
| `/session/[id]/interview` | 9.66 kB | 185 kB |
| `/session/[id]/audit` | 6.5 kB | 149 kB |
| `/r/[token]` | 1.84 kB | 144 kB |
| `/session/[id]/loop` | 16.7 kB | 142 kB |
| `/` | 7.68 kB | 138 kB |
| 全站共享 | — | 87.4 kB |

---

## 2. 规模统计（实测）

- `frontend/app` + `frontend/components` 下 tsx 文件：**67 个**，合计 **13133 行**
  - `app/`：18 个文件 / 4438 行
  - `components/`：49 个文件 / 8695 行
- 最大的 5 个文件：

| 行数 | 文件 |
|---|---|
| 874 | `frontend/app/session/[id]/audit/page.tsx` |
| 823 | `frontend/components/audit/AuditViews.tsx` |
| 637 | `frontend/app/session/[id]/loop/page.tsx` |
| 490 | `frontend/components/canvas/CanvasPanel.tsx` |
| 474 | `frontend/components/loop/LoopViews.tsx` |

- `"use client"` 文件：**60 / 67 = 89.6%**（仅 7 个仍是服务端组件）
- 任意值字号 `text-[Npx]`：**458 次**，其中 `text-[15px]` 338 次、`text-[13px]` 91 次、`text-[24px]` 14 次、`text-[17px]` 6 次、`text-[34px]` 5 次、`text-[52px]` 3 次、`text-[21px]` 1 次
- 全部方括号任意值：**2771 次**
- 硬编码 `rgba(...)` 颜色：**590 次**，去重后 **194 种**；任意十六进制色 `bg-[#...]`：70 次
- `min-h-[44px]`：**121 次**
- `any`：**0 次**（`as any` 0、`ts-ignore`/`ts-expect-error`/`ts-nocheck` 0）——这是一处明确的正面结论
- `className=`：1595 次；`<button>`：135 个；`input/textarea/select`：37 个
- 设计 token：`frontend/app/theme.css` 定义 27 个 `--v-*` 变量，`frontend/app/globals.css` 另有 6 个 `--bg-*`/`--text-*`
- 状态层：`frontend/store/` 8 个文件 3026 行，单一 zustand store（`frontend/store/sessionStore.ts:68`）
- 测试：34 个 `tests/*.test.cjs`，7633 行

---

## 3. 评分（0–100）

| 维度 | 得分 | 判据 |
|---|---|---|
| **类型安全** | **74** | 加分：tsc 0 错误、全仓 0 个 `any`、无 `ts-ignore`、契约层有 `lib/contracts.*.generated.ts` 系列生成类型（8 个文件）。扣分：`frontend/tsconfig.json:7` 为 `"strict": false`，`strictNullChecks` / `noImplicitAny` 全关，因此「tsc 通过」只证明语法与显式标注自洽，不证明空值与隐式 any 安全 |
| **可维护性** | **52** | 685 行的 `AuditPageContent` 单函数承担 19 个 store 选择器 + 12 个 `useState` + 7 个 `useEffect`；两套 UI kit 各写一遍同名原语；全仓 0 lint |
| **性能** | **60** | 最大首屏 195 kB 尚可接受，且已用 `next/dynamic` 分包；但 89.6% 客户端组件、0 处 `next/image`、20 处原生 `<img>`、340 kB 中文字体在 `<head>` 无条件 preload |
| **测试覆盖** | **72** | 358 个用例、7633 行测试、覆盖 SSE 分帧/去重/竞态守卫/页面渲染，质量高于多数同规模项目。缺口：无覆盖率统计、无交互级测试（点击/输入/流式写回）、e2e 仅 1 个 `tests/e2e/api-smoke.test.cjs` 且只测后端 |
| **一致性** | **44** | 194 种手写 rgba 覆盖 27 个设计 token；458 处任意字号而 `tailwind.config.ts:11-14` 已把 `xs`/`sm` 定义为 13px/15px；100 种互不相同的卡片边框类组合 |

**加权总分：61 / 100**（权重 20/25/20/20/15）

一句话定位：**守得住底线（0 any、全绿、测试扎实），但结构债务集中在「巨型客户端页面 + 双份 UI kit + token 失效」这三处。**

---

## 4. 问题清单

### P0（阻塞后续迭代）

**P0-01 审计页单组件 785 行、12 个状态、7 个副作用，职责至少 6 种**
`frontend/app/session/[id]/audit/page.tsx:76-860`
单个 `AuditPageContent` 同时承担：会话加载、Run 续订、审计快照拉取、closing 退避轮询、开场/作答、结束/取消、报告生成、错误码→重同步判定。19 次 `useSessionStore` 订阅使任一 store 字段变化都触发整页重渲染。
同类：`frontend/app/session/[id]/loop/page.tsx:111-141`（15 个 `useState`，其中 6 个是「哪个按钮正忙」的布尔）。

**P0-02 两套 UI kit 逐字复制，修改必漏一处**
`frontend/components/audit/AuditUiKit.tsx:17-18` 与 `frontend/components/loop/LoopUiKit.tsx:49-50` 的 `BTN_PRIMARY` 字符串**字节级完全相同**；`BTN_SECONDARY`、`BTN_AMBER`、`BTN_DANGER`、`Section`（`AuditUiKit.tsx:86` / `LoopUiKit.tsx:74`）、`EmptyHint`、`StringList`、`Spinner` 在两个文件里各实现一遍，共 287 行重复。改一次 44px 触控高度要改 121 处 + 2 处常量。

**P0-03 设计 token 已定义但被完全绕过，视觉改版无法全局生效**
`frontend/app/theme.css` 有 27 个 `--v-*` 变量，但 `components/`+`app/` 里手写了 **590 处 rgba（194 种不同色）** 与 70 处 `bg-[#...]`。换肤、对比度修复、暗色微调都必须逐文件改字符串。
同时 `frontend/tailwind.config.ts:11-14` 已把 `xs→13px`、`sm→15px` 写好，代码里却出现 338 次 `text-[15px]` 与 91 次 `text-[13px]`——**429 处本可写成 `text-sm`/`text-xs` 的等价任意值**，直接导致 Tailwind 的字号主题失去约束力。

### P1（需排期治理）

**P1-04 `strict: false` 让类型检查的保证打折**
`frontend/tsconfig.json:7`。`strictNullChecks` 关闭时，`sessionView` 上 `current_audit_id` 的每一层可选访问判断全靠人肉；0 个 `any` 说明团队自律性好，但没有编译器兜底，新增代码一旦漏写判空不会被拦下。建议分两步开 `strictNullChecks` → `strict`。

**P1-05 首屏字体预算 340 kB，且 `<head>` 无条件 preload**
`frontend/app/layout.tsx:19-35` 对每条路由都 preload `NotoSansSC-400.subset.woff2`（147,688 B）与 `NotoSerifSC-600.subset.woff2`（193,132 B），合计约 340 kB，与首屏主 JS 抢带宽。`frontend/app/theme.css:84-97` 已设 `font-display: swap`（正确），但衬线字体只在标题级使用，却同样全站预加载。
另：`frontend/app/layout.tsx:14` 用 `next/font/google` 引入 Inter，但 `frontend/app/theme.css:110` 的字体栈把 `"V Sans"` 排在 `var(--font-inter)` 之前，Inter 只在拉丁字形回退时才生效——下载收益与成本不匹配。

**P1-06 20 处原生 `<img>`，0 处 `next/image`，图片链路无优化**
`frontend/app/settings/team/page.tsx:148`、`frontend/app/settings/llm/page.tsx:15`、`frontend/app/settings/accounts/page.tsx:162`、`frontend/app/settings/access/page.tsx:84`、`frontend/app/ops/page.tsx:137` 等背景图既无尺寸声明也无格式协商，全部是 `.webp` 原图直出。头像（`frontend/app/session/[id]/page.tsx:125`）已正确加 `loading="lazy"`，但其余多数未加。`next.config.js` 未配置 `images`，切换成本主要在于补齐 `remotePatterns` 与尺寸。

**P1-07 全仓没有 ESLint，构建期显式跳过 lint**
`frontend/next.config.js:19-21` 设 `ignoreDuringBuilds: true`，build 日志如实打印 `Skipping linting`。实测 `node_modules` 中**无 eslint 包、无 eslint 二进制、无 .eslintrc**，而 `frontend/package.json:10` 仍保留 `"lint": "next lint"` 脚本——该脚本必然失败。这意味着 `react-hooks/exhaustive-deps`（785 行 / 7 个 effect 的页面最需要它）、未使用变量、`<img>` 提示等全部无人把关。

**P1-08 轮询与 SSE 并存，但缺统一的「服务端视图 vs 本地状态」仲裁层**
- SSE：`frontend/store/runStream.ts:474` 通过 `openRunEvents` 订阅（`frontend/lib/sse.ts`），已做 `run_id:event_seq` 去重与 generation 守卫，测试覆盖充分。
- 轮询：`frontend/components/interview/InterviewView.tsx:84` 每 30s、`frontend/components/chat/ChatPanel.tsx:97` 每 5s 各跑独立 `setInterval`。
- 审计页另有一套退避轮询（`frontend/app/session/[id]/audit/page.tsx:24` 引入 `CLOSING_POLL_DELAYS_MS`，使用于 `:425-458`）。
三种时间源互不感知，`sessionView` 的刷新时机散落在三个组件里，是「界面数字跳变/短暂不一致」的根因。

**P1-09 错误边界只有路由级，组件级无兜底**
全仓仅 `frontend/app/error.tsx:5` 一个路由级 error boundary，且实测**无常驻会话页面的 error.tsx**（`app/session/[id]/` 下只有 4 个子路由与 `page.tsx`）。`CanvasPanel` / `AuditViews` / `InterviewCamera` 任一渲染抛错会整页白屏。项目已具备 `ConnectionBanner`（`frontend/components/system/ConnectionBanner.tsx`）这类细粒度重试 UI，说明团队重视恢复体验，但缺少「局部崩溃不扩散」的结构保障。

**P1-10 营销首页是 394 行的客户端组件**
`frontend/app/page.tsx:1` 标 `"use client"`，为此页引入了 `useMagnetic` / `useSpotlight` / `useTilt` 三个交互 hook 与 8 张海报卡的动态效果，代价是把整页数据与结构打进客户端 bundle（`/` First Load 138 kB）。对照 `frontend/app/product/page.tsx`（178 B，纯服务端）——同一产品里已有正确范式，落地页却没有沿用。该页已用 `next/dynamic` 懒加载 `HistoryDrawer`（`frontend/app/page.tsx:24`），说明团队知道该怎么做。

### P2（持续优化）

**P2-11 `public/models` 22 MB 静态资源常驻仓库**
实测 `public/models/wasm` 19 MB + `public/models/face_landmarker.task` 3.6 MB。好消息是加载侧已正确懒加载：`frontend/components/interview/InterviewCamera.tsx:198` 用 `await import("@/lib/proctor-gaze")` 动态引入，`lib/proctor-gaze/createProctorSession.ts:5` 的 mediapipe 依赖因此不进首屏。问题在部署与仓库体积，不在运行时。

**P2-12 163 个未抽象的表单/按钮元素 + 100 种卡片类组合**
`<button>` 135 个、`input/textarea/select` 37 个，`className` 字符串里含 `rounded-*+border` 的去重组合达 100 种。与 P0-02 同源但更广：真正的重复在页面级，不只在那两个 kit 里。

**P2-13 `react-markdown` 直达聊天气泡，未分包**
`frontend/components/chat/MessageBubble.tsx:5` 静态引入。它随 `/session/[id]`（195 kB，全站最大首屏）一起下发，是最大单包里少见的、可推迟的依赖。

---

## 5. 最小重构方案（不改视觉、只改结构）

约束：仅移动/合并代码与提取常量，不改任何 className 的最终计算值，因此像素级不变；每步可独立合并、可独立回滚。

**第 1 步｜把两套 UI kit 合成一套（预期 −150 行、−0 视觉风险）**
新建 `components/ui/primitives.tsx`，收编 `AuditUiKit.tsx`(151 行) 与 `LoopUiKit.tsx`(136 行) 中逐字相同的部分：`BTN_*` 9 个常量、`Section`、`EmptyHint`、`StringList`、`Spinner`。
收益：287 行 → 约 140 行；后续 P0-03 的 token 替换写一遍即可全站生效。两处 `BTN_PRIMARY` 字节相同这一事实已实测，合并无分歧成本。

**第 2 步｜`text-[15px]`→`text-sm`、`text-[13px]`→`text-xs`（预期消除 429 处任意值）**
`frontend/tailwind.config.ts:11-14` 已把 `sm`/`xs` 定义为 15px/13px，属纯等价替换，视觉零变化。
收益：任意值从 2771 降到约 2342；`grep -c 'text-\['` 从 458 降到 29，之后可用 lint 规则永久锁死。建议用脚本批量替换后跑 build 比对 CSS 体积。

**第 3 步｜拆 `AuditPageContent`（785 行）为 4 个 hook（预期单文件 −450 行）**
按已存在的职责边界切：`useAuditSession`（加载 + 续订，`:76-140`）、`useAuditClosingPoll`（`:425-458`，已是完整闭包，几乎可直接搬出）、`useAuditActions`（开场/作答/结束/取消/重试）、`useAuditView`（选择器 + 派生）。
收益：`audit/page.tsx` 从 874 行降到约 420 行；7 个 `useEffect` 收敛到 3 个文件，`CLOSING_POLL_DELAYS_MS` 的退避逻辑可被 `loop` 页复用（该页同样需要「等后端进终态」）。

**第 4 步｜补齐 lint 与 error boundary（预期 0 行结构变化，堵住回归）**
`npm i -D eslint eslint-config-next` + 建 `.eslintrc.json` + 把 `frontend/next.config.js:20` 改回 `false`；同时为 `app/session/[id]/` 增补 `error.tsx`。
收益：785 行、7 个 effect 的页面从此有 `exhaustive-deps` 兜底；P1-09 的白屏风险降为局部降级。

**第 5 步｜把 194 种 rgba 收敛到 theme.css 的 token**
按出现频次取前 20 个 rgba 提升为 `--v-*` 变量（覆盖多数场景），再机械替换。因第 1 步已把常量集中到一处，此步只需改共享常量与页面级字面量。
收益：590 处 rgba → 预计 < 120 处；这是 5 步里唯一会触及视觉的步骤，因此放在最后，且可用前 4 步建立的 lint + build 做安全网。

> 顺序理由：1→2 是纯机械等价替换（先做，风险最低、立刻减少 diff 噪音）；3 是结构重排但被 4 的测试网保护不了，所以 4 紧随其后；5 动视觉，放最后。

---

## 6. 一条最关键建议

**先做第 1 步（合并两套 UI kit），并且只做这一步。**

理由是它同时是 P0-02 和 P0-03 的前置条件：现在 187 个按钮式元素分散在 67 个文件里，任何「统一 44px 触控高度」「统一 token」的意图都会退化成一次全仓字符串替换；把 `BTN_*` 与 `Section`/`Spinner` 等 15 个共享原语先收到一处（287 行 → 约 140 行，改动量小到能在一个 PR 内评审完），后面 458 处任意字号、590 处 rgba 的治理才有唯一落点。反之，若先动 token 或先拆巨型组件，两套 kit 会在拆分过程中继续分叉，重复实现的问题只会更隐蔽。

---

*本报告所有行号与计数均为本次实测；未修改仓库任何文件。*
