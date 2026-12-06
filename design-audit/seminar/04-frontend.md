# 前端工程评审（PM Brainstorm）

## 结论

最该修的一个工程问题是 **react-markdown 全链路静态进了客户端首屏**。它只服务两条路由，却带来 34.4 kB gzip 的独立增量，把 `/session/[id]` 推到 189 kB、`/session/[id]/interview` 推到 180 kB（全站仅有的两个超过 150 kB 的页面），并与零虚拟化、18 处整店订阅叠加，构成主路径的包体与渲染双重缺口。先把它做成「流式期间纯文本 + 结束后按需加载」，是收益最高的一刀。

## 构建与包体（实测）

`cd frontend && npx next build`：Next.js 14.2.35，11 个路由，编译成功，exit 0。

| 路由 | First Load JS | 路由 | First Load JS |
|---|---|---|---|
| `/session/[id]` | **189 kB** | `/settings/llm` | 110 kB |
| `/session/[id]/interview` | **180 kB** | `/settings/access` | 108 kB |
| `/session/[id]/audit` | 144 kB | `/settings/team` | 108 kB |
| `/session/[id]/loop` | 141 kB | `/settings/accounts` | 106 kB |
| `/` | 133 kB | `/login` | 99.2 kB |
| `/ops` | 117 kB | `/product` | 96.3 kB |
| 共享基线 | 87.4 kB | `/_not-found` | 87.6 kB |

超过 150 kB 的只有 `/session/[id]`（189 kB）与 `/session/[id]/interview`（180 kB）。按 `.next/app-build-manifest.json` 逐 chunk 实测，两者的共同增量是 `static/chunks/551-f49a75e7e5102b9d.js`（raw 114.6 kB / gzip 34.4 kB），且**只有这两条路由引用它**。其特征串计数为 micromark 1、mdast 2、hast 3、remark 5，即 react-markdown 的解析链。引入点是 `components/chat/MessageBubble.tsx:5` 的静态 import（用于 `:49` 与 `:90`），经 `components/chat/MessageList.tsx:5` 汇入 `components/chat/ChatPanel.tsx:7`，最终由 `app/session/[id]/page.tsx:9` 静态引入。

反向证据是同类重库处理正确：`@mediapipe/tasks-vision` 经 `components/interview/InterviewCamera.tsx:198` 的 `await import("@/lib/proctor-gaze")` 懒加载，未进首屏。团队已有按需加载能力，markdown 未用。共享大头 `fd9d1056`（raw 168.8 / gzip 52.6）是 react-dom，17 条路由共用，属正常基线。

`npx tsc --noEmit` 为 0 错误；但 `frontend/tsconfig.json` 是 `"strict": false`，实测 `tsc --noEmit --strict` 只报 2 个错误，严格化成本极低。显式 `any` 全仓 0 处，`as unknown as` 4 处（`lib/apiTransport.ts:277`、`:283`、`lib/sse.ts:391`、`store/sessionStore.ts:197`），类型卫生好于常见项目。真正的门禁缺口是 lint：仓库无 ESLint 配置，`npm run lint` 直接进入 `next lint` 的交互式配置向导，`next.config.js` 另设 `eslint.ignoreDuringBuilds: true`，因此 `components/loop/LoopViews.tsx:353/360/399` 三条 `exhaustive-deps` 豁免永不会被检查。

## 性能与状态

- **列表无虚拟化**：`components/chat/MessageList.tsx:214` 对 `rendered` 全量 `map`，`components/HistoryDrawer.tsx:175` 对 `historySessions` 全量 `map`；全仓 0 处 `react-window`/`react-virtual`。历史会话加载 `store/sessionStore.ts:407` 直接 `api<SessionSummary[]>("/api/session")`，无 limit；消息侧靠 `store/sessionHydration.ts:221` 的 `limit: 100` 分页兜底。
- **零 memo 化**：全仓 `React.memo`/`memo(` 为 0 处，`MessageBubble` 未包裹，流式每个 token 都让整个消息列表重渲染并重解析已完成的 markdown。
- **整店订阅**：18 处 `useSessionStore()` 不取选择器（`components/chat/MessageList.tsx:75`、`components/interview/InterviewView.tsx:48` 等），任一字段变更即整树重渲染；带选择器调用 46 处。
- **同一概念多处存**：`messages` 与 `messagesBySession` 双写（`store/sessionMessages.ts:45-47` 单向镜像）；`canvas` 与 `canvases` 双存，而 `canvases` 写于 `store/sessionHydration.ts:121/151`、**全仓无读取点**，是死状态；`productState`/`productStates` 并存（仅取基线版本）；`phase` 与 `v2Phase` 双源且 `store/runStream.ts:382` 同时写，消费端以 v2 优先、legacy 兜底。
- **竞态已受控**：SSE 与 REST 都写 `canvas`/`productVersion`，但有 `acceptProductVersion` 单调守卫（旧版本 pushWarning 后 break）与 `SessionGuard{sessionId,generation}` 的 `isGuardCurrent`，`store/sessionHydration.ts:94-96` 另用版本比较把 `generating` 复位。未发现无守卫双写。
- **泄漏**：`seenEvents` 为 `Map<string, Set<string>>`，`store/runStream.ts:471` 只 `set` 不 `delete`，唯一清理点是 `store/sessionStore.ts:525` 的 `reset()`，长会话多轮 Run 下无限增长。定时器侧对称（`app/login/page.tsx:76`、`components/chat/ChatPanel.tsx:95`、`components/interview/InterviewView.tsx:84` 均有 clear）。

