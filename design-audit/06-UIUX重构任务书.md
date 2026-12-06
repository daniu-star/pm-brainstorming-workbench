# PM Brainstorm · UI/UX 重构任务书 v1.0

> 本文件是**派工与验收**用的执行文档，不是设计评论。每条任务都有编号、写作用域、验收断言与回滚点；每条验收都有可执行命令或 DOM 断言。所有量化数字标注出处：`〔实测〕` 表示 `design-audit/00-诊断总报告.md` 记录的本机实测（口径见该文件附录），`file:line` 表示仓库内可核对的代码位置，`[Sxx]` 表示附录 A 的权威来源。
>
> 全文零问句。凡出现「问」字的地方都是对现状的描述，不是征求意见。

---

## 1. 元信息

| 项 | 值 |
| --- | --- |
| 文件 | `design-audit/06-UIUX重构任务书.md` |
| 版本 | v1.0 |
| 日期 | 2026-12-03 |
| 状态 | 待派工（未执行任何代码改动；本文件是唯一产出物） |
| 编制依据 | `design-audit/00-诊断总报告.md`（203 行 / 19,575 B）＋ `specs/01-design-system.md`（899 行 / 60,490 B）＋ `specs/02-code-diagnosis.md`（719 行 / 53,487 B）＋ `specs/03-cinematic-assets.md`（896 行 / 69,380 B）＋ `specs/04-copy-rewrite.md`（374 行 / 53,066 B）＋ `specs/05-ia-flow.md`（787 行 / 67,023 B）＋ `specs/tokens.json`（767 行 / 20,491 B） |
| 规则库 | 会话技能知识库 171 条 UX 规则，其中 30 条新知识编号为 `UX-142…UX-171`（表单错误摘要、触控目标、WCAG 对比度、焦点管理、状态矩阵、动效降级、暗色层级、字号阶梯） |
| 权威来源 | 12 个，见附录 A（S-01…S-12），星数为 2026-12-03 实测 |
| 执行者 | 前端 1 人（主）+ 设计 1 人（评审）+ 后端 0.5 人（仅 T-10 的 `request_id` 字段与 T-11 的日志面） |
| 验收者 | 产品负责人 + 设计负责人双签；`A-01…A-12` 逐条给证据（截图、命令输出、axe JSON） |
| 产物范围 | 仅 `frontend/` 的界面层（`app/`、`components/`、`lib/` 的展示侧、`app/globals.css`、`public/`）；后端只允许补错误体字段与日志，不改业务逻辑 |
| 不在范围 | 后端契约语义变更、鉴权模型重构、数据库迁移、亮色主题、多语言 i18n、原生 App、营销投放 |
| 编码 | UTF-8 无 BOM，CRLF 行尾（与仓库其余 md 一致） |
| 复核口径 | 每个数字必须能回到 `file:line` 或 00 报告的实测表；不可测形容词（更高级、更有质感一类）在本文中零出现 |

### 1.1 依据清单与可信度分级

| 来源 | 行数 | 用途 | 证据等级 |
| --- | --- | --- | --- |
| `00-诊断总报告.md` | 203 | 五 P0 实测数字、反思、执行顺序 | 本机实测（浏览器 + DOM 探针） |
| `specs/01-design-system.md` | 899 | 设计语言、token、材质、动效、呼吸感 | 规格推导 + 对比度实算 |
| `specs/02-code-diagnosis.md` | 719 | 全部缺陷的 `file:line` | 代码逐行核对 |
| `specs/03-cinematic-assets.md` | 896 | 视频/字体/噪点实测字节与许可 | 本机 ffmpeg / curl 实测 |
| `specs/04-copy-rewrite.md` | 374 | 8 条文案规范、226 条替换表、词表 | 源码逐行照抄 |
| `specs/05-ia-flow.md` | 787 | 3+1 导航、五段舞台条、12 态、三态矩阵 | 代码核对 + 线框推导 |
| `specs/tokens.json` | 767 | 三层 token 机读版 | 与 01 同源 |
| 技能知识库 | 171 条 | 可达性与交互基线（UX-142…UX-171） | 权威规则转述，不复制原文 |
| S-01…S-12 | 见附录 A | 设计系统与可达性一手来源 | 星数实测，许可见 R-02 |

### 1.2 可复现环境（三件套）

| 组件 | 启动方式 | 端口 | 备注 |
| --- | --- | --- | --- |
| 后端 | `cd backend` 后以 `uvicorn main:app --host 127.0.0.1 --port 8001` 启动，环境变量见附录 C | 8001 | 用 SQLite 本地库，凭据只在启动命令里，不写入任何文档 |
| 前端 | 必须 `next build` 后 `next start -p 3001`；Node 24 下 `next dev` 请求 `/` 会 404〔实测〕 | 3001 | 生产构建才能测出 LCP 与首屏体积 |
| 浏览器 | Chrome 桌面版，`1440×900` 与 `390×844` 两档，Network 切 4G 节流（1.6Mbps / 750ms） | — | 全页截图与 DOM 探针脚本在临时目录，命令见附录 C |

Cookie 与登录态说明：登录通过 `/api/auth/login` 下发 HttpOnly Cookie，本文不记录任何凭据值；跑验收时用 Playwright `storageState` 在本地生成登录态文件，该文件不提交仓库。详见附录 C.3。

### 1.3 交叉引用约定

- `S-xx` 来源、`D-xx` 决策、`L-xx` 语言条款、`TOK-xx` token 组、`CMP-xx` 组件、`P-xx` 页面、`T-xx` 任务、`A-xx` 验收、`R-xx` 风险。
- 一条缺陷可以映射到多条任务，但矩阵里**每条缺陷必须独立成行**（17 行，不合并）。
- 一条任务可以服务多个页面，但必须在 `P-xx` 章里出现至少一次。
- 引用格式固定为 `T-16`、`A-03`、`file:line`，不带书名号与链接。

### 1.4 分工与交接物

| 角色 | 输入 | 输出 | 交接判据 |
| --- | --- | --- | --- |
| 前端主执行 | 本文件第 5–8 章 | 代码 + 每批 DoD 证据 | 对应 `A-xx` 逐条过 |
| 设计评审 | 第 4–7 章 | 偏差清单（编号 + 截图） | 偏差必须落到 `L-xx` 或 `TOK-xx` 条款 |
| 后端协作者 | T-10、T-11 | 错误体 `request_id` 字段 + 日志面 | `A-10` 能取到可复制的诊断 ID |
| 验收 | 第 14 章 | 双签验收单 | `A-01…A-12` 全绿，或带例外说明 |

---

## 2. 目标与 KPI

八条 KPI 全部可测。基线列要么给实测值，要么明确标注「未取基线」，不允许留空。

| 编号 | 指标 | 基线 | 目标 | 测法 | 验收项 |
| --- | --- | --- | --- | --- | --- |
| KPI-1 | 全站渲染文本 `<12px` 的处数 | 308 处（`text-[10px]` 123 + `text-[11px]` 185，38 个文件）〔实测〕 | 0 处 | 遍历 `document.querySelectorAll("*")`，对每个有文本节点的元素取 `getComputedStyle().fontSize`，计 `<12px` 的数量 | `A-01` |
| KPI-2 | axe-core `critical` + `serious` 违规数 | 未取基线（审计环境未安装 axe-core，不虚报） | 0 | `npx playwright test tests/a11y.spec.ts`，读 axe 结果 JSON 的 `violations[].impact` | `A-02` |
| KPI-3 | 横向溢出 | 390 视口文档宽 535px〔实测〕；1440 下顶栏右边界 x=1595 需元素级复测（02 第五节已修正该条） | `document.documentElement.scrollWidth ≤ window.innerWidth`，1440 与 390 两档均成立 | 两档视口各跑一次探针 | `A-03` |
| KPI-4 | 每屏主 CTA 数量 | 首屏 3 条同权提示条（`session/[id]/page.tsx:146`、`:187`、`:213`）〔实测〕 | 每屏恰好 1 个 `button[data-variant="primary"]` | 统计 `[data-variant="primary"]` 可见元素数 | `A-04` |
| KPI-5 | 首屏媒体资源总量 | 现状 0（无图片/视频素材，素材层为 0）〔实测〕 | ≤900KB（= 921,600 B，按 Img+Media+Font 三类 `Transferred` 求和） | DevTools Network 求和，或 `performance.getEntriesByType("resource")` 按 `initiatorType` 过滤 | `A-05` |
| KPI-6 | LCP | 未取基线（现状首屏为纯文字，LCP 元素即标题） | < 2.5s（4G 节流） | Lighthouse 或 PerformanceObserver 采集 `largest-contentful-paint` | `A-05` |
| KPI-7 | 键盘可达性 | Tab 顺序缺 skip 目标 6 页；`focus-visible` 全站仅 1 处（`HistoryDrawer.tsx:215`） | Tab 顺序覆盖全部主操作，`Esc` 归还焦点，跳转后焦点落在 `<main id="main-content">` | Playwright 键盘脚本，逐 Tab 记录 `document.activeElement` 的 `id` 与 `data-testid` | `A-07` |
| KPI-8 | 每个列表页与详情页的 H1 数量 | 多个页面无 H1（工作台与审计/闭环子页缺失） | 每页恰好 1 个 H1，且不与 display-2 同屏 | `document.querySelectorAll("h1").length === 1` | `A-06` |

### 2.1 非目标（明确不投入）

| 非目标 | 理由 | 反向线索 |
| --- | --- | --- |
| 引入 UI 组件库或动画库 | 现有 33 个组件已可重构，引入即引入新依赖与许可面 | 第 7 章组件规格按现有 DOM 写，不留库绑定 |
| 亮色主题 | 设计语言建立在暗场与单向光上，亮色需重做对比度全表 | `L-01`、`D-06` |
| 多语言 | 文案规范的前提是中文单语 | 第 11 章 |
| 移动端原生壳 | KPI 只覆盖 Web 两档视口 | `P-04` |
| 后端接口语义变更 | 本任务书只补 `request_id` 与日志，不改协议 | `T-10`、`T-11` |

### 2.2 节奏约束

- 三档动效固定 120ms / 280ms / 560ms，退出 = 入场 ×0.6，禁止另起第四档。
- 单屏字号种类 ≤5，相邻层级字号比 ≤1.33×。
- 同屏 `backdrop-filter` ≤2 处，面积 ≤25% 视口。
- 静息无限循环 ≤2 个，周期 4–8s。

---

## 3. 诊断映射矩阵（17 条，逐条不合并）

矩阵的三列是硬约束：症状列必须带 `file:line`，任务列必须能落到第 13 章的分批表，断言列必须能落到第 14 章的 `A-xx`。

| # | 编号 | 症状 | 证据（file:line / 实测） | 任务 | 验收断言 | 验收项 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | P0-01 | 三重门禁让 `/`、`/ops`、`/settings/*` 成死页 | `frontend/components/auth/AuthGate.tsx:10`（`PUBLIC_PATHS` 仅含 `/login`、`/product`）；`frontend/lib/llmConfig.ts:69`（`GATE_ALLOWED_PATHS` 同两项加 `/settings/llm`）；`frontend/components/llm/LlmConfigGate.tsx:80` 白名单外整页替换 | T-01,T-02,T-03,T-04,T-05,T-06,T-08,T-09 | 三种登录/配置组合下 `/` 均返回 200 且渲染三种不同页面；未登录访问 `/` 不产生 `/api/sessions` 请求；`/ops` 对管理员可达、对普通用户给出权限说明 | A-11,A-02 |
| 2 | P0-02 | 移动端顶栏溢出，390 视口文档宽 535px | `frontend/components/Header.tsx:30`（`justify-between` 无 `min-w-0` 与 `flex-wrap`）；`frontend/components/NavButtons.tsx:44` 起 7 个按钮每个 `min-w-[44px]`；右区 7×44+6×6=344px，左区约 165px，加内边距 32px 约 541px，与实测 535px 同量级〔实测〕 | T-13,T-14,T-15 | 390 视口 `scrollWidth === 390`；顶栏可点区 ≤3；导航收进抽屉后抽屉内每项 `min-h ≥48px` | A-03,A-12 |
| 3 | P0-03 | 错误原文裸奔，服务端 message 直出界面 | `frontend/components/audit/AuditViews.tsx:443-446` 拼接 `loadErrorText`；`frontend/lib/apiTransport.ts:168` 起 `errorMessage()` 回落到 `error.message`；`frontend/lib/auditViewErrors.ts:243` 原样取值 | T-10,T-11,T-39 | 页面文本 grep `SELECT `、`sqlite3`、`Traceback`、`sk-` 命中 0；错误卡含四要素；详情区只允许四类字段 | A-10 |
| 4 | P0-04 | 审计/闭环页 736px 居中，两侧各约 352px 空白 | `frontend/app/session/[id]/audit/page.tsx:545`、`frontend/app/session/[id]/loop/page.tsx:462` 均为 `max-w-3xl`（768−32=736，实测 735）〔实测〕 | T-18,T-30,T-31,T-32 | 1440 下内容宽 1080–1200px；底部空带 ≤120px；审计四区与闭环三区首屏可见 | A-09 |
| 5 | P0-05 | 首屏叠加 3 条同权提示条 | `frontend/app/session/[id]/page.tsx:146`（共享，owner 恒真）、`:187`（审计）、`:213`（闭环）三条类名同构，按钮均 `min-h-[32px]`（`:157`、`:197`、`:221`）〔实测〕 | T-16,T-17,T-20 | 每屏 1 主 1 次；横幅总高 ≤48px；六组「阶段×角色」截图无叠加 | A-04 |
| 6 | P1-01 | 阶段标签 4 套映射冲突 | `frontend/components/Header.tsx:8`（legacy 表）、`:15`（v2 表）、`frontend/lib/access.ts:74` 起、`frontend/components/chat/MessageList.tsx:14` 起；判断分散至 `NavButtons.tsx:24`、`lib/briefDraft.ts:40`、`lib/loopViewDecisions.ts:270` | T-12,T-20 | 全站只有 `lib/phaseModel.ts` 一处定义标签；单测断言 4 个阶段的 `label` 与允许动作集合 | A-09 |
| 7 | P1-02 | 无 skip-link 目标（6 个主页面无 `#main-content`） | `frontend/app/layout.tsx:21` 有 skip link，但 `id="main-content"` 只在 `app/page.tsx:75`、`app/ops/page.tsx:133`、`settings/access/page.tsx:77`、`settings/llm/page.tsx:10`、`settings/team/page.tsx:141` 五处 | T-24 | 每个路由一支 `page.tsx` 都含 `id="main-content"`；Tab 第一下聚焦 skip link，回车后焦点进入主内容 | A-07 |
| 8 | P1-03 | `focus-visible` 全站仅 1 处；`motion-reduce` 0 处 | `HistoryDrawer.tsx:215` 是唯一命中；`app/globals.css` 无 `:focus-visible` 基础规则（该文件 330 行有 `prefers-reduced-motion` 但只处理动画时长） | T-25,T-34 | 所有可交互元素在键盘聚焦时出现 2px 环 + 2px 偏移；`prefers-reduced-motion` 下无视频播放、无位移动画 | A-02,A-07 |
| 9 | P1-04 | 触控目标 <44px，10 处以上 | quick-start 约 27px（`app/page.tsx:213-221` 一带）、提示条按钮 32px（`session/[id]/page.tsx:157`、`:197`、`:221`）、审计/闭环刷新 36px、`HistoryDrawer.tsx:215` 36×36、`ChatPanel.tsx:199`、`:230` 40×40、product CTA 40px（`app/product/page.tsx:61`） | T-26 | 所有可点区域 `getBoundingClientRect()` 宽高 ≥44，或伪元素把命中域扩到 44 | A-12 |
| 10 | P1-05 | `md:w-[440px]` 固定右栏，移动端 `h-screen` 被地址栏裁 | `frontend/app/session/[id]/page.tsx:141`（`h-screen`）、`:272`（`md:w-[440px]`） | T-27 | 移动端首屏纵向不出现滚动条内滚动；`h-dvh` 下地址栏收放不裁切输入区；右栏宽度随视口在 360–520px 区间 | A-03 |
| 11 | P1-06 | LLM 配置页依赖 `[pathname]` 重复拉取，首进串联两个全屏 loading | `frontend/components/llm/LlmConfigGate.tsx:24` 起 `useEffect` 依赖 `pathname`；`frontend/components/auth/AuthGate.tsx:73` 全屏 loading | T-07 | 首次进入业务页全屏骨架最多 1 次；同一会话内路由切换 0 次全屏 loading | A-11 |
| 12 | P1-07 | 审计/闭环页自建 header，脱离全局导航 | `audit/page.tsx:507`、`loop/page.tsx:425` 各自 sticky header；`Header` 全仓仅 `session/[id]/page.tsx:142` 一处使用 | T-18,T-31,T-32 | 审计/闭环页顶部含面包屑三级与 SessionTabs；`[aria-current="page"]` 恰 1 个 | A-09 |
| 13 | P2-01 | 无字号体系，10/11px 泛滥，正文 14px 偏小 | `text-[10px]` 123 处、`text-[11px]` 185 处、`text-zinc-500` 200 处〔实测〕；最密文件 `LoopArtifactViews.tsx` 37 处 | T-22 | 全站 `<12px` 0 处；中文正文 ≥15px；字号种类 ≤5/屏 | A-01 |
| 14 | P2-02 | 硬编码语义色 257 处 / 42 文件 | `AuditViews.tsx:443-446` 一带 `text-red-400`、`ConnectionBanner.tsx:49` 一带 amber 三连、`app/globals.css:6` 起 6 个旧变量硬编码 | T-23 | 组件层不出现 `text-{color}-{shade}` 直写；语义色全部走 `--th-signal-*` | A-02 |
| 15 | P2-03 | `.bg-dots` 等死样式 | `app/globals.css:62` 起 `.bg-dots` 全仓零引用；同文件还有 `.bg-grid`、`.bg-mesh` 与首屏颗粒叠加风险 | T-33 | 死类删除；首屏不得同时出现网格 + 点阵 + 颗粒 | A-05 |
| 16 | P2-04 | `transition-all` 13 处 | `NavButtons.tsx:48`、`:57`、`:87`、`:96`、`:105`、`InputBox.tsx:172`、`:185`、`:197`、HistoryDrawer 2 处、RoleSelector 2 处、CanvasPanel 1 处 | T-35 | 组件层 `transition-all` 0 处；过渡属性白名单为 transform / opacity / background-color / border-color / color | A-05 |
| 17 | P2-05 | 三套 header 语言并存 | `app/page.tsx:79` 一带 fixed 营销头、`Header.tsx:30` 应用头 56px、`interview/InterviewHeader.tsx:18` 沉浸头 64px；审计/闭环另有 52px 子页头 | T-13,T-18 | 全站只有 `AppShell` 的 3 个 variant；`--header-h` 只有一个取值 56px（沉浸态 64px 登记为例外） | A-09 |

### 3.1 矩阵使用规则

