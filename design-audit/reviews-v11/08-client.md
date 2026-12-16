# 08 · 客户端开发组评审（「提前审」v11）

> 范围：`frontend/` 的渲染边界、状态机与竞态、登录态、缓存语义、首屏性能、类型与测试。方法：只读静态分析 + `npm test` 基线 + 隔离无头 Chrome 实测（1440 / 375 两档，复用现有 3001/8001 服务）。未改代码、未起服务；验证模型保存回跳时在本地测试库写入过一条配置，已删除回滚，生产未触碰。

## 1. 一句话结论 + 五维评分

一句话结论：客户端把「跑起来」的硬活做对了——SSE 重连退避、轮询兜底、幂等键、乐观回滚、版本门限都在；但它把最该失效的两样东西缓存成了永久值（登录态、模型配置），再叠上「顶栏永远显示登录、全站没有退出、历史会话只在面试页」，已登录用户会反复怀疑自己到底登没登上。

| 维度 | 得分 | 判据 |
| --- | --- | --- |
| 状态机与竞态 | 62/100 | 重连/退避/轮询/幂等/回滚齐；并发刷画布无序号、乐观消息按内容配对会删错 |
| 登录态一致性 | 30/100 | 顶栏恒显「登录」、无退出入口、`/login` 后 `useAuth` 残留、v2 的 401 不广播 |
| 缓存与失效语义 | 34/100 | 模型配置 Promise 永久缓存、保存成功不失效；`invalidateAuth` 全仓无调用 |
| 性能预算 | 52/100 | 会话页 187KB gzip、共享基线 105KB、字体 340KB preload、首屏 6 条 RSC 预取、无虚拟化 |
| 类型与测试保障 | 44/100 | `strict:false` + 构建期关 eslint；363 条测试全是纯函数/字符串断言，零浏览器交互 |

综合 44/100。

基线：`cd frontend && npm test` → **363 tests / 363 pass / 0 fail / 23.5s**（34 个 `tests/*.test.cjs` 加 `tests/e2e/api-smoke.test.cjs`，后者只打后端接口；无真实 DOM、键盘、布局、竞态用例）。

实测：已登录访问 `/session/683207d018c546f8b7b84e8d43a7eb37`，顶栏完整序列为 `产品脑暴工作台 | 01 写下 | 02 澄清 | 03 八席讨论 | 04 六维审计 | 05 报告 | 共享 | 画布 | 闭环 | 看报告 | 面试演练 | 产品全景 | 登录`；未登录点深链 → `/login` 登录 → SPA 回 `/` 后 1.6s 弹出登录框；清 cookie 后点「共享」只报「请先登录」且无弹窗；用 CDP 拦截伪造 `requires_config:true` 复现闸门死锁（本地栈是 system 模式，生产默认 byok）。

## 2. P0（必须修，6 条）

