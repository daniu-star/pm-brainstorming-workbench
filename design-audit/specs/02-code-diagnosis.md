# 02 前端结构性缺陷诊断（代码级）

> 审查对象：`frontend/`（Next.js 14 App Router + React 18 + Tailwind 3.4 + zustand）
> 审查方式：仅静态阅读，未启动 dev server / build，未改动 `.next`；未修改任何业务代码。本文是唯一产物。
> 结论口径：P0 5 条、P1 7 条、P2 5 条，共 17 条。所有 `file:line` 均可在当前工作区直接核对。

---

## 结论摘要（按严重度）

| 编号 | 缺陷 | 一句话结论 | 优先级 |
|---|---|---|---|
| P0-01 | 路由可达性矩阵错误 | 302 行落地页 `app/page.tsx` 在任何登录/配置状态下都不可见；`/ops`、`/settings/team`、`/settings/access` 被模型闸门整屏吞掉 | P0 |
| P0-02 | 顶部导航无响应式策略 | 390px 下 `scrollWidth=535`（溢出 145px），根因是 Header 行 `min-width:auto` + 7 个 44px 按钮不折行、不横向滚动、不折叠 | P0 |
| P0-03 | 错误信息裸奔内部细节 | 审计页把 `OperationalError: ... no such column: steps.created_at [SQL: SELECT …]` 原文渲染给用户，三层均无「对外文案/内部诊断」边界 | P0 |
| P0-04 | 审计页 / Loop 页布局失控 | `max-w-3xl`（768px）单列 + `min-h-screen`：1440 下内容宽 736px、左右各 352px 空白，底部大面积空带；同类问题出现在 loop 页 | P0 |
| P0-05 | 工作台三条并列提示条 | owner + brainstorming / audit_completed 阶段必然同时出现 3 条同权重横幅（共享 / 审计 / Loop），且审计还有 NavButtons 第三入口 | P0 |
| P1-01 | 阶段标签 4 套映射 | Header、`lib/access.ts`、MessageList、Loop 各自一套阶段文案；同一 `clarifying` 有「产品教练·思路梳理 / 澄清中 / 澄清」三种叫法，可用性判断分散在 5 处 | P1 |
| P1-02 | skip-link 目标缺失 | layout 提供 `#main-content` 跳转，但 6 个主页面没有该 id，快捷键等于普通滚动 | P1 |
| P1-03 | 键盘焦点几乎不可见 | 全项目 `focus-visible` 仅 1 处（HistoryDrawer），按钮/链接无全局焦点样式 | P1 |
| P1-04 | 触控目标 <44px 清单 | 落地页 quick-start 27px、三提示条按钮 32px、审计页 36px、product 页 CTA 40px 等 10+ 处 | P1 |
| P1-05 | 宽屏固定 440 + 移动端 `h-screen` | 工作台右栏 `md:w-[440px]` 不随视口增长，`h-screen` 在移动浏览器被地址栏裁切 | P1 |
| P1-06 | llm-config 每次导航重拉 | LlmConfigGate 依赖 `[pathname]` 无缓存无单飞；首次进入业务页串联 2 个全屏 loading | P1 |
| P1-07 | 子页无全局导航 | audit / loop 子页自建精简 header，脱离 `Header`，只能靠一条返回链接 | P1 |
| P2-01 | 字号体系缺失 | `text-[10px]` 123 处 + `text-[11px]` 185 处 = 308 处 / 38 文件，无 token、无阶梯 | P2 |
| P2-02 | 硬编码色板 | `text-{red,amber,…}-400` 类 257 处（42 文件），绕过设计 token | P2 |
| P2-03 | 死样式 `.bg-dots` | globals.css 8 个被点名的自定义类中仅 `.bg-dots` 零引用 | P2 |
| P2-04 | `transition-all` 13 处 | 集中在 NavButtons/InputBox，非全局滥用，但缺统一过渡规范 | P2 |
| P2-05 | 三套 header 设计语言 | 落地页（自建 fixed header）、登录页、工作台（`Header` 组件）、子页（精简 header）互不复用 | P2 |

---

## 0. 复核基线

**做了什么**
- 逐文件静态阅读门禁、路由页、共享组件、`lib/`、`store/`、`app/globals.css`。
- 全量 grep 统计：字号、色板、`aria-label`、`focus-visible`、`whitespace-nowrap`、`overflow-x-auto`、`transition-all`、固定宽度、`id="main-content"`、`/ops` 链接、自定义 CSS 类引用。
- 对「三条提示条」按 phase 枚举触发条件；对「双门禁」按模块级缓存与 effect 依赖推演请求时序。

**没做什么**
- 未启动 dev server / build / 未触碰 `.next`（3001 生产构建与 8001 后端均未影响）。
- 像素级实测数据（1440×900 的 x=1595、390px 的 535、735px 内容宽、底部 260px 空白、按钮高度 29/20px）来自需求方实测；本文只用代码复核其**机制**，能算出吻合值的给出算式，算不出的列入第五节「需修正」。

---

## 一、P0 缺陷

### P0-01 路由可达性矩阵错误：落地页是死页，`/ops` 与设置页被模型闸门整屏吞掉

**现象**
未登录访问 `/` 一律 302 到 `/login`；登录后若未配置模型 key，`/`、`/session/*`、`/ops`、`/settings/team`、`/settings/access` 全部被同一张「先配置你自己的模型 API」卡片替代。`app/page.tsx` 那 302 行落地页在任何状态下都不会被任何用户看到。

**证据**
- `frontend/app/layout.tsx:16-33`：全站路由被 `<AuthGate><LlmConfigGate>{children}</LlmConfigGate></AuthGate>` 包裹。
- `frontend/components/auth/AuthGate.tsx:10`：`const PUBLIC_PATHS = new Set(["/login", "/product"]);` → 不含 `/`。
- `frontend/components/auth/AuthGate.tsx:42-54`：`/api/auth/me` 返回 401 时 `router.replace(\`/login?next=${next}\`)`。
- `frontend/app/login/page.tsx:100-107`：登录成功后的 `next` 缺省为 `/`，于是用户落回 `/`。
- `frontend/lib/llmConfig.ts:69`：`GATE_ALLOWED_PATHS = ["/login", "/product", "/settings/llm"]`。
- `frontend/components/llm/LlmConfigGate.tsx:80-81`：白名单直接 `return <>{children}</>`；`:118-145` `requires_config` 渲染「先配置你自己的模型 API」面板。
- `frontend/app/page.tsx:75`：落地页本体 `<main id="main-content" …>`（302 行，含 hero + 快速开始 + 流程 + 页脚）。
- `frontend/app/ops/page.tsx:133`：ops 页 `<main id="main-content">`（267 行，只读 `/health/detail`）。
- `/ops` **全站零入口**：`href="/ops"`、`push("/ops")`、`replace("/ops")` 在 `frontend/` 下匹配数 = 0。
- 三份「路径清单」各自硬编码：`AuthGate.tsx:10`、`llmConfig.ts:69`、登录默认落点 `login/page.tsx:100-107`。

**根因**
路由可达性是「两个独立白名单 + 一个默认落点」的隐式乘积，没有任何单一真源，也没有测试矩阵。`/` 同时是登录成功默认落点，却被两份白名单双双遗漏；`/ops` 是「既要鉴权又没有任何入口」的孤儿页；`/settings/team`、`/settings/access` 被当作业务页挡在模型闸门外，但这两个页面本身并不需要模型配置。闸门的语义是「进工作台必须配 key」，实现却写成了「除三个路径外一切皆需 key」。

**修复方案**
1. 新建 `frontend/lib/routeAccess.ts`，成为唯一真源：