1. 派工时按任务编号派，不按缺陷编号派：一条缺陷拆成多条任务时，任务之间用依赖（第 13 章「强依赖」列）串起来。
2. 验收时按缺陷编号回归：17 行每行都要有一张「改前 / 改后」截图与一条断言输出。
3. 矩阵只登记「有可复现症状」的任务。9 条横切任务不占行，由第 13 章依赖列与第 14 章共同兜住：`T-05`（营销段落迁 `/product`，随 `P0-01` 走）、`T-19`（SessionTabs 与视图记忆，随 `P1-07` 走）、`T-21`（`tokens.css` 三层变量，是所有 TOK 任务的前置）、`T-28`（PageShell/EmptyState/Skeleton/ErrorState 四件套，服务 `A-02`）、`T-29`（卡片去实边框，服务 D-05）、`T-36`（视频重编落位）、`T-37`（poster 与 LCP 保护、字体清理）、`T-38`（226 条文案替换）、`T-40`（12 条验收脚本化 + CI 门禁）。
4. 矩阵里任何一行如果证伪（复测不成立），按 `R-07` 处理：先复测、再改断言、最后改任务，禁止直接删行。

---

## 4. 设计决策记录 D-01…D-08

每条写四件事：决策、替代方案、放弃理由、可回退条件。可回退条件是硬要求：没有回退路径的决策不允许进 W 序列。

### 4.1 D-01 不做全站玻璃拟态，只在浮层与席位局部使用

| 项 | 内容 |
| --- | --- |
| 决策 | 全站材质分三档：M0 暗场（纯色 + 暗角）、M1 舞台（亮度阶 + 边缘光，正常态）、M2 取景框（玻璃，仅抽屉/浮层/专家席位的临时态）。M2 同屏 ≤2 处，总面积 ≤25% 视口 |
| 替代方案 | 全站卡片统一 `backdrop-filter: blur(20px)`，营造统一「通透感」 |
| 放弃理由 | 决策工作台的主要任务是长时间读中文正文；大面积磨砂会把正文对比度压到 4.5:1 以下（现状 `text-zinc-500` 压卡片已是 3.65:1〔实测〕），且 `backdrop-filter` 在 4× CPU 降速下会掉帧；01 规格把「`backdrop-filter` 同屏 ≤2 且面积 ≤25%」写成硬线，全站铺开直接违规 |
| 可回退条件 | 若真实用户测试显示 M1 卡片与背景区分度不足（超过 20% 被试说不清卡片边界），把 M1 卡片底从 `ink-3` 提到 `ink-4` 并加 `elev-2`；不需要启用玻璃 |
| 来源 | [S03] [S04] [S05]，01 §3 材质三档 |

### 4.2 D-02 视频只出现在叙事节点，一页一段

| 项 | 内容 |
| --- | --- |
| 决策 | 四段视频，一页一段：`/` 用 V1 主光、`/session/[id]` 用 V2 烟雾、`/product` 用 V3 散景、`/audit` 用 V4 火星。`/loop` 与 `/login` 明确 0 视频 |
| 替代方案 | 每页都铺一段背景视频，作为统一「电影感」 |
| 放弃理由 | 每页都动会触发静息无限循环 ≤2 的硬线；四段视频均摊 1.2MB 预算后每段只剩 100KB 左右，只能出糊的低码率片；且第 3 页起「光」退化为噪音。实测四段合计 790,304 B（占预算 65.9%），一页一段才装得下 |
| 可回退条件 | 若 LCP 在 4G 节流下破 2.5s，把 V1 换成回文循环版（实测 132,014 B，省 92,800 B），或只留 poster 6,606 B |
| 来源 | [S07] [S10]，03 §2.2 / §5 / §6 反模式 5 |

### 4.3 D-03 先 token 后动效，动效不得在未定尺寸的组件上开工

| 项 | 内容 |
| --- | --- |
| 决策 | 批次顺序固定：W2 落 token 与字号地板 → W3 落材质与构图 → W4 落三档动效。W4 的任务依赖 W2、W3 全部完成 |
| 替代方案 | 先做动效抢「观感」，token 后补 |
| 放弃理由 | 动效参数（位移距离、卡高、时间）依赖组件尺寸；字号从 10/11px 提到 12/13px 会改变卡片高度与行数，先前做的 `stagger` 与位移全部要重调；W2 之前每改一次字号就要重测一次动效，返工成本高于收益 |
| 可回退条件 | 若排期被压缩，允许 W4 只做 `reduced-motion` 分支（合规项）与 120ms 状态过渡，其余配方顺延到下一迭代并登记在 `R-07` |
| 来源 | 00 §7 下行顺序，01 §5 动效 primitive |

### 4.4 D-04 单一强调色，角色灯只做小面积点与环

| 项 | 内容 |
| --- | --- |
| 决策 | 主光青 `light-3 #22D3EE` 是唯一强调色；七个角色灯（coach/cto/designer/ops/user/interviewer/moderator）只允许出现在 ≤24px 的点、环、1px 线上；单屏饱和色相 ≤2 |
| 替代方案 | 每个角色一套主题色，成片大面积铺在气泡与卡片上 |
| 放弃理由 | 七个高饱和色相并置会把「谁在说话」的层级信号变成彩虹噪音，正文对比度也会被拉低；01 §3.3 已规定「角色灯 ≤24px」，且现状 257 处硬编码色正是大面积染色的结果 |
| 可回退条件 | 若可用性测试中用户无法区分专家，把角色灯的环从 40% 提到 60% 并加姓名前缀，不扩散到背景填充 |
| 来源 | [S03] [S04]，01 §2.2 角色灯 |

### 4.5 D-05 卡片默认去掉实边框，层级靠亮度差与边缘光

| 项 | 内容 |
| --- | --- |
| 决策 | 卡片默认无 `border`；底 `ink-3 #0E1520`，配 `elev-2`（内顶高光 + 负 spread 阴影），与下层表面 ΔL* ≥2。实边框只保留给可交互容器（输入框、可点卡片），描边 `hairline-strong 16%` |
| 替代方案 | 保留 `border-zinc-800/50` 一类实线，作为卡片边界 |
| 放弃理由 | 暗场上实线边界会把视线钉在轮廓而不是内容上，且 1px 灰线在 4× 缩放下会抖；01 §4.2 的五类边界替代已逐条给出替代方案，卡片外框是第 1 类 |
| 可回退条件 | 若无边框卡片在密集列表里出现「粘成一坨」（相邻卡片 ΔL* 测不到 2），给列表容器加 `divide-y` 而不是给卡片加 border |
| 来源 | [S03] [S04] [S12]，01 §4.2 |

### 4.6 D-06 用 CRT 扫描感替代发光霓虹

| 项 | 内容 |
| --- | --- |
| 决策 | 「胶片/CRT」质感由三样东西组成：一次性扫描线（`command-scan` 从 5s 无限循环改为播放一次）、颗粒层（`feTurbulence` tile 160、不透明度 3.5%、静态）、片门 letterbox（上下黑边 + 单帧光带）。禁止 `box-shadow` 发光与外发光霓虹 |
| 替代方案 | 青色发光描边 + 外发光阴影，做「赛博霓虹」 |
| 放弃理由 | 发光会吃掉对比度预算（阴影把背景提亮，白字对比度下降），且 01 §5 明确「阴影永远在右下、spread ≤0、不带颜色」；发光只有在全暗且无文字时才安全，本产品每屏都有正文 |
| 可回退条件 | 若首屏需要更强的仪式感，允许在首屏标题下加一条 560ms 的单次光带扫过（不循环），这已在 01 §5 配方 5 登记 |
| 来源 | [S07] [S10]，01 §4 / §5，03 §3 |

### 4.7 D-07 导航收敛为 3+1，模型配置退出导航带

| 项 | 内容 |
| --- | --- |
| 决策 | 一级导航 = 2 个目的地（推演台/会话库）+ 1 个一级动作（新建推演）+ 1 个更多菜单（AccountMenu）。模型 API、团队、权限、额度、运维健康、退出全部进 AccountMenu；专家审计改为会话内二级 Tab |
| 替代方案 | 保留 7 个等权导航项，靠图标与文案区分 |
| 放弃理由 | 7 项里模型配置的使用频率比业务目的地低两个数量级，却与「新建」同权重；这既是 390 溢出的直接成因（7×44px），也让「当前在哪」失去唯一答案。计数口径固定为「是否在导航带一屏可见且可点」，避免自欺 |
| 可回退条件 | 若账号菜单内的配置入口点击率低于阈值，在「下一步卡片」与门禁引导两处补触点，仍不进导航带 |
| 来源 | [S08] [S09]，05 §2 |

### 4.8 D-08 错误文案与日志分离，界面只留四类诊断字段

| 项 | 内容 |
| --- | --- |
| 决策 | 界面错误卡固定四要素：发生了什么（人话）、数据是否安全、一个主恢复动作、可展开详情（仅 HTTP 状态码、业务错误码、`request_id`、耗时/重试次数）。原始堆栈、SQL、上游 JSON 只进日志与 `/ops` |
| 替代方案 | 直接把服务端 message 渲染出来，视为「信息透明」 |
| 放弃理由 | 现状 `AuditViews.tsx:443-446` 已把 SQL 语句与堆栈整段给用户看，三重伤害：暴露表结构与内部路径（安全）、用户无法据此行动（可用性）、支持成本转移到客服（成本）。用户报障只需要一串 `request_id` |
| 可回退条件 | 若排查效率不足，扩详情区字段到五类（加 `upstream`），但仍在折叠区且长度上限 120 字，不放堆栈 |
| 来源 | [S09] [S10] [S11]，05 §6.4–6.6，`UX-142` |

---

## 5. 设计语言 L-01…L-18

每条一句可判定陈述 + 一个反例 + 起作用来源。判定方式统一写在 5.1，验收时逐条打勾。

| 编号 | 可判定陈述 | 反例（现状或易犯写法） | 来源 |
| --- | --- | --- | --- |
| L-01 | 画布底固定 `ink-1 #06090E`，正文色不低于 `paper-2 #AEB9C8`（对 `ink-2` 为 9.61:1） | 现状 `text-zinc-500` 压卡片仅 3.65:1，压画布 4.13:1〔实测〕 | [S03] [S10] |
| L-02 | 每视口只允许 1 个最高亮度焦点，候选仅三种：页面标题、当前问题、当前决策条 | 首屏同时出现 72px 标题 + 亮色主按钮 + 高亮提示条 | [S03] [S12] |
| L-03 | 主光方向固定 135°（左上入、右下压），不得出现反向光或第二主光 | 卡片右上角出现高光，或光源在画面中下部 | [S04] |
| L-04 | 相邻承载信息的表面明度差 ΔL* ≥2，浮层与下层 ≥3 | 卡片 `#111925` 压在画布 `#06090e` 上，肉眼看不出边界 | [S03] |
| L-05 | 正文对比度 ≥4.5:1，大字（≥24px 或 ≥18.66px 粗体）≥3:1，非文本控件边界 ≥3:1 | 11px 脚注用 `#5c6469`，实测 2.93:1〔实测〕 | [S10] `UX-151` |
| L-06 | 中文正文 ≥15px，标签与元信息 ≥12px，全站 `<12px` 文本 0 处 | 现状 `text-[10px]` 123 处、`text-[11px]` 185 处 | [S09] `UX-168` |
| L-07 | 卡片默认无实边框，层级靠明度差 ΔL* ≥2 与内顶高光 | 8 个独立卡各带 `border border-zinc-800/50`，边界互相打架 | [S03] [S04] |
| L-08 | 实边框只允许出现在可交互容器上（输入框、可点卡片），用 `hairline-strong 16%`，聚焦换 `light-3 60%` + 2px 环 | 静态卡片与区块分隔都用实线 | [S04] [S08] |
| L-09 | 同屏 `backdrop-filter` ≤2 处，总面积 ≤25% 视口，blur 12–24px | 顶栏、抽屉、浮层、席位条四处同时磨砂 | [S05] |
| L-10 | 颗粒层 tile 160×160、`feTurbulence` 静态、单页 ≤3 处、不覆盖文本行、不参与动画 | 颗粒铺满阅读列并随滚动位移 | [S07] |
| L-11 | 三档时长 120/280/560ms，退出 = 入场 ×0.6，只动 `transform` 与 `opacity` | 入场退场同为 300ms、动 `width` 与 `filter` | [S07] |
| L-12 | 静息无限循环 ≤2 个、周期 4–8s、位移 ≤6px 或透明度 Δ ≤0.15，正文列 0 个 | `command-scan` 5s 无限循环扫描线压在正文区 | [S07] [S10] |
| L-13 | 每个交互组件具备 7 态：default / hover / focus-visible / active / disabled / loading / error | 只有 hover 与 disabled，focus 与 loading 缺失 | [S06] [S11] `UX-160` |
| L-14 | 焦点环固定 `outline: 2px solid light-2` + `outline-offset: 2px`，禁止用颜色变化替代焦点环 | 现状全站仅 1 处 `focus-visible`，其余靠 `focus:ring-2` 或什么都没有 | [S08] [S10] |
| L-15 | 所有可点目标命中域 ≥44×44px，视觉高度可 32px 但用伪元素补足 | quick-start 27px、提示条按钮 32px、刷新 36px | [S09] [S10] `UX-145` |
| L-16 | 导航当前项必须同时具备 `aria-current` 与非颜色线索（下划线 + 字色提升） | 只把文字从 zinc-500 改成 cyan，色弱用户无法区分 | [S08] [S10] |
| L-17 | 错误展示四要素齐全，技术串零泄漏，详情区默认折叠且只允许四类字段 | 错误卡只有一行红字 + 原始 message | [S09] [S11] `UX-142` |
| L-18 | 文案零问句，按钮 = 动词 + 对象且 ≤8 字，标签为名词 ≤6 字 | `window.confirm` 里带疑问句，按钮写「确定」 | [S12] `UX-166` |

### 5.1 判定方法（四条，验收时逐条执行）

| # | 判定对象 | 方法 | 不通过判据 |
| --- | --- | --- | --- |
| 1 | 明度差与对比度 | 取 `getComputedStyle` 的 `color` 与 `backgroundColor`，用 WCAG 相对亮度公式算比值；ΔL* 用 CIELAB 换算 | 正文 <4.5:1 或相邻面 ΔL* <2 |
| 2 | 字号阶梯 | 采集一屏内所有含文本元素的 `fontSize`，去重排序 | 去重后种类 >5，或相邻比值 >1.33 |
| 3 | 动效档位 | 采集所有 `transition-duration` 与 `animation-duration` 的去重值 | 出现 120/280/560ms 之外的值（0ms 与 80ms 按压级除外） |
| 4 | 状态覆盖 | 对每个组件逐个触发 7 态（用键盘与程序化 `:focus-visible`） | 任一态无可见反馈，或无对应 DOM 标记 |

---

## 6. Token TOK-01…TOK-08

token 三层结构：`primitive`（原始值）→ `semantic`（按角色命名）→ `component`（组件级）。CSS 变量前缀固定 `--th-`，Tailwind 只暴露语义层，组件内禁止写十六进制（唯一例外：`globals.css` 的材质段）。本节数值与 `specs/01-design-system.md` 一致，并与 `specs/tokens.json`（767 行）逐项核对，差异登记在 6.9。

### 6.1 TOK-01 颜色（八组子表）

**墨阶 Ink（H≈213，画布与容器）**

| 变量 | 取值 | 语义 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-ink-0` | `#04070B`（L*2.0） | 片门/代码块/letterbox | 用作页面底 |
| `--th-ink-1` | `#06090E`（L*2.4） | 画布底（=旧 `--bg-primary`） | 承载正文以外的装饰块 |
| `--th-ink-2` | `#0A1018`（L*4.5） | 舞台底（=旧 `--bg-secondary`） | 与 `ink-3` 相邻时无边缘光 |
| `--th-ink-3` | `#0E1520`（L*6.6） | 抬起面/卡片底 | 用作页面底 |
| `--th-ink-4` | `#131C28`（L*10.0） | hover 面/输入底/进度槽 | 承载 12px 以下文本 |
| `--th-ink-5` | `#1A2534`（L*14.4） | 边缘基色 | 大面积填充 |
| `--th-ink-6` | `#243247`（L*20.5） | 强边缘/图表网格 | 用作文字色 |
| `--th-ink-7` | `#33445C`（L*28.4） | 非文本线条上限 | 承载文本 |
| `--th-ink-8` | `#465A75`（L*37.7） | 仅装饰 | 任何文本 |

**纸阶 Paper（文字，括号内为对 `ink-2` 的对比度）**

| 变量 | 取值 | 语义 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-paper-0` | `#F7F9FC`（18.1:1） | 标题/主数字 | 大面积正文（过亮刺眼） |
| `--th-paper-1` | `#E4E9F0`（15.64:1） | 正文强调/按钮字 | — |
| `--th-paper-2` | `#AEB9C8`（9.61:1） | 正文常规（替代 `#a1a1aa`） | 用于 12px 以下的次要信息之外的场景 |
| `--th-paper-3` | `#8C98AA`（6.53:1） | 次级说明/标签，12px 起可用 | 用于正文段落 |
| `--th-paper-4` | `#59667A`（3.28:1） | 仅禁用态/占位符 | 任何可读信息 |
| `--th-paper-5` | `#3A4555`（1.97:1） | 非文本分隔 | 文本 |

**主光 Light（唯一强调色系）**

| 变量 | 取值 | 语义 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-light-0` | `#E6FBFF` | 光池核心（≤2% 面积） | 文本 |
| `--th-light-1` | `#A5F3FC` | hover/焦点环内圈 | 大面积填充 |
| `--th-light-2` | `#67E8F9` | 品牌文字/图标（=旧 brand-300） | 正文段落 |
| `--th-light-3` | `#22D3EE` | 主操作底/激活（=旧 brand-400） | 与 `paper-1` 以外的文字搭配（前景必须 `#03131A`，10.68:1） |
| `--th-light-4` | `#06B6D4` | 按压/进度填充（=旧 brand-500） | 文字 |
| `--th-light-5` | `#0891B2` | 10% 填充基色（=旧 brand-600） | 主按钮底（对比度不足） |

**角色灯（≤24px 点/环/1px 线）**

| 变量 | 取值 | 语义 | 对比度 |
| --- | --- | --- | --- |
| `--th-role-coach` | `#FCD34D` | 产品教练 | 13.2:1 |
| `--th-role-cto` | `#60A5FA` | 技术负责人 | 7.51:1 |
| `--th-role-designer` | `#C084FC` | 设计师 | 7.22:1 |
| `--th-role-ops` | `#4ADE80` | 运营负责人 | 10.95:1 |
| `--th-role-user` | `#FB923C` | 目标用户 | 8.43:1 |
| `--th-role-interviewer` | `#F87171` | 审计官 | 6.90:1 |
| `--th-role-moderator` | `#94A3B8` | 主持人 | 7.44:1 |

**信号灯（文本 300/400 级，填充 12%、边 35%）**

| 变量 | 文本色 | 语义 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-signal-success` | `#34D399`（9.93:1） | 已完成/通过 | 用作主按钮底 |
| `--th-signal-warning` | `#FBBF24`（11.43:1） | 需注意/额度低 | 整卡染色 |
| `--th-signal-danger` | `#F87171`（6.90:1） | 失败/危险操作 | 大面积背景 |
| `--th-signal-info` | `#38BDF8`（8.91:1） | 提示/中性通知 | 与主光青混用在同一按钮 |

**透明度基色**

