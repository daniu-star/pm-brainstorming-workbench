# 07 · 用户增长运营组评审（「提前审」v11）

> 评审视角：只从用户增长与运营看，不评视觉细节。事实基线为本地仓库代码与 `https://www.brainstorming.top` 的页面路径。

## 1. 一句话结论与五维评分

一句话结论：这条漏斗**每一段都断，而且断的地方全都不联网**——没有一行埋点、没有一个可验证的外部证据、没有一个能把站外访客带回来的分享出口；所以现在的增长问题不是「转化率低」，而是**量不出来、也传不出去**。

| 维度 | 得分 | 判据 |
| --- | --- | --- |
| 漏斗完整度 | 55/100 | 落地→提交→登录→澄清→脑暴→审计→报告→分享→回访九段齐全，但登录墙位置、限流假冷却、议题丢失三处硬断点 |
| 信任证据可信度 | 30/100 | 首页唯一社会证明是一段固定示例，标注的会话 id 在库里不存在，且不可点开验证 |
| 分享传播力 | 25/100 | `/r/<token>` 无 OG、无标题、无图、正文无 CTA、报告不含议题原文，转发出去是白卡 |
| 留存与回访机制 | 20/100 | 零召回、零回访、零「回到上次」；`GET /api/v2/sessions` 接口现成却没人用 |
| 运营可度量性 | 10/100 | 全仓零埋点，连「今天有几个人提交了议题」都答不出来 |

综合 28/100。

## 2. 漏斗逐段：流失发生在哪

| 段 | 页面/代码 | 流失原因（具体到文案、等待、空态、断点） | 严重度 |
| --- | --- | --- | --- |
| 落地页 | `frontend/app/page.tsx:140-215` | 首屏只有「先审清楚，再动手」加一行副标题；三个数字 08/06/01 无单位无解释；无客户数、无评价、无名气背书；匿名停留 1.6 秒被弹窗打断 | 高 |
| 落地页→提交 | `frontend/app/page.tsx:88-104` | 匿名先写议题、点提交才弹登录；`problem` 只在 `useState`（`:39`），弹窗里点「打开完整登录页」（`frontend/components/auth/LoginForm.tsx:455`）跳 `/login` 不带 next，议题与续跑 ref 全丢 | 极高 |
| 登录（验证码） | `backend/api/auth_routes.py:67-117` | 点完发送立刻乐观切到输码步（`LoginForm.tsx:141-148`），而服务端是后台线程投递、固定回 `queued`（`backend/core/auth.py:667-685`），用户不知道信在不在来 | 高 |
| 登录（限流） | `backend/core/auth.py:160/172/182` | 拒绝文案没有阿拉伯数字，`backend/api/auth_routes.py:83` 的 `re.search(r"\d+")` 取不到 → `wait_seconds = 60`，UI 只倒计时 60 秒，真实封锁是一小时，可无限循环 | 极高 |
| 登录→澄清 | `frontend/app/session/[id]/page.tsx:152-172` | 首屏是「正在召集八席」纯等待态（`OPENING`），无「预计 X 秒」、无 skeleton、无取消；失败态（`:174-189`）只有「回到首页」 | 高 |
| 澄清 | `frontend/app/product/page.tsx:32` | 营销页承诺「3–5 个问题」，实际是产品教练多轮追问，无进度指示、无「还剩几个问题」 | 中 |
| 脑暴 | `frontend/components/layout/Chrome.tsx:15-21` | 五段阶段导航全部指向 `/product#brief` 等营销锚点，不在当前会话里；用户点「六维审计」会离开工作区去看营销页 | 高 |
| 审计→报告 | `frontend/app/session/[id]/report/page.tsx:198-211` | 未完成态写「答完至少 3 题并覆盖六维之后」，与文案组已提的「六维全部覆盖才允许结束」是两套规则，用户不知道该信哪个 | 中 |
| 报告→分享 | `frontend/app/session/[id]/report/page.tsx:39-53` | 「重新生成链接」点一次签一枚新 token，但旧链接不失效、新链接只存在组件 state 里，刷新就永久丢失 | 极高 |
| 公开链接→回访 | `frontend/app/r/[token]/page.tsx:85-90` | 全页只有一个页头「了解这个产品 →」，正文 `:117` 读完即结束，无回站 CTA、无议题上下文（`_PUBLIC_FIELDS` 不含 `problem_statement`） | 极高 |
| 回访 | `frontend/components/layout/Chrome.tsx:122-137` | 「使用记录」在无当前会话时 `href="/"`；`frontend/store/sessionStore.ts:330` 的 `currentSessionId` 不持久化；落地页无「最近议题」 | 高 |

