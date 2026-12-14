# 前端审计 · v10

只读审计，对象 `frontend/`（Next.js 14 App Router、React 18、zustand、Tailwind 3.4）。门禁沿用既有 `npx tsc --noEmit`、`npm test`（358 用例）、`next build`。本报告不写代码，只给判定、证据与改法。

## 1. 评分

**63 / 100**

| 判据 | 分数 | 依据 |
| --- | --- | --- |
| 类型安全 | 48 | `frontend/tsconfig.json:7` 为 `"strict": false`，全仓 0 处 `any`、0 处 `@ts-ignore`，但门禁在非严格模式下拦不住 null 与隐式 any，40+ 个手写返回类型全靠人工对齐后端 |
| 组件复用 | 58 | audit 与 loop 各自一套 UiKit、同名常量类名完全不同，`INPUT_CLASS` 四份，按钮高度三套口径 |
| 渲染性能 | 62 | 61/68 个 tsx 是客户端组件，15 处整 store 解构，流式回复逐 token 触发平滑滚动，消息列表存在 O(n²) 统计 |
| 可维护性 | 66 | 单文件最大 901 行，但 lib 纯函数化（`auditView`/`loopView`/`phaseRouter`）与 358 条用例是真资产，`components/motion/CursorAura.tsx` 只挂 2 个空 div 的做法是全仓最佳范式 |

## 2. 量化

- `frontend/app`：18 个 `.tsx`、4474 行。`frontend/components`：50 个 `.tsx`、8893 行。合计 68 个 tsx、13367 行。
- 最大的 8 个文件（行数）：`frontend/app/session/[id]/audit/page.tsx` 901、`frontend/components/audit/AuditViews.tsx` 867、`frontend/app/session/[id]/loop/page.tsx` 628、`frontend/components/canvas/CanvasPanel.tsx` 490、`frontend/components/brief/BriefCard.tsx` 478、`frontend/components/loop/LoopViews.tsx` 474、`frontend/components/auth/LoginForm.tsx` 453、`frontend/components/interview/InterviewCamera.tsx` 381。
- 目录分布：loop 5 文件 1512 行、chat 9 文件 1229 行、audit 3 文件 1120 行、interview 4 文件 841 行、auth 3 文件 657 行、canvas 5 文件 656 行、llm 2 文件 428 行、layout 4 文件 324 行。
- `"use client"`：61 处（app 15、components 46）。app 下只剩 `layout.tsx`、`loading.tsx`、`not-found.tsx` 三个文件留在服务端。
- `useEffect`：35 个 tsx 内共 66 处。
- 重复 UI kit：`frontend/components/audit/AuditUiKit.tsx` 导出 14 个常量（`BTN_PRIMARY`/`BTN_BRAND_SM`/`BTN_SECONDARY`/`BTN_GHOST`/`BTN_GHOST_DANGER`/`BTN_AMBER`/`BTN_AMBER_LG`/`BTN_DANGER`/`BTN_DANGER_LG`/`LINK_BTN`/`LINK_BTN_LG`/`TEXTAREA_CLASS`/`CARD_ERROR`/`CARD_AMBER`）加 5 个组件；`frontend/components/loop/LoopUiKit.tsx` 导出 5 个同名常量（`BTN_PRIMARY`:49/`BTN_SECONDARY`:51/`BTN_AMBER`:53/`BTN_DANGER`:55/`INPUT_CLASS`:57）加 4 张 Tone 映射与 6 个组件。同名常量视觉完全不同：audit 是 teal 描边配 `rounded-lg`，loop 是 `#E08725` 实心配 `rounded-[2px]`；`Section`、`EmptyHint`、`StringList`、`Spinner` 四个组件语义相同、实现两份。
- 重复常量：`INPUT_CLASS` 四份（`LoopUiKit.tsx:57`、`components/share/SharePanel.tsx:37`、`components/llm/LlmConfigForm.tsx:14`、`app/settings/accounts/page.tsx:30`）另加 `app/settings/team/page.tsx:33` 一份变体；`BUTTON_CLASS` 一份在 `app/settings/accounts/page.tsx:31`。按钮高度三套口径并存：`min-h-[44px]` 82 处、`min-h-11` 45 处、同名常量 14 个。
- useEffect 瀑布：业务请求的串行不在 effect 内，而在 store 内。`frontend/store/sessionLegacy.ts:297→307→309→314` 是四段 `await` 接力，`frontend/store/sessionHydration.ts:168→196` 内部再两段。effect 层的真问题是重入与重依赖：`frontend/components/llm/LlmConfigGate.tsx:55` 依赖 `[pathname]`，每次导航重拉一次配置。

