# PM Brainstorm 设计系统规格 v1.0 ·「黑场剧场 THEATER/01」

> 状态：设计规格（只读审计产物，不代表已经改代码）。
> 适用：`frontend/`（Next.js 14 App Router + React 18 + Tailwind 3.4 + zustand，无 UI 库/动画库/图标库）。
> 目标：把现有"暗色 SaaS 工作台"重构为「Decision Theater」——暗场、单主光、舞台化信息、可验收的呼吸感。
> 配套文件：`design-audit/specs/tokens.json`（三层 token 的机器可读版本）。

---

## 0. 结论先行

**现状的问题不是"不够电影化"，而是"用 1px 边框和 10/11px 小字替代了光与层级"。** 全站 308 处 10/11px 文本、200 处 `text-zinc-500`，而 `#71717A` 在画布 `#06090E` 上对比度只有 **4.13:1**（在 `#0A1018` 上 3.95:1），已低于 WCAG AA 的 4.5:1；同时 `backdrop-blur` 仅 10 处、`shadow-` 仅 9 处，说明立体感几乎全靠描边。先把"字号地板"和"描边依赖"换掉，电影感才有立足点。

**「暗场 + 单光源 + 舞台化信息」成立，但必须收紧为三条硬约束：单主光固定 135°、每屏只照亮一个决策、用光阶（L* 阶梯）而不是 1px 线做分层。** 否则执行下去必然退化成一堆"渐变压暗卡片"，也就是我们要明确拒绝的 SaaS 模板。

**落地顺序必须是 Token → 材质 → 动效。** 反过来先做动效，只会得到一个"会动的旧界面"；先做 token 和材质，即使零动效，页面也已经换了一个物种。

三条最关键结论（与验收直接对应）：

1. 字号地板：**中文正文 ≥15px、标签 ≥12px、全站 <12px 文本 = 0 处**；现有 123 处 `text-[10px]` 与 185 处 `text-[11px]` 必须在 P0 批次清零。
2. 材质令：**卡片默认无描边**，用 `surface` 亮度阶（相邻层 ΔL* ≥2）+ 135° 左上边缘光 + 低位阴影分层；`backdrop-filter` 同屏 ≤2 处、面积 ≤25% 视口。
3. 静息令：**任一屏幕静息态可见的无限循环动画 ≤2 个**，周期 4–8s，位移 ≤6px 或透明度变化 ≤0.15，且不得出现在正文阅读列内。

---

## 1. 设计方向：黑场剧场

### 1.1 一句话定调

> **把"暗"当作舞台而不是背景色，把"光"当作信息层级而不是装饰，把"一屏一决策"当作镜头语言。**
> 命名：**黑场剧场（BLACKBOX STAGE）**，设计语言代号 **THEATER/01**。

"黑场"取自黑箱剧场（black box theater）：没有布景、没有彩灯，只有一束可移动的主光和演员。映射到产品：界面不提供"好看的背景"，只提供"被照亮的那一个决策"；其余信息退到暗处，但保留可读的最低亮度。

### 1.2 对"暗场 + 单光源 + 舞台化信息"的判断

判断：**方向成立，但原表述有三处会走偏，需要收紧。**

| 原表述 | 风险 | 本规格的收紧定义 |
| --- | --- | --- |
| 暗场 | 只把背景调黑，所有卡片仍靠灰边框浮起，得到"暗色线框稿" | 暗场 = 画布 L*≈2.4 + 片门（letterbox）L*≈2.0 + 暗角；**暗的职责是退后，不是装饰** |
| 单光源 | 每张卡各自发光、四边高光、多个渐变中心，变成"霓虹暗卡" | **单一主光，方向固定 135°（左上→右下）**；全屏只有一个主光池，角色色只做 ≤24px 的"灯片" |
| 舞台化信息 | 每块信息都做成"舞台卡片"，卡片套卡片，反而更碎 | **一个视口只有一个主角**；舞台是"当前决策/当前问题/当前产物"，其余是台下区（暗场） |

视觉参照系不是 SaaS 官网，而是**剧场节目单 + 电影片门 + 审讯室单灯**：大面积近黑、一种冷白主光、极少量高饱和色、信息以"字幕条/席位/光池"组织。

### 1.3 三条"我们不做什么"

**D1 · 不做玻璃霓虹 SaaS。** 禁止：紫蓝渐变文字、彩色发光描边、满屏 `backdrop-blur`、玻璃卡片堆叠、AI 味渐变按钮。
判定：同屏 `backdrop-filter` >2 处、饱和面积 >8%、出现 `bg-clip-text` 渐变标题 → 违规。

**D2 · 不做描边信息仓库。** 禁止：每个区块都 `border border-white/10`、卡片嵌套超过 2 层、用 10/11px 小字塞信息、7 种角色色同屏平铺。
判定：任一卡片同时有"实色边框 + 阴影 + 圆角 ≥12"；容器嵌套边框深度 >2；同屏饱和色相 >2（主光青不算）；<12px 文本存在 → 违规。

**D3 · 不做装饰电影感。** 禁止：循环扫描线、全屏网格 + 噪点铺满阅读区、视差、伪造胶片划痕、为了"高级"而加的缓慢缩放。
判定：阅读列内存在无限装饰动画；页面同时叠加 `bg-mesh + bg-grid + bg-dots`；噪点覆盖正文 → 违规。电影感只能来自**光、留白、剪辑节奏**三件事。

### 1.4 五条不可协商的构图律

1. **一屏一主角**：每个视口只允许 1 个最高亮度焦点（标题、当前问题、当前决策条三选一）。
2. **光从左上**：所有渐变、边缘高光、阴影方向统一为 135°±5°，同一视图不得出现反向光。
3. **暗处可读**：退到暗场的信息最低对比度 4.5:1（非禁用态），"暗"不等于"看不清"。
4. **边界靠差，不靠线**：相邻层用亮度差（ΔL* ≥2）和边缘光区分；实线只留给可交互边界。
5. **动是剪辑，不是表演**：状态 120ms、入场 280ms、转场 560ms；退出总是比入场快（0.6×）；只动 `transform` / `opacity`。

---

## 2. 三层 Token 体系

### 2.1 架构与命名

```
primitive（原始值：ink/paper/light、字号、间距、圆角、阴影、时长、z）
   ↓ 语义别名（surface/content/line/action/signal/role/type/measure/material）
component（按钮/输入/卡片/徽标/席位/气泡/进度/头部/浮层）
```

命名规则：

- CSS 变量统一前缀 `--th-`（theater），语义层用"角色"命名而不是"颜色"命名：`--th-surface-stage`，不要 `--th-dark-800`。
- Tailwind 扩展只暴露语义层，不暴露 primitive：`bg-surface-stage`、`text-content-secondary`、`border-line-hairline`、`text-signal-danger`。
- 任何组件不得直接写十六进制；唯一允许的裸值在"噪点/光照渐变"这类无法 token 化的材质表达式里，且必须集中在 `globals.css` 的材质段。
- 旧 token 进入废弃期：保留变量名做 alias，值指向新 token，禁止新增引用。

### 2.2 Primitive

#### 2.2.1 颜色（墨阶 / 纸阶 / 光阶 / 角色灯 / 信号灯）

**墨阶 Ink（中性面，H≈213，低彩度，带极轻冷偏）**

| Token | 值 | L* | 用途 |
| --- | --- | --- | --- |
| `--th-ink-0` | `#04070B` | 2.0 | 片门/最底层 letterbox、代码块底 |
| `--th-ink-1` | `#06090E` | 2.4 | 画布（原 `--bg-primary`，值不变） |
| `--th-ink-2` | `#0A1018` | 4.5 | 舞台台面（原 `--bg-secondary`，值不变） |
| `--th-ink-3` | `#0E1520` | 6.6 | 抬起面（卡片、区块底） |
| `--th-ink-4` | `#131C28` | 10.0 | 悬停面、输入底、进度槽 |
| `--th-ink-5` | `#1A2534` | 14.4 | 边缘/分隔基色、深色描边 |
| `--th-ink-6` | `#243247` | 20.5 | 强边缘、图表网格 |
| `--th-ink-7` | `#33445C` | 28.4 | 非文本图形线条上限 |
| `--th-ink-8` | `#465A75` | 37.7 | 仅装饰性图形，禁止承载文本 |

**纸阶 Paper（文本亮度梯）**

| Token | 值 | 对 `ink-2` 对比度 | 用途 |
| --- | --- | --- | --- |
| `--th-paper-0` | `#F7F9FC` | 18.1:1 | 标题、主数字（比旧 `#f4f4f5` 略冷，匹配主光） |
| `--th-paper-1` | `#E4E9F0` | 15.6:1 | 正文强调、按钮文字 |
| `--th-paper-2` | `#AEB9C8` | **9.61:1** | 正文常规（替代 `#a1a1aa`） |
| `--th-paper-3` | `#8C98AA` | **6.53:1** | 次级说明/标签（12px 起可用） |
| `--th-paper-4` | `#59667A` | 3.3:1 | 仅禁用态/占位，不承载必读信息 |
| `--th-paper-5` | `#3A4555` | 2.0:1 | 非文本分隔、图轴 |

