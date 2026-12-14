# 02 · 版式与设计系统审计（v10）

审计对象：`frontend/app/**`（18 个 .tsx，含 14 个 page.tsx）与 `frontend/components/**`（50 个 .tsx）；token 源 `frontend/app/theme.css`（1072 行）与 `frontend/tailwind.config.ts`。
方式：只读，所有计数取自 grep 实测，未改动任何代码。

## 一、四维评分（0–100）

| 维度 | 分 | 判据 |
| 栅格一致性 | 38 | 1248 版心在 19 处成立，是唯一成形的共识；但内容宽 26 档、栏距 10 档、栏宽无一处落在同一整数栅格；登录页 600+144+392=1136，比版心少 112px |
| 型阶与字重 | 45 | 89.7% 的字号落在 13/15px（540/602），底子是稳的；但字号用了 11 档、字重只有 500/600 两档、栏目标题 13px 小于条目 15px 形成倒挂、`.mono` 不含等宽字体 |
| 间距节奏 | 30 | gap 17 个像素档、py 17 档、卡片内边距 6 档、主区上边距 24/32/40/56/92 五档；4px 基线只在 13/15 两级对齐 |
| 组件一致性 | 35 | 按钮 4 套、发丝线 4 套、状态 chip 3 套、卡片 5 套；`theme.css` 内 `.v-btn` 与 `.v-field` 各定义两次；一对导出常量逐字相同 |

## 二、grep 量化

### 字号 `text-[Npx]`

共 602 次、11 档：`15px` 291 / `13px` 249 / `17px` 25 / `34px` 15 / `24px` 14 / `52px` 2 / `20px` 2 / `56px` `44px` `40px` `26px` 各 1。
另有 `text-xs`（配置里 =13px）106 次、`text-sm`（=15px）69 次，与上两项同像素异写法：等价写法合计 715 处，占全部字号声明的 92%。

### 字距 `tracking-[`

共 36 次、8 档：`0.14em` 12 / `0.06em` 6 / `0.10em` 5 / `0.02em` 5 / `0.16em` 3 / `0.12em` 2 / `-0.01em` 2 / `0.01em` 1。另有 `theme.css:141` −0.012em 与 `theme.css:169` 0 对同一条 h1 互相覆盖。

### 圆角 `rounded-[`

任意值 100 次：`4px` 47 / `2px` 19 / `6px` 18 / `8px` 7 / `12px` 6 / `3px` 2 / `14px` 1。
另 `rounded-lg` 92（渲染 8px）、`rounded-full` 78、`rounded` 20（4px）、`rounded-md` 11（6px）。实际渲染半径共 8 档。

### 最小高 `min-h-[`

共 102 次、11 档：`44px` 82（80.4%）/ `72px` 5 / `48px` 2 / `900px` `74px` `60px` `430px` `38px` `120px` `104px` 各 1 / `calc(100vh-136px)` 1。

### `gap-` 与 `py-`

`gap-` 319 次、17 个像素档：`gap-2`(8) 127 / `gap-3`(12) 47 / `gap-1.5`(6) 39 / `gap-1`(4) 24 / `gap-4`(16) 20 / `gap-6`(24) 9 / `gap-8`(32) 6，另有 `gap-5` `gap-7` `gap-10` `gap-12` `gap-16` `gap-x-14` `gap-x-20` `gap-[144px]` 各 1–4 次。
`py-` 211 次、17 档：`py-2` 58 / `py-1.5` 49 / `py-0.5` 22 / `py-2.5` 17 / `py-3` 16 / `py-1` 13 / `py-4` 9 / `py-8` 8 / `py-[32px]` 1。

### 旁证

`max-w-[…]` 26 档（`1248px` 19 次、`880px` 5、`640px` 5、`560px` 4，其余 22 档各 1–3 次）；`leading-*` 27 种写法、16 个像素档。
token 采纳率：`var(--fs-*)` 11 次、`var(--r-*)` 11 次、`var(--gap-*)` 1 次，对 602 处 `text-[Npx]` 与 319 处 `gap-*` 约 0.9%。