```ts
export type RouteAccess = "public" | "app";           // public: 免登录
export const PUBLIC_ROUTES = ["/", "/product", "/login", "/ops"] as const;
export const LLM_FREE_ROUTES = ["/", "/product", "/login", "/ops", "/settings"] as const; // 前缀匹配
export function isPublic(path: string) { return PUBLIC_ROUTES.some(p => path === p || path.startsWith(p + "/")); }
export function isLlmFree(path: string) { return LLM_FREE_ROUTES.some(p => path === p || path.startsWith(p + "/")); }
```

2. `AuthGate` 用 `isPublic(pathname)` 替换 `PUBLIC_PATHS`；`LlmConfigGate` 用 `isLlmFree(pathname)` 替换 `GATE_ALLOWED_PATHS`。
3. 明确 `/` 的产品策略（二选一，不要留空）：
   - 方案 A（推荐，保住 302 行落地页）：`/` 为 public 的营销页；未登录点「开始脑暴」→ `router.push("/login?next=/session/new")`；已登录且无 key → 在 `/` 顶部挂一条 `bypass` 提示而不是整屏替换。
   - 方案 B：`/` 服务端 `redirect("/product")`，并把落地页内容并入 `/product`，删掉 `app/page.tsx`。
4. 给 `/ops` 一个入口（设置页脚或 `Header` 的「系统状态」），或明确标为内部页并从 public 移除——不能维持现状的「既不可达又要登录」。
5. 补单测：`routeAccess.test.ts` 对 `PUBLIC_ROUTES × {未登录, 已登录未配 key, 已登录已配 key}` 断言放行结果；`gateState`（`lib/llmConfig.ts:83-92`）同理。

**优先级与影响面**
P0。影响 100% 用户的第一屏：新用户看不到产品介绍，老用户被一张配置卡片挡在门外。落地页 302 行 + product 页 280 行设计投入全部沉没。

---

### P0-02 顶部导航无响应式策略：390px 溢出 145px，7 个 44px 按钮平铺

**现象**
390px 视口下 `document.documentElement.scrollWidth = 535`（溢出 145px），整个工作台可横向拖动；顶部 7 个入口（历史会话 / 新对话 / 专家审计 / 模型 API / 团队 / 权限 / 退出）在窄屏挤成一行并把页面撑宽。

**证据**
- 真正的溢出容器是 `frontend/components/Header.tsx:30` 的 `header`：
  `<header className="h-14 bg-dark-800/80 backdrop-blur border-b border-zinc-800/50 flex items-center justify-between px-4 shrink-0">`
  它是 flex 行，**无 `flex-wrap`、无 `min-w-0`、无 `overflow-x-auto`**；`shrink-0` 只作用于纵向（父级 `h-screen flex flex-col`），不解决横向。
- 左区 `Header.tsx:31` `flex items-center gap-4`（logo + 分隔符 + 阶段标签），logo 文案 `PM BRAINSTORM` 不可断行。
- 右区 `Header.tsx:49` `<div className="flex items-center gap-3">` 包裹 NavButtons，**该 div 无 `min-w-0`**，作为 flex 子项默认 `min-width:auto` 不发生收缩。
- 内层 `frontend/components/NavButtons.tsx:44`：`<div className="flex items-center gap-1.5">`；7 个按钮（:48 / :57 / :68 / :87 / :96 / :105 / :115）全部 `min-h-[44px] min-w-[44px] whitespace-nowrap`；文字用 `hidden sm:inline` 隐藏（:48 等），但按钮本身仍是 44px 最小值，**隐藏文字不解决最小宽度**。
- `frontend/components/quota/QuotaBadge.tsx:44`：`hidden … md:inline-flex` → <768 不占位（因此 390px 时是 7 个而非 8 个按钮）。
- 前一组算式（可复核）：左区 ≈ logo 32 + gap 10 + 文字 75 + gap 16 + 分隔 4 + gap 16 + 阶段标签 ≈165；右区 ≈ 7×44 + 6×6 = 344；header 内边距 32 → **≈541 ≈ 实测 535**。
- 对照：`frontend/components/interview/InterviewHeader.tsx:18-19` 已经用了正确写法（`gap-2 px-4` + 左区 `min-w-0` + 右区 `flex-wrap` + `truncate`），说明仓库里已有可复用范式。

**根因**
按钮尺寸走「触控优先」（44px 最小），容器走「桌面平铺」（一行 + `justify-between`），中间没有断点策略：≥md 该平铺、<md 该折叠成图标 + 溢出菜单。`whitespace-nowrap` 与 `min-w-[44px]` 叠加使 7 个按钮的最小内容宽度刚性为 344px，而 header 无法换行也无法滚动，只能撑破视口。同时 `min-w-0` 缺失让收缩彻底失效。

**修复方案**
1. `Header.tsx:30`：`flex items-center justify-between gap-3 px-4` 保留，但补 `min-w-0`；把右区抽成 `<HeaderActions />`。
2. 断点策略（推荐折叠而非滚动，7 个入口滚动条本身就是反模式）：

```tsx
// Header.tsx:49 右区
<div className="flex min-w-0 items-center gap-2">
  <NavButtons />                       {/* 内部加 hidden md:flex */}
  <MobileNavMenu />                    {/* <md 显示：单个 44px 图标按钮 + 抽屉 */}
</div>

// NavButtons.tsx:44
<div className="hidden items-center gap-1.5 md:flex">…</div>

// MobileNavMenu：同一份 items 数据源，渲染 <button aria-label="打开导航" aria-expanded aria-controls="mobile-nav">
// 抽屉复用 HistoryDrawer 的 fixed right-0 w-[280px] max-w-[85vw] 模式，每项 min-h-[48px]
```

3. 若不想做抽屉，最低成本兜底：`NavButtons` 容器 `flex overflow-x-auto scrollbar-none`、按钮 `shrink-0`，并把 `Header` 里 logo 文案 `hidden sm:inline`、阶段标签 `hidden lg:inline`。
4. 加回归检查：Playwright 脚本在 390 / 768 / 1024 / 1440 四档断言 `document.documentElement.scrollWidth === clientWidth`。

**优先级与影响面**
P0。影响全部 <768 用户（移动端整页横向滚动、fixed 元素错位、输入框被推出视口）。注意：1440 下的溢出数字见第五节修正（代码层面无法复现，需元素级复测），但修复方案对两种宽度都成立。

---

### P0-03 错误态裸奔：审计页把 SQLAlchemy / SQLite 的运行期异常原文渲染给用户

**现象**
审计页把 `OperationalError: (sqlite3.OperationalError) no such column: steps.created_at [SQL: SELECT …]` 整段展示；用户看到表名、列名、SQL 语句，既看不懂也无法自助，同时暴露内部数据模型。

**证据**
- 渲染点：`frontend/components/audit/AuditViews.tsx:439-458`，其中 `:443-446`

  ```tsx
  <p className="text-sm text-red-400">
    {AUDIT_LOAD_ERROR_TEXT}
    {entryState.loadErrorText ? `：${entryState.loadErrorText}` : ""}
  </p>
  ```

  `AUDIT_LOAD_ERROR_TEXT` 大概是「审计信息读取失败，请重试」，后面直接拼接原始 message，**无截断、无分类、无折叠、无复制入口**。