**主光 Light（唯一位于品牌色域的"灯"）**

| Token | 值 | 用途 |
| --- | --- | --- |
| `--th-light-0` | `#E6FBFF` | 光池中心/高光核心（≤2% 面积） |
| `--th-light-1` | `#A5F3FC` | 悬停高亮、焦点环内圈 |
| `--th-light-2` | `#67E8F9` | 品牌文字/图标（原 `brand-300`） |
| `--th-light-3` | `#22D3EE` | 主操作底、激活态（原 `brand-400`） |
| `--th-light-4` | `#06B6D4` | 按压态、进度填充（原 `brand-500`） |
| `--th-light-5` | `#0891B2` | 10% 透明填充的基色（原 `brand-600`） |
| `--th-light-deep` | `#164E63` | 深色光晕/暗部青（原 `brand-900`） |

**角色灯 Role gel（仅用于 ≤24px 的点/环/1px 线，不做大面积填充）**

| Token | 值 | 对 `ink-2` | 被替换的旧值 |
| --- | --- | --- | --- |
| `--th-role-coach` | `#FCD34D` | 13.2:1 | 新增（教练/引导） |
| `--th-role-cto` | `#60A5FA` | 7.51:1 | `accent.cto #3B82F6`（5.19:1，刚过 AA，但 6px 点/1px 环亮度不足） |
| `--th-role-designer` | `#C084FC` | 7.22:1 | `accent.designer #A855F7` |
| `--th-role-ops` | `#4ADE80` | 10.95:1 | `accent.ops #22C55E` |
| `--th-role-user` | `#FB923C` | 8.43:1 | `accent.user #F97316` |
| `--th-role-interviewer` | `#F87171` | 6.90:1 | `accent.interviewer #EF4444` |
| `--th-role-moderator` | `#94A3B8` | 7.44:1 | 新增（主持人/系统） |

**信号灯 Signal（语义状态，文本用 300/400 级，填充用 10–15% 透明）**

| Token | 文本值 | 填充 | 边框 | 对 `ink-2` |
| --- | --- | --- | --- | --- |
| success | `#34D399` | `rgb(52 211 153 / 12%)` | `rgb(52 211 153 / 35%)` | 9.93:1 |
| warning | `#FBBF24` | `rgb(251 191 36 / 12%)` | `rgb(251 191 36 / 35%)` | 11.43:1 |
| danger | `#F87171` | `rgb(248 113 113 / 12%)` | `rgb(248 113 113 / 35%)` | 6.90:1 |
| info | `#38BDF8` | `rgb(56 189 248 / 12%)` | `rgb(56 189 248 / 35%)` | 8.91:1 |

**透明度基色 Alpha**

| Token | 值 | 用途 |
| --- | --- | --- |
| `--th-alpha-hairline` | `rgb(255 255 255 / 8%)` | 结构性细分隔（原 `#27272A`） |
| `--th-alpha-hairline-strong` | `rgb(255 255 255 / 16%)` | 可交互边界（输入/焦点容器） |
| `--th-alpha-divider` | `rgb(255 255 255 / 6%)` | 段落级分隔、film-rule 两端透明 |
| `--th-alpha-highlight` | `rgb(255 255 255 / 6%)` | 内顶高光（inset） |
| `--th-alpha-wash` | `rgb(255 255 255 / 4%)` | 悬停洗光 |
| `--th-scrim` | `rgb(0 0 0 / 72%)` | 抽屉/弹层遮罩 |
| `--th-dark-text` | `#03131A` | 主光底上的深色文字（对 `#22D3EE` 10.68:1） |

#### 2.2.2 光阶（用亮度分层，取代描边）

| 层 | Token | L* | 与下一层 ΔL* | 使用规则 |
| --- | --- | --- | --- | --- |
| 片门 | `ink-0` | 2.0 | +0.4 | 仅 letterbox/画布最底 |
| 画布 | `ink-1` | 2.4 | +2.1 | 页面底，不承载卡片 |
| 舞台 | `ink-2` | 4.5 | +2.1 | 主信息面板 |
| 台面 | `ink-3` | 6.6 | +2.1 | 卡片、区块、代码容器 |
| 悬停/输入 | `ink-4` | 10.0 | +3.4 | hover、输入、进度槽 |
| 边缘/描边基色 | `ink-5` | 14.4 | — | 仅强边界与非文本图形 |

**硬规则**：相邻两个承载信息的表面 ΔL* ≥2；浮层与下层 ΔL* ≥3；单屏亮度层不超过 5 级；不允许"画布上直接放纯黑卡片"（对比反向，显脏）。

#### 2.2.3 字体与字号（primitive）

| Token | 值 | 说明 |
| --- | --- | --- |
| `--th-font-display-cjk` | `"Source Han Serif SC", "Songti SC", serif` | 展示中文，仅 H1/H2/大数字短语 |
| `--th-font-display-latin` | `"Inter", sans-serif` | 展示拉丁，600/700 |
| `--th-font-ui-cjk` | `"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif` | 系统字体，0 字节首屏成本 |
| `--th-font-ui-latin` | `"Inter", sans-serif` | 已由 next/font 自托管 variable |
| `--th-font-mono` | `"JetBrains Mono", ui-monospace, monospace` | 编号、版本、统计数字 |

字号 primitive（px）：`12 13 14 15 17 20 24 28 32 36 44 56 72 88`
行高 primitive（px）：`18 20 22 24 26 28 30 32 34 38 44 50 52 56 62 76`
字重 primitive：`400 500 600 700`（中文系统字仅有 400/700 可靠，见 3.6）
字距 primitive：`-0.03em -0.02em -0.01em 0 0.01em 0.02em 0.04em 0.08em`

#### 2.2.4 间距

`--th-space-0:0` `2` `4` `8` `12` `16` `20` `24` `32` `40` `48` `64` `80` `96` `128` `160`

| 语义 | 值 | 用途 |
| --- | --- | --- |
| `--th-gap-hair` | 4px | 图标与文本、徽标内边 |
| `--th-gap-xs` | 8px | 任意两块相邻信息的最小间距 |
| `--th-gap-s` | 12px | 同组行间距、表单标签与控件 |
| `--th-gap-m` | 16px | 卡片内主间距、聊天气泡间距 |
| `--th-gap-l` | 24px | 卡内边距上限、列间距 |
| `--th-gap-xl` | 32px | 舞台内区块间距 |
| `--th-gap-2xl` | 48px | 区块之间（移动端） |
| `--th-gap-3xl` | 64px | 区块之间（桌面） |
| `--th-gap-section` | 96px | 落地页大节之间 |
| `--th-gap-act` | 128px | 幕与幕之间（最多每页 1 次） |

禁用间距：`6 10 14 18 22 28 36 52 60 72`（这些值在现有代码里散布，全部归并到上表）。

#### 2.2.5 圆角

| Token | 值 | 用途 |
| --- | --- | --- |
| `--th-radius-0` | 0 | 片门、代码块、表格 |
| `--th-radius-1` | 2px | 标签底、气泡尾角 |
| `--th-radius-2` | 4px | 按钮、输入、复选框容器（比现在的 8px 更"器械"，更少 SaaS 感） |
| `--th-radius-3` | 8px | 卡片、气泡、席位卡 |
| `--th-radius-4` | 12px | 舞台面板、抽屉内面板 |
| `--th-radius-5` | 16px | 浮层/弹层（仅顶部两角可更大） |
| `--th-radius-full` | 999px | 徽标、头像、进度条 |

规则：嵌套时外层圆角 − 内层圆角 ≥4px；圆角不得超过元素短边的 1/2；卡片不再使用 `rounded-2xl(16)`。

#### 2.2.6 高度（elevation）

暗界面的高度 = **亮度 + 边缘光 + 阴影**，不是单靠 box-shadow。

| Token | 值 | 使用 |
| --- | --- | --- |
| `--th-elev-0` | `none` | 画布、片门 |
| `--th-elev-1` | `inset 0 1px 0 rgb(255 255 255 / 4%)` | 舞台台面（平放） |
| `--th-elev-2` | `inset 0 1px 0 rgb(255 255 255 / 6%), 0 8px 24px -12px rgb(0 0 0 / 55%)` | 卡片、抬起面 |
| `--th-elev-3` | `inset 0 1px 0 rgb(255 255 255 / 7%), 0 24px 64px -24px rgb(0 0 0 / 70%)` | 浮层、抽屉 |
| `--th-elev-4` | `inset 0 1px 0 rgb(255 255 255 / 8%), 0 32px 96px -32px rgb(0 0 0 / 85%)` | 模态 |
| `--th-elev-5` | `0 12px 32px -8px rgb(0 0 0 / 70%)` | Toast（唯一允许正向 spread 的场景） |

规则：`spread` 默认 ≤0，用负 spread 收光；阴影不带颜色（禁止 `shadow-cyan-950`）；同一元素最多 2 层阴影 + 1 层 inset。