## 3. 问题清单

**P0**

- **P0** `frontend/tsconfig.json:7` 为 `"strict": false`，`allowJs: true` + `skipLibCheck: true`。现象：`tsc --noEmit` 是门禁却不校验 null 与隐式 any，后端契约变了编译期无感。风险：`lib/api.ts` 的 40+ 手写泛型与 `store/*.ts` 的 581 行状态机靠运行期才发现字段缺失。改法：先单独一轮开 `strictNullChecks` 与 `noUncheckedIndexedAccess`，从 `lib/`、`store/` 开始收口，`next build` 保持 `ignoreBuildErrors: false`。
- **P0** `frontend/app/layout.tsx:47` 把 `AuthGate` 与 `LlmConfigGate` 串行套在 `<body>` 里，且全仓无 `middleware.ts`、无服务端登录态注入。现象：非白名单页首屏必经两次全屏 loading（「正在验证登录状态…」→「正在检查模型配置…」）。风险：冷启与冷唤醒时首屏被两次 RTT 钉死。改法：`RootLayout` 改 async，读 cookie 与配置后把 `initialAuth` / `initialLlmView` 作为 props 下传，两个 Gate 首帧直接有值。
- **P0** `frontend/components/auth/AuthGate.tsx:50-51` 用 5s `AbortController` 兜底，`setAuthorized(false)` 在 effect 首行。现象：每个非公开路径首次进入都先渲染整屏 loading 再发 `/api/auth/me`；注释自述 Space 唤醒最坏 43s。风险：一旦 `me` 慢于 5s，先放行再报「登录状态校验超时」，页面随后被业务 401 打回。改法：`me` 的结果随首屏 RSC 下发，Gate 只做 401 兜底跳转，不做阻塞渲染。
- **P0** `frontend/components/llm/LlmConfigGate.tsx:27-55` 依赖 `[pathname]` 且无模块级缓存。现象：每次客户端导航都重新 `getLlmConfig()`，而它串行在 AuthGate 之后。风险：会话 → 审计 → 闭环 三次跳转额外三次 `/api/v2/llm-config`。改法：把配置并入 `me` 响应的同一份 bootstrap，或加模块级 promise 缓存（`useAuth` 已有该模式可照抄）。
- **P0** `frontend/store/sessionLegacy.ts:297-318` `hydrateV2` 严格串行：`getSession` → `hydrateMessages` → `hydrateProductAndCanvas` → `hydrateFailedRun`，之后才并发丢出 audit/loop/subscribe。风险：打开任意会话最坏 5 个串行 RTT（session → messages → product-state → canvas → failed-run），首屏卡在 4 次串行网络。改法：四段中 `messages` 与 `product/canvas` 互不依赖，先 `Promise.all` 再补 failed-run；`sessionView` 拿到即可放行渲染。
- **P0** `frontend/components/chat/MessageList.tsx:170-174` 滚动 effect 依赖 `[items.length, streamingContent]` 并调 `scrollIntoView({ behavior: "smooth" })`。现象：流式输出每来一个 token 就发起一次平滑滚动。风险：中低端机流式全程主线程被 scroll 动画抢占，用户上滑阅读被强行拽回底部。改法：改依赖 `[items.length]`，流式期间用 `scrollTop = scrollHeight` 直接赋值或 `requestAnimationFrame` 节流到 ~100ms。

**P1**