### 判定

「同一语义多种实现」成立，且不是零星漂移：字号语法、分隔线、按钮、状态标签四类基础积木各有 3–4 套并行实现，容器与输入框各有 4–5 套。

## 三、问题清单

### P0

**P0-1 `frontend/app/theme.css:733`** — `.mono` 只设 `font-variant-numeric: tabular-nums`，不换字体；Tailwind `font-mono` 才真正换。全库 48 处 `.mono` 与 16 处 `font-mono` 承担同一个「编号/大写 meta」语义却渲染两种字体，`frontend/app/product/page.tsx:60`（font-mono）与 `:87`（mono）同页并存。
改法：`.mono` 追加 `font-family: "V Mono", ui-monospace, Menlo, monospace`；16 处 `font-mono` 全量替换为 `mono`。

**P0-2 `frontend/app/theme.css:258` 与 `frontend/app/theme.css:826`** — `.v-btn` 被定义两次，后者覆盖前者：padding 20→24px、gap 8→10px、字重 500→600、字距 0.02→0.01em、border 1px transparent→0。改法：删除 258–277 旧块，只保留 826 一份，并把 gap 固定为 8px、padding 固定 0 24px。

**P0-3 `frontend/app/theme.css:62-63` 与 `frontend/tailwind.config.ts:9`** — 半径 token 与工具类语义冲突：`--r-md:8px` 但 `rounded-md`=6px，`--r-lg:12px` 但 `rounded-lg`=8px。92 处 `rounded-lg` 实际渲染 8px，与 token 声明的 12px 差一档；配置里 `theme.extend` 没有 `borderRadius`。
改法：在 `tailwind.config.ts` 的 `extend.borderRadius` 显式绑定 `sm/md/lg/xl = 4/8/12/22px`；同步把 47 处 `rounded-[4px]`、20 处 `rounded`、11 处 `rounded-md` 收敛到这三档。

**P0-4 `frontend/components/audit/AuditUiKit.tsx:17-58`** — 11 个按钮常量注释写「36px / 40px / 44px」三档，实际全部 `min-h-[44px] rounded-lg`，主/次/幽灵只剩颜色差异，高度层级消失；且 `LINK_BTN`（:53）与 `LINK_BTN_LG`（:57）字符串逐字相同。
改法：主 44（px-4）/ 次 40（min-h-[40px] px-3）/ 幽灵 36（min-h-[36px] px-2.5），三者字号同为 13/20；删除 `LINK_BTN_LG`，改为引用 `LINK_BTN`。

### P1

**P1-1 `frontend/components/audit/DimensionRail.tsx:45`** — 栏目标题 h2 用 13px/600，条目名 `:71` 用 15px，标题比正文小 2px；`frontend/components/audit/AuditUiKit.tsx:120` 小节标题同为 `text-xs`。改法：栏目标题升为 17/28 600（或 24/32 serif 600），条目名保持 15/24。

**P1-2 `frontend/app/login/page.tsx:47`** — `lg:grid-cols-[600px_392px] lg:gap-[144px]` 合计 1136，比 1248 版心少 112px；`:48 max-w-[664px]` 与 `:77 max-w-[392px]` 两条上限互相打架；`gap-[144px]` 是全库唯一的任意值栏距。
改法：`lg:grid-cols-[768px_448px] lg:gap-8`（5 栏 + 3 栏 = 1248），并删掉这两处 max-w。

**P1-3 `frontend/app/page.tsx:133`、`:155`、`:205`** — 左栏硬编码 588、表单再写一次 `lg:w-[588px]`、右卡写 596，靠 `lg:top-[404px]` 与 `lg:top-[124px]` 绝对定位对齐，栅格退化为魔法数。改法：4 栏 + 4 栏（608 + 608，栏距 32），垂直位置改用 `pt-16` / `pt-24` 两档。

**P1-4 `frontend/app/page.tsx:110`** — 首屏 `min-h-[900px]`，而 `frontend/app/product/page.tsx:50`、`frontend/app/login/page.tsx:26`、`frontend/app/session/[id]/report/page.tsx:63` 都是 `min-h-dvh`。改法：统一 `min-h-dvh`，900 这个硬地板在 768 高屏幕上直接产生 132px 的强制滚动。