- `frontend/lib/auditViewErrors.ts:243`：`loadErrorText: showLoadError && error ? errorMessage(error) || AUDIT_LOAD_ERROR_TEXT : null`。
- `frontend/lib/apiTransport.ts:168-193` `errorMessage()`：`CODE_MESSAGES[error.code] ?? (error.message || statusMessage(error.status))` —— 未知 code 回退后端原文。
- `frontend/lib/apiTransport.ts:227-264` `errorFromResponse()`：v2 体 `{error:{code,message}}` 时 `message` **原样保留**；旧体 `{detail}` 只做 `detail.slice(0, 200)`（截断的是字符数，不是敏感信息，SQL 前 200 字符足够暴露表结构）。
- `frontend/store/sessionStore.ts:170-177` `runFailureMessage()`：只判断「是否含中文」，纯英文 detail 在未知 code 下会落到 `detail || "任务执行失败"` 分支被返回，进而进入 `setError`（:273-277 / :378-379）。
- `frontend/lib/auditViewRecovery.ts:35-56` 与 `:94-113`：两条失败恢复路径都**优先原样使用 runErrorText**。
- `frontend/components/chat/ChatPanel.tsx:157-182`：错误横幅同样直接渲染 `displayError`（`:158` 只做了 `break-words` 防溢出，不做脱敏）。

**根因**
前端没有区分「用户文案」与「诊断信息」两个通道：`errorMessage()` 一个函数承担两种职责，未知错误码时以「可读性」为由回退后端原文；上层组件把 message 当作用户文案直接渲染。日志型异常（SQLAlchemy `OperationalError`、`no such column`、`Traceback`）恰好走「未知 code / 纯英文 detail」这条路径，于是原样泄漏。

**修复方案**
1. 新建 `frontend/lib/errorText.ts`，把「对外文案」与「内部诊断」拆开：

```ts
const LEAK_PATTERNS = [/OperationalError/i, /sqlite3/i, /no such column/i, /\[SQL:/i, /Traceback/i, /psycopg/i, /\bat .*\(.*:\d+:\d+\)/];
export type UserFacingError = { title: string; hint?: string; detail?: string; code?: string; requestId?: string };

export function toUserError(err: unknown): UserFacingError {
  if (!(err instanceof ApiError)) return { title: "操作失败，请稍后重试", detail: safeDetail(err) };
  if (err.status >= 500 || err.code === "INTERNAL") return { title: "服务暂时不可用，请稍后重试", code: err.code };
  const mapped = CODE_MESSAGES[err.code as keyof typeof CODE_MESSAGES];   // 已有的已知码映射
  if (mapped) return { title: mapped, code: err.code };
  return { title: "操作失败，请稍后重试", detail: safeDetail(err), code: err.code };
}
function safeDetail(err: unknown): string | undefined {
  const raw = err instanceof Error ? err.message : "";
  if (!raw) return undefined;
  if (LEAK_PATTERNS.some(re => re.test(raw))) return undefined;   // 命中即隐藏
  return raw.length > 120 ? raw.slice(0, 120) + "…" : raw;
}
```

2. `errorMessage()` 增加第二参数 `{ exposeDetail?: boolean }`（默认 `false`），内部诊断改走新的 `errorDetail()`；`auditViewErrors.ts:243`、`auditViewRecovery.ts:35-56/94-113`、`sessionStore.ts:170-177`、`ChatPanel.tsx:157-182` 全部改用 `toUserError()`。
3. 统一错误组件 `components/common/ErrorSummary.tsx`：标题（人话）+ 可选 hint + `<details><summary>诊断信息</summary><pre>{detail}</pre></details>` + 「复制诊断 ID」；生产环境默认收起。
4. 后端配合：v2 错误体补 `request_id`，`apiTransport.errorFromResponse` 解析后在详情里展示，用户报障可定位到日志。
5. 审计页失败卡（`AuditFailureCard` / `AuditStepFailureCard`，由 `auditViewRecovery.ts` 驱动）改用同一组件，不再直接渲染 `runErrorText`。

**优先级与影响面**
P0。所有后端异常/迁移失败场景都会命中；既是可用性问题也是信息泄漏问题（表结构、文件路径、SQL）。此外用户拿到无法理解的英文长串后，唯一动作是截图给开发者，产品内无自愈路径。

---

### P0-04 审计页与 Loop 页布局失控：`max-w-3xl` 单列 + `min-h-screen`

**现象**
审计页内容固定 736px 居中，1440 下左右各约 352px 空白；内容高度不足时底部出现整块空带（实测约 260px）；769 行页面全部单列堆叠，宽屏没有任何第二栏可用。Loop 页复制了同一套布局。

**证据**
- `frontend/app/session/[id]/audit/page.tsx:505`：根 `<div className="min-h-screen bg-dark-900 bg-mesh">`。
- `:507`：精简 sticky header `sticky top-0 z-10 flex min-h-[52px] items-center gap-3 border-b … px-4 backdrop-blur`；`:527` 右侧 `ml-auto flex flex-wrap items-center gap-2`（状态 Chip / 进度 / 版本号 / 刷新）。
- `:545`：`<main className="mx-auto w-full max-w-3xl space-y-3 px-4 py-4">` → `max-w-3xl = 768px`，减 `px-4×2 = 32` → **内容宽 736px**（与实测 735 吻合）；`(1440 − 736) / 2 = 352` 两侧空白。
- `:580-751`：报告 / 问题卡全部 `space-y-3` 单列堆叠。
- `frontend/app/session/[id]/loop/page.tsx:424` 根 `min-h-screen bg-mesh`、`:425` 同款 header、`:462` 同款 `max-w-3xl` → 同一布局病。

**根因**
把「阅读型长文」的窄栏（`max-w-3xl` + `mx-auto`）套在「工作型密界面」上，而且是加在内容层而不是页面栅格层：宽屏时没有利用横向空间做目录/元信息栏，窄屏时 `px-4` 又不足以撑开；`min-h-screen` 让空白随视口变大，配合内容自然高度不足就出现大片空带。

**修复方案**
1. 把 `main` 从「居中窄栏」改成「页面栅格」：

```tsx
// audit/page.tsx:545
<main className="mx-auto w-full max-w-6xl px-4 py-4 lg:grid lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-6">
  <AuditSideNav />                          {/* sticky top-16，六维/证据/风险/命令锚点，lg 以下 hidden */}
  <div className="min-w-0 space-y-4">{/* 现有 580-751 的内容 */}</div>
</main>
```

2. 宽屏第二栏（二选一）：左侧 220px 目录，或右侧 320px「审计元信息 + 进度 + 返回工作台 + Loop 入口」，`lg:grid-cols-[minmax(0,1fr)_320px]`。
3. 把 `min-h-screen` 换成 `min-h-dvh`，并去掉无内容的占位；卡片从「8 个独立卡片」改为一个 `divide-y divide-zinc-800/60 rounded-xl border` 容器，减少视觉碎片。
4. Loop 页同样处理（`:462`），两页共用 `<WorkbenchPageShell>` 组件，避免第三次复制。
5. 断点验收：1280 / 1440 / 1920 三档下内容宽度应 ≥1080、≤1200；页面底部空带 ≤120px。

**优先级与影响面**
P0。审计报告是产品核心交付物，1280+ 桌面用户在主功能页读不下去；Loop 页同步受影响。

---

### P0-05 工作台首屏三条并列提示条：三个「下一步」互相打架

**现象**
owner 进入 brainstorming 会话时，顶部连续出现三条同权重横幅：共享条、审计入口条、Loop 入口条；每条都是「11px 灰色说明 + 右侧 32px 小按钮」，横向占满、纵向再吃 3×~30px；audit_completed 同样三条。审计还有 `NavButtons`「专家审计」这第三个入口。