| 变量 | 取值 | 语义 |
| --- | --- | --- |
| `--th-alpha-hairline` | `rgb(255 255 255 / 8%)` | 静态分隔与卡片内边 |
| `--th-alpha-hairline-strong` | `rgb(255 255 255 / 16%)` | 可交互容器描边 |
| `--th-alpha-divider` | `rgb(255 255 255 / 6%)` | 段落分隔（film-rule 两端） |
| `--th-alpha-highlight` | `rgb(255 255 255 / 6%)` | 内顶高光 |
| `--th-alpha-wash` | `rgb(255 255 255 / 4%)` | hover 洗光 |
| `--th-scrim` | `rgb(0 0 0 / 72%)` | 浮层遮罩 |

**语义映射（组件只读这一层）**

| 语义变量 | 指向 | 说明 |
| --- | --- | --- |
| `--th-surface-canvas` | `ink-1` | 页面底 |
| `--th-surface-stage` | `ink-2` | 舞台/内容区 |
| `--th-surface-raised` | `ink-3` | 卡片 |
| `--th-surface-hover` | `ink-4` | hover / 输入底 |
| `--th-surface-sunken` | `ink-0` | 代码块/片门 |
| `--th-content-primary` | `paper-0` | 标题 |
| `--th-content-secondary` | `paper-2` | 正文 |
| `--th-content-tertiary` | `paper-3` | 次级说明 |
| `--th-content-disabled` | `paper-4` | 禁用 |
| `--th-line-hairline` | `hairline` | 静态线 |
| `--th-line-strong` | `hairline-strong` | 可交互边 |
| `--th-action-primary-bg` | `light-3` | 主按钮底 |
| `--th-action-primary-fg` | `#03131A` | 主按钮字 |
| `--th-focus-ring` | `light-2` | 焦点环 |

### 6.2 TOK-02 字号（中英双轨，四档 + 五级正文标签）

| 语义 | CSS 变量 | 中文 | 拉丁 | 用途 | 禁用写法 |
| --- | --- | --- | --- | --- | --- |
| display-1 | `--th-type-display-1` | 72/76，700 | 72/76，700，-0.03em | 仅落地页 H1 | 一屏出现两个 |
| display-2 | `--th-type-display-2` | 56/62，700 | 56/62 | 章节开场 | 与 display-1 同屏 |
| display-3 | `--th-type-display-3` | 44/50，600 | 44/50 | 次级章节 | 正文区 |
| title-1 | `--th-type-title-1` | 36/44，600 | 36/44 | 页面标题 | 卡片标题 |
| title-2 | `--th-type-title-2` | 28/38，600 | 28/36 | 区块标题 | 列表项 |
| title-3 | `--th-type-title-3` | 24/34，600 | 24/32 | 卡片主标题 | 正文 |
| title-4 | `--th-type-title-4` | 20/30，600 | 20/30 | 卡片副标题 | 密集列表 |
| body-1 | `--th-type-body-1` | 17/30，400 | 17/28 | 长文正文 | 表格单元 |
| body-2 | `--th-type-body-2` | 15/26，400 | 15/24 | 常规正文（地板） | 低于此值 |
| label-1 | `--th-type-label-1` | 14/22 | 14/22 | 按钮/字段名 | 正文段落 |
| label-2 | `--th-type-label-2` | 13/20 | 13/20 | 徽标/次级按钮 | 长段落 |
| label-3 | `--th-type-label-3` | 12/18 | 12/18 | 元信息（硬地板） | 任何更小字号 |
| mono-meta | `--th-type-mono` | 12/18，500，tabular | 同 | ID/耗时/计数 | 正文 |

### 6.3 TOK-03 字重

| 变量 | 取值 | 用途 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-weight-regular` | 400 | 正文、标签 | — |
| `--th-weight-medium` | 500 | 拉丁 UI、按钮 | 中文层级（Windows 雅黑仅 400/700，500 会回退） |
| `--th-weight-semibold` | 600 | 拉丁标题、展示字 | 中文正文 |
| `--th-weight-bold` | 700 | 中文标题、展示字 | 中文正文段落 |

### 6.4 TOK-04 行高

| 变量 | 取值 | 用途 | 判据 |
| --- | --- | --- | --- |
| `--th-leading-display` | 1.05–1.15 | display-1…3 | 展示行高 ≤1.15× |
| `--th-leading-title` | 1.2–1.3 | title-1…4 | — |
| `--th-leading-body` | 1.6–1.8 | body-1/2（17/30、15/26） | 中文正文 ≥1.6× |
| `--th-leading-label` | 1.4–1.5 | label-1…3、mono | — |

### 6.5 TOK-05 间距

| 变量 | 取值 | 用途 | 禁用值 |
| --- | --- | --- | --- |
| `--th-gap-hair` | 4px | 图标与文字 | — |
| `--th-gap-xs` | 8px | 相邻块最小间距 | 6px |
| `--th-gap-s` | 12px | 段间 | 10px、14px |
| `--th-gap-m` | 16px | 卡内边距（下限） | 18px、22px |
| `--th-gap-l` | 24px | 卡内边距（常规）/区块间距 | 28px |
| `--th-gap-xl` | 32px | 舞台内区块间距 | 36px |
| `--th-gap-2xl` | 48px | 区块之间（移动端） | 52px |
| `--th-gap-3xl` | 64px | 区块之间（桌面） | 60px、72px |
| `--th-gap-section` | 96px | 落地页大节之间（唯一值） | 64px、80px |
| `--th-gap-act` | 128px | 每页最多 1 次 | 多次使用 |

### 6.6 TOK-06 圆角

| 变量 | 取值 | 用途 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-radius-0` | 0 | 片门/表格/代码块 | — |
| `--th-radius-1` | 2px | 标签底/气泡尾角 | — |
| `--th-radius-2` | 4px | 按钮/输入框 | 卡片 |
| `--th-radius-3` | 8px | 卡片/气泡/席位 | 卡片用 16px 以上 |
| `--th-radius-4` | 12px | 舞台面板/抽屉内面板 | 全站通用 |
| `--th-radius-5` | 16px | 浮层（仅顶部两角） | 四角全圆 |
| `--th-radius-full` | 999px | 徽标/头像 | 卡片 |

嵌套规则：外层圆角 − 内层圆角 ≥4px；圆角 ≤短边 1/2。

### 6.7 TOK-07 阴影与高度

| 变量 | 取值 | 用途 | 判据 |
| --- | --- | --- | --- |
| `--th-elev-0` | `none` | 平面 | — |
| `--th-elev-1` | `inset 0 1px 0 rgb(255 255 255 / 4%)` | 舞台面 | 内顶高光 |
| `--th-elev-2` | `inset 0 1px 0 rgb(255 255 255 / 6%), 0 8px 24px -12px rgb(0 0 0 / 55%)` | 卡片（默认） | spread ≤0 |
| `--th-elev-3` | `inset 0 1px 0 rgb(255 255 255 / 7%), 0 24px 64px -24px rgb(0 0 0 / 70%)` | 抽屉/浮层 | — |
| `--th-elev-4` | `inset 0 1px 0 rgb(255 255 255 / 8%), 0 32px 96px -32px rgb(0 0 0 / 85%)` | 模态 | — |
| `--th-elev-5` | `0 12px 32px -8px rgb(0 0 0 / 70%)` | Toast（唯一正向 spread） | 其他组件禁用 |

硬规则：阴影不带颜色（禁 `shadow-[0_0_40px_rgba(34,211,238,.4)]`）；spread ≤0；每元素 ≤2 层阴影 + 1 层 inset；blur ≤96px。

### 6.8 TOK-08 动效

| 变量 | 取值 | 用途 | 禁用写法 |
| --- | --- | --- | --- |
| `--th-dur-press` | 80ms | 按压/焦点反馈 | — |
| `--th-dur-state` | 120ms | 状态变化（hover/active/选中） | 300ms 以上的状态过渡 |
| `--th-dur-enter` | 280ms | 入场 | 与退出同长 |
| `--th-dur-scene` | 560ms | 转场 | 第四档时长 |
| `--th-exit-factor` | 0.6 | 退出 = 入场 ×0.6 | 退出慢于入场 |
| `--th-ease-state` | `cubic-bezier(0.2, 0, 0, 1)` | 状态 | bounce/elastic/back |
| `--th-ease-enter` | `cubic-bezier(0.16, 1, 0.3, 1)` | 入场 | — |
| `--th-ease-exit` | `cubic-bezier(0.4, 0, 1, 1)` | 退出 | — |
| `--th-ease-scene` | `cubic-bezier(0.65, 0, 0.35, 1)` | 转场 | — |
| `--th-stagger` | 24ms(>6 项) / 40ms(4–6) / 60ms(≤3) | 列表与席位 | 全列表 100ms 以上步进 |
| `--th-distance` | 4 / 8 / 12px（场景级 24px 上限） | 入场位移 | `translateY(-40px)` 一类 |
| `--th-ambient-period` | 6s（4–8s 合法区间） | 环境呼吸 | 3s 以下 |
| `--th-ambient-amplitude` | 6px 或透明度 Δ0.15 | 环境呼吸 | 位移 >6px |

### 6.9 与 tokens.json 的对齐核对

| 核对项 | tokens.json 位置 | 结论 |
| --- | --- | --- |
| 元信息 | `$meta`：name `THEATER/01 · BLACKBOX STAGE`、version 1.0.0、date 2026-12-03、prefix `th`、`--th-{group}-{name}` | 一致 |
| 原始色阶 | `primitive.color.ink` 0–8 带 `labL` 与 `use`；`paper` 0–5 带 `contrastOnInk2` | 一致，本文对比度取自该字段 |
| 主光 | `primitive.color.light` 0–5 + `deep` + `darkText` | 一致 |
| 语义层 | `semantic.surface / content / line / action / signal / role / focus / material` | 一致；本文 6.1 末表为组件读取子集 |
| 焦点 | `semantic.focus.ringWidthPx = 2`、`ringOffsetPx = 2` | 一致（L-14） |
| 材质 | `material.stageLight`（径向光池）、`stageBase`（135° 线性底）、`edgeLight`、`grain`（tile 160 / baseFrequency 0.8 / opacity 0.035 / maxPerPage 3 / animated false）、`glass`（72% 底 + blur 20 / 移动 12） | 一致（L-09、L-10、D-01、D-06） |
| 组件层 | `component`（tokens.json 第 610 行起） | 与第 7 章 10 个组件规格一一对应 |
| 规则 | `rules`（第 758 行起） | 与第 5 章 18 条列条款互证 |

差异处理：若实现期发现本文与 tokens.json 冲突，**以 tokens.json 为准并同步修改本文**，不允许两边各写一套；修改需在同一次提交里完成，并在 PR 描述里贴 diff。

### 6.10 禁用写法清单（code review 直接查）

| 禁用 | 原因 | 替代 |
| --- | --- | --- |
| `text-[10px]` / `text-[11px]` / 任意 `text-[Npx]` | 破坏字号阶梯（KPI-1） | `text-label-3`（12px）起 |
| 组件内十六进制（`#0E1520`） | 绕过语义层 | 语义变量 |
| `bg-brand-600/15` 一类品牌色直写 | 语义不清 | `--th-signal-*` 或 `light-10%` |
| `rounded-2xl` 用在卡片 | 圆角过大，与嵌套规则冲突 | `rounded-lg`（8px） |
| `shadow-[...]` 手写 | 阴影层数失控 | `elev-2/3/4` |
| `transition-all` | 过渡属性不可控 | 属性白名单（L-11） |
| `z-[9999]` | 层级失控 | z-index 语义表（base 0 / sticky 20 / header 30 / drawer 40 / overlay 50 / modal 60 / toast 70 / tooltip 80） |

---

## 7. 组件规格 CMP-01…CMP-10

十个组件是重构的最小复用单元。每个组件必须同时满足：7 态齐全（L-13）、a11y 契约可脚本断言、尺寸下限不低于触控目标、禁止项进 code review。组件内不得出现十六进制颜色与 `text-[Npx]`。

### 7.1 CMP-01 Button（`components/ui/Button.tsx`，新建）

三档尺寸：`sm` 视觉 32 / `md` 视觉 40 / `lg` 视觉 48，三档命中域一律 ≥44px（用 `::before` 扩域，不用 padding 撑高）。

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 静息 | `lg`：底 `light-3`、字 `#03131A`；`md`：透明底、字 `paper-1`、边 `hairline-strong` | `data-variant="primary"` 仅主按钮 |
| hover | 指针悬停 | primary 底 `light-2`；secondary 底 `wash`；ghost 字 `paper-0` | 120ms 过渡，仅 background-color 与 color |
| focus-visible | 键盘 Tab | 2px `light-2` 环 + 2px offset | 必须由 `:focus-visible` 触发，鼠标点击不出现 |
| active | 按下 | primary 底 `light-4`；其余底降一档 | 80ms |
| disabled | 不可用 | 底 `ink-4`、字 `paper-4`、无阴影 | 保留 `disabled` 属性；必须同时给 `aria-describedby` 指向原因文本 |
| loading | 提交中 | 左侧 16px spinner + 文案改为进行时（如「正在提交」） | `aria-busy="true"`，禁止只换 spinner 不换文案 |
| error | 动作失败 | 按钮本身不变色，错误由 CMP-07 或错误卡承担 | 禁止按钮变红 |

| 项 | 要求 |
| --- | --- |
| a11y | 原生 `<button>`；图标按钮必须有 `aria-label`；`loading` 时不可重复点击（`disabled` 或 `aria-disabled` + 事件拦截） |
| 尺寸下限 | 命中域 44×44；文案单行，`white-space: nowrap`；图标 + 文字间距 8px |
| 禁止项 | 用 `<div onClick>`；只靠颜色区分 primary/secondary；`title` 承载禁用原因（必须内联文本，见 `UX-145`） |
| 任务 | T-26、T-15、T-16 |

### 7.2 CMP-02 Input（含 textarea 与字段容器）

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 静息 | 底 `ink-4`、边 `hairline-strong 16%`、占位 `paper-4` | `id` 与 `<label for>` 绑定 |
| hover | 悬停 | 边提到 22% | — |
| focus-visible | 聚焦 | 边 `light-3 60%` + 2px 环 | 输入框允许去掉默认 outline，但必须换成环 |
| active | 输入中 | 同 focus | — |
| disabled | 只读 | 底 `ink-3`、字 `paper-4`、`cursor: not-allowed` | `disabled` 或 `readonly` 语义明确 |
| loading | 异步校验 | 右侧 12px spinner，不遮挡文本 | `aria-busy` |
| error | 校验失败 | 边 `danger 60%`，下方 12px 红字 + 图标，`aria-invalid="true"` | 错误文本由 `aria-describedby` 关联，不止视觉 |

| 项 | 要求 |
| --- | --- |
| a11y | 单行 40px 高、多行最低 120px；`required` 字段必须有可见标记 + `aria-required`；错误摘要按 `UX-142` 实现（表单顶部汇总 + 逐字段内联） |
| 尺寸下限 | 高度 40 / 120px；命中域 ≥44（整数行高时用容器补偿） |
| 禁止项 | `placeholder` 代替 label；`<input>` 无 `name`；错误只写 `title` |
| 任务 | T-26、T-28 |

### 7.3 CMP-03 Card

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 静息 | 底 `ink-3`、圆角 8、内边距 16/20/24、`elev-2`、**无边框** | `<section>` 或 `<article>` + `aria-labelledby` |
| hover | 可点卡片悬停 | `translateY(-2px)` + 底 `surface-hover`，边缘光加亮 | 仅可点卡片允许 hover 位移 |
| focus-visible | 可点卡片聚焦 | 2px 环 + 8px 场内缩进（避免被裁） | 可点卡片必须是 `<a>` 或 `<button>` 语义 |
| active | 按下 | 位移回 0，底再降一档 | 80ms |
| disabled | 不可用 | 整体 `opacity 50%`，指针 `not-allowed` | 必须给禁用原因文本 |
| loading | 内容加载 | 骨架屏（形状与真实内容一致），不显示 spinner | `aria-busy` |
| error | 区块失败 | 卡内切错误态（四要素），不整页替换 | `role="alert"` 只在首次出现时播报 |

| 项 | 要求 |
| --- | --- |
| a11y | 卡片标题层级从 h2 起（页面已有 h1）；嵌套卡片 ≤2 层 |
| 尺寸下限 | 内边距 ≥16；最小内容宽 160（安静块 160×160） |
| 禁止项 | `border border-zinc-800/50`；`rounded-2xl`；卡片内再嵌带边框的卡 |
| 任务 | T-29、T-31、T-32 |

### 7.4 CMP-04 Sheet（内嵌面板，用于 428 配置模型抽屉内的表单面板）

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 打开 | 底 `ink-2`、圆角 12、内边距 20、`elev-3` | `role="dialog"` + `aria-modal="true"` |
| hover | 面板内可点项 | 底 `wash` | — |
| focus-visible | 进入 | 焦点落在首个可操作元素 | 打开时用 `focus-trap`，关闭归还触发元素 |
| active | 拖动/滚动 | 无位移，仅内容滚动 | 面板本体不参与 transform |
| disabled | 前置未满足 | 提交按钮禁用 + 原因文本 | — |
| loading | 保存中 | 按钮内 spinner + 面板不关闭 | 保存失败必须留在面板内 |
| error | 保存失败 | 面板内错误卡（四要素），URL 不变 | 禁止跳页到 `/settings/llm` |

| 项 | 要求 |
| --- | --- |
| a11y | `aria-labelledby` 指向面板标题；`Esc` 关闭；关闭后焦点回到触发按钮（`UX-149`） |
| 尺寸下限 | 移动端宽度 `min(100vw - 32px, 480px)`；最大高度 `85dvh` |
| 禁止项 | 用整页门禁替代本面板（现状 `LlmConfigGate.tsx:80` 行为）；关闭后丢失原动作 |
| 任务 | T-03、T-28 |

### 7.5 CMP-05 Drawer（会话库 / 导航 / 共享）

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 打开 | 右侧 280–360px，底 `ink-2`、左边缘 `hairline` | `role="dialog"`，遮罩 `scrim 72%` |
| hover | 列表项 | 底 `wash` | — |
| focus-visible | 进入 | 焦点落首个可操作项，Tab 循环在抽屉内 | 焦点陷阱 |
| active | 点击项 | 立即导航，抽屉关闭 | 关闭动画 168ms（280×0.6） |
| disabled | 无权限项 | `paper-4` + 原因 | — |
| loading | 列表加载 | 骨架 3 行，不整块 spinner | — |
| error | 拉取失败 | 抽屉内错误行 + 重试文字链 | 不关闭抽屉 |

| 项 | 要求 |
| --- | --- |
| a11y | 打开时背景 `aria-hidden`；`Esc` 关闭并归还焦点；每项 `min-h 48px`（移动） |
| 尺寸下限 | 宽 `min(320px, 85vw)`；每项高 ≥48px |
| 禁止项 | 抽屉内容用 `overflow-x` 横滚；遮罩上叠第二层遮罩 |
| 任务 | T-15、T-17 |

### 7.6 CMP-06 StageBar（五段舞台进度条）