## 3. P0（必须修，8 条）

- **P0-1 全站零埋点，九段漏斗没有一段可度量。** `frontend/app/api/` 下只有 `email-proxy/route.ts` 一个路由；前端全仓 grep `analytics|gtag|umami|posthog|plausible|mixpanel|clarity` 零命中，后端无事件表。影响：任何增长动作都无法算提升。改法：暂不引第三方脚本，先加五个事件（`landing_view` / `problem_submit` / `auth_success` / `session_created` / `report_shared`）打到自建 `/api/events`。
- **P0-2 首页唯一的社会证明是不可验证的固定样例，且标注的会话 id 在库里不存在。** `frontend/app/page.tsx:227` 写「真实审计摘录 · 9631078A」，`:17-26` 注释自认「这是**固定示例**，不随数据库变化」；本地 `sessions` 表无任何以 `9631` 开头的 id（真实 id 是 32 位 hex，如 `683207d018c546f8b7b84e8d43a7eb37`）。影响：懂行的访客一眼判定这是手写样例，「真实」二字反而把整页可信度清零。改法：换成一份真实报告的 `/r/<token>` 可点链接，或把标签改成「示例审计（已脱敏）」，并补上时点。
- **P0-3 公开报告页没有 OG/metadata，是分享链路的黑洞。** `frontend/app/r/[token]/page.tsx:1` 是 `"use client"`，内容靠 `:33` 的 `useEffect` fetch；全站唯一 metadata 在 `frontend/app/layout.tsx:10-17`（title「产品脑暴工作台｜写下决定之前，先把这件事审清楚」），无 `opengraph-image`、无 `sitemap.ts`、无 `robots.ts`。影响：链接发到微信、Slack、X 是无标题无图白卡，而这是产品唯一免登录、能从站外带流量的页面。改法：给 `/r/[token]` 加 `generateMetadata`（服务端读 `backend/api/v2/public_reports.py:149` 同一份快照，title 用议题＋结论句），补一张 1200×630 的 OG 图。
- **P0-4 公开报告页正文末尾没有 CTA，访客读完无处可去。** 全页仅 `frontend/app/r/[token]/page.tsx:85-90` 页头一个「了解这个产品 →」，正文 `:117` 用 `<ReportView readOnly />` 收尾。影响：最高意向的访客（认真读完一整份六维报告的人）被放生。改法：正文后加「这份报告是用『提前审』跑出来的 → 写下你的议题」，带输入框直接跳 `/` 的 `#start`。
- **P0-5 注册墙卡在转化最高点，用户刚写的议题会被丢掉。** 匿名可以填议题，但 `frontend/app/page.tsx:88-104` 点提交时才弹登录；`problem` 只是 `useState`（`:39`），续跑靠 `pendingCreate = useRef`（`:42`）与 `pm:auth-resolved` 事件（`:50-58`）。弹窗内「打开完整登录页」（`frontend/components/auth/LoginForm.tsx:455`）跳 `/login` 且不带 next，议题与续跑标记同时丢失；整页刷新同样丢。改法：议题写 `localStorage` 草稿（`frontend/app/page.tsx:167-215` 的 textarea 加 debounce 存），`:455` 的链接补上 next 参数。
- **P0-6 限流拒绝文案没有数字，前端把一小时锁死显示成 60 秒，用户陷入无限重试。** `backend/core/auth.py:160`「发送过于频繁，请一小时后再试」、`:172`「该邮箱发送过于频繁，请一小时后再试」、`:182`「当前发送请求过多，请稍后再试」三句都不含阿拉伯数字；`backend/api/auth_routes.py:82` 用 `re.search(r"\d+", str(exc))` 取重试秒数，取不到就回落 `wait_seconds = 60`（`:83`），前端 `frontend/components/auth/LoginForm.tsx:159` 与 `:181-182` 照此倒计时。对比 `backend/core/auth.py:627`「请等待 {wait_seconds} 秒后重新发送」与 `:333`「请 3600 秒后再试」都能正常解析。影响：用户等完 60 秒再试仍是 429，循环三五次即放弃——注册环节最贵的一处流失，代价是改三句文案。改法：三处文案改成带真实剩余秒数（对齐 `:627` 的写法），密码路径同步 `backend/api/auth_routes.py:194`。
- **P0-7 验证码邮件没有回站链接、没有退订、没有中文品牌名，投递失败用户不可见。** `backend/core/auth.py:535-556` 主题「PM Brainstorm 登录验证码」，正文只有验证码与有效期，没有一个能点回 `brainstorming.top` 的链接，品牌名与站点名「产品脑暴工作台」也不一致；`frontend/app/api/email-proxy/route.ts:235-242` 取 env 凭据、`:244-250` 硬拒 587/25 端口。`backend/core/auth.py:667-685` 异步投递固定返回 `queued`，失败只写日志并在下一次 `/api/auth/methods`（`backend/api/auth_routes.py:151-173`）才体现。影响：信进垃圾箱时用户既不知道谁发的、也找不到回站入口。改法：邮件正文加「回到登录页继续」按钮＋页脚反馈入口；`queued` 改成可轮询的 delivery 状态。
- **P0-8 没有任何回访/召回机制，留存结构上为 0。** 全仓 grep `召回|回访|reminder|digest|newsletter|订阅|周报` 无业务命中（命中的都是 SSE 订阅与 hash digest）；`frontend/store/sessionStore.ts:330` 的 `currentSessionId: null` 纯内存不持久化；`frontend/components/layout/Chrome.tsx:122-137` 的「使用记录」在无当前会话时 `href="/"`，等于点回原页；`frontend/app/page.tsx` 落地页没有任何最近会话入口。影响：关掉标签页就再无入口回来。改法：落地页读现成的 `GET /api/v2/sessions`（`backend/api/v2/sessions.py:58-65`），登录态下直接列「最近三个议题」＋「继续上次」。