**证据**
- `frontend/app/session/[id]/page.tsx:146-170` 共享条：条件 `sessionView && canManageShares(sessionView.owner_email, myEmail)`，**与 phase 无关**，owner 永远看到。文案「可以邀请同事只读查看，或一起提交命令（额度仍记在你名下）」。
- `:172-203` 审计条：`legacyMode || !sessionView` 返回 null；`v2Phase ∈ {brainstorming, auditing, audit_completed}` 时显示；文案三态；`Link` 指向 `/session/{id}/audit`。
- `:205-227` Loop 条：`shouldShowLoopEntry({ v2Phase, legacyMode })` → `frontend/lib/loopViewDecisions.ts:273-279` = `!legacyMode && canStartLoopPhase(v2Phase)`；`frontend/lib/loopViewLabels.ts:20` `LOOP_PHASES = ["brainstorming", "audit_completed"]`。文案两态，`Link` 指向 `/session/{id}/loop`。
- 三条的类名完全同构：`flex shrink-0 items-center gap-3 border-b border-zinc-800/50 bg-dark-800/40 px-4 py-1.5`，说明文字 `text-[11px] text-zinc-500`，按钮 `min-h-[32px]`（`:157` / `:197` / `:221`）→ 视觉权重 1:1:1，无法判断哪个是主行动。
- 第三入口：`frontend/components/NavButtons.tsx:64-81` 的「专家审计」按钮（`:24` 仅 `v2Phase === "clarifying"` 时 disabled）。

**触发矩阵（复核结论：不互斥，必然叠加）**

| session phase | 共享条（owner） | 审计条 | Loop 条 | 横幅数 |
|---|---|---|---|---|
| clarifying | ✓ | ✗ | ✗ | 1 |
| brainstorming | ✓ | ✓ | ✓ | **3** |
| auditing | ✓ | ✓ | ✗ | 2 |
| audit_completed | ✓ | ✓ | ✓ | **3** |
| legacy（coach/interview） | ✓ | ✗ | ✗ | 1 |

**根因**
入口渲染条件按「各功能自身是否可用」独立判断，没有页面级「当前主行动」模型；三条复用同一模板，信息密度与视觉权重完全相同，所以没有任何排序线索。Loop 与审计在 brainstorming 阶段都合法 → 必然并列；共享条本属低频设置项，却被提升为常驻横幅。

**修复方案**
1. 新建 `frontend/lib/nextActions.ts`，把「下一步」收敛为单一决策函数：

```ts
export type NextAction = { id: "start-audit" | "view-audit" | "enter-loop" | "share"; label: string; href?: string; primary: boolean };
export function pickNextActions(i: { phase: Phase; isOwner: boolean; hasBrief: boolean }): NextAction[] {
  const out: NextAction[] = [];
  if (i.phase === "brainstorming") out.push({ id: "start-audit", label: "进入六维审计", primary: true },
                                            { id: "enter-loop", label: "先做闭环打磨", primary: false });
  if (i.phase === "auditing")     out.push({ id: "view-audit",  label: "继续审计",   primary: true });
  if (i.phase === "audit_completed") out.push({ id: "enter-loop", label: "进入 Loop 打磨", primary: true },
                                              { id: "view-audit", label: "查看审计报告", primary: false });
  return out.slice(0, 2);   // 永远最多 1 主 + 1 次
}
```

2. 用单条 `<NextActionBar>` 渲染：主按钮 `min-h-[44px] px-4 bg-brand-600 text-sm`，次按钮 `text-sm text-zinc-400 underline-offset-4 hover:underline`，整条高 44-48px，**替代现有三条横幅**。
3. 共享条降级：移入 `Header` 右侧一个「共享」图标（44px，`aria-label="共享这个会话"`），点开复用现有 `SharePanel`（session 页 `:162-168` 已有）；或放进会话设置抽屉。不再占横幅。
4. `NavButtons` 的「专家审计」在 `brainstorming` 阶段改为次要样式（`text-zinc-400`）或直接隐藏，避免与主行动重复三入口。
5. 验收：六组截图（3 phase × owner/viewer）中横幅高度 ≤48px，主按钮唯一。

**优先级与影响面**
P0。所有会话 owner 首屏被 3 行横幅吃掉 ~90px 垂直空间（叠加 P0-02 的移动端问题），并且用户不知道先点哪个；审计与 Loop 两条路径的转化会互相稀释。

---

## 二、P1 缺陷

### P1-01 阶段标签 4 套映射 + 可用性判断分散在 5 处

**现象**
同一个会话阶段在不同组件里有不同的名字、颜色和可用性：`clarifying` 在 Header 叫「产品教练 · 思路梳理」、在权限页叫「澄清中」、在消息列表叫「澄清」；`audit_completed` 在 Header 是 emerald、在消息列表是 red。

**证据（四套映射）**
| 位置 | 覆盖范围 | 示例 |
|---|---|---|
| `frontend/components/Header.tsx:8-12` `PHASE_LABELS`（legacy：coach/brainstorm/interview） | 旧流程 | coach「产品教练 · 思路梳理」amber |
| `frontend/components/Header.tsx:15-20` `V2_PHASE_LABELS` | v2 四阶段 | clarifying「产品教练 · 思路梳理」amber / brainstorming「多角色脑暴」brand / auditing「AI 审计中」red / audit_completed「审计已完成」emerald；`:25-27` 优先 v2、再旧、兜底「脑暴中」 |
| `frontend/lib/access.ts:74-83` `PHASE_LABELS` + `:86-88` `phaseLabel()` | 历史抽屉 `HistoryDrawer.tsx:176`、权限页 `settings/access/page.tsx:167,242` | clarifying「澄清中」/ brainstorming「脑暴中」/ auditing「审计中」/ audit_completed「审计完成」 |
| `frontend/components/chat/MessageList.tsx:14-19` `STAGE_LABELS` + `:21-26` `STAGE_COLORS` | 消息级阶段轴（clarify/brainstorm/audit/system） | clarify「澄清」sky / audit「审计」red |
| `frontend/lib/loopViewLabels.ts:26-32,42-56` | Loop 五阶段 | ideate「创意发散」… |

**证据（同一阶段的可用性判断分散）**
- `NavButtons.tsx:24`：`auditBlocked = v2Phase === "clarifying"`（审计按钮 disabled）。
- `lib/briefDraft.ts:40-42`：确认简报只在 `clarifying` 可见；`:55-68` 给出各阶段只读说明（这套文案本身是全项目最完整的阶段说明）。
- `session/[id]/page.tsx:176-182`：审计入口从 `brainstorming` 起才显示。
- `lib/loopViewDecisions.ts:273-279` + `loopViewLabels.ts:20`：Loop 入口在 `brainstorming` / `audit_completed`。
- `components/chat/InputBox.tsx:31,89-90,115`：`auditing` 判定、跳过/确认按钮、`audit_completed` 提示各自一套条件。
- `components/chat/ChatPanel.tsx:126-137`：又一套 `v2Phase ? … : legacy phase` 的三元链。
- `store/sessionLegacy.ts:301-302`：store 里同时保留 `phase`（legacy 归一化值）与 `v2Phase`，组件各自选择读哪个 → 旧值会继续泄漏到 UI。

**根因**
阶段是产品最核心的状态机，却是「每个组件自己推导」：映射表按需各建一份，判断条件在各处重复书写，没有 `Phase` 类型收口、没有 selector、没有测试。legacy 与 v2 双轨并存放大了问题。

**修复方案**
1. 新建 `frontend/lib/phaseModel.ts` 作为唯一真源：

```ts
export type Phase = "clarifying" | "brainstorming" | "auditing" | "audit_completed";
export const PHASE_META: Record<Phase, { label: string; short: string; tone: "amber" | "brand" | "red" | "emerald"; next: NextActionId[] }> = { … };
export function usePhase() { const p = useSession(s => s.v2Phase); return { phase: p, meta: PHASE_META[p] ?? PHASE_META.clarifying }; }
```