**P1-5 `frontend/app/page.tsx:147-148` 对 `frontend/app/product/page.tsx:87-89`** — 同一个「大数字 + 标签」统计块：数字 24px 的 leading 一处 `1.1`（26.4px）一处 `none`（24px）；标签 13px 一处 `1.4`（18.2px）一处 `1.65`（21.5px）。改法：数字固定 24/32（`leading-[32px]`），标签固定 13/20。

**P1-6 发丝线 4 套** — `frontend/app/page.tsx:216`、`:246` 用 `h-px bg-[rgba(255,255,255,0.10)]`；`frontend/app/product/page.tsx:108` 用 `.v-rule`（`theme.css:871`，0.10 实色）；`frontend/app/session/[id]/report/page.tsx:130` 用 `border-[rgba(255,255,255,0.12)]`；`frontend/components/audit/DimensionRail.tsx:56` 用 `divide-y var(--v-line-soft)`。透明度并存 0.10（20 次）/ 0.12（12 次）/ 0.14（5 次）/ 0.16（7 次）。
改法：只保留 `.v-rule`（0.10）与新增 `.v-rule-strong`（0.16）两个类，其余写法全删。

**P1-7 `frontend/app/session/[id]/page.tsx:256`、`:299`** — 三栏 170 + 32 + 622 + 32 + 392 恰好凑成 1248，但 170/622/392 都不是 128 的整数倍；主区上边距 `pt-[24px]` 与 `frontend/app/session/[id]/report/page.tsx:116` 的 `pt-[40px]`、`frontend/app/session/[id]/audit/page.tsx:614` 的 `py-[32px]`、`frontend/app/login/page.tsx:47` 的 `pt-[92px]` 四档并存。
改法：改为 2 栏 + 4 栏 + 2 栏（288 + 608 + 288，栏距 32）；主区上边距统一 32px。

**P1-8 `frontend/app/session/[id]/audit/page.tsx:615`、`:865`** — `min-h-[calc(100vh-136px)]` 是魔法数；header `:557 min-h-[72px]`，而右栏 `top-[84px]` 比头高多 12px、`max-h-[calc(100vh-104px)]` 又比头高少 32px，三处各自算一遍头高。改法：头高设为 CSS 变量 `--h-chrome:72px`，主区 `min-h-[calc(100dvh-var(--h-chrome)-32px)]`，右栏 `top-[calc(var(--h-chrome)+12px)]`。

**P1-9 `frontend/components/audit/AuditViews.tsx:248` 与 `:264`** — 相邻两个 `v-btn v-btn-line min-h-11` 按钮，一个 `px-4 text-[13px]`、一个 `px-5 text-[15px]`，同排两种字号与内边距。改法：都改 `px-4 text-[13px]`，高度靠 `.v-btn` 默认 44px，删掉 `min-h-11`。

### P2

**P2-1 `frontend/components/brief/BriefCard.tsx:266`、`:292`、`:295`** — 状态 chip 13px/px-1.5 与 `frontend/components/audit/AuditUiKit.tsx:79` 的 15px/px-2/rounded-full、`frontend/components/audit/DimensionRail.tsx:75` 的 13px/px-1.5 三套并存；标签列宽 `w-[76px]`，而 `frontend/app/product/page.tsx:111` 是 92px、`frontend/app/login/page.tsx:67` 是 48+160px、`frontend/app/page.tsx:225` 是 150px；`:295` 的值用 17px/1.65，比正文 15px 大。改法：chip 统一 13/20 + `px-2 py-1` + `rounded-[4px]`；标签列统一 76px；值改 15/24。

**P2-2 `frontend/app/theme.css:207`** — `.surface` 被定义成「透明、无边框、无圆角、无阴影」，名字与行为相反；实际在用的是 `glass` 21 次、`solid` 38 次、`spot-card` 13 次、`surface` 3 次、`flat` 2 次加若干内联 `bg-[rgba(6,9,13,0.86)]`，共 5 类容器语汇。改法：删 `.surface` 与 `.surface-quiet`，容器只留 `glass`（浮层）/ `solid`（内容面）两类。