#### 2.2.7 动效（primitive）

| Token | 值 |
| --- | --- |
| `--th-dur-0` | 80ms（按压/焦点） |
| `--th-dur-1` | 120ms（状态反馈） |
| `--th-dur-2` | 280ms（元素入场） |
| `--th-dur-3` | 560ms（场景转场） |
| `--th-ease-state` | `cubic-bezier(0.2, 0, 0, 1)` |
| `--th-ease-enter` | `cubic-bezier(0.16, 1, 0.3, 1)` |
| `--th-ease-exit` | `cubic-bezier(0.4, 0, 1, 1)` |
| `--th-ease-scene` | `cubic-bezier(0.65, 0, 0.35, 1)` |
| `--th-exit-factor` | 0.6（退出 = 入场 × 0.6） |
| `--th-stagger-1` | 24ms（>6 项） |
| `--th-stagger-2` | 40ms（4–6 项） |
| `--th-stagger-3` | 60ms（≤3 项/首屏） |
| `--th-distance-1` | 4px（微移） |
| `--th-distance-2` | 8px（入场） |
| `--th-distance-3` | 12px（上限，除场景级 24px） |
| `--th-ambient-period` | 6s（允许 4–8s） |
| `--th-ambient-amplitude` | 6px / 透明度 Δ0.15 |

#### 2.2.8 层级（z-index）

| Token | 值 | 用途 |
| --- | --- | --- |
| `--th-z-base` | 0 | 普通内容 |
| `--th-z-canvas` | 1 | 画布节点 |
| `--th-z-stage` | 10 | 当前舞台 |
| `--th-z-sticky` | 20 | 吸底决策条 |
| `--th-z-header` | 30 | 顶栏 |
| `--th-z-drawer` | 40 | 历史/共享抽屉 |
| `--th-z-overlay` | 50 | 遮罩 |
| `--th-z-modal` | 60 | 模态 |
| `--th-z-toast` | 70 | Toast |
| `--th-z-tooltip` | 80 | Tooltip |

禁止 `z-[9999]`、`z-50` 随意堆叠；同层级内按 DOM 顺序决定覆盖。

#### 2.2.9 布局 primitive

| Token | 值 | 说明 |
| --- | --- | --- |
| `--th-header-h` | 56px | 全站顶栏统一（现为 56/52 混用） |
| `--th-tap-min` | 44px | 触控最小尺寸 |
| `--th-rail-chat` | 440px（<1280）/ 480px（≥1280） | 工作台右栏（现固定 440） |
| `--th-measure` | 720px | 正文最大行宽容器（审计页 `max-w-3xl` 已是 768，收窄） |
| `--th-stage-max` | 1200px | 画布/舞台最大宽 |
| `--th-gutter-page` | 24px（<768）/ 32px（≥768）/ 48px（≥1440） | 页面左右留白 |
| `--th-section-y` | 64px（<768）/ 96px（≥768） | 区块纵向间距 |
| `--th-quiet-min` | 160×160px | 每屏至少一处"无字无框"留白区 |

### 2.3 Semantic

语义层只做"意图 → primitive"的映射，组件只消费语义层。

| 语义组 | Token | 指向 |
| --- | --- | --- |
| surface | `canvas` / `letterbox` / `stage` / `raised` / `hover` / `sunken` / `scrim` | ink-1 / ink-0 / ink-2 / ink-3 / ink-4 / ink-0 / scrim |
| content | `primary` / `secondary` / `tertiary` / `disabled` / `inverse` / `on-light` | paper-0 / paper-2 / paper-3 / paper-4 / ink-1 / dark-text |
| line | `hairline` / `strong` / `divider` / `focus` | alpha-hairline / alpha-hairline-strong / alpha-divider / light-2 |
| action | `primary-bg` / `primary-fg` / `secondary-bg` / `secondary-fg` / `ghost-fg` / `danger-fg` | light-3 / dark-text / transparent / paper-1 / paper-2 / signal-danger |
| signal | `success` / `warning` / `danger` / `info`（各含 text/bg/border） | 见 2.2.1 |
| role | `coach` / `cto` / `designer` / `ops` / `user` / `interviewer` / `moderator` | 角色灯 |
| focus | `ring` / `ring-offset` / `width` | light-2 / canvas / 2px + 2px |
| material | `stage-light` / `edge-light` / `grain` / `glass` | 见第 4 节 |
| type | `display-1..3` / `title-1..4` / `body-1..2` / `label-1..3` / `mono-meta` | 见第 3 节 |
| measure | `cjk` / `latin` / `prose` / `stage` | 34em / 66ch / 720 / 1200 |

### 2.4 Component

| 组件 | Token 组 | 关键值 |
| --- | --- | --- |
| Button | `btn-primary` / `btn-secondary` / `btn-ghost` / `btn-danger` | 高 32/40/48；圆角 4；内边距 12/16/24；标签 13/14 500；焦点环 2px+2px；禁用 opacity 50% |
| Input | `input` | 高 40（单行）/ 最低 120（多行）；底 ink-4；边 hairline-strong；圆角 4；聚焦边 light-3 60% + 环 light-3 20%；占位 paper-3 |
| Card/Stage | `card` | 底 ink-3；圆角 8；内边距 16/20/24；elev-2；**默认无边框**；标题 20/28 600 |
| Chip/Badge | `chip` | 高 22；水平内边距 8；圆角 full；12/18 500；底信号 12%；边信号 35% |
| Seat（专家席位） | `seat` | 头像 40/48；环 1px 角色灯 40%；姓名 13/18 600；副标题 12/16 400 |
| Bubble | `bubble` | 最大宽 68ch/34em；内边距 12×16；圆角 8，尾角 2；正文 15/26；无边框，底 ink-3 |
| Progress | `progress` | 槽 4px ink-4；填充 3px light-4；圆角 full；无发光；数值 12 tabular |
| Header | `header` | 高 56；底 ink-1 92%；底部分隔 hairline；**不用 backdrop-blur** |
| Overlay | `overlay` | scrim 72%；面板 glass（见 4.4）；圆角 16（仅顶部）；elev-4 |
| Focus | `focus` | `outline: 2px solid light-2; outline-offset: 2px`；禁止用颜色变化替代焦点环 |

按钮状态矩阵（所有按钮共用，避免审计页 10 个 BTN_* 常量继续漂移）：

| 状态 | Primary | Secondary | Ghost | Danger |
| --- | --- | --- | --- | --- |
| default | 底 light-3 / 字 dark-text | 透明 / 字 paper-1 / 边 hairline-strong | 透明 / 字 paper-2 / 无边 | 底 danger 12% / 字 danger / 边 danger 35% |
| hover | 底 light-2 | 底 wash 4% / 边 hairline-strong | 字 paper-0 | 底 danger 18% |
| active | 底 light-4 | 底 ink-4 | 字 paper-0 + 底 wash | 底 danger 22% |
| disabled | 底 ink-4 / 字 paper-4 / 无阴影 | 同左 | 同左 | 同左 |
| focus | 2px light-2 环 + 2px offset | 同左 | 同左 | 同左 |

### 2.5 现有 6 个 CSS 变量的替换映射

位置：`frontend/app/globals.css:5-12`。

| 旧变量 | 旧值 | 现用途（证据） | 新 token | 新值 | 理由 |
| --- | --- | --- | --- | --- | --- |
| `--bg-primary` | `#06090E` | 全站 body 底、画布 | `--th-surface-canvas` + 新增 `--th-surface-letterbox` | `#06090E` / `#04070B` | 值保留以延续品牌黑；拆出 letterbox 让首屏出现"片门"，暗场才有构图 |
| `--bg-secondary` | `#0A1018` | Header、面板、工作台右栏 | `--th-surface-stage` | `#0A1018` | 值保留，但语义改为"舞台台面"；卡片不得再用它，否则层级塌陷 |
| `--bg-tertiary` | `#111925` | 卡片/hover/区块底 | 废弃，拆为 `--th-surface-raised` + `--th-surface-hover` | `#0E1520` / `#131C28` | 旧值 L*8.55 夹在台面 4.5 与边框 15.75 之间，所有卡都"浮着"；新值形成 2.1/3.4 的稳定亮度阶 |
| `--text-primary` | `#F4F4F5` | 标题正文 | `--th-content-primary` | `#F2F5F9` | 降 1% 亮度并加 2% 冷偏，匹配 135° 冷白主光；对比度仍 17.5:1 |
| `--text-secondary` | `#A1A1AA` | 说明文字、次级信息 | 拆为 `--th-content-secondary` + `--th-content-tertiary` | `#AEB9C8` / `#8C98AA` | 旧值同时承担"正文"和"元数据"，导致 10px 元数据滥用；新值 9.6:1 / 6.5:1，两级可辨 |
| `--border-color` | `#27272A` | 卡片/输入/分隔 | `--th-line-hairline` + `--th-line-strong` | `rgb(255 255 255 / 8%)` / `16%` | 实色灰线是"线框稿"观感的源头；改为从主光派生的半透明发丝线，且只用于交互边界 |