2. `Header`、`access.ts`、`MessageList`（stage 由 phase 派生，不再独立枚举）、`NavButtons`、`NextActionBar`、`BriefCard`、`InputBox` 全部改为读 `PHASE_META` / `usePhase()`。
3. legacy 值在 store 边界一次性归一（`store/sessionLegacy.ts:301` 已 `mapV2Phase`，但要保证组件只见 `v2Phase`）；`Header.tsx:8-12` 的旧表在迁移完成后删除。
4. 加单测：每个 phase 断言 `PHASE_META[p].label` 与「允许动作集合」，防止再分叉。

**优先级与影响面**
P1。不阻断流程，但同一状态三种叫法会持续制造沟通成本与误判（尤其「审计已完成」在消息流里显示为红色）。影响所有会话页 + 历史抽屉 + 权限页。

---

### P1-02 skip-link 目标缺失：6 个主页面没有 `#main-content`

**现象**
`layout.tsx` 提供了「跳到主要内容」的 skip link，但在主应用页面按 Tab 后跳转无效——目标 id 不存在，浏览器只会做一个普通滚动。

**证据**
- `frontend/app/layout.tsx:20-25`：`<a href="#main-content" className="sr-only focus:not-sr-only …">跳到主要内容</a>`（即实测的 1×1 元素）。
- `id="main-content"` 全项目仅 5 处：`app/page.tsx:75`、`app/ops/page.tsx:133`、`app/settings/access/page.tsx:77`、`app/settings/llm/page.tsx:10`、`app/settings/team/page.tsx:141`。
- **缺失**：`app/login/page.tsx`、`app/product/page.tsx`、`app/session/[id]/page.tsx`、`app/session/[id]/audit/page.tsx`、`app/session/[id]/loop/page.tsx`、`app/session/[id]/interview/page.tsx`。
- 多数页面也没有语义 `<main>` 元素（用 `<div>` 承担）。

**根因**
skip-link 放在 layout，目标由每个页面自行提供，但没有任何约定或检查；页面模板是复制来的，所以 id 只出现在最早写的一批页面里。

**修复方案**
1. 约定：每个路由顶层内容容器必须是 `<main id="main-content" tabIndex={-1}>`（`tabIndex` 保证 focus 能落到容器）。
2. 抽 `<PageShell>` / `<WorkbenchPageShell>` 组件统一渲染该容器，避免逐个页面手写。
3. CI 兜底：`scripts/check-a11y.mjs` 遍历 `app/**/page.tsx`，断言每个文件包含 `id="main-content"`。
4. 顺带补 h1：工作台页与子页目前没有页面级 `<h1>`，标题层级从 `h2` 开始。

**优先级与影响面**
P1。键盘/读屏用户在主流程（登录 → 工作台 → 审计）无法跳过导航，WCAG 2.4.1 不合规。

---

### P1-03 键盘焦点几乎不可见：`focus-visible` 仅 1 处

**现象**
全项目只有 1 处 `focus-visible`（HistoryDrawer 删除按钮），其余按钮、链接、卡片在键盘聚焦时没有可见指示；部分输入框用 `focus:ring` 尚可，但按钮类交互几乎全靠 `hover:`。

**证据**
- `frontend/components/HistoryDrawer.tsx:215`：唯一 `focus-visible:opacity-100 focus-visible:pointer-events-auto`。
- `frontend/app/globals.css`（351 行）无 `:focus-visible` 基础规则，也未在 `@layer base` 定义焦点样式。
- `frontend/components/chat/InputBox.tsx:172` 用 `focus:ring-2`（输入框尚可）；`NavButtons` 全部按钮无焦点样式（:48/:57/:68/:87/:96/:105/:115）。
- 部分组件显式 `focus:outline-none`（如 `InputBox.tsx:172`、:185/:197 的 `focus:outline-none focus:ring-2`，后者靠 ring 兜底）。

**根因**
焦点样式没有进入设计系统，靠组件作者自觉；Tailwind 默认的 `outline` 在暗色背景下对比度低，作者为了避免难看直接 `outline-none`，没有等价替代。

**修复方案**
1. `globals.css` 增加全局兜底：

```css
@layer base {
  :focus-visible { outline: 2px solid #67e8f9; outline-offset: 2px; border-radius: 6px; }
  /* 已有 ring 的输入框不重复描边 */
  input:focus-visible, textarea:focus-visible { outline: none; }
}
```

2. 移除按钮上的 `focus:outline-none`（保留输入框的 `focus:ring`）。
3. 交互卡片（quick-start、会话列表项）加 `focus-visible:ring-2 focus-visible:ring-cyan-300/60`。

**优先级与影响面**
P1。键盘用户无法判断焦点位置，整站不可键盘操作。

---

### P1-04 触控目标 <44px 清单

**现象**
多个高频按钮低于 44×44 触控下限，移动端误触率高；落地页快速开始按钮实测约 27-29px。

**证据**
| 位置 | 尺寸 | 说明 |
|---|---|---|
| `app/page.tsx:213-221` | `text-[10px] px-2.5 py-1.5` ≈27px | 落地页 quick-start（实测 29px） |
| `app/session/[id]/page.tsx:157` / `:197` / `:221` | `min-h-[32px]` | 三条提示条按钮 |
| `app/session/[id]/audit/page.tsx`（Loop 入口 / 刷新） | `min-h-[36px]` | 审计页头部动作 |
| `app/session/[id]/loop/page.tsx`（刷新） | `min-h-[36px]` | Loop 页 |
| `components/HistoryDrawer.tsx:215` | `min-h-[36px] min-w-[36px]` | 删除按钮 |
| `components/chat/ChatPanel.tsx:199` / `:230` | `min-h-[40px] min-w-[40px]` | 底部提示条关闭 |
| `app/product/page.tsx:59-65` | `h-10`（40px） | product header CTA |
| `components/chat/InputBox.tsx:185` / `:197` | 48px | 达标，作为对照 |

**根因**
触控下限（44/48px）只在 NavButtons、HistoryDrawer 部分按钮、InputBox 上执行，装饰性/次要动作按钮按视觉尺寸（32/36/40px）直接写死，没有统一的按钮尺寸组件。

**修复方案**
1. 建 `components/ui/Button.tsx`：`size: "sm" | "md" | "lg"` → 视觉 `h-8`/`h-10`/`h-12`，但**点击域一律 ≥44px**：`className="relative before:absolute before:-inset-1.5"`。
2. 快速替换清单中 10 处；落地页 quick-start 至少改为 `min-h-[44px] items-center inline-flex`（或 `py-2.5`）。
3. 加 lint：`scripts/check-touch-targets.mjs` 扫描 `<button` 且无 `min-h-[44`/`h-11`/`h-12` 的行，输出告警。

**优先级与影响面**
P1。移动端所有用户；drop in 转化率直接受落地页按钮影响。

---

### P1-05 宽屏固定 440 + 移动端 `h-screen`

**现象**
工作台右栏固定 `md:w-[440px]`，1440 时画布 1000px、1920 时画布仅 1480 却仍不与审计页（736px）对齐；移动端 `h-screen`（100vh）在浏览器地址栏存在时把底部输入框裁掉。

**证据**
- `frontend/app/session/[id]/page.tsx:141`：`<div className="h-screen flex flex-col bg-dark-900 bg-mesh">`。
- `:261-272`：`flex-1 flex … md:flex-row`，左 canvas `min-w-0`，右栏 `md:flex-none md:w-[440px]`。
- `:230-235`：移动端视图切换 tab（`md:hidden`），说明移动端是单列切换而非并排。
- `app/session/[id]/audit/page.tsx:505`、`loop/page.tsx:424` 用 `min-h-screen`（同样 100vh 问题）。