五段固定为：澄清 → 推演 → 审计 → 闭环 → 交付（文案以 `lib/phaseModel.ts` 为准）。段状态三档：已完成、当前、未来。

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 已完成段 | 底 `light-5`、字 `paper-2`、可点回看 | `<a>` 或 `<button>`，`aria-current` 不设 |
| hover | 已完成段悬停 | 底提一档 + 下划线 | 未来段无 hover 反馈 |
| focus-visible | 键盘 | 2px 环 | — |
| active | 当前段 | 底 `light-3`、字 `#03131A`、`aria-current="step"` | 全条只允许 1 个 `aria-current="step"` |
| disabled | 未来段 | 底 `ink-4`、字 `paper-4`，点击无效并内联说明原因 | `aria-disabled="true"` + 原因文本常驻（不仅 tooltip） |
| loading | 阶段推进中 | 当前段右侧 12px spinner + 「进行中」 | `aria-busy` |
| error | 阶段失败 | 当前段底 `danger 12%`、边 `danger 35%` + 图标 | 失败原因进错误卡，不塞进段内 |

| 项 | 要求 |
| --- | --- |
| a11y | `<nav aria-label="推演阶段">` + `<ol>`；5 段；`aria-current="step"` 恰 1 个；键盘左右箭头可移动焦点 |
| 尺寸下限 | 桌面高 36px、移动 32px（折叠为当前段 + 展开按钮）；每段命中域 ≥44（用 padding 扩） |
| 禁止项 | 未来段可点击跳转；用颜色区分状态而不给 `aria-disabled`；把 5 段写成 5 个无关联的 div |
| 任务 | T-20、T-12 |

### 7.7 CMP-07 NextStepCard（下一步卡片）

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 有唯一待办 | 白卡片 `ink-3` + 左侧 3px `light-3` 竖条 + 1 个徽标；主按钮 ≥40px（移动 48px） | `role="region"` + `aria-labelledby` |
| hover | 悬停按钮 | 按钮态（见 CMP-01），卡片本身不位移 | — |
| focus-visible | 键盘 | 焦点只落在主按钮与次链 | 卡片容器不可聚焦 |
| active | 点击主按钮 | 立即进入 loading 态并禁用 | — |
| disabled | 前置缺失 | 主按钮禁用 + 其下 11px→12px 原因文本（L-06 地板，故用 12px） | 原因必须可见，不靠 tooltip |
| loading | 运行中 | 按钮内嵌进度或百分比（如「推演中 62%」）+ 禁用 | `aria-busy`，`aria-live="polite"` 只播报一次 |
| error | 动作失败 | 整卡切错误态（四要素 + 重试），不再叠加 toast | 同一错误只允许一个展示面 |

| 项 | 要求 |
| --- | --- |
| a11y | 主按钮全卡唯一；正文 ≤2 句、≤60 字；`aria-live` 播报不重复；终态无待办时整卡不渲染（不写「暂无操作」） |
| 尺寸下限 | 桌面高 88px、移动 96px；主按钮高 40/48 |
| 禁止项 | 两个同权主按钮；正文写形容词；运行时用 spinner 替代阶段文案 |
| 任务 | T-16、T-17、T-20 |

### 7.8 CMP-08 ExpertSeat（专家席位）

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 待命 | 头像 40/48 + 1px 角色灯环 40% + 姓名 13px | `<li>` + `aria-label="技术负责人 · 待命"` |
| hover | 悬停 | 环提到 60%，出现「发言记录」文字链 | 仅已发言席位可点 |
| focus-visible | 键盘 | 2px 环，环色为角色灯 | — |
| active | 发言中 | 环常亮 + 右侧 3 根波形条（静态图形，不循环） | `aria-current="true"` |
| disabled | 未入场 | `opacity 40%` + 「待命」文本 | 不隐藏，保持 5 席占位稳定 |
| loading | 拉取发言 | 姓名区骨架 | — |
| error | 席位数据失败 | 该席位显示「离线」+ 原因提示，不影响其他席位 | 单席失败不拖垮整条 |

| 项 | 要求 |
| --- | --- |
| a11y | 席位条 `role="list"`；状态变化用 `aria-live="polite"` 播报一次；角色名与状态同时可读 |
| 尺寸下限 | 头像 40/48；席位条桌面 64px、滚动收缩 40px；每席命中域 ≥44 |
| 禁止项 | 角色灯做背景填充（>24px）；用头像动效表达状态（`L-12`） |
| 任务 | T-31、T-34 |

### 7.9 CMP-09 AuditDimensionRow（六维审计行）

六维固定为：问题真实性、方案完整性、技术可行性、体验一致性、商业可行、风险可控（以 `lib/contracts.enums.generated.ts:218` 的 `AUDIT_DIMENSIONS` 为准）。

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 未判定 | 左侧 6px 灰点、维度名 `paper-2`、右侧「待判定」 | `<li>` + 数据属性 `data-dimension="..."` |
| hover | 悬停 | 行底 `wash`，出现「查看依据」文字链 | 已有判定才可点 |
| focus-visible | 键盘 | 2px 环 | — |
| active | 当前维度 | 左侧点变 `light-3`、行底 `ink-4`、右侧「当前」+ `aria-current="true"` | 六行中恰 1 个 |
| disabled | 不可达维度 | 行 `opacity 50%` + 「本轮未覆盖」 | 收尾后未覆盖维度落 `not_discussed`，仍要显示 |
| loading | 判定中 | 行右 12px spinner + 「判定中」 | — |
| error | 判定失败 | 行右「失败」+ 重试文字链 | 不改变其他行 |

| 项 | 要求 |
| --- | --- |
| a11y | 行内四要素可读：维度名、状态、覆盖计数（如 4/4）、依据条数；`aria-label` 拼接完整语义 |
| 尺寸下限 | 行高 ≥40px；点击域 ≥44；计数用 `mono-meta` 12px tabular |
| 禁止项 | 只用颜色表示判定结果；把六维写成一句汇总而不逐行；数字用比例字体 |
| 任务 | T-31 |

### 7.10 CMP-10 Timeline（闭环时间线）

| 态 | 触发 | 视觉 | DOM 契约 |
| --- | --- | --- | --- |
| default | 已有轮次 | 竖线 + 轮次节点（序号 + 阶段名 + 评分） | `<ol>` + `<li>`，节点可聚焦 |
| hover | 悬停节点 | 右侧出现「查看产物」文字链 | — |
| focus-visible | 键盘 | 2px 环 + 焦点进入时竖线高亮该段 | — |
| active | 当前轮 | 节点底 `light-3`、序号字 `#03131A`、`aria-current="step"` | 恰 1 个 |
| disabled | 未开始轮 | 节点 `opacity 40%` + 「未开始」 | 仍显示以稳定布局 |
| loading | 新一轮生成 | 末尾追加 1 个骨架节点 + 「第 N 轮生成中」 | `aria-live` 播报一次 |
| error | 轮次失败 | 节点标红点 + 「失败 · 重试」文字链，产物保留 | 不清空历史节点 |

| 项 | 要求 |
| --- | --- |
| a11y | 时间线整体 `aria-label="闭环轮次"`；每节点含轮次、阶段、评分三项可读文本；键盘上下移动焦点 |
| 尺寸下限 | 节点高 ≥56px；竖线 1px `hairline`；移动端横向滚动容器 ≤2 个（`L-R10`） |
| 禁止项 | 把时间线做成无文本的纯图形；用动画表达轮次切换（`L-11` 只允许 560ms 一次） |
| 任务 | T-32 |

### 7.11 组件与任务、页面、验收的对照

| 组件 | 页面 | 任务 | 验收项 |
| --- | --- | --- | --- |
| CMP-01 Button | 全部 | T-26 | A-04、A-12 |
| CMP-02 Input | P-04、P-07 | T-26 | A-02 |
| CMP-03 Card | P-01…P-09 | T-29 | A-05 |
| CMP-04 Sheet | P-04、P-07 | T-03 | A-11 |
| CMP-05 Drawer | P-04、P-08 | T-15、T-17 | A-03、A-07 |
| CMP-06 StageBar | P-04…P-06 | T-20 | A-09 |
| CMP-07 NextStepCard | P-04…P-06 | T-16 | A-04 |
| CMP-08 ExpertSeat | P-05 | T-31 | A-09 |
| CMP-09 AuditDimensionRow | P-05 | T-31 | A-09 |
| CMP-10 Timeline | P-06 | T-32 | A-09 |

---

## 8. 页面任务 P-01…P-09

每页固定七段：现状（`file:line`）、目标、改动点、依赖、验收断言、回滚点、预估人日。人日取自 `specs/05-ia-flow.md` 的估算表，不重新拍脑袋。

### 8.1 P-01 `/`（落地页 / 应用主页三态）

| 项 | 内容 |
| --- | --- |
| 现状 | `frontend/components/auth/AuthGate.tsx:10` 把 `/` 排除在公开路径外，未登录访问必跳 `/login`；`frontend/lib/llmConfig.ts:69` 又把 `/` 排除在模型白名单外，已登录未配模型者看到整页配置卡；`frontend/app/page.tsx:75` 起是 302 行营销页（`main id="main-content"` 在此）；新建动作 `NavButtons.tsx:31` 反而 `router.push("/")` 回到营销页 |
| 目标 | 一个路由三种渲染：未登录→公开主页（价值主张 1 屏 + 3 个只读示例 + 主 CTA「登录开始」+ 次链「产品全景」）；已登录未配模型→引导页（BYOK 与数据边界 1 句 + 主 CTA「配置模型」+ 次链「先浏览示例会话」+ 半屏 hero 保留上下文）；已登录已配→AppHome（会话库网格最近 3 个 + 新建输入框 + 空态引导） |
| 改动点 | ①新建 `frontend/lib/routeAccess.ts`（`PUBLIC_ROUTES` 含 `/`、`/product`、`/login`、`/ops`；`isPublic`、`isLlmFree`）；②`AuthGate.tsx:10` 与 `:23`、`:26` 改读 `isPublic`；③`llmConfig.ts:69` 与 `:88` 改读 `isLlmFree`，`/` 返回 `bypass`；④`app/page.tsx` 拆 `LandingHero` / `ModelOnboarding` / `AppHome` 三分支；⑤新建动作改 `push("/?new=1")` 并自动聚焦；⑥保留 `#start` 锚点兼容旧链接；⑦`document.title` 与 canonical 按三态切换 |
| 依赖 | T-01 先行；T-07 可与本页并行；T-05 必须在营销段迁出后合并 |
| 验收断言 | 三种态各截一图且页面标题不同；未登录时 Network 无 `/api/sessions` 请求；`/?new=1` 落地后 `document.activeElement` 是新建输入框；`#start` 仍能滚动到表单锚点 |
| 回滚点 | 只回滚 `app/page.tsx` 与 `routeAccess.ts` 两个文件即可回到单分支渲染；白名单常量保留但值恢复为原两项 |
| 人日 | 0.5–1 |

### 8.2 P-02 `/login`

| 项 | 内容 |
| --- | --- |
| 现状 | `frontend/app/login/page.tsx` 有 `next` 参数但缺省值回落到 `/`（`:100-107` 一带）；页面缺 `id="main-content"`，skip link 失效；错误文案带「请」字与条件从句（`AuthGate.tsx:52`、`:61` 一带的同类文案） |
| 目标 | 登录页是「入场前的黑」：单列表单、无视频、无营销段落；`next` 缺省时按登录态判断落点（已配模型→`/`，未配→`/` 引导态）；错误用 CMP-03 错误卡四要素 |
| 改动点 | ①补 `<main id="main-content" tabIndex={-1}>`；②`next` 解析与回跳改为白名单内路径，含 `?view=` 的完整路径原样带回；③登录失败文案统一走 `lib/errorText.ts`；④补唯一 H1「登录」 |
| 依赖 | T-01、T-10 |
| 验收断言 | 未登录访问 `/session/x/audit` 被跳登录后，登录成功回到 `audit` 视图而非工作台首页；Login 页 `document.querySelectorAll("h1").length === 1`；Tab 第一下聚焦 skip link |
| 回滚点 | `login/page.tsx` 单文件可独立回滚，不影响三态 |
| 人日 | 0.5（含在 `A-11` 用例内） |

### 8.3 P-03 `/product`（营销承接页）

| 项 | 内容 |
| --- | --- |
| 现状 | `frontend/app/product/page.tsx` 280 行，纯 Server Component，未登录可看；自建 nav（`:51-67` 一带）与 `Header.tsx:30`、`InterviewHeader.tsx:18` 三种头部语言并存；CTA 高度 40px（`:61`）与 48px（`:88`、`:261`）混用 |
| 目标 | 承接从 `/` 迁出的营销内容（五段叙事），统一头部为 `AppShell variant="marketing"`，CTA 统一 `lg` 48px，英文眉标从 8 处减到 3 处（L-18 与文案规范第 8 条） |
| 改动点 | ①头部换 `AppShell`；②营销段落按 03 的 V3 落位（右半屏 sticky 背景，懒加载）；③CTA 统一 CMP-01 `lg`；④英文眉标删除 5 处、保留 3 处 |
| 依赖 | T-05、T-13、T-36 |
| 验收断言 | 未登录可访问且无 `/api/sessions` 请求；页面内主 CTA 恰好 1 个 `data-variant="primary"`；视频进入前 400px 才挂载（Network 首屏无 mp4） |
| 回滚点 | 营销内容迁出前，`/product` 保持现文件不动；迁出后用 git 单文件回滚 |
| 人日 | 1（含在 05 的「导航收敛 2–3 人日」内） |

### 8.4 P-04 `/session/[id]`（工作台）

| 项 | 内容 |
| --- | --- |
| 现状 | `session/[id]/page.tsx:141` `h-screen`；`:146`、`:187`、`:213` 三条同权提示条；`:272` 固定 440px 右栏；`:230-235` 移动 tablist；`Header` 只在此页使用 |
| 目标 | 单壳单列：Header 52 + SessionTabs 44 + StageBar 36 + NextStepCard 88/96，首屏从「三条公告」变成「一个答案」；右栏改 `clamp(360px, 32vw, 520px)`；移动端 tab 保留但 Tab 语义正确 |
| 改动点 | ①`h-screen`→`h-dvh min-h-0`；②删三条提示条，接 `NextActionBar`（`lib/nextActions.ts` 派生）；③共享入口降级为 Header 44px 图标；④右栏改 clamp；⑤补移动 `pb-[env(safe-area-inset-bottom)]`；⑥接 SessionTabs 与 StageBar；⑦补 `<main id="main-content">` 与唯一 H1 |
| 依赖 | T-12（阶段单一真源）、T-16（nextActions）、T-19、T-20；强依赖 T-27（响应式）先合 |
| 验收断言 | 首屏 `[data-variant="primary"]` 可见数 = 1；横幅总高 ≤48px；390 下 `scrollWidth === 390`；三阶段×owner/viewer 六组截图无叠加；`h1` 数 = 1 |
| 回滚点 | 提示条删除可单独回滚（保留组件文件，仅切回渲染入口）；`h-dvh` 与右栏 clamp 属低风险 CSS，一次提交内可回 |
| 人日 | 1–2（提示条合并）+ 1（导航与舞台条） |

### 8.5 P-05 `/session/[id]/audit`（审计现场）

| 项 | 内容 |
| --- | --- |
| 现状 | `audit/page.tsx:545` 单列 `max-w-3xl`（实测内容宽 735，两侧各约 352 空白）；`:507` 自建 52px header 脱离全局导航；四段纵向 Section（`:580-751`）；错误原文在 `AuditViews.tsx:443-446` 直出 |
| 目标 | 四区布局（≥1280）：专家席位条 64（滚动收 40）+ 六维覆盖 320 + 问答流主栏 ≥820 + 控制与元信息；宽屏两栏 `[220px_minmax(0,1fr)]`，底部空带 ≤120px |
| 改动点 | ①`max-w-3xl`→`max-w-6xl` + 两栏网格；②接 `CompositionShell`（审计/闭环共用）；③六维行接 CMP-09；④席位条接 CMP-08；⑤错误卡接 T-10 的 `ErrorSummary`；⑥V4 火星视频落左侧风险水位（懒加载、`aria-hidden`、不进阅读列） |
| 依赖 | T-18（子页头）、T-29（卡片）、T-31；强依赖 T-21（token）、T-12（阶段模型） |
| 验收断言 | 1440 下内容宽 1080–1200；不滚动同屏可见「第 N/6 问 + 当前维度 + 覆盖 3/6 + 提交按钮」；`[aria-current="page"]` 恰 1 个；页面文本 grep 技术串 0 命中 |
| 回滚点 | 布局改动集中在 `page.tsx` 与两个新组件，可单独回滚到单列版本；数据侧零改动 |
| 人日 | 2–3 |

### 8.6 P-06 `/session/[id]/loop`（闭环工作室）

| 项 | 内容 |
| --- | --- |
| 现状 | `loop/page.tsx:462` 同款单列 736；`:425-460` 自建 header；`:451-459` 与内容区各有一个刷新入口；`:463-618` 纵向堆叠，整屏约 4 行文字〔实测〕 |
| 目标 | 三区：时间线（CMP-10）+ 5 条泳道 + 产物卡；首屏可见；空白面积 <20% 视口；页面内仅 1 个「同步」按钮；0 视频（用静态 poster 雾带） |
| 改动点 | ①接 `CompositionShell`；②时间线接 CMP-10；③删 header 内刷新，保留单一「同步」；④产物卡用 CMP-03；⑤`min-h-screen`→`min-h-dvh`；⑥雾带用 V5 poster 静态图 |
| 依赖 | T-18、T-29、T-31；强依赖 T-21（token） |
| 验收断言 | 首屏时间线 + 5 泳道 + 产物卡可见；`document.querySelectorAll('[data-action="refresh"]').length === 1`；空白面积 <视口 20%；无 `<video>` 在播放 |
| 回滚点 | 单文件回滚；时间线组件可降级为现有纵向列表 |
| 人日 | 2 |

### 8.7 P-07 `/settings/llm`（模型 API）

| 项 | 内容 |
| --- | --- |
| 现状 | `settings/llm/page.tsx:10` 已有 `main id="main-content"`；`LlmConfigGate.tsx:24` 起 `useEffect` 依赖 `pathname` 每次路径变化重拉；首进串两个全屏 loading（`AuthGate.tsx:73` 与 `LlmConfigGate.tsx:107` 一带）；保存成功后无成功反馈规范 |
| 目标 | 首进只有 1 次全屏骨架；配置页可独立访问（`/settings/*` 在 `isLlmFree` 前缀内）；保存成功 toast 只做「已保存」，失败走四要素错误卡 |
| 改动点 | ①`getLlmConfigCached(ttl=30s)` + inflight 单飞；②Gate 只在首次 `view === null` 时全屏；③保存成功/失败反馈拆分；④补唯一 H1 |
| 依赖 | T-07；与 T-03 同批 |
| 验收断言 | 同一会话内从 `/` 到 `/session/x` 到 `/settings/llm` 全屏骨架出现次数 ≤1（用 MutationObserver 计数）；保存成功不刷新整页 |
| 回滚点 | 缓存层可关（ttl=0 即等价旧行为）；单文件回滚 |
| 人日 | 0.5–1 |

### 8.8 P-08 `/settings/team` + `/settings/access`