- **P1** `frontend/components/chat/ChatPanel.tsx:30`、`frontend/components/chat/MessageList.tsx:86`、`frontend/components/brief/BriefCard.tsx:71`、`frontend/components/canvas/CanvasPanel.tsx:309` 共 15 处 `= useSessionStore();` 无选择器解构。现象：拿整个 store，任意字段变化全量重渲染；全仓另有 52 处已用选择器，说明范式已存在却未统一。风险：一个 token 更新会让 SeatRail、画布浮层、简报卡同帧重算。改法：按字段 `useSessionStore((s) => s.x)`，跨字段用 `useShallow`。
- **P1** `frontend/components/chat/MessageList.tsx:249-250` 在 `rows.map` 内做 `rows.slice(0, index + 1).filter(...).length` 求轮次号。风险：行数 n 时 O(n²)，长会话（数百条）每次重渲染都重算。改法：进 map 前一次 `reduce` 预算出 `roundNumberByKey`，或让 `MessageList` 直接消费带序号的 view。
- **P1** `frontend/lib/shares.ts:60-68` `getCurrentEmail()` 是全仓第三处打 `/api/auth/me`（另两处是 `AuthGate.tsx:51` 与 `lib/useAuth.ts:26`），且被 `frontend/app/session/[id]/page.tsx:122-130` 在 effect 里调用。风险：打开会话页同帧两次 me；该处走 `api()`，401 会命中 `frontend/lib/api.ts:97-99` 的全局登录弹窗，把「读不到邮箱」升级成「请你登录」。改法：删掉这次请求，改读 `useAuth().user` 的模块级缓存。
- **P1** `frontend/lib/api.ts:92-102` 对所有非 `/api/auth` 路径的 401 一律 `dispatch("pm:auth-required")`。现象：任何后台轮询（run 快照、审计 closing 轮询）的 401 都会弹全屏登录框。风险：登录态真过期与单个接口 401 无法区分，误弹把用户从流程里打断。改法：只在用户显式动作（sendCommand/startAudit）的 401 弹窗，后台轮询改为静默失败并降级。
- **P1** `frontend/components/auth/LoginForm.tsx:127-128` 登录成功后 `router.replace()` 紧跟 `router.refresh()`。现象：`refresh()` 强制整棵 RSC 树重渲染，等于让 `AuthGate`、`LlmConfigGate` 的模块级标记与缓存再走一遍无效路径。风险：登录后到工作台可用被多叠一次 RSC 往返。改法：只 `replace()`；确需刷新数据时由目标页自己拉。
- **P1** `frontend/lib/interaction/cursor.ts:82` 与 `:103` 在每次 `pointermove` 里各做一次 `closest()`（`isTextField` 与 `isInteractive`），且 `:116` 监听挂在 `window` 上。风险：鼠标快速移动时每个事件两次 DOM 树查询，长列表页可测到掉帧；虽然 rAF 指数阻尼与 `settled` 停帧（`:76-78`）方向正确，但入口开销未省。改法：缓存 `lastTarget`，target 未变直接复用上次判定。
- **P1** `frontend/app/session/[id]/audit/page.tsx` 单文件 901 行、7 个 `useEffect`、单页面内联 4 段状态机（closing 轮询、resync、recovery、confirm 弹窗）。风险：任何一处状态判断改错都难以定位，`AuditViews.tsx` 已 867 行仍救不了页面层。改法：抽出 `useAuditController`（数据与副作用）与 `useAuditActions`（命令与回执），页面只留布局；报告类视图下沉到 `AuditViews` 子文件。
- **P1** `frontend/app/api/email-proxy/route.ts:213` 以 `provided !== expected` 明文比较 `x-api-key`。风险：时序侧信道可逐字节猜测（虽在 Node 内网仍属缺陷），且密钥走环境变量单点。改法：`crypto.timingSafeEqual` 加等长校验；密钥轮换与最小权限独立处理。
- **P1** `frontend/app/api/email-proxy/route.ts:255-261` GET 无条件返回 `configured` 与完整 payload 结构提示。风险：未鉴权即可探测邮件代理是否启用，为供应链探测提供免费信号。改法：GET 也要求 `x-api-key`，或仅在 `NODE_ENV !== "production"` 暴露。

**P2**