**根因**
用 `h-screen` 代替 `h-dvh`（Tailwind 3.4 已支持 `h-dvh`），用固定 px 代替 `clamp()`/`fr`，没有「宽屏信息密度提升」的断点策略。

**修复方案**
1. `:141` → `h-dvh min-h-0`；滚动容器加 `min-h-0` 防止 flex 子项溢出。
2. 右栏 `md:w-[clamp(360px,32vw,520px)]`；1920 时可考虑 `xl:grid xl:grid-cols-[minmax(0,1fr)_520px]`。
3. 移动端补 `pb-[env(safe-area-inset-bottom)]`。

**优先级与影响面**
P1。移动端输入框被裁是功能性问题；宽屏浪费是体验问题。

---

### P1-06 每个业务页导航都重拉 `llm-config`，首次进入串联两个全屏 loading

**现象**
首次进入任一业务页要连过两道全屏 loading（先「正在验证登录状态…」，再「正在检查模型配置…」）；之后每次 SPA 导航都会再发一次 `/api/v2/llm-config`，且没有并发去重。

**证据**
- `frontend/components/auth/AuthGate.tsx:12-14`：模块级 `let authVerified = false`，`:31-34` 命中即跳过请求 → `/api/auth/me` 每个页面会话仅 1 次。`:73-82` 全屏 loading。
- `frontend/components/llm/LlmConfigGate.tsx:23-50`：`useEffect(…, [pathname])`，每次路径变化调用 `getLlmConfig()`；**不清空 `view`**（没有 `setView(null)`），所以后续导航不会回到全屏 loading —— 闪烁只在首次挂载出现一次。
- `frontend/components/llm/LlmConfigGate.tsx:107-116`：`state === "loading"` 全屏。`:118-145` blocked 面板。
- `frontend/lib/llmConfig.ts`：`getLlmConfig()` 无模块级缓存、无 in-flight 单飞；`frontend/lib/api.ts:92-102` `api()/apiV2()` 直接转发，无去重层。
- `frontend/components/quota/QuotaBadge.tsx`：每次 `Header` 挂载请求一次额度；<768 时 `hidden md:inline-flex` 不可见但请求照发。
- `frontend/components/system/ConnectionBanner.tsx:17-41`：只订阅重试通知，**无轮询**（排除该噪音源）。

**根因**
把「会话级配置校验」实现成「按路由校验」，没有缓存 TTL / 单飞；闸门状态没有集中到 store，导致重复请求与重复加载态。

**修复方案**
1. `lib/llmConfig.ts` 加会话级缓存：

```ts
let cache: { at: number; view: LlmConfigView } | null = null;
let inflight: Promise<LlmConfigView> | null = null;
export async function getLlmConfigCached(ttl = 30_000) {
  if (cache && Date.now() - cache.at < ttl) return cache.view;
  inflight ??= getLlmConfig().finally(() => { inflight = null; });
  const view = await inflight; cache = { at: Date.now(), view }; return view;
}
```

2. `LlmConfigGate` 改用缓存版本，只在 `view === null` 时渲染全屏 loading；`pathname` 变化时静默校验，失败不再打断。
3. `QuotaBadge` 在 `hidden` 断点下不发起请求（`matchMedia('(min-width: 768px)')` 判定后再请求）。
4. 合并两道 loading：AuthGate 与 LlmConfigGate 共用一个 `<AppBootSplash>`，避免文案闪两次。

**优先级与影响面**
P1。请求噪音 + 冷启动时间放大；对网络不稳环境（产品背景是 HF Space）尤其明显。

---

### P1-07 子页脱离全局导航：audit / loop 自建精简 header

**现象**
审计与 Loop 页没有 `Header`，只有「← 返回工作台 + 标题 + 状态」的精简头；用户从外部链接或刷新进入后，除了返回链接无其他路径，也看不到「历史会话 / 团队 / 权限」等全局入口。

**证据**
- `Header` 组件全项目仅被 1 处使用：`app/session/[id]/page.tsx:7` import、`:142` 渲染（grep `<Header` 结果数 = 1）。
- `app/session/[id]/audit/page.tsx:507-527`、`app/session/[id]/loop/page.tsx:425-460` 各自实现 sticky header。
- `app/session/[id]/interview/page.tsx` 用 `InterviewHeader`（第三种 header 实现）。

**根因**
没有应用级 shell；每个页面自由决定导航，`Header` 变成了工作台私有组件。

**修复方案**
1. 抽 `<SubPageHeader title backHref actions />` 统一子页头的结构与尺寸（`min-h-[52px]`），并保留「返回工作台 + 历史会话」两个入口。
2. 长期方案：把 `Header` 提升为 AppShell 级组件（layout 内按路由渲染），子页通过 `props` 定制右侧动作。
3. 加路由级 404 / loading 兜底（当前 `app/error.tsx`、`app/not-found.tsx` 存在，但子页无 `loading.tsx`）。

**优先级与影响面**
P1。复杂流程（脑暴 → 审计 → Loop）中用户容易「进得去出不来」，尤其从通知/分享链接进入时。

---

## 三、P2 缺陷

### P2-01 字号体系缺失：`text-[10px]` 123 处 + `text-[11px]` 185 处

**现象**
全项目 308 处任意值字号（10px 123 处、11px 185 处），分布在 38 个文件；工作台信息密度靠不断压小字号实现，移动端 10px 中文几乎不可读。

**证据（top 文件，两档合计）**
| 文件 | `text-[10px]` | `text-[11px]` | 合计 |
|---|---|---|---|
| `components/loop/LoopArtifactViews.tsx` | 13 | 24 | 37 |
| `components/loop/LoopViews.tsx` | 20 | 11 | 31 |
| `components/loop/SandboxPanel.tsx` | 8 | 13 | 21 |
| `app/ops/page.tsx` | 4 | 12 | 16 |
| `components/brief/BriefCard.tsx` | 3 | 13 | 16 |
| `components/loop/LoopBars.tsx` | 4 | 12 | 16 |
| `components/canvas/CanvasPanel.tsx` | 9 | 6 | 15 |
| `components/share/SharePanel.tsx` | 0 | 15 | 15 |
| `components/audit/AuditViews.tsx` | 0 | 14 | 14 |
| `app/session/[id]/loop/page.tsx` | 2 | 12 | 14 |

**根因**
Tailwind 默认字号阶（xs=12px）最小只到 12px，设计想要更小的辅助字就直接写任意值，形成「任意值自由市场」。

**修复方案**
1. `tailwind.config.js` 扩展 `fontSize`：`"3xs": ["10px", { lineHeight: "14px" }]`、`"2xs": ["11px", { lineHeight: "16px" }]`。
2. 全量替换 `text-[10px]` → `text-3xs`、`text-[11px]` → `text-2xs`（sed 可批量，但需人工复核 308 处中的换行断点）。
3. 立规：10px 只允许出现在纯装饰（图标角标、编号），正文辅助信息不低于 12px。

**优先级与影响面**
P2。可读性与设计一致性；批量替换有回归风险，建议独立提交。

---

### P2-02 硬编码色板绕开 token

**现象**
仅 `text-{color}-{shade}` 形式就有 257 处、42 个文件直接写死 Tailwind 色板（`text-red-400`、`text-amber-300`、`text-emerald-400`、`text-cyan-300`…），另有大量 `bg-*-500/15` 未计。语义色（危险/警告/成功）没有 token，改主题必须全局替换。