## 4. P1 / P2

- **P1：匿名首访 1.6 秒自动弹登录，且刚好放过最认真的人。** `frontend/app/page.tsx:60-86` 的 `setTimeout(..., 1600)` 若命中正在输入的 textarea 就直接 return **且不写** `sessionStorage["pm_login_nudge_v2"]`，该 key 没写则后续不再触发；不打字的人被弹窗劝退。改法：删掉自动弹，改右下角常驻轻提示「登录后自动保存」，只在提交时弹。
- **P1：登录接口明文返回账号邮箱列表。** `backend/api/auth_routes.py:135` 返回 `password_emails`（服务端未脱敏），靠前端 `frontend/components/auth/LoginForm.tsx:61-65` 的 `maskEmail` 遮。改法：服务端脱敏后再返回，或只回「是否启用密码登录」。
- **P1：验证码＝事实上的开放注册，无边界与 onboarding。** `backend/core/auth.py:694-714` 只校验 6 位数字与码哈希，`create_session_token`（`:722-729`）接受任意邮箱，无邀请码、无域名白名单；注册后无引导页。改法：加邀请码或域名白名单开关；首次进会话页插一张 30 秒三步卡。
- **P1：验证码错误只有一句「验证码错误或已过期」。** `backend/api/auth_routes.py:219` 把输错、过期、尝试超限压成同一个 401，而 `backend/core/auth.py:37` 的 `MAX_VERIFY_ATTEMPTS=5` 会在第 6 次静默作废验证码。改法：区分三种状态，超限时直接给「重新发送」。
- **P1：报告页没有「再开一个新议题」。** `frontend/app/session/[id]/report/page.tsx:169-191` 只有回审计、闭环工作台、面试演练，回 `/` 只能靠 `:78-83` 的「← 返回工作台」。改法：aside 加「审一个新议题」主按钮，跳 `/` 并带上 `from=report` 参数。
- **P1：营销页只有两个 CTA，全站没有一个「先看一份真报告」的入口。** `frontend/app/product/page.tsx:73` 与 `:198-202` 只指向 `/` 与 `/login`；全站无 `/demo`（`frontend/app` 路由全集确认）。改法：把 P0-2 的那份真实报告固定为 `/demo`，两页各挂一个入口。
- **P1：落地页失败文案把开发环境细节抖给用户。** `frontend/app/page.tsx:112`「创建会话失败，请确认后端服务已启动」。改法：「暂时没能建立决策空间，已记录，点一次重试」。
- **P2：`/product` 页的审计证据也是示例。** `frontend/app/product/page.tsx:133` 写「取自一次真实审计会话，未做美化。」，上方六维列表（`:37-56`）同样无出处、无链接、无时点，与 P0-2 是同一个信任问题，先修首页即可。
- **P2：30 天链接过期无任何提醒。** `backend/api/v2/public_reports.py:32` 的 `LINK_TTL_SECONDS = 30*24*60*60`，页面只在打不开时提示「过期或权限变更后，需要会话所有者重新生成」（`frontend/app/r/[token]/page.tsx:105-115`）。改法：报告页显示到期日。
- **P2：配额（`rate_limits`）对真实用户不构成门槛，但对陌生人也不设门槛。** `backend/core/config.py:91-92` 的 `account_daily_token_limit`/`account_daily_call_limit` 默认都是 0（不限），窗口 `backend/domain/contracts/constants.py:65` 为 24 小时滚动；`backend/services/quota_service.py:171-180` 的超额文案带 UTC 时间。当前不必收紧，但它意味着「谁都能建号跑完整流程」，与 P1 的开放注册是同一个风险面。