- **P2** `frontend/lib/interaction/cursor.ts:381-383` `useRevealOnScroll` 用 `setInterval(scan, 400)` 轮询 6 秒扫 `[data-reveal]`。现象：每页最多 15 次全文档 `querySelectorAll`。风险：与首屏请求争主线程，且 6 秒后新出现的节点永不入场。改法：`MutationObserver` + `IntersectionObserver` 双观察，零轮询。
- **P2** `frontend/app/page.tsx:45-53` 该 `useEffect` 无依赖数组。现象：每次渲染都 `removeEventListener` + `addEventListener`。风险：与 `handleCreate` 闭包错配，登录回调可能拿到旧闭包。改法：补 `[handleCreate]` 或用 ref 转存。
- **P2** `frontend/next.config.js:19-20` `eslint.ignoreDuringBuilds: true`。现象：`next build` 是门禁但 lint 完全失效。风险：`useEffect` 缺依赖、未使用变量这类正被本报告点名的模式无人拦截。改法：单独一步 `next lint` 进 CI，先 `warn` 后 `error`。
- **P2** `frontend/components/motion/CursorAura.tsx:10-18` 只挂两个空 div、CSS 变量驱动光斑，不做每帧 React 渲染。这是全仓最正确的性能决策，反向说明其余动效组件（`useTilt`/`useSpotlight`/`useMagnetic` 在 10+ 页面各挂一份 window 监听）缺统一注册表。
- **P2** `frontend/components/chat/MessageBubble.tsx:14` 未 `memo`，而列表内嵌 `DiscussionRound` 与角色头像。风险：`MessageList` 任意重渲染时全部气泡重算 markdown。改法：`memo` 加自定义比较，`react-markdown` 结果按 message id 缓存。

## 4. 首屏与登录链路的往返账

**非白名单页冷启（例如 `/session/<id>`）**：文档 RSC → `AuthGate` 的 `/api/auth/me` → `LlmConfigGate` 的 `/api/v2/llm-config` → 会话的 `getSession` → `listMessages` → `getProductState` → `getCanvas` → `hydrateFailedRun`。前三条严格串行，后五条严格串行，合计 8 段首屏代价。

- 省第一次往返：`/api/auth/me` 与 `/api/v2/llm-config` 合并为一次 `/api/v2/bootstrap`，或干脆由 `middleware.ts` 读 cookie 把结果写进请求头，`RootLayout` 下发 `initialAuth` + `initialLlmView`。收益：每次非白名单导航省 2 次往返、2 个整屏 loading。
- 省第二次往返：`sessionLegacy.ts:307-314` 的 `messages` 与 `product/canvas/failedRun` 无依赖关系，`Promise.all` 之后只剩 2 段而非 5 段。
- 省第三次往返：`getCurrentEmail()` 复用 `useAuth` 缓存，`router.refresh()` 直接删除。

**登录链路（`/login`）**：`/api/auth/methods`（`LoginForm.tsx:104`）→ `/api/auth/email/verify` 或 `/api/auth/password` → `router.replace` 的 RSC → `router.refresh` 的 RSC → 目标页 `me` → `llm-config` → 会话页第三次 `me`。登录成功到工作台可用共 6 次往返。

- 省第 1 次：`verify` 的响应体直接回 `{ email, llm_configured }` 写入 store 与模块级缓存，登录后不再补 `me`。`AuthDialogHost.tsx:68` 的 `await refresh()` 一并删掉。
- 省第 2 次：删 `LoginForm.tsx:128` 的 `router.refresh()`。`replace()` 已经带上目标路由的 RSC，`refresh()` 是纯重复。
- 省第 3 次：`LlmConfigGate` 在登录成功事件里预取一次并缓存，进入落地页不再等。

三项合计把「登录 → 可用」从 6 次往返压到 3 次，把「非白名单页冷启」从 8 段压到 4 段。

## 5. 最狠的判断

这套前端的问题不是代码写得差，而是**缺一层「一次往返把状态装齐」的入口**：登录态、模型配置、会话快照三条链路各自为政、层层串行，于是每个新页面都要重付一次同款首屏税。两套 UiKit 的视觉分歧只是表象，往返结构才是复利为负的资产——`CursorAura.tsx` 用 18 行证明团队懂性能，而 `layout.tsx:47` 用 6 行把它全抵消掉。