**证据（代表性）**
- 审计错误 `components/audit/AuditViews.tsx:443` `text-red-400`。
- 连接横幅 `components/system/ConnectionBanner.tsx:49-51` `border-amber-400/40 bg-amber-500/15 text-amber-100`。
- 聊天提示 `components/chat/ChatPanel.tsx:199` `text-amber-300/70`。
- 消息阶段色 `components/chat/MessageList.tsx:21-26` 直接给 sky/brand/red 类名。
- 布局背景 `app/globals.css:48-60` 用 `#06090e` / `rgb(...)` 硬编码，与 `:root` 变量并存两套来源。

**根因**
设计 token 只定义了 `dark-*` 与 `brand-*`，缺少语义层（danger/warning/success/info）；开发者按需直接取色板。

**修复方案**
1. `tailwind.config.js` 增加语义色：`danger: colors.red[400]`、`warning: colors.amber[300]`、`success: colors.emerald[400]`、`info: colors.cyan[300]`，并映射到 CSS 变量。
2. 分批替换：先状态类（`text-red-400`→`text-danger`），再装饰类。
3. `globals.css` 的 `#06090e` 改为 `var(--bg-primary)`，与 `:root` 统一。

**优先级与影响面**
P2。主题化/暗色适配成本；低风险但工作量大。

---

### P2-03 死样式：`.bg-dots` 零引用

**现象**
`globals.css` 里有一批「看起来像在用」的自定义类。逐个 grep 引用后：8 个被点名的类里只有 `.bg-dots` 是彻底的死样式。

**证据（逐个引用结论）**
| 类名 | 引用处 | 结论 |
|---|---|---|
| `.bg-mesh` | `app/error.tsx:17`、`app/not-found.tsx:6`、`audit/page.tsx:506,761`、`loop/page.tsx:424`、`session/[id]/page.tsx:82,113,141,287`、`interview/page.tsx:136,152,167,237` | 在用 |
| `.bg-grid` | 同上多处 | 在用 |
| `.bg-dots` | 无 | **未引用（死样式，globals.css:62-65）** |
| `.command-scan` | `app/page.tsx:162` | 在用（落地页，但落地页当前不可见，见 P0-01） |
| `.film-frame` | `app/product/page.tsx:103` | 在用 |
| `.film-rule` | `app/product/page.tsx:115` | 在用 |
| `.cinema-reveal` | `app/product/page.tsx:71,103` | 在用 |
| `.audit-avatar-ring` | `components/interview/InterviewView.tsx:173` | 在用 |
| `.audit-wave-bar` | `components/interview/InterviewView.tsx:196` | 在用 |

**修复方案**
删除 `.bg-dots`（globals.css:62-65）；若产品希望保留「点阵背景」作为备选视觉，则先落到某个页面上再保留，否则即删。建议加 `stylelint` 规则或脚本 `grep -c` 检查全局类引用。

**优先级与影响面**
P2。纯清理，零风险。

---

### P2-04 `transition-all` 13 处，非全局滥用

**现象**
与「transition-all 滥用」的预期不同：全项目仅 13 处 / 5 文件，集中在导航按钮与输入区。

**证据**
- `components/NavButtons.tsx`：5 处（:48 / :57 / :87 / :96 / :105）。
- `components/chat/InputBox.tsx`：3 处（:172 / :185 / :197）。
- `components/HistoryDrawer.tsx`：2 处、`components/chat/RoleSelector.tsx`：2 处、`components/canvas/CanvasPanel.tsx`：1 处。
- 其余交互普遍已用 `transition-colors duration-150`（如 `app/page.tsx:202,217,234`）。

**根因**
`transition-all` 会连带过渡 `width/height/box-shadow`，在布局变化时产生抖动；本项目用得少，但 NavButtons 的 hover 背景色过渡不需要 all。

**修复方案**
NavButtons 5 处 `transition-all duration-200` → `transition-colors duration-150`；InputBox 3 处保留（有 ring/背景变化，但可改 `transition-[background-color,box-shadow]`）。列入统一动效规范：默认 `transition-colors`，需要缩放/位移才用 `transition-transform`。

**优先级与影响面**
P2。性能与观感细节，非用户可感知故障。

---

### P2-05 三套 header 设计语言并存

**现象**
同一个站内存在四种顶部结构：落地页自建 fixed header（`app/page.tsx:79-102`）、登录页自建布局（`app/login/page.tsx:222` 起）、工作台 `Header`（唯一使用处）、子页精简 header（audit/loop/interview 各自实现）。高度 56 / 52 / 64 三种，内边距与右侧动作排布各不相同。

**证据**
- `app/page.tsx:79-102`：`fixed inset-x-0 top-0 z-30 … px-5`，内层 `max-w-7xl`。
- `app/product/page.tsx:51-67`：`h-…` 自建 nav（CTA `h-10`）。
- `components/Header.tsx:30`：`h-14`（56px）。
- `components/interview/InterviewHeader.tsx:18`：`h-16`（64px）。
- `app/session/[id]/audit/page.tsx:507`、`loop/page.tsx:425`：`min-h-[52px]`。

**根因**
没有 AppShell 层，导航是页面级实现；每次新页面复制一份。

**修复方案**
统一为 `<AppShell variant="marketing" | "app" | "immersive">`，内部复用同一个 `<TopBar>`（高度 token：`--header-h: 56px`），营销页允许透明/毛玻璃差异但结构一致。与 P1-07 一并改造。

**优先级与影响面**
P2。品牌一致性与后续维护成本；单次改动面较大，建议排在 P0/P1 之后。

---

## 四、P0 修复顺序表

| 顺序 | 缺陷 | 为什么排这个位置 | 改完怎么验证 |
|---|---|---|---|
| 1 | **P0-01 门禁矩阵** | 不放行落地页，后面所有 UI 修复都没有观测对象；且这是唯一「100% 用户第一步就撞上」的缺陷。改动集中在两个常量 + 一个新模块，风险最低、收益最大。 | ① 未登录直访 `/`、`/product`、`/ops`、`/settings/llm`，断言不跳登录；② 登录后未配 key 访问 `/`、`/session/x`、`/settings/team`，断言仅 `/session/*` 被 blocked；③ `pnpm test routeAccess gateState` 全绿；④ Playwright 三状态 × 六路由矩阵截图 |
| 2 | **P0-02 顶部导航** | 它是全站外壳，P0-05（入口布局）必须在这个外壳里定稿；先改它可避免 P0-05 返工。改动局部（Header + NavButtons + 新 MobileNavMenu），无数据依赖。 | ① 390/768/1024/1440 四档 `document.documentElement.scrollWidth === innerWidth`；② 1440 下确认 7 个入口全部可见；③ 抽屉打开后焦点陷阱 + Esc 关闭；④ 键盘 Tab 顺序 == 视觉顺序 |
| 3 | **P0-03 错误文案** | 独立于布局，可并行；但必须先于审计页视觉改版（P0-04），否则改版后又要把错误区重做一次。风险中等（触及 `errorMessage` 调用面广），需要一次全量调用点梳理。 | ① 注入 mock 500 + `OperationalError` 响应，断言 UI 文本不含 `sqlite3 / OperationalError / [SQL`；② `grep -rn "errorMessage(" frontend | wc -l` 与改造前对账，确认无遗漏；③ 网络断开/超时/404/409 四类错误各截图 |
| 4 | **P0-05 三提示条** | 依赖 P0-02 的导航外壳（共享入口要移到 Header）；依赖 P0-01 的可用环境（否则看不到 brainstorming 阶段）。改动是新增 `nextActions` + 单条 Bar，替换 3 段 JSX。 | ① 3 phase × owner/viewer 六组截图，横幅 ≤1 主 + 1 次；② 主按钮点击路径正确（brainstorming→audit，audit_completed→loop）；③ 共享入口仍能打开 SharePanel |
| 5 | **P0-04 审计页布局** | 改动最大（栅格 + 目录栏 + 卡片合并），且必须在信息架构（主行动）确定后做；放最后可一次成型。 | ① 1280/1440/1920 内容宽 ≥1080；② 页面底部空带 ≤120px；③ 目录锚点跳转正确、`lg` 以下隐藏；④ 769 行页面无横向滚动 |
| — | P1-01（阶段标签） | 建议与 P0-05 同批（都要动 `NextActionBar` 的 phase 判断），避免两次改同一区域 | `PHASE_META` 单测 + 全站 grep 旧映射表已删 |