## 5. 优化空间（含本周三个增长动作，均 <1 人日）

- **动作 A（约 2 小时，最高优先）：让「被锁住」变成「告诉你还要等多久」。** 改 `backend/core/auth.py:160/172/182` 三句文案带真实剩余秒数，同步 `backend/api/auth_routes.py:82-83`、`:194`。衡量指标：登录 429 后 5 分钟内二次尝试成功率、`auth_success / auth_started`。
- **动作 B（约 4 小时）：给 `/r/<token>` 装 metadata＋底部 CTA。** 在 `frontend/app/r/[token]/page.tsx` 加 `generateMetadata`（服务端读 `backend/api/v2/public_reports.py:149-165`），title 用议题＋结论句，补 OG 图；正文后加回站 CTA 与议题输入框。衡量指标：分享链接外部访问量、外部访问→回站点击率。
- **动作 C（约 3 小时）：议题草稿落地＋登录回跳带 next。** `frontend/app/page.tsx:39` 与 `:167-215` 加 `localStorage` 草稿，`frontend/components/auth/LoginForm.tsx:455` 补上 next 参数。衡量指标：`problem_submit → session_created` 转化率。
- **为什么 `/r/<token>` 现在还不够好：它被当成「导出物」而不是「获客页」。** 它是唯一免登录、天然带外部流量的页面，却连自己在审什么都没说清——`backend/api/v2/public_reports.py:35-46` 的 `_PUBLIC_FIELDS` 白名单**没有 `problem_statement`**，访客看到六维结论却不知道审的是哪件事。改成：白名单加脱敏后的议题原文，报告顶部一行「这份审计审的是……」。
- **为什么分享动作现在还不够好：它在最贵的一步失败且不可撤销。** `frontend/app/session/[id]/report/page.tsx:39-53` 每次点都 POST 新 token（`backend/api/v2/public_reports.py:79-85`），`publicUrl` 只活在 `useState`（`:36`）；`:109` 按钮文案从「生成公开链接」变「重新生成链接」，暗示旧链接作废，实际旧链接仍然有效到 30 天（`backend/api/v2/public_reports.py:5-7` 自认「无法逐个撤销，只能靠 30 天过期」）。`:47` 用 `window.location.origin` 拼接，本地会复制出 `http://127.0.0.1:3001/r/...` 死链；`:157-165` 复制成功无任何反馈。改成：生成后写 `sessionStorage` 并显示到期日，复制后给「已复制」态，本地环境提示「此链接仅本机可访问」。
- **为什么回访现在还不够好：连「回到上次」都不存在。** 当前不需要做邮件召回／周报——产品是低频、单人、非订阅的工作台（一次审计 30–60 分钟，一个季度用几次），推送召回成本高于收益，还会抬高发信域名的投诉率。真正该做的是零成本的「回到上次」：落地页列出最近三个议题与「继续上次」，用的是已经存在的 `GET /api/v2/sessions`。
- **为什么团队共享现在还不够好：没有「拉同事一起看」的入口。** `frontend/app/settings/access/page.tsx:154-190` 的共享是会话级 `viewer` 授权，藏在设置页里；报告页 aside 没有任何邀请入口。改成：报告页加「拉一位同事进来看」，复用现成 shares 接口，把单点使用变成小团队使用。