- **P0-1 模型配置保存成功后闸门仍把人挡在门外，设置页与闸门互相打脸。** `frontend/lib/bootstrap.ts:27-40` 把已 resolve 的 `GET /api/v2/llm-config` Promise 永久存在模块级 `inflight`，只有失败才置空；`frontend/components/llm/LlmConfigForm.tsx:97-115` 保存/清除成功后不清缓存，`frontend/app/settings/llm/page.tsx:45` 也不传 `onSaved`；`frontend/components/llm/LlmConfigGate.tsx:56` 的 effect 只依赖 `[pathname]`，`clearBootstrapCache()` 只在 `:64` 的「重试」按钮里调用。影响：BYOK 模式（`backend/core/config.py:84` 默认 byok）下新账号保存成功、表单显示已配置，点「返回工作台」再进任何业务页仍被「先配置你自己的模型 API」挡住，必须整页刷新；实测已复现整条链路。本地栈跑 system 模式（`backend/services/llm_config_service.py:129-131`），所以本地看不到，生产必现。
- **P0-2 会话过期后全站静默失败，不弹登录框也不跳登录页。** `frontend/lib/api.ts:108-110` 的 `apiV2()` 对 401 不做任何派发，只有旧 `api()`（`frontend/lib/api.ts:92-102`）会 `dispatchEvent("pm:auth-required")`；`frontend/components/auth/AuthGate.tsx:54-57` 一旦 `authVerified` 为真就永久放行（`:25` 模块级变量），`frontend/lib/useAuth.ts:45-50` 的 `invalidateAuth()` 全仓无调用。影响：cookie 过期后 getSession/messages/product-state/canvas/audit/loop/commands/shares 全走 v2，用户只看到「读取共享成员失败：请先登录」这类页内报错、顶栏照常显示，没有任何「重新登录」入口；实测清 cookie 后点共享，`[role=dialog]` 不存在、URL 不变。
- **P0-3 已登录用户的顶栏永远显示「登录」，且全站没有退出登录、历史会话、设置入口。** `frontend/components/layout/Chrome.tsx:141-150` 无条件渲染 `<Link href="/login">登录</Link>`（`loginTone` 只改样式）；`NavButtons`（历史会话/新对话/专家审计/闭环/设置/退出，`frontend/components/NavButtons.tsx:56-70` 是唯一 logout 实现）只挂在 `frontend/components/interview/InterviewHeader.tsx:48`，`frontend/components/Header.tsx:50` 全仓无页面引用；落地页 `frontend/app/page.tsx` 除 Chrome 外没有任何链接（`Link` 导入未用），`HistoryDrawer` 只在 `frontend/app/session/[id]/interview/page.tsx:230` 挂载；`frontend/app/login/page.tsx` 对已登录用户也没有重定向或提示。影响：已登录用户在工作台/落地/产品页看到「登录」并会被带到登录页；想回旧会话只能靠记 URL 或先进面试页；退出登录只能手动改 URL 或清 cookie。
- **P0-4 从 `/login` 整页登录成功后，`useAuth` 仍把用户当匿名，回首页会被再弹一次登录框。** `frontend/components/auth/LoginForm.tsx:123-133` 的 `finish()` 只 `markAuthVerified()` + `router.replace(safeNext(next))`，不调 `refresh()`/`clearMeCache()`；`frontend/app/login/page.tsx:79` 不传 `onSuccess`；`frontend/lib/useAuth.ts:62-80` 的 `cachedStatus` 一旦不是 `"unknown"` 就不再拉 `/api/auth/me`（root layout 里常驻的 `AuthDialogHost` 早已把它置成 `anonymous`）。影响：未登录点深链被 `AuthGate` 重定向到 `/login` 的用户，登录成功进入工作台后再点品牌回 `/`，`frontend/app/page.tsx:61-86` 会在 1.6s 后弹「登录后会保存你的会话、审计报告与闭环记录」，点开始又被 `:104` 的 `authStatusNow()` 当匿名再拦一次；实测复现。修法：`finish()` 后 `refresh()`，或让 `useAuth` 在 `pm:auth-resolved`/路由变化时失效重拉。
- **P0-5 中文输入法选词按 Enter 会把半截问题直接发出去。** `frontend/components/chat/InputBox.tsx:169-173` 只判断 `e.key === "Enter" && !e.shiftKey`，没有 `e.nativeEvent.isComposing` 或 `keyCode === 229` 守卫（全仓无 `isComposing` 命中）。影响：拼音输入按 Enter 上屏/选词时触发发送，消息立即入列并消耗一次 run 与配额（`sendMessage` 无二次确认、无撤回）；Chrome 视输入法组合态而定，Safari/部分 Windows IME 必现。修法：`if (e.nativeEvent.isComposing || e.keyCode === 229) return;`。
- **P0-6 375 宽不塌，但手机上没有「共享」、没有产品全景、没有退出入口。** 实测 375×812 会话页 `scrollWidth=375`、header 73px，无横向溢出；`frontend/app/session/[id]/page.tsx:215` 共享按钮 `hidden sm:inline-flex`、`:230` 闭环 `lg:inline-flex`、`:247` 面试演练 `xl:inline-flex`，`frontend/components/layout/Chrome.tsx:101` 产品全景 `hidden md:block`、`:76` 01–05 `hidden lg:flex`。影响：375–639px 只剩 `产品脑暴工作台 | 看报告 | 登录 | 讨论 | 画布`，成员协作与退出登录在手机上完全不可达（叠加 P0-3），移动端只能「一个人提问」。