| 项 | 内容 |
| --- | --- |
| 现状 | `settings/team/page.tsx:141` 与 `settings/access/page.tsx:77` 各有 `main id="main-content"`；两页用 `lib/access.ts:74` 的旧阶段标签；`text-[10px]/[11px]` 密度高；`team page.tsx:157` 出现「一起评审的同事」等与「审计」冲突用词 |
| 目标 | 两页共用 `SettingsShell`（左目录 + 右内容）；阶段标签改读 `phaseModel`；术语统一为「成员组」「权限」；列表页唯一 H1；表格行高 ≥44 |
| 改动点 | ①接 `SettingsShell`；②替换标签源；③术语替换（第 11 章词表）；④字号地板清理；⑤表格行 `min-h-[44px]` |
| 依赖 | T-12、T-22、T-23、T-24 |
| 验收断言 | 两页 `h1` 数 = 1；`<12px` 文本 0 处；阶段标签与工作台一致（同一函数输出） |
| 回滚点 | 术语替换可回滚为旧文案；Shell 可退化为现有布局 |
| 人日 | 1（含在导航收敛批内） |

### 8.9 P-09 `/ops`（运维健康）

| 项 | 内容 |
| --- | --- |
| 现状 | `app/ops/page.tsx:133` 有 `main id="main-content"`；该页在两道闸之外（`PUBLIC_PATHS` 与 `GATE_ALLOWED_PATHS` 都没有它），且全站无入口（href/push/replace 匹配 0）〔实测〕 |
| 目标 | 明确为「管理员排障页」：仅管理员可达，普通用户看到权限说明而不是被静默拦截；入口进 AccountMenu（仅管理员可见）；保留完整原始错误信息（与 C 端文案彻底分离） |
| 改动点 | ①`routeAccess` 增加 `/ops` 公开判定 + 页面内做管理员校验；②AccountMenu 增「运维健康」项（`isAdmin` 才渲染）；③保留原始信息展示，明确标注「仅管理员」 |
| 依赖 | T-01、T-08、T-14 |
| 验收断言 | 管理员可达且能看到原始错误；普通用户得到 403 说明页 + 返回会话语链；未登录访问落到登录页且 `next=/ops` |
| 回滚点 | 入口项可下线，页面保留（不影响主流程） |
| 人日 | 0.5 |

### 8.10 页面与批次对照

| 页面 | 批次 | 主要任务 | 前置强依赖 | 人日合计 |
| --- | --- | --- | --- | --- |
| P-01 `/` | W0、W6 | T-01…T-06、T-09 | T-01 | 0.5–1 |
| P-02 `/login` | W0、W6 | T-01、T-10 | T-01、T-02 | 0.5 |
| P-03 `/product` | W0、W5 | T-05、T-36 | T-05 | 1 |
| P-04 `/session/[id]` | W1、W2 | T-12、T-16、T-20、T-22 | T-12 先合 | 2–3 |
| P-05 `/audit` | W3、W6 | T-29、T-30、T-31、T-10 | T-21 | 2–3 |
| P-06 `/loop` | W6 | T-32 | T-21、T-31 | 2 |
| P-07 `/settings/llm` | W0 | T-07 | T-03 | 0.5–1 |
| P-08 `/settings/*` | W2、W6 | T-22、T-26、T-10 | T-21 | 1 |
| P-09 `/ops` | W0 | T-08 | T-01 | 0.5 |

批次口径与第 13 章一致：W3 只做材质与构图（T-29、T-30、T-33），审计与闭环的现场感重排在 W6（T-31、T-32）；W6 同时收口错误面（T-10、T-11）、文案（T-38、T-39）与验收脚本（T-40）。

---

## 9. 交互状态：三态矩阵、四态矩阵与错误文案边界

### 9.1 三态矩阵（登录 × 模型配置）

判据写在代码里，不靠人判断：`authStatus ∈ {anonymous, authenticated}` × `llmStatus ∈ {unconfigured, configured}`。

| 状态 | 判据 | 应渲染 | 主 CTA（唯一） | 次动作 | 禁止 |
| --- | --- | --- | --- | --- | --- |
| 未登录 | `authStatus === "anonymous"` 且路径在 `PUBLIC_ROUTES` 内 | 公开主页：价值主张 1 屏 + 3 个只读示例 + 产品全景入口；顶部不出现历史/模型/团队 | 登录开始（跳 `/login?next=<当前路径>`） | 产品全景（`/product`） | 整页重定向到登录页（现状 `AuthGate.tsx:42` 一带行为） |
| 已登录未配模型 | `authStatus === "authenticated"` 且 `llmStatus === "unconfigured"` | 引导页：BYOK 与数据边界 1 句 + 半屏 hero 保留上下文 | 配置模型（调用 CMP-04 Sheet，URL 不变） | 先浏览示例会话 | 整页被 `LlmConfigGate` 替换（现状 `LlmConfigGate.tsx:80`） |
| 已登录已配模型 | 其余情况 | AppHome：会话库网格（最近 3 + 全部）+ 新建输入框 + 空态引导 | 新建推演（`/?new=1`） | 继续最近会话 | 展示营销段落（营销内容已迁 `/product`） |

断言方式：用 Playwright 注入 `localStorage`/`storageState` 三份状态文件，逐态截图并断言主 CTA 文本。三态下 `/` 均返回 200，且不互相顶替（`A-11`）。

### 9.2 四态矩阵（空 / 加载 / 失败 / 无权限）

| 态 | 触发 | 必须包含 | 禁止 | 对应组件 |
| --- | --- | --- | --- | --- |
| 空 | 数据合法但为空 | 为什么空 + 怎么才会有内容 + 1 个动作 | 「暂无数据」「还没有内容」单独成句 | CMP-03 + EmptyState |
| 加载 | 请求发出到返回 | `<300ms` 不显示；300ms–10s 骨架形状与真实内容一致；>10s 追加「仍在处理（已用 12s）」与可离开提示 | 整页白屏 spinner；同一屏两个 loading 文案 | Skeleton |
| 失败 | 请求失败或业务失败 | 四要素（见 9.3） | 只弹 toast；把原始 message 直出 | ErrorState |
| 无权限 | 403 或角色不足 | 「你没有这个会话的操作权限」+ 申请权限/复制链接 + 只读可见说明 | 白屏或静默跳转 | ErrorState |

空态四类写法（可直接抄）：

| 类型 | 例句 | 组成 |
| --- | --- | --- |
| 首次空 | 还差 3 项：目标用户、使用场景、核心问题。 | 差什么 + 主按钮「去填写」 |
| 过滤空 | 没有匹配「知识库」的会话（共 12 个）。 | 条件回显 + 总数 + 文字链「清空筛选」 |
| 权限空 | 你没有评审权限，可向 owner 申请编辑。 | 说明 + 「复制会话链接」 |
| 完成空 | 审计已结束，暂无待答问题。 | 不显示空态，直接渲染报告 + 「再次审计」（完成态不写空话） |

### 9.3 错误文案边界：对外文案 vs 内部诊断

现状取证：`frontend/components/audit/AuditViews.tsx:443-446` 直接把 `AUDIT_LOAD_ERROR_TEXT` 与 `entryState.loadErrorText` 拼成一行红字；`loadErrorText` 来自 `frontend/lib/auditViewErrors.ts:243`，其值又来自 `frontend/lib/apiTransport.ts:168` 的 `errorMessage()`，后者在 `CODE_MESSAGES` 未命中时回落到 `error.message`。这条链路就是 SQL 与堆栈直出的通路（`P0-03`）。

行号口径：443 行是 `<p className="text-sm text-red-400">` 开标签，444 行输出固定文案 `AUDIT_LOAD_ERROR_TEXT`，445 行把 `loadErrorText` 以全角冒号拼在后面，446 行是 `</p>` 闭标签，四行合起来就是「一句红字把服务端 message 原样贴脸上」。路径口径：缺陷清单里写作 `frontend/components/AuditViews.tsx`，仓库实际路径是 `frontend/components/audit/AuditViews.tsx`（`audit/` 子目录），本文档全部按实际路径引用。

边界规定：

| 面 | 允许出现 | 禁止出现 | 载体 |
| --- | --- | --- | --- |
| 对外文案（用户界面） | 人话标题（≤1 句）、数据安全说明（≤1 句）、一个主恢复动作、折叠详情（仅 4 类字段） | `SELECT `、`INSERT INTO`、`sqlite3`、`Traceback`、`at /app/`、`node_modules/`、`sk-`、`password`、上游 JSON、堆栈 | `components/common/ErrorSummary.tsx` |
| 内部诊断（日志与 `/ops`） | 完整堆栈、SQL、上游响应、耗时、重试次数 | 用户凭据明文 | 后端日志 + `/ops`（仅管理员） |
| 对账钥匙 | `request_id`（可复制） | 会话 ID 与用户 ID 作为公开标识 | 详情区第一行 |

错误码到人话的映射固定 10 行（401/403/404/409/422/428/429/5xx/网络中断/超时），未命中一律落「操作没有完成，请重试」。5xx 文案基线：「模型服务暂时没有响应。你的输入已保存为草稿，这一轮没有产生费用，可以直接重试。」——含数据安全与恢复动作两要素，不含 HTTP 术语。

验收命令（`A-10`）：

```bash
# 页面文本不得出现技术串（在浏览器控制台执行）
[...document.body.innerText.matchAll(/SELECT |sqlite3|Traceback|sk-|INSERT INTO/g)].length === 0
# 或用 Playwright 抓 body 文本后 grep
npx playwright test tests/error-surface.spec.ts
```

### 9.4 状态优先级与互斥

1. 渲染优先级：`error > loading > empty > content`，同一区块同一时刻只允许一种。
2. 同一错误只允许一个展示面：禁止 toast + 顶部 banner + 行内红字三连（现状审计/闭环有叠加风险）。
3. toast 只用于「已发生且不需要决策」的确认（已复制、已保存）；需要用户决策或恢复的，一律用卡片。
4. 错误不吞输入：任何错误后表单值、草稿、已回答内容必须保留。
5. 提交中按钮禁用防重，禁用原因写在按钮下方 12px 文本，不用 tooltip。

### 9.5 12 态到 NextStepCard 的映射（S0–S12）

| 态 | 条件 | 卡片标题 | 主 CTA | 次动作 |
| --- | --- | --- | --- | --- |
| S0 | hydrate 中 | 不渲染（骨架 88/96px） | — | — |
| S1 | 无 brief 或草稿缺必填 | 先把想法变成一份定义 | 确认产品定义 | 和教练聊清楚 |
| S2 | brief 就绪 | 定义已就绪，确认后开始推演 | 确认产品定义 | — |
| S3 | 已确认/已跳过且无推演消息 | 下一步：让四位专家吵一架 | 开始推演 | — |
| S4 | 推演运行中 | 四位专家推演中 · 第 2 轮 | 推演中 62%（禁用+进度） | 查看实时产出 |
| S5 | 收敛且无审计 | 方案已收敛，进入六维压测 | 开始审计 | — |
| S6 | 审计进行中 | 审计进行中 · 已覆盖 3/6 维 | 继续回答第 3 问 | 结束并生成报告 |
| S7 | 审计收尾 | 正在生成审计报告 | 生成中 · 已用 8s（禁用） | 60s 后出现「重试生成」 |
| S8 | 审计完成且无闭环 | 审计完成，剩 3 个 gap 待闭环 | 进入闭环工作室 | 查看审计报告 |
| S9 | 闭环运行中 | 闭环第 2/3 轮 · 方案开发 | 查看本轮进展 | — |
| S10 | 待决策 | 第 2 轮评分 78，目标 85 | 继续迭代 | 交付（仅此处可交付） |
| S11 | 已交付/已停止 | 已交付，产物可导出 | 导出交付报告 | 开启新闭环 |
| S12 | 失败（428/5xx/网络） | 见 9.3 的对应文案 | 重试这一步 | — |

---

## 10. 动效与素材

### 10.1 三档时长

| 档 | 变量 | 用途 | 退出 | 示例 |
| --- | --- | --- | --- | --- |
| 状态 | `--th-dur-state` 120ms | hover / active / 选中 / 焦点 | 无退出概念 | 按钮底色、导航下划线 |
| 入场 | `--th-dur-enter` 280ms | 卡片、面板、席位、列表项 | 168ms（280×0.6） | `th-rise`、`th-panel-in` |
| 转场 | `--th-dur-scene` 560ms | 阶段切换、Loop 轮次、首屏编排总长 | 336ms（560×0.6） | 光带扫过一次 |

硬规则：只动 `transform` 与 `opacity`；动效不得用于替代状态说明（加载必须有文字或骨架）；禁 bounce/elastic/back 缓动。

### 10.2 五个动效配方

| 配方 | 触发 | 参数 | 降级（reduced-motion） |
| --- | --- | --- | --- |
| 首屏入场 | 落地页/工作台首屏 | `.hero-beat` 用 `th-rise`：`opacity 0 + translate3d(0,12px,0)` → `1`；`dur-2 ease-enter both`；子项延迟 0/60/120/180/240ms（总 520ms ≤560） | 全 0ms，仅 120ms 透明度淡入 |
| 卡片悬停 | 可点卡片 | `transform` + `background-color` 120ms；`hover: translate3d(0,-2px,0)` + `surface-hover`；`::before` 边缘光 0.6→1；不缩放不加阴影 | 无位移，仅背景洗光 120ms |
| 面板展开 | Sheet/Drawer/折叠区 | `th-panel-in`：`opacity 0 + translateY(8px)` → `none`，280ms；高度过渡 280ms `ease-state`（折叠 168ms，唯一登记例外） | 立即显示 |
| 席位入场 | 审计页专家席位条 | `th-seat-in`：`opacity 0 + translateY(10px) + scale .96` → `none`，280ms；6 席 40ms 步进（6×40+280=520ms）；随后 `sweep` 560ms 单次 | 直接显示，环常亮 |
| Loop 轮次 | 闭环页轮次切换 | 0–120ms 旧轮出（−4px）；120–400ms 新轮入（+10px）；0–560ms 顶部 1px 光带扫过一次，不循环 | 120ms 交叉淡化，无光带无位移 |

### 10.3 素材预算表（口径：1,200,000 B，全部为实测字节）

| 编号 | 素材 | 交付规格 | 体积 | 占预算 | 加载策略 | 降级 |
| --- | --- | --- | --- | --- | --- | --- |
| A1 | V1 主光视频 | 6s · 960×540 · CRF28 · 无声 | 224,814 B | 18.73% | `preload="none"`，poster 先出，异步 `play()` | 640×360 CRF30 = 97,507 B；省流仅 poster |
| A2 | V1 poster | WebP q62 960×540 | 6,606 B | 0.55% | 关键路径（`fetchpriority="high"`） | 纯色 `#0a1018` |
| A3 | V2 烟雾视频 | 5s · 540×960 · CRF32 | 176,559 B | 14.71% | IntersectionObserver 400px 预取 | 360×640 = 118,531 B；<1280 不加载 |
| A4 | V2 poster | WebP q62 540×960 | 7,062 B | 0.59% | 同帧懒加载 | 纯色占位 |
| A5 | V3 散景视频 | 6s · 960×540 · CRF32 | 160,958 B | 13.41% | 营销页第三幕懒加载 | 640×360 = 115,652 B |
| A6 | V3 poster | WebP q62 960×540 | 6,606 B | 0.55% | 懒加载 | 纯色占位 |
| A7 | V4 火星视频 | 4s · 540×960 · CRF32 | 227,973 B | 19.00% | 审计页进入即挂载 | 改 3s 或仅 poster（480×854 反而 257,595 B，不划算） |
| A8 | V4 poster | WebP q62 540×960 | 7,062 B | 0.59% | 懒加载 | 纯色占位 |
| B1 | 颗粒层（内联 SVG） | `feTurbulence` 160² | 354 B | 0.03% | 内联 CSS，0 请求 | reduced-motion 下静态 |
| B2 | 雾层（内联 SVG） | `feTurbulence` 480² | 499 B | 0.04% | 内联 CSS，0 请求 | 同 B1 |
| B3 | 划痕层（内联 SVG，默认关） | `feTurbulence` 1200×120 | 429 B | 0.04% | 默认 `display:none` | 恒关闭 |
| C1 | 中文展示字体 | Noto Serif SC 700 · 85 字子集 woff2 | 17,100 B | 1.43% | `preload` + `swap` | 系统宋体 |
| C2 | 拉丁展示字体 | Bebas Neue latin woff2 | 8,928 B | 0.74% | `preload` + `swap` | Impact |
| C3 | 拉丁正文字体 | Inter latin（next/font 产物） | 48,432 B | 4.04% | `preload`（现状已有） | 系统 UI 字体 |
| C4 | 中文正文字体 | 系统栈 | 0 B | 0.00% | — | — |
| 合计 | A1–C4 | — | 893,382 B | 74.45% | 余量 306,618 B | — |

首屏关键路径（`/` 3s 内必须可用）单独核算：`poster 6,606 + 颗粒 354 + 中文字体 17,100 + 拉丁展示 8,928 + Inter 48,432 = 81,420 B`；加异步视频 224,814 B 后为 306,234 B（25.5% 预算）。KPI-5 的 900KB 线（921,600 B）由合计 893,382 B 直接满足，余量 28,218 B。

三类合计：视频 790,304 B（65.9%）、字体 74,460 B（6.2%）、纹理 1,282 B（0.1%）。

### 10.4 reduced-motion 强制分支（8 条，不可选做）

| # | 元素 | 常态 | reduce 分支 |
| --- | --- | --- | --- |
| 1 | 首屏入场 | 4 拍 280ms + 60 stagger | 全 0ms，仅 120ms 透明度 |
| 2 | 卡片 hover | `translateY(-2px)` | 无位移，仅背景洗光 |
| 3 | 面板展开 | 280ms + 高度过渡 | 立即显示 |
| 4 | 席位入场 | 6×40 stagger + 环亮 | 直接显示，环常亮 |
| 5 | Loop 轮次 | 120 出 + 560 光带 + 280 入 | 120ms 交叉淡化 |
| 6 | 环境呼吸 | 6s 循环 | 全静止 |
| 7 | spinner | 旋转 | 静态骨架 + 文案 |
| 8 | 滚动 | `smooth` | `auto` |

同时必须实现 `prefers-reduced-transparency`（关 `mix-blend-mode`、颗粒降到 0.03、玻璃改 96% 实底）、`prefers-contrast: more`（颗粒关闭、视频 opacity 再降 30%、正文 ≥7:1）、`navigator.connection.saveData`（所有视频不加载）、`offline`（强制 poster）。`app/globals.css:330` 已有全局 1ms 降级，保留并按上表补全。

### 10.5 视频落位与叠层参数

| 视频 | 页面 | 位置与尺寸 | 交付字节 | 叠层 | 硬约束 |
| --- | --- | --- | --- | --- | --- |
| V1 主光 | `/` | 首屏上半 `top:0; height:min(720px,72dvh)`，`z-index:-1` | 224,814 B | `opacity .42` + `mix-blend-mode:screen` + 两层暗化（180° 渐变 + 135° 光池） | 不延伸到正文列以下；`aria-hidden` |
| V2 烟雾 | `/session/[id]` | 右栏 `w-[min(360px,28vw)] h-[60dvh]`，仅 `xl` 断点 | 176,559 B | `opacity .30` + screen + 上下 `mask-image` 淡出 + 55% 暗罩 | 不遮气泡；<1280 不加载 |
| V3 散景 | `/product` | 第三幕右半屏 `sticky top:0` | 160,958 B | `opacity .28` + screen + `blur(.4px) saturate(.9)` + 左→右暗化 | 懒加载，进前 400px 才挂载 |
| V4 火星 | `/audit` | 左侧风险水位 `h-[44dvh]` | 227,973 B | `opacity .22` + screen + 底部暖色微光 | 文字层 `isolation:isolate`；不进阅读列 |
| V5 白雾 | `/loop` 仅 poster | ≤18vh 分隔雾带 | 0 B（静态帧） | screen + `opacity .12` + 上下各淡出 40% | loop 页 0 视频；抽帧偏亮，不能整屏 |