**一条硬约束**：上述 5 条按顺序改，但 P1-01 必须和 P0-05 一起做，否则「主行动」会在 4 套阶段文案上再次分叉。

---

## 五、我复核后认为不成立或需修正的说法

1. **「1440×900 下顶部按钮右边界到 x=1595，超出视口 155px」——代码层面不成立，需元素级复测。**
   `Header` 左右两组按内容估算仅约 650-950px（左区 logo+阶段标签 ≈165，右区 7 按钮 + QuotaBadge ≈520，内边距 32），`justify-between` 只会把右组贴到容器右边，不会把内容推到容器外；容器本身是 `flex` 且父级 `h-screen` 无固定宽度。也就是说，1440 下的 1595 无法由 Header 自身解释。**建议**：在浏览器里对 Header 右组做 `document.querySelectorAll('header *')` 遍历取最大 `getBoundingClientRect().right`，或用 DevTools 元素选择器点中越界元素；同时确认截图时浏览器缩放不是 110%/125%。相比之下 **390px 的 535 可以精确复算**（544 估算 vs 535 实测），结论成立。

2. **「AuthGate + LlmConfigGate 导致每次导航两次 /api 请求、加载闪烁」——只有一半成立。**
   - AuthGate 有模块级 `authVerified` 缓存（`AuthGate.tsx:12-14`、`:31-34`），每个页面会话只请求一次 `/api/auth/me`，**不是每次导航都请求**。
   - LlmConfigGate 确实每次 `pathname` 变化都重拉 `/api/v2/llm-config`（`LlmConfigGate.tsx:23-50`），但 effect 不清空 `view`，`gateState` 不会回到 `loading`，**后续导航不会再次全屏加载**；真正的「两次 loading 串联」只发生在首次进入业务页（AuthGate 一次 + LlmConfigGate 一次）。
   - 另外两个真实请求噪音：`QuotaBadge` 每次 Header 挂载请求一次额度（且 <768 隐藏后仍请求）；`ConnectionBanner` 只订阅重试通知、**无轮询**（`ConnectionBanner.tsx:17-41`），不能算作来源。
   修正后的表述见 P1-06。

3. **「/product 是否真的能在登录后看到」——能，且未登录也能看到。**
   两套白名单都含 `/product`（`AuthGate.tsx:10`、`llmConfig.ts:69`），`app/product/page.tsx` 是 280 行纯 Server Component（无 `"use client"`），无客户端依赖。真正「任何状态都看不到」的只有 `/`。

4. **「/ops 是否也在闸门外」——是，而且更彻底：它在两道闸外，同时全站没有入口。**
   `AuthGate` 非 public（`/ops` 不在 `PUBLIC_PATHS`）、`LlmConfigGate` 非白名单（不在 `GATE_ALLOWED_PATHS`）；`href="/ops"` / `push("/ops")` 在 `frontend/` 下 grep 命中 **0**。现状是「既不可达又要登录」，属于孤儿页，需在 P0-01 里明确处置（给入口或删除）。

5. **「PUBLIC_PATHS 不含 /，未登录访问 / 必被重定向 /login」——成立；但重定向链路本身也救不回来。**
   `login/page.tsx:100-107` 的 `next` 缺省为 `/`，用户登录后回到 `/` 仍会被 LlmConfigGate 拦截（若未配 key），所以「改 redirect 目标」不是修复手段，必须改白名单语义。

6. **「product 页 CTA 高 20px」——与代码不符。**
   `app/product/page.tsx:59-65` 的 header CTA 是 `h-10`（40px），`:86-92` 与 `:259-265` 的主 CTA 是 `h-12`（48px）。20px 更可能量的是文案行高（或某个内联文字链接）。该项仍可归入 P1-04（40px < 44px），但不是 20px。

7. **「审计页底部 260px 死白」——机制成立，但「白」不准确。**
   页面底色是 `bg-dark-900` + `bg-mesh`（`audit/page.tsx:505`），空白是深色空带而非白色。260px 这个数值随视口高度变化（内容自然高度固定，`min-h-screen` 撑满），代码层面的成立表述是「内容高度 < 视口时，剩余高度全部为空带」。建议改述为「底部空带」。

8. **「transition-all 滥用」——幅度言过其实。**
   全项目仅 13 处 / 5 文件（NavButtons 5、InputBox 3、HistoryDrawer 2、RoleSelector 2、CanvasPanel 1），且多数已用 `transition-colors`。真问题不是滥用，而是缺少统一动效规范与 focus 样式（见 P1-03）。

9. **「text-[10px]/[11px] 123+185 处」——复核成立，精确为 123 / 185，合计 308 处 / 38 文件。**
   分布见 P2-01 表（最密集的是 Loop 相关组件，LoopArtifactViews 37 处、LoopViews 31 处）。这条不是「需修正」，而是对原说法补充分布证据。

---

## 附录 A：统计口径与可复现命令

在仓库根执行（只读）：

```bash
# 字号分布
grep -rc "text-\[10px\]" frontend --include=*.tsx --include=*.ts | grep -v ":0"
grep -rc "text-\[11px\]" frontend --include=*.tsx --include=*.ts | grep -v ":0"

# 无障碍
grep -rn "focus-visible" frontend --include=*.tsx
grep -rn "aria-label" frontend --include=*.tsx | wc -l
grep -rn 'id="main-content"' frontend --include=*.tsx

# 响应式
grep -rn "whitespace-nowrap" frontend --include=*.tsx
grep -rn "overflow-x-auto" frontend --include=*.tsx
grep -rn "min-w-\[[0-9]*px\]\|w-\[[0-9]\{3,\}px\]" frontend --include=*.tsx

# 动效/色板
grep -rc "transition-all" frontend --include=*.tsx | grep -v ":0"
grep -rcE "text-(red|amber|emerald|cyan|sky|rose)-[0-9]{3}" frontend --include=*.tsx | grep -v ":0"

# 入口可达性
grep -rn 'href="/ops"\|push("/ops")' frontend --include=*.tsx
grep -rn "PUBLIC_PATHS\|GATE_ALLOWED_PATHS" frontend
```

统计环境：`frontend/` 下 161 个可读文件（6 个因凭据/编码/排除规则跳过，均为配置或二进制，不含业务 tsx）。字号、色板、`aria-label`、`focus-visible` 的计数均为「行命中数」，同一行多个类名只计 1。

## 附录 B：入口矩阵（P0-05 复核表）

| session phase | 共享条（owner） | 审计条 | Loop 条 | NavButtons 专家审计 | 横幅数 |
|---|---|---|---|---|---|
| clarifying | ✓ | ✗ | ✗ | disabled | 1 |
| brainstorming | ✓ | ✓ | ✓ | enabled | 3 |
| auditing | ✓ | ✓ | ✗ | enabled | 2 |
| audit_completed | ✓ | ✓ | ✓ | enabled | 3 |
| legacy（coach/brainstorm/interview） | ✓ | ✗ | ✗ | enabled | 1 |

（条件来源：`session/[id]/page.tsx:146`、`:174-182`、`:208`；`loopViewDecisions.ts:273-279`；`loopViewLabels.ts:20`；`NavButtons.tsx:24,64-81`。）