## 3. P1（应该修，8 条）

- **P1-1 长会话与流式渲染没有做任何减负。** `frontend/components/chat/MessageList.tsx:172` 每个 token 都 `scrollIntoView({ behavior: "smooth" })`（平滑滚动被逐 token 重置），`:226` 把 `aria-live="polite"` 挂在整个消息滚动容器上，`:56` 起全量 `map` 渲染无虚拟化；`frontend/components/chat/MessageBubble.tsx:34,82` 每条 assistant 消息用 `ReactMarkdown` 且未 memo。影响：八席讨论 20+ 轮后流式期间掉帧、滚动抖动；读屏用户每来一个 token 就被重读整段历史；首屏一次渲染全部消息。
- **P1-2 首屏预算没有门禁，页面越大越吃亏。** `.next` 构建产物 gzip：会话页 187.3KB / 访谈 181.8KB / 审计 149.2KB，全站共享基线约 105KB，`/login` 111.7KB 而自有代码只有 4.7KB；`frontend/app/layout.tsx:23-41` 用 `<link rel="preload">` 预载 NotoSansSC-400（147KB）与 NotoSerifSC-600（192KB）两个字重；实测首屏后 208–234ms 连续发出 6 条 RSC 预取（`/`、`/product`、`/audit`、`/loop`、`/interview`、`/login`）与 3 个页面 chunk，另有 8 个头像图首屏全载。影响：4G/弱网下首屏与可交互时间被这些「用户没点」的请求拉长；没有 bundle/请求数预算，后续加功能只会继续涨。
- **P1-3 消息拉取失败被静默吞掉，界面表现为「空会话」。** `frontend/store/sessionHydration.ts:247-249` 的 `hydrateMessages` 用 `catch {}` 不设错误、不提示、不重试，首屏仍判成功。影响：弱网/网关 502 时用户进入会话看到 0 条消息，以为会话被清空或数据丢了；`messages=[]` 时「加载更早」也不出现，刷新前没有恢复入口。
- **P1-4 AuthGate 的 5 秒放行会放过一个迟到的 401，把正在输入的用户踢去登录页。** `frontend/components/auth/AuthGate.tsx:70-86` 用 `Promise.race([prefetchMe(), 5s])`，超时先 `setAuthorized(true)`；`prefetchMe()` 的 401 分支之后仍会 `router.replace("/login?next=...")` 并 toast，没有 `cancelled` 判定。影响：冷启动 + cookie 过期（`/api/auth/me` 慢于 5s）时用户可能已进入工作台、开始输入，随后被整页替换到 /login，输入丢失。
- **P1-5 公开报告链接 `/r/[token]` 是纯客户端渲染，分享出去没有报告标题。** `frontend/app/r/[token]/page.tsx:1,26-52` 为 `"use client"` + `useEffect` 里 fetch 后才渲染正文，首屏是骨架；全仓只有 `frontend/app/layout.tsx:10` 一处站点级 `metadata`，没有 `generateMetadata`/`openGraph`。影响：`/r/<token>` 在微信/飞书/Slack 预览里永远是站点通用标题与描述，首屏先空后填；外部抓取拿不到报告内容，公开分享这个出口的传播价值被浪费。
- **P1-6 乐观消息按「内容计数」配对、序号取「当前最大 +1」，同文连发会删错。** `frontend/store/sessionMessages.ts:74-100` 用服务端确认消息的 `content` 去抵消本地 `local-` 消息：同文连发两条时第一条确认会把两条本地消息都当已确认删掉；`:178-206` 的 `nextSeq` 取当前最大 seq+1，并发/重试的两条乐观消息会撞同一个 seq。影响：消息列表出现重复、丢一条或顺序错位，无报错，只能刷新恢复。
- **P1-7 键盘可访问性有三处缺口。** `frontend/components/auth/AuthDialogHost.tsx` 有 Escape、遮罩关闭、关闭后还焦点，但没有焦点陷阱，Tab 可跑到弹窗后的页面；`frontend/app/session/[id]/page.tsx:332` 画布浮层 `fixed inset-0 z-50` 没有 `role="dialog"`、`aria-modal`、Escape 关闭，只能点「收起」；`frontend/components/chat/MessageList.tsx:226` 的 `aria-live` 粒度过大（见 P1-1）。影响：键盘/读屏用户会丢失上下文或被弹出层困住，WCAG 2.4.3 与 4.1.2 不达标。
- **P1-8 同一会话并发 `refreshCanvas` 没有请求序号，只靠版本单调兜底。** `frontend/store/sessionHydration.ts:97-99` 只在 `projection.product_version < previousVersion` 时丢弃，相等不丢弃；先发后到的响应仍会 `set` 并提前把 `canvasLoading` 置 false（`product_state.updated` 与手动刷新/初始化并发时会撞上）。影响：画布短暂显示旧投影，或「生成中」徽标在结果未落定前提前消失，误导用户以为这一版已定稿。