全部 `<video>` 必须 `muted`、`playsInline`、`loop`、`poster`、`aria-hidden="true"`、`pointer-events:none`，且 `play()` 失败时静默停在 poster。

### 10.6 字体与许可

| 项 | 结论 | 依据 |
| --- | --- | --- |
| 中文字体 | 不加载正文 webfont，中文正文用系统栈（0 B）；展示层只加载 Noto Serif SC 700 的 85 字子集 17,100 B | 全量 TTF 10,540,616 B（30,796 字形），不可上首屏 |
| 展示字体许可 | Noto Serif SC 为 SIL OFL 1.1，可商用、可子集、可自托管；保留 LICENSE，子集若含 Reserved Font Name 须改名 | 03 §4 |
| 现有 Inter | 删除 `app/globals.css:22-28` 只含 `local()` 的 `@font-face` 死代码；`next/font/google` 已把 Inter 自托管到 `/_next/static/media/*.woff2` | 03 §4.6 |
| preload | 恰好 3 个 `rel=preload as=font`（Inter + 中文展示 + 拉丁展示）；不手工重复写 preload | 03 §4.7 |
| 禁用 | 运行时请求 Google Fonts；展示字体用于用户生成内容；同页混用两套展示字体 | L-05、R-03 |

---

## 11. 文案

### 11.1 八条规范

| # | 规则 | 判据（可机检部分） | 反例（现状） | 来源 |
| --- | --- | --- | --- | --- |
| 1 | 按钮 = 动词 + 对象，≤8 字 | 按钮文本字数 ≤8 且首字为动词 | 「确定」「知道了」「进入 Loop 工作室」 | `UX-166` [S12] |
| 2 | 标签与字段 = 名词，≤6 字 | 标签字数 ≤6，不含自造词 | 「思路梳理」「生效参数」「闭环范围」 | `UX-162` |
| 3 | 状态 = 两到四字，一种时态 | 状态徽标字数 2–4，不与「已××+正在×××」叠加 | 「审计已失败」「正在进行中」 | `UX-163` |
| 4 | 单屏解释性文字 ≤2 句、≤60 字 | 段内句号数 ≤2，字数 ≤60 | 40 字长句写「需要复核：简报必填字段已修订或复核人提出反对……」 | `UX-161` |
| 5 | 全站零问句 | 用户可见文案中全角问号的计数 = 0 | 5 处 `window.confirm` 疑问句 + 1 处疑问式标题 | `UX-164` |
| 6 | 一条文案只说一件事 | 副标题不复述主标题，按钮不复述提示条 | 空态同时给出「补想法」与「专家会发言」两件事 | `UX-160` |
| 7 | 实现细节不出界面 | 界面文本不含 `retry_run`、`argv`、`子 Run`、SMTP、哈希校验等 | 闭环页出现「子 Run」「argv」 | `UX-165` |
| 8 | 中英混排只留三处 | 英文眉标只剩品牌、模型 API 技术名词、页脚版权 | 8 处全大写英文小标题（Decision Room 一类） | `UX-167` |

### 11.2 226 条替换表的使用方式

`specs/04-copy-rewrite.md` 第二部分是逐条对照表，按页面分 9 组：A 落地页 27 条、B 产品介绍 24 条、C 登录 21 条、D 模型配置 18 条、E 工作台 11 条、F 审计 33 条、G 闭环 36 条、H 团队/权限/导航 24 条、I 空态/错误/确认框 32 条，合计 226 条。替换规则：

1. 按「文件:行号」定位，不按文本搜索替换（同文案在多处出现会误伤）。
2. 一条替换必须同一次提交内完成，并在 PR 里贴 `git diff --stat`。
3. 替换后跑 `A-07`（焦点/键盘）与 `A-10`（错误面），确认没有因为文案变短导致按钮过窄、或错误卡缺要素。
4. 替换完成的判据是 `grep` 计数：旧串命中数 = 0。

### 11.3 五个示例（新文案基线）

| 位置 | 示例 | 为什么合格 |
| --- | --- | --- |
| 落地页主标题 | 决策先过审，再上线。 | 8 字，任何档位不换行；动词开头；两个动作构成因果；无否定对比；与 CTA「开始推演」同节奏 |
| 主 CTA | 开始推演 | 动词 + 对象，4 字；不用「启动/创建/添加」 |
| 空态 | 还差 3 项：目标用户、使用场景、核心问题。 | 说清差什么 + 可数 + 指向下一步 |
| 错误 | 模型服务暂时没有响应。你的输入已保存为草稿，这一轮没有产生费用，可以直接重试。 | 人话 + 数据安全 + 恢复动作；无 HTTP 术语 |
| 状态徽标 | 失败 / 进行中 / 已完成 / 已取消 | 两到四字，一种时态，不带主语 |

### 11.4 零问句的改法（5 处确认框 + 1 处疑问式标题）

统一改法：陈述后果 + 两个并列动词按钮。

| 现状位置 | 改法 |
| --- | --- |
| `HistoryDrawer.tsx:47` 删除会话确认 | 文案「删除后不可恢复。」+ 按钮「删除 / 保留」 |
| `loop/page.tsx:383` 停止闭环确认 | 文案「停止后本轮产物保留，可再次启动。」+ 按钮「停止 / 继续」 |
| `NavButtons.tsx:28` 退出登录确认 | 文案「退出后需重新登录，草稿与服务端内容不受影响。」+ 按钮「退出 / 留下」 |
| `LlmConfigForm.tsx:127` 覆盖配置确认 | 文案「保存后覆盖原配置。」+ 按钮「覆盖 / 取消」 |
| `LoopBars.tsx:117` 输入占位 | 改名词短语，如「本轮补充说明」 |
| `settings/llm/page.tsx:36` 疑问式标题 | 改陈述式「获取 Key 的位置」 |

全部替换后，用户可见字符串中的全角问号计数必须为 0（检测命令：`grep -c "$(printf '\uFF1F')" frontend/app frontend/components`；注释与文档不计）。

### 11.5 术语唯一叫法（六条高频冲突）

| 概念 | 唯一叫法 | 禁止 | 冲突点位 |
| --- | --- | --- | --- |
| 一次讨论单元 | 会话 | 对话、群聊、聊天机器人 | `NavButtons.tsx:58`、`ChatPanel.tsx:134` |
| 会话主界面 | 工作台 | 决策空间、作战室、Decision Room | `app/page.tsx` 一带、`product/page.tsx` 一带 |
| 六维质询流程 | 审计 | 评审、面试、压力测试 | `Header.tsx:18`、`product/page.tsx` 一带 |
| 五阶段流程 | 闭环 | Loop、循环、迭代闭环 | `session/[id]/page.tsx:223`、`loop/page.tsx:433`、`audit/page.tsx:523` |
| 参与推演的 AI | 专家 + 具体名（CTO / 产品设计 / 商业运营 / 目标用户） | 多角色、技术负责人、设计师、运营负责人 | `MessageList.tsx:31` 一带 |
| 模型接入 | 模型 API | 模型配置、模型密钥、模型设置 | `NavButtons.tsx:88`、`LlmConfigGate.tsx:123` |

统一词表（作为 i18n 键的 zh-CN 值）：会话 · 工作台 · 画布 · 推演 · 澄清 · 讨论 · 审计 · 审计官 · 教练 · 专家 · 闭环 · 闭环工作室 · 阶段 · 轮次 · 交付 · 停止 · 成员组 · 权限 · 模型 API · 商业可行 · 暂无 + 名词 · 失败 / 进行中 / 已完成 / 已取消。

---

## 12. 信息架构与路由

### 12.1 3+1 导航

| 槽位 | 内容 | 类型 | 计数规则 |
| --- | --- | --- | --- |
| 1 | 推演台（最近会话 / 会话库） | 目的地 | 一屏可见且可点才算 |
| 2 | 会话库 | 目的地 | 同上 |
| 3 | 新建推演 | 一级动作（primary） | 全站唯一主 CTA 之一 |
| +1 | 更多（AccountMenu：模型 API / 成员组 / 权限 / 额度明细 / 运维健康（仅管理员）/ 退出） | 菜单 | 不计入 3，但必须一屏可点 |

二级导航：SessionTabs（画布 / 对话 / 专家审计 / 闭环）不占导航名额；面包屑固定三级「会话库 / 会话标题 / 视图名」。

chrome 高度预算：Header 52 + SessionTabs 44 + StageBar 36 = 132px；1440×900 下内容首行 y ≈ 140；主内容宽 = `min(1240, 100vw − 64) − 320 − 24`，1440 时约 856px。移动：Header 48 + Tabs 44 横滚 + StageBar 32（折叠为当前段，点开展开抽屉）。

导航可达性：当前项同时具备 `aria-current` 与 2px 下划线；禁用项（如 clarifying 阶段的「专家审计」）必须内联写明原因「确认产品定义后开放」，禁止只给 `title`。

### 12.2 五段舞台条与阶段×页面矩阵

五段：澄清 → 推演 → 审计 → 闭环 → 交付。同一时刻只有一段 `aria-current="step"`；未来段不可跳转，点击给出原因；已完成段只读回看。

| 阶段 | 画布 | 对话 | 审计 | 闭环 |
| --- | --- | --- | --- | --- |
| 澄清 | 主现场 | 可访问 | 不可用（先确认定义） | 不可用 |
| 推演 | 主现场 | 主现场 | 只读上一轮 | 不可用（先完成审计） |
| 审计 | 可访问 | 可访问 | 主现场（当前问题 + 六维） | 受限（audit_completed 后开放） |
| 闭环 | 可访问 | 可访问 | 报告 | 主现场（时间线 + 泳道） |
| 交付 | 可访问 | 可访问 | 报告 | 主现场（产物与导出） |

切会话默认落到该阶段的主现场；用户手动切换后按会话记住选择（per-session view memory）；阶段推进不强制跳转，只通过 StageBar 与 NextStepCard 提示。

### 12.3 跳转矩阵

| 从 | 到 | 触发 | 备注 |
| --- | --- | --- | --- |
| 任意页 | `/login?next=<完整路径>` | 401 或未登录点动作 | `next` 含 `?view=` 查询串 |
| `/login` | 原路径 | 登录成功 | 不落首页 |
| `/` | `/product` | 点「产品全景」 | 公开页 |
| 任意应用页 | `/?new=1` | 点「新建推演」 | 自动聚焦输入框 |
| 工作台 | `/session/[id]/audit` | NextStepCard 主 CTA 或 SessionTabs | 需 `canStartAuditPhase` |
| 审计 | `/session/[id]/loop` | 审计完成后的 S8 主 CTA | 需 `audit_completed` |
| 闭环 | 导出 | S11 主 CTA | 失败时复制 Markdown 兜底 |
| `/session/[id]/interview` | `/session/[id]/audit` | 308 永久重定向 | 孤儿路由，全仓无入链 |

### 12.4 `/` 三态解耦的落地判据

判据三条，全部可脚本断言：

1. 三态渲染互斥：`document.body.dataset.surface ∈ {landing, onboarding, apphome}`，三选一。
2. 未登录态不发业务请求：Network 中 `/api/sessions`、`/api/llm-config` 命中 0。
3. 已配模型态从工作台点「新建」不再回到营销段落：`location.pathname === "/"` 且 `dataset.surface === "apphome"`。

### 12.5 审计与闭环并入会话壳（保留重定向兼容）

| 项 | 处理 |
| --- | --- |
| 路由 | `/session/[id]`、`/session/[id]/audit`、`/session/[id]/loop` 三个 URL 全部保留（外部已有链接与工单引用） |
| 渲染 | 三页共用 `CompositionShell`（Header + 面包屑 + SessionTabs + StageRail + 内容），不再各自建 header |
| 旧路径 | `/session/[id]/interview` 删除并 308 到 `/audit`；`#start` 锚点保留；`?view=` 参数继续可用 |
| 兼容期 | 一个版本内保留三 URL；下一版本再评估是否合并为单一 URL + 视图参数（需登记 `R-08`） |
| 数据 | 零改动：只改渲染层，不改任何请求路径 |

### 12.6 断点与容器

| 断点 | 范围 | 布局 | 导航形态 |
| --- | --- | --- | --- |
| 移动 | <640 | 单列；StageBar 折叠；SessionTabs 横滚 | 汉堡抽屉（CMP-05） |
| 平板 | 640–1023 | 单列 + 右侧可折叠面板 | 一级导航 hidden，收缩进抽屉 |
| 桌面 | ≥1024 | 主栏 + 320 右栏（工作台）/ 220 目录（审计） | 一级导航完整显示 |

容器宽度：stage-max 1200、measure 720、rail-chat 440（<1280）/480（≥1280）。所有容器 `min-w-0` + `truncate`，防二次溢出。

---

## 13. 分批实施 W0–W6

分批原则：先让所有页面可达（W0），再让导航与「下一步」唯一（W1），然后立字号与 token 地板（W2），材质（W3），动效（W4），素材（W5），最后做现场感重排与收口（W6）。W6 之所以包含文案与验收：文案必须在布局定稿后一次性替换，否则每改一次布局就要重改一次文案。

### 13.0 批次总表

| 批 | 主题 | 任务 | 人日 | 可并行 | 强依赖 |
| --- | --- | --- | --- | --- | --- |
| W0 | 路由与门禁 | T-01…T-09 | 3–4 | T-05/T-06/T-07/T-08 可并行 | T-01 必须先合 |
| W1 | 导航与下一步卡片 | T-12…T-20 | 4–5 | T-14/T-15/T-17 可并行 | T-12 必须先合；依赖 W2 的 T-21 |
| W2 | Token 与字号地板 | T-21…T-28 | 4–5 | T-22/T-23/T-24/T-25/T-26 按文件分区并行 | T-21 必须先合 |
| W3 | 材质与构图 | T-29、T-30、T-33 | 2 | T-33 可并行 | W2 完成 |
| W4 | 三档动效 | T-34、T-35 | 2 | 可并行 | W2、W3 完成（D-03） |
| W5 | 素材层 | T-36、T-37 | 2 | 可并行 | W3、W4 完成 |
| W6 | 审计/闭环重排与收口 | T-09、T-10、T-11、T-31、T-32、T-38、T-39、T-40 | 6–8 | T-31/T-32 可并行；T-38 最后 | W1…W5 全部完成 |

合计 23–29 人日（与 `specs/05` 估算表 11–15 人日的差异，来自本任务书把可达性、素材、验收脚本单列；如排期紧张，W3 的材质微调可顺延）。

### 13.1 W0 路由与门禁

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-01 | 新建 `frontend/lib/routeAccess.ts`，导出 `PUBLIC_ROUTES`、`LLM_FREE_ROUTES`、`isPublic`、`isLlmFree`，附单测 | 常量只有一处定义；单测 6 条全绿 | `npx tsx --test frontend/tests/routeAccess.test.ts` | 删除文件，恢复两处内联常量 |
| T-02 | `AuthGate.tsx:10`、`:23`、`:26` 改读 `isPublic`；`/` 与 `/ops` 入公开集 | 未登录访问 `/`、`/product`、`/login`、`/ops` 不跳登录 | `A-11` 用例 | 单文件回滚 |
| T-03 | `llmConfig.ts:69`、`:88` 改读 `isLlmFree`；`/` 与 `/ops` 返回 `bypass`；`/settings/*` 前缀放行 | 未配模型访问 `/` 不被整页替换 | `A-11` | 单文件回滚 |
| T-04 | `app/page.tsx` 拆 `LandingHero` / `ModelOnboarding` / `AppHome`，写 `data-surface` | 三态互斥且各有唯一主 CTA | `A-04`、`A-11` | 保留旧页为 `page.legacy.tsx` 一周 |
| T-05 | 营销段落整体迁 `/product`，`/` 只留 hero 摘要 | `/product` 内容完整，`/` 不再出现五步流程 | 目视 + `A-05` | 迁出前不合并 W0 |
| T-06 | `NavButtons.tsx:31`、`HistoryDrawer.tsx:166` 一带改 `push("/?new=1")` | 新建后输入框自动聚焦 | `document.activeElement.dataset.testid === "new-session-input"` | 单行回滚 |
| T-07 | `llmConfig` 加 `getLlmConfigCached(30s)` + inflight 单飞；Gate 只在 `view === null` 全屏；`QuotaBadge` 延迟到 `matchMedia` 命中；合并 `AppBootSplash` | 首进业务页全屏骨架 ≤1 次 | MutationObserver 计数脚本 | 缓存 ttl 设 0 即等价旧行为 |
| T-08 | `/ops` 入公开集 + 页内管理员校验；AccountMenu 增管理员项 | 管理员可达、普通用户得到 403 说明 | `A-11` 变体 | 下线菜单项 |
| T-09 | 三态 e2e：三份 `storageState` + 断言脚本 | 3 态 × 2 视口 = 6 张截图与断言全绿 | `npx playwright test tests/home-three-states.spec.ts` | 删除用例 |

写作用域：`frontend/lib/routeAccess.ts`、`frontend/lib/llmConfig.ts`、`frontend/components/auth/AuthGate.tsx`、`frontend/components/llm/LlmConfigGate.tsx`、`frontend/app/page.tsx`、`frontend/app/product/page.tsx`、`frontend/components/NavButtons.tsx`、`frontend/components/HistoryDrawer.tsx`、`frontend/app/ops/page.tsx`、`frontend/tests/`。