**P2-3 `frontend/app/globals.css:6-12` 对 `frontend/app/theme.css:10-46`** — 两套色板并存：globals 的 `--bg-primary/--text-secondary/--border-color` 与 theme 的 `--v-bg/--v-t2/--v-line`，同名语义两套变量。改法：globals 只保留 `--bg-primary` 一处引用并指向 `var(--v-bg-lo)`，其余删除。

**P2-4 `frontend/components/audit/DimensionRail.tsx:50` 对 `frontend/app/page.tsx:148` 对 `frontend/app/session/[id]/report/page.tsx:137`** — 同为 13px 文本，行高分别 `leading-relaxed`（21.1px）、`leading-[1.4]`（18.2px）、`leading-[1.7]`（22.1px），13px 一级共 6 种行高。改法：13px 只允许 20px 一档（`leading-[20px]`）。

## 四、一屏一套栅格的落地规格

| 项 | 规格 |
| 内容宽 | 1248px；视口 <1280 时降为 100% − 48px 外边距，不再出现第二内容宽 |
| 栏 | 8 栏 × 128px，栏距 32px；栏跨宽 = 128n + 32(n−1)：1 栏 128 / 2 栏 288 / 3 栏 448 / 4 栏 608 / 5 栏 768 / 6 栏 928 / 8 栏 1248 |
| 大片分配 | 首页 4+4（608+608）· 登录 5+3（768+448）· 工作台 2+4+2（288+608+288）· 审计 6+2（928+288）· 报告 6 栏居中（928）· 产品 4+4 |
| 基线 | 4px；所有行高取 4 的整数倍 |
| 型阶 6 档 | 13/20 500 0.02em（meta）· 15/24 400（正文）· 17/28 400（导语）· 24/32 600 serif（小节）· 34/44 600 serif −0.012em（页标题）· 52/60 600 serif −0.02em（封面） |
| 字距 2 档 | 正文 0；全大写 mono 标签 0.14em，别处不写字距 |
| 间距刻度 8 档 | 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 |
| 半径 3 档 | 4（内嵌小件、标签）· 8（按钮、输入、卡片）· 12（浮层）；full 只给头像与状态点 |
| 按钮 3 档 | 主 44 / 次 40 / 幽灵 36，字号同为 13/20，主次靠填充与描边区分而非字号 |

当前实现偏离 7 项：
① 内容宽 26 档，1248 只覆盖 19/69 处 `max-w`；
② 栏距应有唯一 32，实有 0 / 20 / 24 / 40 / 48 / 56 / 64 / 80 / 144；
③ 栏宽无一处是 128 的整数倍：588 / 596 / 600 / 612 / 622 / 653 / 664 / 392 / 300 / 170；
④ 基线失守：`leading` 16 个像素档，17px 与 34px 的行高为 28.9 / 42.2，均不在 4px 网格上；
⑤ 型阶：h1 四值 40 / 44 / 52 / 56，h2 四值 13 / 17 / 20 / 24，正文在 15 与 17 之间混用；
⑥ 刻度：20 / 28 / 40 / 56 / 80 五个刻度外值出现在 `gap` / `py` / `pt`；
⑦ 半径 8 档、按钮高度 2 档（44 / 48，`frontend/app/product/page.tsx:73` 的 `h-12` 覆盖 `.v-btn` 的 44px）。

## 五、最狠的一条

这套系统最贵的不是缺规则，而是**规则写了两遍、执行走了第三遍**：`theme.css` 里量好的 8 档字号、8 档间距、3 档半径被页面以 0.9% 的采纳率忽略，页面真正跑的是 Tailwind 默认刻度，于是 `--r-lg` 写 12px、`rounded-lg` 渲成 8px，`--gap-6` 写 32px、`gap-6` 渲成 24px——每一处间距和圆角都在与自己的 token 打架，设计系统成了文档，不是约束。