## 4. P2（可以修，5 条）

- **P2-1 类型与 lint 两道闸门在构建期都是关的。** `frontend/tsconfig.json:7` `"strict": false`；`frontend/next.config.js:19` `eslint.ignoreDuringBuilds: true`。代码里 `: any`/`as any` 计数为 0 值得肯定，但 null/undefined 与回调参数仍靠 363 条测试兜底，漏一个 `useEffect` 依赖或 `possibly undefined` 编译器不会拦。影响：后续加页与重构的回归成本全部压到测试与人工评审上。
- **P2-2 Tailwind 扫描范围漏掉 `lib/` 与 `hooks/`。** `frontend/tailwind.config.ts` 的 `content` 只有 `./app/**` 与 `./components/**`；任何在 `lib/`、`hooks/` 里拼出的类名都不会进构建产物。影响：目前没炸，但一旦有人把类名映射抽到 `lib/` 就会静默丢样式，构建期无警告。
- **P2-3 SSE 重连 URL 同时带两个 `after_seq`。** `frontend/store/runStream.ts:474-475` 传给 `openRunEvents` 的 url 已由 `frontend/lib/api.ts:146-149` 拼好 `?after_seq=N`，`frontend/lib/sse.ts:175-180` 的 `withAfterSeq` 见到已有 `?` 再拼 `&after_seq=N`，`frontend/lib/sse.ts:271` 实际发出 `...?after_seq=N&after_seq=N`。影响：当前两值相同、FastAPI 取最后一个，功能无害；但语义依赖参数解析顺序，日后只改一处就会错位，应删掉重复拼接。
- **P2-4 死代码与未用导入。** `frontend/components/Header.tsx` 无任何页面引用（NavButtons 真实宿主只有 InterviewHeader）；`frontend/app/page.tsx:3` 导入 `Link` 未使用；`frontend/store/runStream.ts:93` 的 `runStreamCancel` 是 create 时求值的死变量。影响：读代码的人会误以为 Header 仍是全站顶栏，排查登录/导航问题时走错路。
- **P2-5 `app/theme.css` 没有任何宽度断点，移动端完全押在 Tailwind 默认断点上。** `frontend/app/theme.css` 的 12 处 `@media` 全是 `prefers-reduced-motion` 与 `hover: none`；实测 375 宽不塌，但栅格、字号、浮层高度全由类名控制。影响：后续任何在 `theme.css` 里写死宽度的样式都会绕过响应式体系，移动端回归只能靠人肉。

## 5. 用户想不到的 bug / 边界（6 条）