### 13.2 W1 导航与下一步卡片

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-12 | 新建 `frontend/lib/phaseModel.ts`：`Phase` 四值 + `PHASE_META`（label/short/tone/next）+ `usePhase()`；替换 `Header.tsx:8`、`:15`、`lib/access.ts:74`、`MessageList.tsx:14` 四处映射 | 全站标签只有一处定义；单测断言 4 阶段的 label 与允许动作 | `npx tsx --test frontend/tests/phaseModel.test.ts` | 保留旧映射为 `@deprecated` 导出，一版后删 |
| T-13 | 新建 `AppShell` + `TopBar`（3 variant）+ `PrimaryNav`（3+1） | 全站只剩 3 种壳；`--header-h` 单值 56px | `A-09` | 新旧壳并存，按 feature flag 切换 |
| T-14 | 新建 `AccountMenu`：模型 API / 成员组 / 权限 / 额度明细 / 运维健康（管理员）/ 退出 | 顶栏可点区 ≤3；菜单项键盘可达且 `Esc` 关闭归还焦点 | `A-07` | 菜单项回退为原 7 钮（仅回退壳，不回退 `/` 三态） |
| T-15 | 新建 `MobileNavMenu`（抽屉 280–360px，`aria-expanded`、`aria-controls`）；`Header.tsx:30` 加 `min-w-0`、右区 `flex-wrap`、兜底 `overflow-x-auto` | 390 视口 `scrollWidth === 390`；抽屉每项 ≥48px | `A-03`、`A-12` | 保留 `overflow-x-auto` 兜底，先上兜底再上抽屉 |
| T-16 | 新建 `frontend/lib/nextActions.ts`（`pickNextActions` 返回 ≤1 主 + ≤1 次）+ `NextActionBar` 组件 | 12 态映射表全绿；每屏主 CTA = 1 | `A-04` | 旧三条提示条组件保留，按 flag 切回 |
| T-17 | 共享入口降级为 Header 44px 图标（`aria-label="共享这个会话"`），复用 `SharePanel` | 共享功能仍可达；首屏不再有共享提示条 | 目视 + `A-04` | 图标可临时改回文字入口 |
| T-18 | 新建 `SubPageHeader`（52px，含返回与面包屑）；删除 `/interview` 路由并 308 重定向；补子页 `loading.tsx` | 审计/闭环页有面包屑三级；`/interview` 返回 308 | `curl -I http://127.0.0.1:3001/session/x/interview` 见 308 | 路由删除单独一次提交，可 revert |
| T-19 | 新建 `SessionTabs`（4 项，`aria-current="page"`）+ per-session view memory（`sessionStorage` 键 `view:<id>`） | 任意时刻 `[aria-current="page"]` 恰 1 个；切换后刷新仍停在原视图 | `A-09` | 去掉 memory，回退为默认主现场 |
| T-20 | 新建 `StageBar`（5 段，`aria-current="step"` 恰 1，未来段禁用 + 原因文本） | 5 段可见；未来段点击无跳转且出现原因 | `A-09` | 组件可退化为纯文本阶段标签 |

写作用域：`frontend/components/shell/*`（新建）、`frontend/components/nav/*`（新建）、`frontend/lib/phaseModel.ts`、`frontend/lib/nextActions.ts`、`frontend/components/Header.tsx`、`frontend/components/NavButtons.tsx`、`frontend/app/session/[id]/page.tsx`、`frontend/lib/access.ts`、`frontend/components/chat/MessageList.tsx`。

### 13.3 W2 Token 与字号地板

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-21 | 新建 `frontend/styles/tokens.css`（三层变量）+ `tailwind.config.ts` 映射语义色与字号；旧 6 变量保留 alias | 组件层无十六进制；Tailwind 只暴露语义层 | `grep -rn "#[0-9a-fA-F]\{6\}" frontend/components` 命中 0（白名单除外） | 保留旧变量，tokens 以追加方式引入 |
| T-22 | 清 308 处 `<12px`（123 + 185）：升到 label-3 12px / label-2 13px；正文 14px → body-2 15px | 全站 `<12px` = 0；字号种类 ≤5/屏 | `A-01` | 按文件粒度回滚，先改 10 个最密文件 |
| T-23 | 257 处硬编码语义色换 `--th-signal-*` 与 `--th-role-*` | 组件层无 `text-{color}-{shade}` | `A-02` | 语义类先并存，一版后删旧色 |
| T-24 | 每个 `page.tsx` 补 `<main id="main-content" tabIndex={-1}>`；skip link 生效 | 6 个缺失页全部补齐 | `A-07` | 单文件回滚 |
| T-25 | `globals.css` 加 `:focus-visible` 基座（2px `light-2` + 2px offset）；移除按钮上的 `focus:outline-none` | 键盘聚焦处处可见环 | `A-02`、`A-07` | 基座规则可单独注释掉 |
| T-26 | 新建 `components/ui/Button.tsx`（3 尺寸 7 态）+ 替换 10 处触控不足 | 触控目标全部 ≥44 | `A-12` | 组件保留，调用点逐个回退 |
| T-27 | `h-screen` → `h-dvh`；右栏 `md:w-[440px]` → `md:w-[clamp(360px,32vw,520px)]`；补 `safe-area` | 390 纵向不裁切；右栏随视口 | `A-03` | CSS 级回滚 |
| T-28 | 新建 `PageShell` / `EmptyState` / `Skeleton` / `ErrorState` 四件套（空态四要素、骨架形状一致） | 四态互斥且各有断言 | `A-02` | 旧空态组件保留 |

写作用域：`frontend/styles/`（新建）、`frontend/tailwind.config.ts`、`frontend/app/globals.css`、`frontend/components/ui/`（新建）、`frontend/components/common/`（新建）、全部 `page.tsx`。

### 13.4 W3 材质与构图

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-29 | CMP-03 卡片去实边框（底 `ink-3` + `elev-2`）；可交互容器保留 `hairline-strong`；面板分区改 135° 边缘光 | 卡片零 `border`；相邻面 ΔL* ≥2 | 目视 + CIELAB 脚本 | `border` 一行即可临时恢复 |
| T-30 | 光池（每屏 1 个 135° 径向）、边缘光、颗粒层（tile 160 / 3.5% / 静态 / ≤3 处） | 同屏光池 1 个；颗粒不覆盖正文列 | `A-05` | 颗粒层可整体 `display:none` |
| T-33 | 删 `.bg-dots`（`globals.css:62` 起，全仓零引用）；首屏移出 `.bg-grid`/`.bg-dots`；段落分隔改 `film-rule` | 死类 0；首屏不出现三重纹理 | `A-05` | 单文件回滚 |

### 13.5 W4 三档动效

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-34 | 动效 token（1.1 表）+ 5 配方（10.2 表）+ `reduced-motion` 8 条分支 | 时长去重只出现 80/120/280/560/0；reduce 下无视频播放 | `A-12` | 配方逐个开关，token 保留 |
| T-35 | 13 处 `transition-all` 改属性白名单；36 处加载态归位（只留 spinner，pulse/bounce 改骨架或环境光） | `transition-all` 0 处；加载态文案唯一 | `A-05` | 单文件回滚 |

### 13.6 W5 素材层

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-36 | 四段视频重编与落位（10.5 表），全部 `muted`/`playsInline`/`loop`/`poster`/`aria-hidden` | 一页一段；loop 与 login 0 视频 | 03 §7 的 8 条清单 | 删 `public/stage/*`，组件回退纯渐变 |
| T-37 | poster 与 LCP 保护（`preload="none"`、异步 `play()`、`play().catch`）；字体：删 `globals.css:22-28` 死 `@font-face`、Noto Serif SC 700 85 字子集 17,100 B、3 个 preload；预算门禁 | LCP <2.5s；媒体合计 ≤1,200,000 B；第三方字体请求 0 | `du -cb frontend/public/stage/*.mp4 frontend/public/fonts/*.woff2 | tail -1` | 只保留 poster 模式即可回退 |

### 13.7 W6 审计/闭环现场感重排与收口

| 任务 | 改动点 | DoD | 验收命令 | 回滚 |
| --- | --- | --- | --- | --- |
| T-31 | 审计页四区（席位条 64/40 + 六维 320 + 问答流 ≥820 + 控制元信息）；`max-w-3xl` → `max-w-6xl` 两栏；接 CMP-08/09 | 1440 下内容宽 1080–1200；不滚动可见「第 N/6 问 + 覆盖 3/6 + 提交」 | `A-09` | 回退单列布局，组件保留 |
| T-32 | 闭环页三区（时间线 + 5 泳道 + 产物卡）；删重复刷新；`min-h-screen` → `min-h-dvh` | 首屏三区可见；刷新按钮 1 个；空白 <20% | `A-09` | 回退纵向列表 |
| T-10 | 新建 `lib/errorText.ts`（`LEAK_PATTERNS`、`toUserError`）+ `components/common/ErrorSummary.tsx`（标题/安全说明/恢复动作/折叠详情/复制诊断 ID）；`AuditViews.tsx:443-446` 改用它 | 错误四要素齐全；详情区仅四类字段 | `A-10` | 旧红字保留为 `ErrorLegacy`，一版后删 |
| T-11 | 技术串泄漏门禁（CI grep 清单）；`/ops` 保留完整原始信息并标「仅管理员」 | 页面文本技术串命中 0；`/ops` 可看原始 | `A-10` | 门禁脚本可先 warning |
| T-38 | 226 条文案替换 + 术语统一 + 零问句（11.2–11.5） | 旧串 grep 命中 0；全角问号计数 0 | `grep -c "$(printf '\uFF1F')"` 用户可见串 = 0 | 按组回滚（A–I 九组） |
| T-39 | 12 态卡片文案与错误文案基线（9.5、9.3）落地到代码常量 | 12 态文案可从常量表反查 | 单测遍历 12 态 | 常量表回滚 |
| T-40 | `A-01…A-12` 全部脚本化 + CI 门禁（字号、触控、泄漏、预算、`transition-all`、`transition` 时长） | 12 条验收可一条命令跑完 | `npx playwright test` | 门禁先以报告模式接入 |

### 13.8 依赖图（文字版）

```
T-01 → T-02 → T-03 → T-04 → T-05 → T-06
        ↘ T-07 → T-08 → T-09
T-21 → T-22/T-23/T-24/T-25/T-26/T-27/T-28
T-12 → T-13 → T-14/T-15 → T-16 → T-17 → T-19/T-20 → T-18
T-21 → T-29 → T-30 → T-34 → T-36 → T-37
T-33 与 W2 并行（只依赖 T-21）
T-10/T-11 → T-31/T-32 → T-38 → T-39 → T-40
```

并行边界：同一文件同一时间只允许一个任务写（写作用域已在 13.1–13.7 列出）；跨文件任务可并，跨批任务不可并（后一批的 DoD 依赖前一批的产物）。

---

## 14. 验收 A-01…A-12

统一前置：`cd frontend && node node_modules/next/dist/bin/next build` 后 `next start -p 3001`；后端 8001（命令见附录 16.2）。截图基线目录 `design-audit/baselines/2026-12-03/<viewport>/<route>.png`，视口固定 `1440x900`、`390x844`、`1280x800`、`768x1024` 四档。axe 通过 `@axe-core/playwright` 注入，Lighthouse 用 `lighthouse --only-categories=performance --form-factor=mobile`。

### A-01 字号地板

| 项 | 内容 |
| --- | --- |
| 断言 | 渲染态所有文本节点 `computedStyle.fontSize ≥ 12px`；中文正文 ≥15px |
| 命令 | `node scripts/check-font-floor.mjs`（遍历 9 个路由 × 4 视口，走 `document.createTreeWalker` 取文本节点） |
| DOM 断言 | `[...document.querySelectorAll('*')].filter(el => el.textContent.trim() && parseFloat(getComputedStyle(el).fontSize) < 12)` 长度为 0；且不含 `sr-only` 与 `aria-hidden="true"` 子树 |
| 补充 | `grep -rn "text-\[1[01]px\]" frontend/app frontend/components` 命中 0；`grep -o "fontSize" frontend/tailwind.config.ts` 中最小档 = 12 |
| 失败判定 | 任一文本节点 <12px，或正文类节点 <15px |
| 基线 | `baselines/2026-12-03/1440x900/session-audit.png` |

### A-02 axe 与对比度

| 项 | 内容 |
| --- | --- |
| 断言 | 12 个路由（含三态 `/`）axe `critical` + `serious` = 0；`color-contrast` = 0 |
| 命令 | `npx playwright test tests/a11y.spec.ts`，内部 `new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze()` |
| 重点规则 ID | `color-contrast`（现存 `text-zinc-500` 4.13:1、`text-zinc-600` 2.93:1 必须归零）、`aria-required-attr`、`aria-valid-attr-value`、`aria-allowed-attr`、`button-name`、`link-name`、`label`、`select-name`、`html-has-lang`、`document-title`、`duplicate-id-aria`、`landmark-one-main`、`page-has-heading-one` |
| 阈值 | 对比度：正文 ≥4.5:1，大字（≥18.66px 或 ≥14px 粗体）≥3:1，非文本控件边界 ≥3:1 |
| 失败判定 | 任一 critical/serious 命中即失败，不允许 `disableRules` |
| 基线 | `baselines/2026-12-03/axe/{route}.json`（每次对比命中项集合差） |

### A-03 横向溢出

| 项 | 内容 |
| --- | --- |
| 断言 | 四档视口下 `document.documentElement.scrollWidth ≤ window.innerWidth`；390 下 TopBar 可见可点元素 ≤3 |
| 命令 | `npx playwright test tests/overflow.spec.ts` |
| DOM 断言 | `document.documentElement.scrollWidth === window.innerWidth`；并找出 `getBoundingClientRect().right > innerWidth + 1` 的元素应为空数组 |
| 覆盖路由 | `/`、`/login`、`/product`、`/session/[id]`、`/session/[id]/audit`、`/session/[id]/loop`、`/settings/llm`、`/settings/team`、`/settings/access`、`/ops` |
| 失败判定 | 任一视口溢出 ≥1px；或 390 下顶栏出现横向滚动容器 |
| 基线 | `baselines/2026-12-03/390x844/*.png` |

### A-04 唯一主 CTA

| 项 | 内容 |
| --- | --- |
| 断言 | 每个页面（含 12 态）恰好 1 个 primary 按钮；每屏（首屏视口内）主 CTA ≤1 |
| 命令 | `npx playwright test tests/cta.spec.ts` |
| DOM 断言 | `document.querySelectorAll('[data-variant="primary"]').length === 1`；折叠区、Sheet 内按钮不计入但必须无 `data-variant="primary"` |
| 三态补充 | 三态的 primary 文本分别为「登录开始」「配置模型」「新建推演」 |
| 失败判定 | 0 个或 ≥2 个 primary；或主 CTA 文案与 9.5 表不一致 |
| 基线 | `baselines/2026-12-03/1440x900/{route}-state{0,1,2}.png` |

### A-05 首屏媒体与 LCP

| 项 | 内容 |
| --- | --- |
| 断言 | 首屏三类资源合计 ≤1,200,000 B；首屏前 5 项 ≤350,000 B；LCP <2,500ms（移动模拟，Slow 4G） |
| 命令 | `du -cb frontend/public/stage/*.mp4 frontend/public/fonts/*.woff2 \| tail -1`；`npx lighthouse http://127.0.0.1:3001 --form-factor=mobile --throttling-method=simulate --only-categories=performance --output=json` |
| DOM/性能断言 | LCP 元素 tagName 为 `IMG`/`H1`/`SECTION`，不得为 `VIDEO`；`performance.getEntriesByType('largest-contentful-paint')` 最大项 <2500 |
| 阈值 | LCP <2.5s；CLS <0.1；TBT <300ms；首屏视频 `preload="none"` |
| 失败判定 | LCP ≥2.5s、或 LCP 元素为 video、或媒体合计 >1,200,000 B |
| 基线 | `baselines/2026-12-03/lh/{route}.report.json` |

### A-06 唯一 H1

| 项 | 内容 |
| --- | --- |
| 断言 | 每个路由恰 1 个 `h1`；列表页与详情页都有；`h1` 不与 display-2 同级共存 |
| 命令 | `npx playwright test tests/heading.spec.ts` |
| DOM 断言 | `document.querySelectorAll('h1').length === 1`；标题层级无跳级（h1 → h3 视为失败） |
| 覆盖 | 10 个路由 + 三态 `/` |
| 失败判定 | h1 数量 ≠1，或出现层级跳级 |
| 基线 | 同 A-02 的 axe `page-has-heading-one` 结果 |

### A-07 键盘与焦点

| 项 | 内容 |
| --- | --- |
| 断言 | Tab 顺序覆盖全部主操作；首 Tab 是 skip link 且可见；`#main-content` 可聚焦；无键盘陷阱；Esc 关闭抽屉并归还焦点 |
| 命令 | `npx playwright test tests/keyboard.spec.ts`（`page.keyboard.press('Tab')` 逐次记录 `document.activeElement`） |
| DOM 断言 | 第 1 次 Tab 后 `activeElement.textContent === "跳到主要内容"` 且可见；第 2 次 Tab 后焦点在导航区；`document.activeElement.id === 'main-content'` 在点击 skip link 后成立；每个交互元素 `:focus-visible` 有 2px 可见轮廓 |
| 失败判定 | 首 Tab 不是 skip link；任一主 CTA 无法 Tab 到达；焦点丢失（`activeElement === body`）出现在主流程中 |
| 基线 | `baselines/2026-12-03/focus/{route}-tab{n}.png` |

### A-08 表单可访问性与可访问名

| 项 | 内容 |
| --- | --- |
| 断言 | 所有图标按钮有 `aria-label`；所有表单控件有关联 label；必填项有 `aria-required` + 可见标记；错误摘要按 `UX-142` 实现并聚焦到第一个错误字段 |
| 命令 | `npx playwright test tests/forms.spec.ts`；axe 规则 `label`、`aria-required-attr`、`aria-input-field-name`、`form-field-multiple-labels` |
| DOM 断言 | 提交空表单后：`[role="alert"]` 或错误摘要存在且含字段名；`document.activeElement === 第一个错误字段`；`input[aria-invalid="true"]` 数量 ≥1 |
| 覆盖 | `/login`、`/settings/llm`、`/settings/team`、`/settings/access`、审计回答框、新建会话输入框 |
| 失败判定 | 图标按钮无可访问名 ≥1；错误摘要缺失或不聚焦 |
| 基线 | `baselines/2026-12-03/1440x900/settings-llm-error.png` |

### A-09 导航与 IA

| 项 | 内容 |
| --- | --- |
| 断言 | 一级导航 = 3+1；`[aria-current="page"]` 恰 1；StageBar `[aria-current="step"]` 恰 1；面包屑三级；审计页同屏可见「第 N/6 问 + 覆盖 3/6 + 提交按钮」；闭环页首屏三区可见 |
| 命令 | `npx playwright test tests/ia.spec.ts` |
| DOM 断言 | `document.querySelectorAll('nav [aria-current]').length === 1`；`document.querySelectorAll('[data-stagebar] [aria-current="step"]').length === 1`；面包屑 `ol > li` 数量 = 3；审计页 `main` 宽度 ∈ [1080,1200]@1440；闭环页空白占比 <20% |
| 失败判定 | 导航项 >4；出现两个 current；面包屑非 3 级；审计主栏 <820px |
| 基线 | `baselines/2026-12-03/1440x900/session-{audit,loop}.png` |

### A-10 错误面与泄漏

| 项 | 内容 |
| --- | --- |
| 断言 | 页面文本不含技术串；错误卡四要素齐全；折叠详情只含四类字段；同一错误只有一个展示面；错误后输入不丢失 |
| 命令 | `npx playwright test tests/error-surface.spec.ts` |
| grep 清单 | `SELECT `、`INSERT INTO`、`sqlite3`、`Traceback`、`at /app/`、`node_modules/`、`sk-`、`password` |
| DOM 断言 | 断网/5xx 后：`[data-error-surface]` 恰 1 个；含主恢复按钮 1 个；`<details>` 默认 `open === false`；展开后仅出现 HTTP 状态码、业务错误码、`request_id`、耗时/重试次数四类键 |
| 失败判定 | 任一 grep 命中；或出现两个错误展示面；或错误后 textarea 内容为空 |
| 基线 | `baselines/2026-12-03/1440x900/error-{401,428,500}.png` |

### A-11 门禁与三态