### 2.6 现状类名的替换映射

| 旧类名 | 实测次数 | 新 token/规则 | 理由 |
| --- | --- | --- | --- |
| `text-[10px]` | 123 | `label-3` 12px（中文）/ `mono-meta` 12px（数字） | 10px 中文在任何 DPI 下都无法稳定识别；12px 是硬地板 |
| `text-[11px]` | 185 | `label-2` 13px 或 `label-3` 12px | 11px 只差 1px 却让整页显廉价；统一并入 12/13 |
| `text-zinc-500`(#71717A) | 200 | `content-tertiary`(#8C98AA) 或 `content-secondary` | 旧值对画布 4.13:1、对台面 3.95:1，低于 4.5:1；新值 6.5:1 |
| `prose-sm`（14px 正文） | 聊天气泡/Markdown | `body-2` 15/26（中文） | 中文正文 14px 偏小；15px 是可用下限 |
| `border-zinc-800/50`、`border-white/10` | 全站面板 | 删除；改用 `surface` 亮度阶 + `edge-light` | 去掉"每个区块一圈线"的线框感 |
| `rounded-xl`(12)/`rounded-2xl`(16) 用于卡片 | 全站 | `radius-3` 8px（卡片）/ `radius-4` 12px（舞台） | 收小圆角，减少"气泡 SaaS" |
| `bg-brand-600/15` 彩色底 | 审计/Loop 按钮 | `signal` 12% 或 `light` 10%，且仅用于状态 | 彩色底大面积出现会破坏单光源 |
| `animate-pulse/bounce` 于头像/加载 | 36 处 | 仅保留 spinner；其余改 `ambient-light`（4–8s，透明度 Δ≤0.15） | 弹跳是"表演"，不是"待机" |

### 2.7 Tailwind 主题扩展草案（只定义，不在本次改代码）

```ts
// tailwind.config.ts 目标形态（review 用，勿直接套用旧 components）
theme: {
  extend: {
    colors: {
      surface: { canvas: "var(--th-surface-canvas)", stage: "var(--th-surface-stage)",
                 raised: "var(--th-surface-raised)", hover: "var(--th-surface-hover)" },
      content: { primary: "var(--th-content-primary)", secondary: "var(--th-content-secondary)",
                 tertiary: "var(--th-content-tertiary)" },
      line:   { hairline: "var(--th-line-hairline)", strong: "var(--th-line-strong)" },
      light:  { 1: "var(--th-light-1)", 2: "var(--th-light-2)", 3: "var(--th-light-3)" },
      signal: { success: "var(--th-signal-success)", warning: "var(--th-signal-warning)",
                danger: "var(--th-signal-danger)", info: "var(--th-signal-info)" },
      role:   { cto: "var(--th-role-cto)", designer: "var(--th-role-designer)",
                ops: "var(--th-role-ops)", user: "var(--th-role-user)",
                interviewer: "var(--th-role-interviewer)" },
    },
    borderRadius: { sm: "2px", DEFAULT: "4px", md: "8px", lg: "12px", xl: "16px" },
    fontSize: { /* 用第 3 节语义阶梯，禁止裸 px 类 */ },
    transitionDuration: { 0: "80ms", 1: "120ms", 2: "280ms", 3: "560ms" },
    transitionTimingFunction: { state: "var(--th-ease-state)", enter: "var(--th-ease-enter)",
                                exit: "var(--th-ease-exit)", scene: "var(--th-ease-scene)" },
  }
}
```

同时把 `dark-*`、`brand-*`、`accent-*` 标记为 deprecated（保留但不再新增引用），在 lint/CI 阶段用脚本阻断新用法。

---

## 3. 排版阶梯

### 3.1 字体方案（可商用 / 可自托管 woff2 / 子集化）

| 角色 | 字体 | 许可 | 体积与加载策略 |
| --- | --- | --- | --- |
| 展示中文 | **思源宋体 Source Han Serif SC** 600/700 | SIL OFL 1.1，可商用、可子集、可自托管 | 只用于 H1/H2/大数字短语；按页面文案做**静态子集**（≤200 字），woff2 单文件 25–60KB，`preload` 仅落地页 1 个 |
| 展示备选 | **得意黑 Smiley Sans**（单字重） | SIL OFL 1.1 | 语气更"海报/年轻"，子集 60–120KB；与思源宋体二选一，不得同页混用 |
| UI 中文 | 系统栈：`PingFang SC` / `Hiragino Sans GB` / `Microsoft YaHei` / `Noto Sans SC` | 系统字体，0 字节 | 正文/标签/后台全用它；跨平台一致性要求高时再加载 Noto Sans SC（OFL）切片 |
| UI 拉丁 | **Inter** variable（现有 next/font） | SIL OFL 1.1 | next/font 构建期自托管，latin 子集约 45–55KB；`--font-inter` 保留 |
| 等宽/数字 | **JetBrains Mono** 400/500 | SIL OFL 1.1 | 只子集 ASCII+数字（约 20–25KB）；若只用于数字，可改用 Inter `font-variant-numeric: tabular-nums` 省掉一个字体族 |

**子集化命令（示例，落地时执行）**

```bash
# 展示中文：从落地页/产品页文案提取字形，再做静态子集
pyftsubset SourceHanSerifSC-Bold.otf \
  --text-file=design-audit/fonts/display-glyphs.txt \
  --flavor=woff2 --output-file=public/fonts/sh-serif-display.woff2 \
  --no-hinting --desubroutinize --layout-features='kern'
```

规则：

- 展示字体**不得**用于用户生成内容（问题文本、会话标题），否则子集失效、被迫加载全量 8–10MB 中文字体。
- 正文中文**不加载 webfont**，用系统栈；这是首屏预算的关键决定。
- 首屏字体预算 ≤120KB：Inter latin（≈50KB）+ 展示子集（≈40KB）+ 等宽（0 或 25KB）。
- 自托管路径 `public/fonts/`，`font-display: swap`，仅展示字体 `preload`；禁止运行时请求 Google Fonts（next/font 已规避）。
- 保留 OFL LICENSE；若字体含 Reserved Font Name，子集后必须改名。

### 3.2 中文排版四档（硬约束：正文 ≥15px，标签 ≥12px）

| 层级 | Token | 用途 | 字号/行高 | 字重 | 字距 | 行长上限 | 字体 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 展示 | `display-1` | 落地页 H1、审计结论大标题 | 72/76（移动 40/44，`clamp(40px,6vw,72px)`） | 700 | +0.01em | ≤16 字/行，最多 2 行 | 思源宋体 |
| 展示 | `display-2` | 副标题、章节大标题 | 56/62 | 700 | +0.01em | ≤18 字/行 | 思源宋体 |
| 展示 | `display-3` | 幕标题、数字短语 | 44/50 | 600 | 0 | ≤20 字/行 | 思源宋体 |
| 标题 | `title-1` | 区块标题（“六维审计”） | 36/44 | 600 | 0 | ≤20 字/行 | 系统/思源黑体 |
| 标题 | `title-2` | 卡片组标题、阶段名 | 28/38 | 600 | 0 | ≤22 字/行 | 系统 |
| 标题 | `title-3` | 中段标题（题眼/引导句） | 24/34 | 600 | 0 | ≤24 字/行 | 系统 |
| 标题 | `title-4` | 小节标题、面板头 | 20/30 | 600 | 0 | ≤26 字/行 | 系统 |
| 正文 | `body-1` | 首屏导语、审计问题、报告正文 | 17/30（1.76） | 400 | +0.01em | ≤34 字/行 | 系统 |
| 正文 | `body-2` | 常规正文、聊天气泡、说明 | 15/26（1.73） | 400 | +0.01em | ≤34 字/行 | 系统 |
| 标签 | `label-1` | 按钮、面板头、字段名 | 14/22 | 400/700 | +0.02em | 不限制（≤30 字） | 系统 |
| 标签 | `label-2` | 席位副标题、状态、元信息 | 13/20 | 400 | +0.02em | ≤36 字 | 系统 |
| 标签 | `label-3` | 最小标签、eyebrow、单位 | **12/18（硬地板）** | 400/500 | +0.04em | ≤40 字 | 系统 |
| 数字 | `mono-meta` | 版本、轮次、计数、评分 | 12/18 | 500 | +0.02em | — | JetBrains Mono / tabular |

### 3.3 拉丁排版四档

| 层级 | Token | 字号/行高 | 字重 | 字距 | 行长 | 字体 |
| --- | --- | --- | --- | --- | --- | --- |
| 展示 | `display-1` | 72/76 | 700 | −0.03em | 8–18 字符/行 | Inter |
| 展示 | `display-2` | 56/62 | 700 | −0.02em | 12–24 字符/行 | Inter |
| 展示 | `display-3` | 44/50 | 600 | −0.02em | 16–30 字符/行 | Inter |
| 标题 | `title-1` | 36/44 | 600 | −0.01em | ≤20 字符/行 | Inter |
| 标题 | `title-2` | 28/36 | 600 | −0.01em | ≤24 字符/行 | Inter |
| 标题 | `title-3` | 24/32 | 600 | 0 | ≤28 字符/行 | Inter |
| 正文 | `body-1` | 17/28 | 400 | 0 | **45–75 字符/行**（66ch） | Inter |
| 正文 | `body-2` | 15/24 | 400 | 0 | 45–75 字符/行（66ch） | Inter |
| 标签 | `label-eyebrow` | 12/18 | 500 | **+0.08em，全大写** | ≤24 字符 | Inter |
| 数字 | `mono-meta` | 12/18 | 500 | +0.02em | — | JetBrains Mono |

行长换算：中文 34 字 ≈ 拉丁 68 字符（CJK 字符宽 ≈ 2×拉丁平均宽），因此 `max-width: 34em`（中文 17px 下约 578px）与 `max-width: 66ch`（拉丁 17px 下约 561px）视觉等宽，二者都落在 45–75 字符带内。

### 3.4 Hero → 正文的中段修复（现有断层 72px → 14/12/10px）

现状：`frontend/app/page.tsx:119` 的 H1 是 72px（`text-5xl md:text-7xl`），下一层正文是 17px（`text-base md:text-lg`），再往下直接掉到 14/12/10px。缺少 44/36/28/24 的中段，导致标题像"贴在页面上"而不是"由标题引出正文"。

**新增中段阶梯（相邻级 ≤1.33×，形成连续焦点）**

| 过渡位 | 字号/行高 | 用途 | 与上一级比 |
| --- | --- | --- | --- |
| H1 | 72/76 | 主命题（最多 2 行） | — |
| `display-2` | 56/62 | 副命题/第二行强调（可选，不用于中文长句） | 1.29× |
| `display-3` | 44/50 | 章节幕标题 | 1.27× |
| `title-1` | 36/44 | 区块标题 | 1.22× |
| `title-2` | 28/38 | 卡片组/阶段名 | 1.29× |
| `title-3` | **24/34（新中段）** | H1 与正文之间的"题眼"句：一行为什么值得看 | 1.17× |
| `title-4` | 20/30 | 正文前的小标题 | 1.2× |
| `body-1` | 17/30 | 导语/正文 | 1.18× |
| `body-2` | 15/26 | 次级正文 | 1.13× |
| `label-3` | 12/18 | 标签（地板） | — |

规则：

- 展示层到正文层必须**至少经过 2 个中间级**，禁止 72px 直接接 15px。
- 任何相邻两个排版层级的字号比 ≤1.33×；出现 >1.33× 的跳跃视为"断层"，验收不通过。
- H1 只允许 1 个，且不与 `display-2` 同时出现；中文 H1 每行 ≤16 字。

### 3.5 行长、对齐与数字规则

- 正文最大宽：`--th-measure: 720px`；中文 `max-width: 34em`；拉丁 `max-width: 66ch`；超过即分栏或收窄。
- 中文段落首行不缩进（Web 场景），段间距 ≥12px；列表项行高 1.6–1.75。
- 标题与正文的距离：`title` 下边距 ≥16px、`display` 下边距 ≥24px，且不小于标题字号 ×0.24。
- 数字一律 `font-variant-numeric: tabular-nums`；版本号、轮次、计数用 `mono-meta` 12px。
- 中文不使用 `letter-spacing > 0.04em`（会散架）；拉丁全大写 eyebrow 才允许 0.08em。
- 中英混排：中英文之间加 4px 视觉间隙（用 `word-break: keep-all` + 手写空格 `&nbsp;` 或 `text-spacing`），不在代码层做正则替换。

### 3.6 排版禁止清单

1. 禁止 `<12px` 的任何文本（含徽标、单位、版权、快捷键提示）。
2. 禁止中文正文 `<15px`（`prose-sm` 的 14px 不得用于中文段落）。
3. 禁止中文使用 `font-weight: 500/600` 作为唯一层级手段：Windows 的微软雅黑仅有 400/700，500/600 会被浏览器合成，字重不可靠；中文用 **字号 + 颜色 + 间距** 建层级，标题直接 700。
4. 禁止全大写中文（中文没有大小写）；`uppercase` 只用于拉丁 eyebrow。
5. 禁止渐变文字（`bg-clip-text`）；主光的颜色由光池/底色提供，文字只允许纯色。
6. 禁止一段文字超过 5 行不换段；超过 75 字符行宽的容器必须加 `max-width`。
7. 禁止用 `text-[10px]`、`text-[11px]`、任意 `text-[Npx]` 新写法；只允许语义字号类。

---

## 4. 材质系统

### 4.1 三档材质

| 档 | 名称 | 用于什么信息层级 | 表面 | 边缘 | 阴影/光 | 噪点 |
| --- | --- | --- | --- | --- | --- | --- |
| **M0** | 暗场 Offstage | 背景、台下信息、非焦点、片门 | `ink-0/ink-1` 纯色 + 暗角 | 无 | 无 | 页面级 2–3%，不进入正文 |
| **M1** | 舞台 Stage | 主信息层：画布列、对话区、审计问题、决策条 | `ink-2/ink-3` 纯色 + 135° 光池（≤10% 青） | 左上 1px 边缘光（渐变，非实色） | elev-1/2 | 3.5%，仅台面 |
| **M2** | 取景框 Viewfinder | 浮层/临时信息：历史抽屉、共享、命令面板、Toast、模态 | 玻璃（见 4.4） | 1px 半透明边 + 内顶高光 | elev-3/4 + blur | 2.5%，可不加 |

层级关系：**M0 永远不描边、不加模糊；M1 是页面的"正常状态"；M2 是临时的、可关闭的、最多 2 个同屏。** 若一个界面同时出现 3 个 M2，说明信息层级失控，必须把其中一个降为 M1。

### 4.2 单向光与边缘光

- **主光方向固定 135°**（左上 → 右下）。所有 `linear-gradient` 写作 `135deg`；所有 radial 光池中心落在左上 20–35% / 顶部 0–15%。
- **每屏一个主光池**：椭圆 `radial-gradient(120% 90% at 28% 0%, rgb(103 232 249 / 7%) 0%, transparent 55%)`，中心对准当屏主角（标题/问题/决策条），到 55% 处完全衰减；第二个光池只允许出现在浮层上，且面积 ≤10%。
- **边缘光只在左上/顶部**：右、下边缘不得同时发光；高光色为 `rgb(255 255 255 / 8–14%)`，不是品牌青。
- **阴影永远在右下**：`0 8px 24px -12px` 这类负 spread 收光；禁止 `shadow-[0_0_40px_rgba(34,211,238,0.4)]` 发光阴影。
- **角色灯只做灯片**：≤24px 的点/环/1px 线；同一屏最多 2 个饱和色相（主光青 + 1 个语义/角色灯）。

### 4.3 噪点叠层参数与 CSS

参数：`baseFrequency 0.8`、`numOctaves 3`、`stitchTiles`、tile **160×160**、不透明度 **3.5%（范围 2.5–4%）**、混合模式 `overlay`、**静态不参与动画**、单页最多 3 处、不得覆盖文本行。

```css
:root {
  --th-grain: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.8' numOctaves='3' stitchTiles='stitch'/><feColorMatrix type='saturate' values='0'/></filter><rect width='100%25' height='100%25' filter='url(%23n)'/></svg>");
  --th-grain-opacity: 0.035;
}

.stage-grain { position: relative; isolation: isolate; }
.stage-grain::after {
  content: ""; position: absolute; inset: 0; z-index: 0;
  background-image: var(--th-grain);
  background-size: 160px 160px;
  opacity: var(--th-grain-opacity);
  mix-blend-mode: overlay;
  pointer-events: none;
}
```

降级：`@media (max-width: 768px)` 或 `prefers-reduced-data: reduce` 时 `--th-grain-opacity: 0`，改用单一 135° 渐变。

### 4.4 玻璃/磨砂的具体 CSS

```css
.glass-panel {
  background: rgb(10 16 24 / 72%);
  -webkit-backdrop-filter: blur(20px) saturate(120%);
  backdrop-filter: blur(20px) saturate(120%);
  border: 1px solid rgb(255 255 255 / 8%);
  border-radius: 16px 16px 0 0;
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 6%),
    0 24px 64px -24px rgb(0 0 0 / 70%);
}

/* 不支持 blur 时的固态降级 */
@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .glass-panel { background: rgb(10 16 24 / 94%); border-color: rgb(255 255 255 / 12%); }
}

@media (prefers-reduced-transparency: reduce) {
  .glass-panel { background: rgb(10 16 24 / 96%); backdrop-filter: none; -webkit-backdrop-filter: none; }
}
```

参数约束：`blur 12–24px`（移动端 12，桌面 20）、`saturate 110–130%`、面板不透明度 72–80%（低于 70% 文本开始发灰）、**同屏最多 2 个**、**总面积 ≤25% 视口**、**blur 元素上不得跑 transform 动画**、**滚动列表/顶栏不得用 blur**。

### 4.5 用光分层替代 1px 描边

五类边界，各有替代法；顺序即优先级：

| 原边界 | 替代手法 | 规格 |
| --- | --- | --- |
| 卡片外框 `border border-white/10` | 亮度阶 + 内顶高光 | 底 `ink-3`，`elev-2` 的 inset 高光；与下层 ΔL* ≥2（浮层 ≥3）；**无实边框** |
| 面板分区线 | 135° 边缘光 | `::before` 用渐变描边（左上 14% → 透明 62%），仅 1px，只出现在左上 |
| 段落分隔 | film-rule | 1px `linear-gradient(90deg, transparent, rgb(255 255 255 / 12%), transparent)`；两端各留 ≥24px 透明 |
| 输入/可点容器 | 保留实线 | `hairline-strong 16%`；聚焦时换 `light-3 60%` + 2px 环；这是唯一允许持续存在的实边框 |
| 嵌套卡片 | 删除内层边框 | 内层用 `ink-2`（比外层暗）而不是描边；嵌套深度 ≤2 |

边缘光 CSS（渐变描边，不是 border）：

```css
.edge-light { position: relative; }
.edge-light::before {
  content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
  padding: 1px;
  background: linear-gradient(135deg,
    rgb(255 255 255 / 14%) 0%,
    rgb(255 255 255 / 3%) 28%,
    transparent 62%);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor;
  mask-composite: exclude;
}
```

光池 CSS（舞台底）：

```css
.stage-surface {
  background:
    radial-gradient(120% 90% at 28% 0%, rgb(103 232 249 / 7%) 0%, transparent 55%),
    linear-gradient(135deg, #0E1520 0%, #0A1018 48%, #080D14 100%);
}
```

### 4.6 性能预算与降级

**硬预算**

| 项 | 上限 | 检测方法 |
| --- | --- | --- |
| `backdrop-filter` 元素 | 同屏 ≤2，面积 ≤25% 视口，blur ≤24px，saturate ≤130% | DevTools Rendering / 自检脚本 |
| 噪点层 | 单页 ≤3，tile 160px，静态 | CSS 审计 |
| `box-shadow` | 每元素 ≤3 层，blur ≤96px，spread ≤0 | CSS 审计 |
| 长任务 | 无 >50ms 的任务（滚动/展开时） | Performance 面板 4× CPU 降速 |
| 帧率 | 1440p 下滚动工作台 10s，掉帧 <10 | Performance 面板 |
| 首屏字体 | ≤120KB（Inter + 展示子集） | Network 面板 |
| 光池 | 每屏 1 个主光池（浮层可 +1，≤10% 面积） | 视觉检查 |

**降级表**

| 档 | 触发 | 材质变化 |
| --- | --- | --- |
| A 全量 | 桌面 ≥1024px、正常 GPU | 全部 M0–M2、噪点 3.5%、光池 1 个、blur 20 |
| B 精简 | <1024px 或 `prefers-reduced-data` | 噪点仅页面级（2%）、blur 12 且仅允许 1 个 M2、阴影只用 elev-2、光池半径 −30% |
| C 固态 | `prefers-reduced-transparency` / 低端设备（GPU 黑名单）/ 无 `backdrop-filter` | **无 blur、无噪点、无环境动画**；M2 → 94% 实底；光池改平涂；仅保留 120ms 状态过渡 |

C 档不是"丑化版"，而是"剧场关灯后的静场版"：层级仍靠 L* 阶梯，不靠描边。

---

## 5. 动效语法

### 5.1 时长 / 缓动 / 节奏

| 类型 | 时长 | 缓动 | 用途 |
| --- | --- | --- | --- |
| 按压/焦点 | 80ms | `ease-state` | 按钮按下、焦点环出现 |
| 状态反馈 | **120ms** | `ease-state` | hover、选中、颜色切换、复选框 |
| 元素入场 | **280ms** | `ease-enter` | 卡片、气泡、席位、面板内容 |
| 场景转场 | **560ms** | `ease-scene` | 首屏、审计开场、Loop 轮次切换、抽屉 |

- **退出 = 入场 ×0.6**：退出 72/168/336ms，缓动 `ease-exit`；禁止退出与入场同速（会显得拖沓）。
- **stagger**：≤3 项 60ms；4–6 项 40ms；>6 项 24ms；**任何一组入场总时长 ≤560ms**（延迟总和 + 单项时长）。
- **只动 `transform` / `opacity`**；颜色/边框/阴影允许 ≤120ms 的状态过渡；**禁止**动 `width/height/top/left/margin/filter`（面板展开的高度动画是唯一登记在案的例外，见配方 3）。
- 元素入场位移 ≤12px；场景级 ≤24px；禁止缩放超过 1.06（会糊字，且像"弹窗广告"）。
- 环境动画：周期 4–8s，位移 ≤6px 或透明度 Δ≤0.15，位置限定在周边 20% 区域，正文列内为 0。

### 5.2 `prefers-reduced-motion` 降级表

| 场景 | 正常 | reduced-motion |
| --- | --- | --- |
| 首屏入场 | 4 拍 280ms + 60ms stagger | 全部 0ms 直接显示；仅保留 120ms 透明度淡入 |
| 卡片悬停 | translateY −2px | 无位移，仅背景洗光 120ms |
| 面板展开 | 280ms 上升 + 高度过渡 | 立即显示（高度 0ms），不做位移 |
| 专家席位入场 | 6×40ms stagger + 环亮起 | 直接显示，环常亮 |
| Loop 轮次切换 | 120ms 出 + 560ms 光带 + 280ms 入 | 120ms 交叉淡化，无光带、无位移 |
| 环境呼吸 | 6s 循环 | 全部静止 |
| 加载 spinner | 旋转 | 静态骨架 + 文案（不转） |
| 滚动 | smooth | `scroll-behavior: auto` |

现有 `globals.css:330-339` 已有全局 `1ms` 降级，保留；但需补"环境动画停止"和"骨架替代 spinner"，否则 reduced-motion 下页面只剩一堆 1ms 闪烁。

### 5.3 五个具体动效配方

**配方 1 · 首屏入场（Opening Shot）**

```css
@keyframes th-rise {
  from { opacity: 0; transform: translate3d(0, 12px, 0); }
  to   { opacity: 1; transform: translate3d(0, 0, 0); }
}
.hero-beat { animation: th-rise var(--th-dur-2) var(--th-ease-enter) both; }
.hero-beat:nth-child(1) { animation-delay: 0ms; }    /* eyebrow */
.hero-beat:nth-child(2) { animation-delay: 60ms; }   /* H1 */
.hero-beat:nth-child(3) { animation-delay: 120ms; }  /* 题眼 24px */
.hero-beat:nth-child(4) { animation-delay: 180ms; }  /* 导语 */
.hero-beat:nth-child(5) { animation-delay: 240ms; }  /* CTA */
/* 总时长 240 + 280 = 520ms ≤ 560ms */
```
Framer Motion 伪代码：`<motion.div variants={{hidden:{opacity:0,y:12},show:{opacity:1,y:0}}} transition={{duration:.28,ease:[.16,1,.3,1]}} />` + `staggerChildren: 0.06`。

**配方 2 · 卡片悬停（Light Touch）**

```css
.card {
  transition: transform var(--th-dur-1) var(--th-ease-state),
              background-color var(--th-dur-1) var(--th-ease-state);
  will-change: auto;
}
.card:hover { transform: translate3d(0, -2px, 0); background-color: var(--th-surface-hover); }
.card::before { opacity: .6; transition: opacity var(--th-dur-1) var(--th-ease-state); }
.card:hover::before { opacity: 1; }  /* 边缘光加亮，不加阴影、不缩放 */
```

**配方 3 · 面板展开（Panel Reveal）**

```css
@keyframes th-panel-in {
  from { opacity: 0; transform: translate3d(0, 8px, 0); }
  to   { opacity: 1; transform: none; }
}
.panel { animation: th-panel-in var(--th-dur-2) var(--th-ease-enter) both; }
```
高度过渡（唯一例外）：`transition: height 280ms var(--th-ease-state)`，仅用于一次性展开，且展开后移除 transition；折叠时 168ms。

**配方 4 · 审计专家席位入场（Seat Call）**

```css
@keyframes th-seat-in {
  from { opacity: 0; transform: translate3d(0, 10px, 0) scale(.96); }
  to   { opacity: 1; transform: none; }
}
@keyframes th-sweep {
  from { transform: scaleX(0); }
  to   { transform: scaleX(1); }
}
.seat { animation: th-seat-in var(--th-dur-2) var(--th-ease-enter) both; }
.seat:nth-child(1) { animation-delay: 0ms; }
.seat:nth-child(2) { animation-delay: 40ms; }
/* …6 席，40ms 步进：6×40 + 280 = 520ms */
.sweep { transform-origin: left center; animation: th-sweep var(--th-dur-3) var(--th-ease-scene) both; }
```

**配方 5 · Loop 轮次切换（Round Cut）**

```css
@keyframes th-round-out { to { opacity: 0; transform: translate3d(0, -4px, 0); } }
@keyframes th-round-in  { from { opacity: 0; transform: translate3d(0, 10px, 0); } }
@keyframes th-light-wipe { from { transform: scaleX(0); } to { transform: scaleX(1); } }

.round-exit  { animation: th-round-out calc(var(--th-dur-1)) var(--th-ease-exit) both; }
.round-enter { animation: th-round-in var(--th-dur-2) var(--th-ease-enter) 120ms both; }
.round-wipe  { transform-origin: left; animation: th-light-wipe var(--th-dur-3) var(--th-ease-scene) both; }
```
时序：0–120ms 旧轮出；120–400ms 新轮入；0–560ms 顶部 1px 光带扫过（只做一次，不循环）。

### 5.4 动效禁令

1. 禁止内容元素使用 `bounce / elastic / back` 缓动（"弹"是玩具感）。
2. 禁止无限循环的装饰动画进入正文列；`command-scan` 这类 5s 循环扫描线必须改为一次性。
3. 禁止同时动 3 个以上属性；禁止动 `filter: blur()`（移动端直接掉帧）。
4. 禁止入场与退场使用同一时长/缓动；禁止退场比入场慢。
5. 禁止用动画替代状态说明（加载必须同时有文字/骨架，不能只有 spinner）。

---

## 6. 呼吸感与自然感的可测量定义

"呼吸感"不写成形容词，写成 12 条可验收规则。每条都给出测量方式。

| # | 规则 | 数值 | 怎么测 |
| --- | --- | --- | --- |
| R1 | 相邻信息块最小间距 | ≥8px（一个 8px 阶）；段落之间 ≥12；卡片内边距 ∈ {16,20,24} | 截图量 px；CSS 检查 `gap/padding` |
| R2 | 区块纵向节奏 | 移动 ≥48px、桌面 ≥64px；大节 ≥96px；每页最多 1 次 128px "换幕" | 量首屏到下一节的空白 |
| R3 | 中文行高 | 正文行高 ≥1.6× 字号；展示 ≤1.15×；标签 1.4–1.5× | 计算 `line-height/font-size` |
| R4 | 行长 | 拉丁 45–75 字符；中文 24–38 字；正文块 ≤舞台宽 72% | 数一行字符 / 量 `max-width` |
| R5 | 留白区 | 每屏至少 1 处 ≥160×160px 无文字无边框 | 截图目测 + 矩形测量 |
| R6 | 环境动画 | 静息态无限循环元素 ≤2；周期 4–8s；位移 ≤6px 或透明度 Δ≤0.15 | 自检脚本 + 录屏 8s |
| R7 | 阅读列安静 | 正文列（居中 50% 宽）内环境动画 = 0；动画只在周边 20% | 自检脚本按 bounding box 判定 |
| R8 | 色彩预算 | 中性面 ≥90% 像素；主光青 ≤8%；每个语义/角色色 ≤2%；同屏饱和色相 ≤2 | 截图取色统计 |
| R9 | 焦点数量 | 每视口 1 个主 CTA、≤3 个高对比焦点；标题视觉重量 ≥正文 2× | 截图；对比字号×字重×颜色 |
| R10 | 容器嵌套 | 卡片嵌套 ≤2 层；同屏 M2 浮层 ≤2；滚动容器 ≤2 层 | 代码检查 |
| R11 | 边缘呼吸 | 页面左右留白 ≥24；舞台内边距 ≥24；内容不贴视口边（片门背景除外） | 量边距 |
| R12 | 运动幅度 | 入场位移 ≤12px；悬停 ≤2px；缩放 ≤1.06；同一视图无反向运动 | 录屏 + CSS 检查 |

补充两条"自然感"判据：

- **节奏不均分**：同一屏内不要所有区块等高、等距、等字号；主块与次块的高度比 ≥1.6，标题字号至少跨 2 级。
- **材质不均质**：M0/M1/M2 三档必须在同一页出现（背景/舞台/浮层），否则页面像一张平面图；但 M2 只能出现在"临时信息"上。

### 6.1 一键自检脚本（浏览器 Console）

```js
(() => {
  const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const all = [...document.querySelectorAll('*')].filter(visible);
  const sizes = [];
  all.forEach(el => { const s = getComputedStyle(el);
    [...el.childNodes].forEach(n => { if (n.nodeType === 3 && n.textContent.trim()) sizes.push(parseFloat(s.fontSize)); }); });
  const looping = all.filter(el => { const s = getComputedStyle(el);
    return s.animationName !== 'none' && s.animationIterationCount === 'infinite'; });
  const glass = all.filter(el => (getComputedStyle(el).backdropFilter || 'none') !== 'none');
  const bordered = all.filter(el => { const s = getComputedStyle(el); const r = el.getBoundingClientRect();
    return r.height > 80 && parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle === 'solid'; });
  const centered = looping.filter(el => { const r = el.getBoundingClientRect();
    return r.left < innerWidth * .75 && r.right > innerWidth * .25; });
  console.table({
    minFontPx: Math.min(...sizes),
    textRunsUnder12: sizes.filter(n => n < 12).length,
    loopingAnimations: looping.length,
    loopingInReadingColumn: centered.length,
    backdropFilters: glass.length,
    borderedBoxesOver80px: bordered.length
  });
})()
```

通过线：`minFontPx ≥ 12`、`textRunsUnder12 = 0`、`loopingAnimations ≤ 2`、`loopingInReadingColumn = 0`、`backdropFilters ≤ 2`、`borderedBoxesOver80px ≤ 2`（仅输入/焦点容器）。

---

## 7. 四个页面的视觉处方

每条一句、可直接改、可验收。

### 7.1 落地页（`frontend/app/page.tsx`）

1. H1 去掉 `bg-gradient-to-r ... bg-clip-text`（第 121 行），改纯 `paper-0`；颜色交给 H1 后方的单光池，文字不发光。
2. 字号全部上移一档：3 个 `text-[10px]` 徽标/统计标签 → `label-3` 12px；导语 16/18px → `body-1` 17/30；页脚 11px → 12px；全页 `<12px` 归零。
3. H1 与导语之间加一行 `title-3` 24/34 的"题眼"（例："四位专家 · 六维审计 · 一次可交付的决策"），补上 72→17 的中段。
4. Command panel 删除 `command-panel::before` 的 125° 高光渐变与 5s 无限 `command-scan` 扫描线；改为 `stage-surface` + `edge-light`，扫描线只在首屏入场时扫一次（560ms）。
5. `landing-grid` 72px 网格改为 96px、透明度 3%→2%、mask 提前到 60% 结束；或直接删除网格，只保留暗角（避免"CAD 线框"感）。
6. 专家 2×2 网格的 `gap-px + bg-white/10`（第 175 行）改为 24px 间距、无分隔线；角色色只保留 6px 圆点/40px 头像环。
7. 五步工作流（第 268 行）去掉外层 `border + bg-white/10` 拼接线，改为 5 个无边框舞台块 + 24px 间距；序号 12px mono `paper-3`，标题 20/30。
8. 两个 CTA 高度 48 保留，圆角 8→4；删除 `shadow-lg shadow-cyan-950/40`（彩色阴影），改 `elev-2` 无色阴影 + 2px 焦点环。
9. 首屏加 letterbox：`main` 顶部/底部各 40px 的 `ink-0` 遮带，暗角从 54% 降到 40%，让第一屏像"片门"而不是"网页"。
10. 全页只保留 2 处拉丁 uppercase eyebrow（第 116、257 行），字距 0.08em、12px；不允许再出现第 3 处。

### 7.2 工作台（`session/[id]/page.tsx` + `Header.tsx` + `ChatPanel` + `CanvasPanel`）

1. 顶栏统一 56px（现在 `Header` 是 `h-14` 56，审计页 52）；底 `ink-1` 92% + 1px `hairline`，**删除 `backdrop-blur`**（顶栏覆盖滚动列表，是掉帧源）。
2. 工作台双栏比例固定：画布弹性、右栏 `--th-rail-chat` 440/480；中间分隔用 1px `divider` 渐变线或 16px 间距，不用 `border-zinc-800/50`。
3. 工作台加载态/空态同时叠加 `bg-mesh + bg-grid`（第 82、287 行），正常态（第 141 行）也叠了 `bg-mesh`；三层纹理属装饰过载，全部收敛为 `ink-1` + 1 个 135° 光池。
4. 聊天气泡正文从 `prose-sm`(14px) 升到 `body-2` 15/26；气泡宽 `max-w-[75%]` → 34em/68ch；底 `dark-800/60` + 边框改为 `ink-3` + `elev-2`，无边框，圆角 8/尾角 2。
5. 角色名 13/18 600 + 角色灯 6px 点；`AiGeneratedBadge` 的 10px 文案升 12px，且同一条消息只出现一次。
6. 画布 9 种节点色收敛为 4 组：问题/风险（warm）、方案/决策（青）、假设/问题（纸灰）、实验/证据（success）；每节点彩色填充 ≤10%，其余为 `ink-3`。
7. 加载态 4 个头像的 `animate-bounce`（第 93 行）改为 6s 呼吸（透明度 0.55↔1，位移 0）或静态 + 1 条一次性扫光；加载页同时保留文字说明（不能只有头像跳）。
8. 会话级入口条（审计/Loop，第 148、187、213 行）三行都是 `border-b + py-1.5` 的"公告条"，合并为 1 行 40px 的"下一步"决策条：左侧 13px 文案、右侧 1 个主操作；其余入口收进顶栏菜单。
9. 输入区：底 `ink-2` 92% + 顶部边缘光，去掉 `border-t`；输入 15px、`min-h-[44px]`；发送按钮 40×40、圆角 4、仅在聚焦/有内容时点亮主光青。
10. 消息列表节奏：同角色连续消息内间距 8px、不同角色间距 16px；阶段分隔用 film-rule 渐变线，不用实线；空态一行 15px + 一行 12px，居于 ≥160px 留白中。

### 7.3 审计页（`session/[id]/audit/page.tsx` + `AuditViews.tsx` + `AuditUiKit.tsx`）

1. 内容宽度从 `max-w-3xl`(768) 收到 `--th-measure` 720px，左右 `gutter 32`；问题正文 `17/30`，每行 ≤34 字。
2. 六个维度不再用 6 张彩色边框卡（`sm:grid-cols-2` 那张），改成一张舞台台面上的 6 行"席位表"：维度名 13/18 600、状态 12px 灯点 + 文字、证据数 12px mono；行高 40。
3. 专家席位：头像 48、1px 角色灯环（40% 透明）；标题「专家审计」14/20 600；版本 `vX` 12px mono；状态 chip 高 22、12px。
4. 每条审计问题是一个"舞台"：题干预 17/30、最多 34 字/行；追问/上下文 15/26；回答框 15/26、`min-h 120`；同一屏只允许 1 个问题主舞台。
5. 六维进度改成一行 `mono-meta`：`已回答 3 · 六维覆盖 3/6 · 上限 18`；进度条 4px 槽 / 3px 填充、无发光；禁止同时出现第二个百分比。
6. 状态色统一映射 `signal-*`：created/opening 用纸灰、active 用主光、closing 用 warning、completed 用 success、failed 用 danger；12px 文本一律用 300/400 级（禁止 500 级）。
7. 顶栏 56px、`ink-1` 92% 实底 + 底部 `hairline`，删除 `backdrop-blur`；返回链接 13px，聚焦环 2px。
8. 报告区：`Section` 的 `rounded-xl border + p-4` 改为无边框舞台块（`ink-3`、radius 8、pad 24、elev-2），标题 20/30 600 + film-rule，段落 15/26；维度评估行最小高 40。
9. 操作区最多 1 个 primary + 1 个 ghost；危险操作只用 danger 12% 底 + danger 文本，不再与 amber 同时出现（现有 11 个 `BTN_*` 常量收敛为 4 类 × 3 尺寸）。
10. 「未生成」空态统一为：一行 13px `paper-3` + 一句下一步动作；同一屏不得重复出现 3 次以上"未生成"。

### 7.4 Loop 页（`session/[id]/loop/page.tsx` + `LoopUiKit.tsx` + `LoopViews.tsx` + `LoopBars.tsx`）

1. 五阶段 stepper（创意发散→假设验证→方案开发→测试验证→评分复盘）用一条 1px 渐变连接线 + 5 个 8px 灯点；当前节点 = 主光核心 + 24px 4% 光晕；已完成 = `paper-3` 实心；不再为每个阶段做一张描边卡。
2. 轮次切换用配方 5 的"剪辑"：旧轮 120ms 出、顶部 1px 光带 560ms 扫过、新轮 280ms 入；轮次号用 12px mono，禁止对大数字做脉冲。
3. 评分卡七维（功能可用性/技术可行性/用户价值/风险与验证/交付完整度/可测试性/文档与交接）用 7 行横条：维度名 13、3px 条、分数 20–24 tabular；总分 44/50 展示级；**不用雷达图**（七边形在多轮对比中不可读）。
4. 吸底决策条：`ink-2` 95% + 顶部边缘光 + `elev-3`，最多 3 个动作（继续迭代/交付/停止），主按钮 44、verdict chip 12px；禁止整条用彩色底。
5. 产物区（MVP 规格/假设检验/原型代码/测试报告/评分卡/执行记录）每类一个舞台：标题 20/30、元信息 12 mono、正文 15/26；同类产物不得再嵌套卡片。
6. 阶段状态色只用 3 类：进行中=主光、已完成=success、失败=danger；pending 用 `paper-3` 实心小点，不用虚线，也不用 `animate-pulse` 待机点。
7. 进度只用两层：顶部整体 3px 条 + 当前阶段 2px 条；每屏最多 1 个百分比数字，其余用"3/5"这种分数。
8. 沙盒面板做成 `ink-0` 终端面：12/20 mono、行号 `paper-5`、最多 3 行强调色（命令/成功/失败）；滚动区高度 ≤480px，双层滚动只允许这里。
9. 页面纵向节奏：区块间 24，卡片内 20，整页最多 2 个主按钮；五阶段全部展开时，用户不滚动也能看到当前阶段与下一步。
10. 顶栏与工作台一致 56px + `hairline`；Loop 标题 20/30 600；阶段标签 13；删除任何 `tracking-wide` 的 10px 全大写英文。

---

## 8. 验收清单（10 条，浏览器里逐条打勾）

| # | 怎么做 | 通过标准 |
| --- | --- | --- |
| 1 | 在落地页/工作台/审计页/Loop 页分别跑 6.1 自检脚本 | `minFontPx ≥ 12` 且 `textRunsUnder12 = 0` |
| 2 | DevTools 选中所有正文段落，看 `font-size` | 中文正文 ≥15px；英文正文 ≥15px；无 14px 中文段落 |
| 3 | 用对比度插件抽查 `paper-2/3` 文本、角色名、状态 chip | 全部 ≥4.5:1（禁用态除外）；`#71717A` 旧灰不再作为正文色 |
| 4 | 自检脚本 + 目测浮层 | `backdropFilters ≤2`，且二者面积合计 ≤25% 视口；顶栏与滚动列表上无 blur |
| 5 | 观察静息 8 秒并数动画 | 无限循环元素 ≤2；周期 4–8s；无循环动画落在正文列；无 `bounce` 内容动画 |
| 6 | 检查任意卡片 | 默认无实边框；容器嵌套 ≤2 层；相邻表面亮度可辨（截图能看出 ΔL*） |
| 7 | OS/浏览器开启"减少动态效果"后重看四页 | 无位移/缩放/循环；仅 ≤120ms 淡入；加载有静态骨架 + 文案 |
| 8 | 浏览器缩到 320px、再放大到 200% | 无横向滚动；文字不被裁；点击目标 ≥44px；H1 不断词 |
| 9 | 键盘 Tab 走完一屏 | 每个可交互元素有 2px 主光焦点环 + 2px offset；焦点不被裁切 |
| 10 | Performance 面板 4× CPU 降速，滚动工作台/审计页 10s | 掉帧 <10；无 >50ms 长任务；首屏字体请求 ≤120KB |

附加一条（不占 10 条名额，但必须做）：**在 3001 现有构建上刷新验证，不启动新 server、不改业务代码**；本规格只作为改造合同，落地由后续批次执行。

---

## 9. 落地顺序（按依赖，不按页面）

| 批次 | 内容 | 触及文件 | 完成标志 |
| --- | --- | --- | --- |
| P0 | Token 落地 + 字号地板 | `globals.css`（变量段）、`tailwind.config.ts`、全站 `text-[10px]/[11px]` 替换 | 自检脚本 `under12=0`；L* 阶梯生效 |
| P1 | 材质：去描边、加边缘光、噪点、玻璃限额 | `globals.css` 材质段、卡片/面板组件 | 卡片无边框；`backdropFilters ≤2` |
| P2 | 动效：三档时长 + 五配方 + 降级 | `globals.css` @keyframes、页面入场、审计/loop 切换 | 静息循环 ≤2；reduced-motion 通过 |
| P3 | 四页处方逐条执行 | 落地/工作台/审计/Loop | 第 8 节 10 条全绿 |

依赖原因：字号与 token 决定所有组件的尺寸/间距；材质决定卡片是否还需要边框；动效在错误的尺寸/材质上做会返工。

---

## 10. 边界与版本

- 本规格不改任何业务代码，不新增依赖；Framer Motion 仅作为"若未来引入"的伪代码，当前实现以 CSS keyframes 为准。
- 颜色/字号/间距数值均以 `tokens.json` 为准；本文与 JSON 冲突时，以 JSON 为机器可读源，以本文为解释源。
- 版本：`THEATER/01`，2026-12-03。下一次修订触发条件：出现第 3 档材质需求（如视频/实时协作），或字号地板在 12px 下仍不可读（需评估 13px 起步）。