## 6. 用户想不到、也测不出来的流失点（4 条）

- **限流窗口按整点对齐，文案说「一小时」但真实等待可能是 1 分钟，也可能是 59 分钟。** `backend/repositories/auth_repo.py:205` 的 `window_start = now // window_seconds * window_seconds`：10:59 触发限流，11:00 就解禁；10:01 触发则要等到 11:00。用户永远无法从文案推断何时能再试，只能反复点，而每点一次都在加深「这站坏了」的判断。
- **「重新生成链接」既撤销不了旧链接，也拿不回新链接。** `frontend/app/session/[id]/report/page.tsx:44-47` 每次都签新 token，旧链接继续有效到 30 天（`backend/api/v2/public_reports.py:5-7`）；新链接只存在页面 state，刷新后连拥有者自己也拿不到。想收回一份发错的报告，产品里没有任何按钮——这是 B 端最不可接受的一种失败。
- **最认真输入的那批用户，永远看不到登录引导；而随手点进来的那批，被 1.6 秒弹窗赶走。** `frontend/app/page.tsx:68-78`：1.6 秒时若 `document.activeElement` 是输入框就 `return` 且不写 `sessionStorage["pm_login_nudge_v2"]`，这个 key 没写则后续 effect（依赖 `[authStatus]`）也不再触发；结果是打字的人被静默放过、提交时才被打断，不打字的人被弹窗劝退。两个方向都拦错了人。
- **公开报告不含议题，导致它天然不可转发。** `backend/api/v2/public_reports.py:35-46` 白名单不含 `problem_statement`，`frontend/app/r/[token]/page.tsx:117` 直接渲染 `ReportView`；访客拿到的是一份「某几维有证据、某几维是缺口」的结论，读不出上下文，转发者的同事更读不懂。分享率低不是文案问题，是报告缺了第一句。

## 7. 最狠的一条判断

这个产品把 90% 的力气花在「审得对不对」上，却把「有没有人来、来了会不会走、走了能不能回来」全部留空：零埋点、零 OG、零回访，首页唯一证据是一段库里查不到的固定样例，而把用户挡在门外的，是三句没有数字的「请一小时后再试」。**它现在不是一个漏斗，而是一个只进不出的漏斗口——所有人都在同一个 60 秒倒计时里流失，而团队看不见，因为没有任何一个数字被记下来。**