| 项 | 内容 |
| --- | --- |
| 断言 | `/`、`/product`、`/login`、`/ops` 未登录 200；`/settings/*` 未配模型不被整页替换；无重定向循环；`/` 三态互斥且未登录不发业务请求 |
| 命令 | `npx playwright test tests/gates.spec.ts`；`curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3001/` |
| DOM 断言 | `document.body.dataset.surface ∈ {landing,onboarding,apphome}`；未登录态 Network 中 `/api/sessions` 命中 0；`location.pathname` 在三次跳转后收敛 |
| 失败判定 | 任一公开路由被 302 到 `/login`；出现 `ERR_TOO_MANY_REDIRECTS`；三态互相顶替 |
| 基线 | `baselines/2026-12-03/1440x900/home-state{0,1,2}.png` |

### A-12 触控目标与动效降级

| 项 | 内容 |
| --- | --- |
| 断言 | 所有可点元素命中区 ≥44×44；`prefers-reduced-motion: reduce` 下无视频播放、无循环动画、无位移动效 |
| 命令 | `node scripts/check-touch-targets.mjs`；`npx playwright test tests/motion.spec.ts --project=reduced` |
| DOM 断言 | 遍历 `a,button,[role="button"],input,select,textarea`，`rect.width >= 44 && rect.height >= 44`（视觉可小，命中区必须 ≥44，用 `getBoundingClientRect` + 伪元素补偿检测）；reduce 下 `[...document.querySelectorAll('video')].every(v => v.paused)` 为 true；`getAnimations().filter(a => a.playState === 'running' && a.effect.getTiming().iterations === Infinity).length === 0` |
| 失败判定 | 任一控件命中区 <44；或 reduce 下仍有视频播放/无限动画 |
| 基线 | `baselines/2026-12-03/390x844/touch-{route}.png` |

---

## 15. 风险 R-01…R-08

| 编号 | 风险 | 触发条件 | 影响面 | 等级 | 缓解 | 监测 | 回退 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R-01 | 技能数据契约漂移 | `UX-142…UX-171` 所在知识库 JSON schema 变更，或规则编号重排 | 第 2/6/9/11 章的「依据」引用失效，评审无法反查 | 中 | 把 30 条规则以 ID + 一句话结论固化进仓库 `design-audit/ux-rules.snapshot.json`，并加 schema 快照测试；引用只写 ID 不复述原文 | CI 快照 diff；快照文件 hash 变更即 fail | 快照文件回滚到上一版，任务书引用不动 |
| R-02 | 来源许可风险 | S09 uswds 为 NOASSERTION（无明确许可声明）；S10 wcag 为 W3C 文档许可（不可改写再分发） | 若直接把两条来源的条款文本抄进仓库或产品文案，存在许可瑕疵 | 中 | 本任务书只引用来源 ID 与「结论」层面的重述，不复制原文段落；附录 16.1 标注每个来源的许可与使用边界；新增 `NOTICE.md` 列来源 | 代码评审检查是否出现整段英文原文 | 删除被引原文段落，只留 ID 与中文重述 |
| R-03 | CJK 字体子集丢字 | 85 字子集未覆盖后续新增文案（例如新专家名、新阶段标签） | 展示标题出现豆腐块，首屏观感直接受损 | 高 | 子集生成脚本 `scripts/build-font-subset.mjs` 从全仓中文字符集抽取并断言覆盖；缺字时回退系统宋体（`font-display: swap` + `font-family` 栈已含 Songti SC）；子集若含 Reserved Font Name 后必须改名 | 构建期断言：子集字符集 ⊇ 展示层实际字符集 | 移除子集 font-face，自动回退系统宋体 |
| R-04 | 视频许可陷阱 | 误用 Mixkit 标注「720p Version for Personal Use only / Restricted License」的条目（已确认踩中 #47285 与 #45298） | 商业使用侵权，需下架重编，素材层整体延期 | 高 | 只保留 V1–V5 五条已核 commercial 条目；每条在 `frontend/public/stage/SOURCES.md` 记录 item 页原文与核验日期；上线前二次核验 | 每次新增视频必须附 item URL 与许可截图 | 删除该视频，回退 poster 或纯渐变 |
| R-05 | 门禁误伤真实用户 | 白名单收窄后，`/ops`、`/settings/*`、`/` 的合法用户被 302 到 `/login` 或看到引导页 | 直接阻断使用，属最高优先级故障 | 高 | 保留 `GATE_LEGACY_MODE` flag 一版；灰度按 10%→50%→100%；被拦截页必须给出路（登录/配置/回会话库）；埋点记录 `gate_blocked` 事件 | 灰度期按小时看 `gate_blocked` 与 401 率 | 置 `GATE_LEGACY_MODE=1` 立即恢复旧白名单 |
| R-06 | SSR/hydration 不一致 | `AppShell`/`usePhase`/`useSession` 在渲染期读 `localStorage` 或 `matchMedia` | 首屏闪烁、React 报 hydration mismatch、错误边界误触发 | 中 | 服务端渲染同构占位（骨架）；所有 storage 读取放 `useEffect`；`suppressHydrationWarning` 只用于时间戳等局部节点，不整页使用 | E2E 监控 console 中 `Hydration failed` 数量 = 0 | 关闭该组件的客户端分支，退回服务端渲染 |
| R-07 | 性能回退 | 噪点 + 玻璃 + 多层阴影叠加，或 token 与组件层引入额外 CSS 体积 | 滚动掉帧、LCP 恶化、低端机卡顿 | 中 | 预算硬线：backdrop-filter 同屏 ≤2 且面积 ≤25%、噪点单页 ≤3、每元素阴影 ≤3 层；`du` 体积门禁；4× CPU 降速下测 10s 滚动掉帧 <10 | Lighthouse CI + 掉帧脚本 | 降级到档位 B/C（关 blur、关噪点、光池平涂） |
| R-08 | 跨端一致性 | Windows 微软雅黑与 macOS 苹方字宽差异导致中文标题换行点不同；360 与 390 视口差异 | 标题断行难看、按钮文字被截、390 验收通过但 360 溢出 | 中 | 中文标题设 `max-width` 与 `word-break: keep-all`，关键句 ≤16 字；断点按 360/390/414 三档补测；截图基线双平台（Windows 与 macOS 各一份） | 双平台截图 diff；每行字数断言 | 收紧标题字数或改 clamp 字号 |

---

## 16. 附录

### 16.1 权威来源表 S-01…S-12

星数与许可为 2026-12-03 实测（GitHub API 取值），全文引用只写编号。

| 编号 | 来源 | 星数 | 许可 | 本任务书用途 | 使用边界 |
| --- | --- | --- | --- | --- | --- |
| S-01 | awesome-design-md | 131,655 | MIT | 设计决策记录的写法与评审结构 [D-01…D-08] | 只借鉴结构，不复制文案 |
| S-02 | shadcn-ui | 129,841 | MIT | 组件 API 形态与组合约定 [CMP-01…CMP-05] | 不引入其运行时依赖 |
| S-03 | ant-design | 100,469 | MIT | 表单错误摘要与校验时机 [CMP-02、L-09] | 只取交互结论 |
| S-04 | material-ui | 99,437 | MIT | 状态矩阵与 elevation 分层 [CMP-01、TOK-07] | 不用其配色与字体 |
| S-05 | tailwindcss | 99,107 | MIT | token 到工具类的映射方式 [TOK-01…TOK-08] | 只暴露语义层 |
| S-06 | storybook | 91,862 | MIT | 组件状态矩阵的可视化验证 [CMP-01…CMP-10] | 仅作验证手段 |
| S-07 | motion | 36,029 | MIT | 三档时长与 reduced-motion 实现 [L-14、CMP-06] | 只用 CSS/原生实现，不强制引入库 |
| S-08 | radix-ui | 19,769 | MIT | 抽屉/菜单/对话框的 a11y 契约 [CMP-04、CMP-05] | 不引入其包，只对齐语义 |
| S-09 | uswds | 7,256 | NOASSERTION | 错误摘要与触控目标规则 [UX-142、UX-152] | 无明确许可，只重述结论，不复制原文 |
| S-10 | wcag | 1,539 | W3C 文档许可 | 对比度、焦点、目标尺寸 [A-02、A-07、A-12] | 只重述判据，不再分发原文 |
| S-11 | axe-core | 7,960 | MPL-2.0 | 自动化验收规则 ID [A-02、A-08] | 作为工具依赖使用，不修改其源码 |
| S-12 | google-labs-code/design.md | 29,341 | Apache-2.0 | 文案规则与设计决策记录格式 [第 11 章、D-01…D-08] | 引用需保留版权声明 |

技能知识库对应关系：`UX-142…UX-171` 共 30 条，覆盖表单错误摘要（UX-142）、触控目标（UX-152）、WCAG 对比度、焦点管理、状态矩阵、动效降级、暗色层级、字号阶梯八组；本任务书引用格式统一为「结论 + 规则 ID + 来源 ID」，例：「错误摘要按 UX-142 实现 [S09]」。

### 16.2 命令清单

```bash
# 后端（占位符不得写入真实凭据）
cd backend
AUTH_SECRET_KEY=<REDACTED> AUTH_PASSWORD_EMAIL=<REDACTED> AUTH_PASSWORD=<REDACTED> \
LLM_KEY_MODE=byok DATABASE_URL="sqlite:///./data/local_ui_review.db" \
../.venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8001

# 前端（必须生产构建：Node 24 下 next dev 对 / 返回 404）
cd frontend
NEXT_PUBLIC_API_URL=http://127.0.0.1:8001 node node_modules/next/dist/bin/next build
NEXT_PUBLIC_API_URL=http://127.0.0.1:8001 node node_modules/next/dist/bin/next start -p 3001

# 验收
npx playwright test                                   # A-01…A-12 全量
npx playwright test tests/a11y.spec.ts                # A-02
npx playwright test tests/overflow.spec.ts            # A-03
npx playwright test tests/cta.spec.ts                 # A-04
npx playwright test tests/heading.spec.ts             # A-06
npx playwright test tests/keyboard.spec.ts            # A-07
npx playwright test tests/forms.spec.ts               # A-08
npx playwright test tests/ia.spec.ts                  # A-09
npx playwright test tests/error-surface.spec.ts       # A-10
npx playwright test tests/gates.spec.ts               # A-11
npx playwright test tests/motion.spec.ts              # A-12
node scripts/check-font-floor.mjs                     # A-01 静态扫描
node scripts/check-touch-targets.mjs                  # A-12 静态扫描
du -cb frontend/public/stage/*.mp4 frontend/public/fonts/*.woff2 | tail -1   # A-05 体积
npx lighthouse http://127.0.0.1:3001 --form-factor=mobile --only-categories=performance --output=json --output-path=./lh.json   # A-05
```

### 16.3 文件清单

新建（均在 `frontend/` 内，不含后端改动）：

| 路径 | 用途 | 任务 |
| --- | --- | --- |
| `lib/routeAccess.ts` | 公开路由与免模型路由单一真源 | T-01 |
| `lib/phaseModel.ts` | 四阶段元数据与 `usePhase` | T-12 |
| `lib/nextActions.ts` | 12 态到「下一步」的纯函数 | T-16 |
| `lib/errorText.ts` | `LEAK_PATTERNS`、`toUserError` | T-10 |
| `components/shell/AppShell.tsx`、`TopBar.tsx`、`PrimaryNav.tsx`、`SubPageHeader.tsx`、`PageShell.tsx` | 三种壳与子页头 | T-13、T-18 |
| `components/nav/AccountMenu.tsx`、`MobileNavMenu.tsx`、`SessionTabs.tsx`、`StageBar.tsx` | 导航与舞台条 | T-14、T-15、T-19、T-20 |
| `components/action/NextActionBar.tsx` | 下一步卡片实现 | T-16 |
| `components/ui/Button.tsx`、`Input.tsx`、`Card.tsx`、`Sheet.tsx`、`Drawer.tsx` | CMP-01…CMP-05 | T-26 |
| `components/common/EmptyState.tsx`、`Skeleton.tsx`、`ErrorState.tsx`、`ErrorSummary.tsx` | 四件套与错误面 | T-28、T-10 |
| `components/audit/ExpertSeat.tsx`、`AuditDimensionRow.tsx`、`AuditSideNav.tsx` | 席位与六维 | T-31 |
| `components/loop/LoopTimeline.tsx` | 时间线与泳道 | T-32 |
| `styles/tokens.css` | 三层 token | T-21 |
| `tests/*.spec.ts`（a11y/overflow/cta/heading/keyboard/forms/ia/error-surface/gates/motion/home-three-states） | 验收脚本 | T-40 |
| `scripts/check-font-floor.mjs`、`check-touch-targets.mjs`、`build-font-subset.mjs` | 静态门禁与字体子集 | T-22、T-26、T-37 |
| `public/stage/*.mp4`、`public/stage/*.webp`、`SOURCES.md` | 素材与许可台账 | T-36 |
| `public/fonts/noto-serif-sc-700-subset.woff2` | 17,100 B 中文展示子集 | T-37 |

修改（按章索引，`file:line` 均取自 `specs/02` 复测）：`app/layout.tsx:21`、`components/auth/AuthGate.tsx:10`、`lib/llmConfig.ts:69`、`components/Header.tsx:30`、`components/NavButtons.tsx:26/31/48/57/58/69/88/97/106/116`、`components/audit/AuditViews.tsx:443-446`、`app/session/[id]/audit/page.tsx:545`、`app/session/[id]/loop/page.tsx:462`、`app/session/[id]/page.tsx:141/146/272`、`app/globals.css:6/22-28/62/330`、`app/product/page.tsx:61/88/95/261`、`components/HistoryDrawer.tsx:215`、`components/chat/MessageList.tsx:14-19`、`lib/access.ts:74-83`。

不改：`backend/` 任何文件；数据库 schema；`/api/*` 路径契约（错误体只加 `request_id` 字段，向后兼容）。

### 16.4 术语表

| 术语 | 定义 | 歧义处理 |
| --- | --- | --- |
| 会话 | 一次完整的产品定义 → 推演 → 审计 → 闭环过程 | 旧文案中的「对话/群聊/聊天机器人」一律替换 |
| 工作台 | 会话主界面（`/session/[id]`） | 旧「决策空间/作战室/Decision Room」废止 |
| 画布 / 对话 | 工作台的两个视图 | 与「页面」区分：视图不是页面 |
| 推演 | 多角色专家并行产出方案 | 旧「脑暴/讨论/多角色脑暴」统一为「推演」 |
| 澄清 | 产品教练把模糊想法收敛为产品定义 | 阶段名，不是页面名 |
| 审计 | 六维质询流程（问题真实性/用户价值/技术可行性/商业可行/交付风险/可验证性） | 旧「评审/面试/压力测试」废止 |
| 闭环 | 五阶段迭代到评分达标 | 旧「Loop/循环」废止 |
| 阶段 / 轮次 | 阶段 = 五段之一；轮次 = 闭环的一次迭代 | 不得互换 |
| 席位 | 审计页中一个专家的位置（CMP-08） | 不叫「头像」或「卡片」 |
| 泳道 | 闭环页按维度横向排列的进度带 | 不叫「行」 |
| 舞台条 | 五段进度条（CMP-06） | 不叫「进度条」以区别于上传进度 |
| 下一步卡片 | 每屏唯一的行动入口（CMP-07） | 不叫「提示条/Tip」 |
| 诊断 ID | 后端返回的 `request_id` | 不在界面显示用户 ID |
| 门禁 | 登录门禁与模型门禁（AuthGate / LlmConfigGate） | 不叫「拦截器」 |

### 16.5 与 `00`–`05` 的对应关系

| 本任务书 | 主要依据 | 对应小节 |
| --- | --- | --- |
| 第 2 章 KPI | `00-诊断总报告.md` §2 实测、§6.4 目标 | 字号直方图、对比度、结构空白 |
| 第 3 章 17 条映射 | `00` §2、`specs/02-code-diagnosis.md` 全文 | 每条缺陷的 `file:line` 与修复方向 |
| 第 4 章 D-01…D-08 | `00` §6.2 五条反思、§6.3 定义表 | 决策与放弃理由 |
| 第 5 章 L-01…L-18 | `specs/01-design-system.md` §1、§2 | 五条构图律、三条验收硬线、排版禁令 |
| 第 6 章 TOK-01…08 | `specs/01` §2、`specs/tokens.json`（767 行，已核对） | primitive / semantic / component / rules 四段 |
| 第 7 章 CMP-01…10 | `specs/01` §2.6 组件级 token、§3 材质与动效 | 状态矩阵、尺寸、禁用项 |
| 第 8 章 P-01…P-09 | `specs/05-ia-flow.md` §7 三态、§5.1 审计四区；`specs/02` 各页证据 | 页面现状与改动点 |
| 第 9 章 交互状态 | `specs/05` §6 状态架构、§4.3 十二态 | 四要素、错误码映射 |
| 第 10 章 动效与素材 | `specs/01` §3、`specs/03-cinematic-assets.md` 全篇 | 时长、配方、预算、降级 |
| 第 11 章 文案 | `specs/04-copy-rewrite.md` 八条规范与 226 条表 | 示例取自 §1 主标题候选 A |
| 第 12 章 IA 与路由 | `specs/05` §2 导航、§3 五段、§2.7 删除清单 | 3+1、矩阵、跳转 |
| 第 13 章 W0–W6 | `00` §6.5 执行顺序、`specs/05` §8 工作量估算 | 批次与依赖 |
| 第 14 章 A-01…A-12 | `specs/01` §5 验收、`specs/03` §7 八条、`specs/05` §9 十条 | 命令与阈值 |
| 第 15 章 R-01…R-08 | `specs/03` 许可段、`specs/02` §5 修正、`00` §6.6 | 风险与回退 |
| 第 16 章 附录 | 全部 | 来源、命令、文件、术语、对照 |

### 16.6 环境与凭据说明

1. 生产口径优先：前端必须 `next build` + `next start`，不允许用 `next dev` 截图取证（Node 24 下 `/` 在 dev 模式返回 404）。
2. 后端固定 `127.0.0.1:8001`，前端固定 `127.0.0.1:3001`；数据库用独立 sqlite 文件，不复用开发库。
3. 门禁凭据来自环境变量 `AUTH_SECRET_KEY`、`AUTH_PASSWORD_EMAIL`、`AUTH_PASSWORD`，文件中一律写 `<REDACTED>`，不落任何真实值。
4. Cookie 只写名称与用途，不写值：会话 Cookie 用于登录态，配置后由浏览器自动携带；截图与录屏前必须清空，避免泄漏到基线文件。
5. 截图基线需在无痕窗口生成，且关闭所有浏览器扩展；同一台机器生成同一批基线，不混用操作系统。
6. 三态验收需要三份 `storageState`：匿名、已登录未配模型、已登录已配模型；由测试账号脚本生成，凭据同样走环境变量。

### 16.7 变更记录

| 版本 | 日期 | 变更 | 作者 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-03 | 首版：16 章、9 套编号、17 条缺陷全映射、40 个实施任务、12 条验收、8 条风险 | 设计审计组 |

---

（全文完。共 16 章；编号体系：S-01…S-12、D-01…D-08、L-01…L-18、TOK-01…TOK-08、CMP-01…CMP-10、P-01…P-09、T-01…T-40、A-01…A-12、R-01…R-08。）