## 可访问性（统计）

| 指标 | 实测 | 指标 | 实测 |
|---|---|---|---|
| `<button` | 123（38 个缺 `type`） | `aria-` | 111（含 aria-label 76） |
| `:focus-visible` | 8（仅 2 文件） | `<label` | 24 |
| `<img` / `alt=` | 20 / 20 | `role=` | 46 |
| `onKeyDown` | 7 | `tabIndex` | 2 |

图标按钮缺 `aria-label` 为 0 处（首轮正则报的 13 处全是误报），`<img>` 100% 带 `alt`（装饰图 `components/HistoryDrawer.tsx:194` 用 `alt=""`，正确）。缺口有三：其一，`app/theme.css:317-321` 有全局 `:where(...):focus-visible` 兜底，但本地只有 8 处 `focus-visible`，与 27 处 `outline-none`（`app/login/page.tsx:405` 等）叠加后焦点可见性不可保证；36 个表单控件中 14 个既无 `aria-label` 也无 `id`（`components/loop/LoopBars.tsx:71/82/94/113/204`、`app/settings/accounts/page.tsx:190/200/210` 等），只靠包裹式 `<label>` 隐式关联。其二，123 个 button 有 38 个未写 `type`（`components/HistoryDrawer.tsx:107/152`、`app/session/[id]/audit/page.tsx:690/697`），在 form 内默认 submit。其三，全站唯一带 `role="dialog"` 的是 `components/HistoryDrawer.tsx:98-100`（含 `aria-modal`、Escape、焦点归还，做对了），其余模态均无 dialog 语义。

## 错误处理

传输层扎实：`lib/apiTransport.ts:429` 超时 15 s、`:445` 首试 12 s、`:443` 4 次尝试、`:446-449` 退避 800/1600/3000 ms 加 250 ms 抖动；写请求默认不重试并自动带 `Idempotency-Key`（`:561-562`）；200 但正文非 JSON 时抛 `INVALID_RESPONSE`（`:613-623`），修复了旧实现 `return undefined as T` 被 `isEndpointUnavailable` 误判而静默降级 legacy 的 FE-02 P1；`errorFromResponse` 先 `text()` 再 parse，避免网关 HTML 502 吞掉 code。SSE 侧 `lib/sse.ts:136` 空闲 45 s、`:247-252` 连接 3 次、连接超时 10 s、502/503/504 重试，按 `run_id + event_seq` 去重。

会让界面卡死或白屏的有三处：第一，**唯一的真白屏**：`lib/llmConfig.ts:90` 在 `view === null` 时返回 `"loading"`，而 `components/llm/LlmConfigGate.tsx:37-41` 对 401 只 `setFailed(false)`、不置 `view`，于是整屏「正在检查模型配置…」永不出队。第二，`lib/audio.ts:30` 的 `let aborted = false` 是从未置 true 的死变量，`fetch` 无 signal、无超时，TTS 请求可永久挂起、播放按钮卡住。第三，`components/interview/InterviewView.tsx:84-110` 每 30 s 发一次无超时、无 in-flight 保护的 `fetch(/api/voice/capabilities)`，弱网下请求叠加。边界只覆盖根级：全站仅 `app/error.tsx` 与 `app/loading.tsx`，`/session/[id]`、`audit`、`interview`、`loop` 下无嵌套边界，任一渲染异常都会整页被根边界替换、导航与已加载状态全丢。

契约侧：`lib/contracts.generated.ts` 文件头自述为 M1 手写镜像而非自动生成，后端 `backend/tests/test_contract_parity.py` 拼接 `contracts*.generated.ts` 做 parity 守卫。业务侧无手拼 URL 构造请求体，`fetch` 仅 5 处且 3 处在传输层；残留是 `app/login/page.tsx:131/168/204` 三处内联 `JSON.stringify` 请求体，无契约类型约束。

## 改法

1. `MessageBubble` 拆分双路径：流式期间只渲染纯文本，流结束后再用 `next/dynamic` 加载 markdown 渲染器；顺带给 `MessageBubble` 包 `React.memo`，把 18 处整店订阅改成选择器。
2. `MessageList` 引入虚拟化（或对已渲染条目做窗口裁剪），`HistoryDrawer` 改成分页游标。
3. 删掉 `canvases`、`productStates` 死镜像；`messages` 由 `messagesBySession` 单一派生；合并 `phase`/`v2Phase`。
4. `LlmConfigGate` 的 401 分支改为 `setFailed(true)` 或渲染错误态；`lib/audio.ts` 接 `AbortController` 与 15 s 超时；`InterviewView` 的轮询加单飞守卫（in-flight 时不发下一次）。
5. 补 4 个路由级 `error.tsx`/`loading.tsx`；补 ESLint 配置与 `lint` 脚本；打开 `strict`。

## 验收断言

- `npx next build` 中 `/session/[id]` First Load JS ≤ 160 kB、`/session/[id]/interview` ≤ 150 kB，且两条路由的 manifest 不再引用含 `micromark` 特征的 chunk。
- 1000 条消息的会话首屏渲染的 `MessageBubble` 实例 ≤ 30（虚拟化生效），流式期间已完结气泡不再重渲染。
- `npm test` 358/358 通过（当前 357，唯一失败为 `tests/report-cover-render.test.cjs:99` 断言 `/img/r1-report-stack.jpg`，而 `components/audit/AuditViews.tsx:90` 已改为 `/img/poster-audit.jpg`）。
- `npm run lint` 存在且 exit 0；`npx tsc --noEmit --strict` exit 0。