- **U-1 登录成功后被当成匿名（缓存时序）。** 根因不是 `AuthGate` 的 `authVerified`（`finish()` 已置真），而是 `useAuth` 的另一份 `cachedStatus`：常驻 root layout 的 `AuthDialogHost` 在匿名打开页面时就把它置成 `anonymous`，`frontend/lib/useAuth.ts:62-80` 只在 `unknown` 时重拉，`frontend/components/auth/LoginForm.tsx:123-133` 的整页登录路径只清前者不清后者。实测：回 `/` 后 1.6s 弹窗出现且不自动消失，此时 `/api/auth/me` 已是 200。
- **U-2 配置保存成功、闸门仍拦（缓存）。** `prefetchLlmConfig` 缓存的是 Promise 本身，resolve 后不失效；保存/清除成功路径没有 `clearBootstrapCache()`；`/settings/llm` 又恰好是闸门白名单页，不会触发重拉，于是「设置页说已配置、业务页闸门说没配」同屏矛盾，用户会以为保存按钮坏了。
- **U-3 会话过期后界面仍说已登录（边界）。** 旧 `api()` 路径还会弹登录框，v2 全部静默，形成「部分操作弹、部分不弹」的分裂；`authVerified` 永不复位，`cachedStatus` 也不会因 401 失效，所以顶栏、额度、账号态照常显示，只有具体请求报「请先登录」。
- **U-4 一条确认删掉另一条消息（竞态）。** `dropConfirmedLocalMessages` 按 `content` 计数配对：同文连发两条，第一条确认到达时把两条 local 都当已确认删除，第二条确认到达后反而找不到对应消息；同时 `nextSeq = 最大 +1` 会让并发的两条乐观消息拿同一个 seq，排序和 React key 都可能抖一下。
- **U-5 冷启动迟到的 401 把人从输入框踢走（边界）。** `Promise.race` 5s 超时先放行，`prefetchMe()` 的 401 分支没有检查页面是否已放行/已卸载，迟到后直接 `router.replace("/login?next=...")`；用户此时可能在工作台里已经敲了半段问题。
- **U-6 消息拉取失败显示成空会话（边界）。** `hydrateMessages` 的 `catch {}` 把 502/超时吞成「0 条消息」，首屏判成功，`loadEarlierMessages` 的「加载更早」又依赖已有 `earliestSeq` 才能出现，用户没有任何入口知道是拉取失败还是会话真的空了。

## 6. 优化空间（5 条）

- **拆 layout 与 client 边界。** 把 `AuthDialogHost`、`CursorAura`、`ToastProvider`、`ConnectionBanner`、`LlmConfigGate` 按路由段下沉：`/login` 不该背 111.7KB（自有 4.7KB），`/r/[token]` 公开页不该包在登录闸门与模型闸门里；`/r/[token]` 应改为服务端取数 + `generateMetadata`，标题与摘要按报告生成。
- **给首屏立预算。** landing/产品页的 `Link` 预取改 hover 触发或 `prefetch={false}`（先砍 6 条 RSC 与 3 个页面 chunk）；头像 `loading="lazy"` 并限尺寸；字体只 preload 正文字重，标题字重延后或走 `font-display: swap`；`llm-config` 与 `me` 合并成一次引导请求，或由服务端注入首屏态。
- **长会话渲染。** 消息列表做窗口化（保留尾部 + 加载更早）；消息按 id `memo`、ReactMarkdown 结果按消息缓存；滚动改 rAF 节流 + 80px 阈值；`aria-live` 换成独立 live region 只播报最新一条或「正在生成」摘要；提供「回到底部」按钮替代强制跟随。
- **类型与测试闸门。** 先开 `strictNullChecks` + `noImplicitAny`，`eslint` 移到 CI；补 Playwright 冒烟：登录→创建→流式→审计→报告、401 过期、模型保存回跳、IME Enter、375 顶栏，并把 401/缓存失效做成 store 级单测。
- **导航补齐。** 顶栏右侧改成账号菜单（账号、设置、历史会话、退出登录），移动端加收纳菜单；产品全景与 `/ops` 在移动端要有入口；`HistoryDrawer` 不应只属于面试页。

## 7. 最狠的一条判断

这套前端把最难的状态机写对了，却把最贵的两个缓存写错了：登录态和模型配置都没有失效路径。于是产品最核心的两句承诺——「每一步都留痕」和「配好就能用」——在客户端这一层会静默失效：过期了不提示，保存了不生效；而 363 条测试全绿，一条都没碰到这两处。一个卖「把事审清楚」的产品，自己的前端有两处会对用户说谎。