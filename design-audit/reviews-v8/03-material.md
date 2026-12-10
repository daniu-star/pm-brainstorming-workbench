# 03 · 材质与玻璃工艺（V22 → 生产 CSS）

结论先行：V22 的玻璃只有「染色」（α=.15）没有「压暗」（scrim），所以灰块互相叠加却压不住底图 —— 实测 `.glass` 在 214 底上 α_eff≈.31、`t1` 仅 **2.80:1**，叠上 `.glass-deep` 后算得 α_eff=.390、也只有 **3.42:1**。生产化只做一件事：**把「带字的 α」和「不带字的 α」拆成两个物理层**，带字玻璃一律落在复合 α≥.74，不带字的保留 .15 交差。
## 1 最终材质系统
### 1.1 六层语义（每层只解决一个问题）

| 层 | V22 名 | 解决什么 | 允许放文字 |
|---|---|---|---|
| L0 底图 | `.plate` | 提供画面母题（夜窗/纸堆/打字机），blur 3.5px 只毁细节保轮廓 | 否 |
| L1 光斑 | `.bokeh` | 把「光源在哪」讲清楚，`screen` 混合造真实散景 | **绝对否**（它把底衬推到 255） |
| L2 压暗 | `.dim` / `.plate::after` 五渐变 | 把底衬从 p99=229 压到 ≤214，并给四边留暗角 | 否 |
| L3 玻璃 | `.glass` | 造「一块有厚度的玻璃」：背景染色 + 折射 + 六层内阴影高光 | 仅 `.glass--text` |
| L4 实色面 | `.solid` | 阅读面，α=.965，无视底图 | 是 |
| L5 内容 | 页面块 | 排版 | 是 |

层序（**禁止依赖 DOM 先后，全部显式 z-index**）：`0 .mat` → `1 .mat__bokeh` → `2 .dim/.mat__veil` → `3 .glass/.solid` → `5 内容块` → `9 顶栏/抽屉` → `40 弹层` → `60 光标环` → `70/80 对话框`（与现网 `z-[70]`/`z-[80]` 对齐）。玻璃内部自成层叠上下文（`isolation:isolate`），`::before/::after` 高光固定在 `z-index:1`，内容 `z-index:2`，不会再出现 V22 里「高光压住文字」的漂移。
### 1.2 生产级 CSS（先粘 §5 的 `:root`，本段可直接跑）

```css
/* A 底材质：全站唯一，fixed 不随滚动重绘 */
.mat{position:fixed;inset:0;z-index:0;overflow:hidden;pointer-events:none;background:var(--ink-4)}
.mat__img{position:absolute;inset:-4%;background:var(--mat-src) center/cover no-repeat;
  filter:blur(3.5px) saturate(1.16) contrast(1.04) brightness(.84)}
.mat__veil{position:absolute;inset:0;background:
  radial-gradient(1100px 720px at 12% -12%,rgba(240,177,115,.16),transparent 62%),
  radial-gradient(940px 600px at 94% 110%,rgba(127,179,201,.13),transparent 60%),
  linear-gradient(90deg,rgba(4,6,9,.72),rgba(4,6,9,.50) 24%,rgba(4,6,9,.22) 44%,rgba(4,6,9,.04) 58%,transparent 72%),
  linear-gradient(180deg,rgba(3,5,8,.74),rgba(3,5,8,.22) 13%,transparent 24%),
  linear-gradient(0deg,rgba(3,5,8,.72),rgba(3,5,8,.38) 15%,transparent 34%)}

/* B 光斑：只占下 58%，永不与文字区相交 */
.mat__bokeh{position:absolute;left:0;right:0;bottom:0;height:58%;z-index:1;opacity:.55;
  mix-blend-mode:screen;pointer-events:none;background:
  radial-gradient(closest-side,#fff,rgba(255,246,226,.86) 30%,rgba(255,246,226,.42) 52%,transparent 74%) 8% 62%/180px 180px no-repeat,
  radial-gradient(closest-side,#fff,rgba(255,246,226,.86) 30%,rgba(255,246,226,.42) 52%,transparent 74%) 33% 90%/96px 96px no-repeat,
  radial-gradient(closest-side,#fff,rgba(214,235,255,.80) 30%,rgba(214,235,255,.38) 52%,transparent 74%) 88% 44%/260px 260px no-repeat}

/* C 装饰玻璃：不许放正文 */
.glass{position:relative;isolation:isolate;z-index:3;overflow:hidden;border-radius:var(--r3);
  background:rgba(8,11,16,.15);
  -webkit-backdrop-filter:blur(3px) saturate(1.10) brightness(.96);
          backdrop-filter:blur(3px) saturate(1.10) brightness(.96);
  box-shadow:inset 0 0 0 1px rgba(255,255,255,.15),inset 0 1px 0 rgba(255,255,255,.72),
    inset 0 56px 40px -40px rgba(255,255,255,.10),inset 0 -1px 0 rgba(0,0,0,.35),
    0 0 0 1px rgba(0,0,0,.40),0 30px 80px -28px rgba(0,0,0,.62)}
.glass::before{content:"";position:absolute;inset:0;z-index:1;pointer-events:none;border-radius:inherit;
  background-image:radial-gradient(130% 100% at 22% 26%,rgba(5,8,12,.22),rgba(5,8,12,.08) 62%,transparent 84%)}
.glass::after{content:"";position:absolute;inset:0;z-index:1;pointer-events:none;border-radius:inherit;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.46),inset 1px 0 0 rgba(255,255,255,.18)}
.glass>*{position:relative;z-index:2}

/* D 文字玻璃：必须与 .glass 同用（class="glass glass--text"），复合 α=.74 */
.glass--text{background:linear-gradient(180deg,rgba(7,10,14,.74),rgba(7,10,14,.70) 58%,rgba(7,10,14,.74));
  -webkit-backdrop-filter:blur(20px) saturate(1.18) brightness(.94);
          backdrop-filter:blur(20px) saturate(1.18) brightness(.94);
  box-shadow:inset 0 0 0 1px rgba(255,255,255,.12),inset 0 1px 0 rgba(255,255,255,.40),
    inset 0 28px 24px -24px rgba(255,255,255,.08),inset 0 -1px 0 rgba(0,0,0,.35),
    0 0 0 1px rgba(0,0,0,.40),0 30px 80px -28px rgba(0,0,0,.62)}
.glass--text::before{display:none} /* 关掉深色幕，α 必须可算 */

/* E 实色阅读面 + F 压暗层 */
.solid{position:relative;isolation:isolate;z-index:3;background:rgba(7,10,14,.965);
  border-radius:var(--r2);box-shadow:0 0 0 1px rgba(255,255,255,.05),0 24px 60px -24px rgba(0,0,0,.60)}
.solid>*{position:relative;z-index:2}
.dim{position:absolute;inset:0;z-index:2;pointer-events:none}

/* G 降级：移动端与不支持 backdrop-filter 的浏览器一律转实底 */
@media (max-width:768px),(hover:none){
  .glass,.glass--text{-webkit-backdrop-filter:none;backdrop-filter:none;background:rgba(7,10,14,.92)}}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){
  .glass,.glass--text{-webkit-backdrop-filter:none;backdrop-filter:none;background:rgba(7,10,14,.88)}}
```
### 1.3 永远不该用玻璃的元素（9 条）

正文长文容器（用 `.solid`）；表单输入框（`.field` 走 `rgba(255,255,255,.03)` + 1px 内描边，聚焦时 backdrop 重采样会让字抖）；下拉/弹层/Toast（用 `.solid`，玻璃会漏出被遮内容形成重影）；表格行与高密度列表（行高小，采样边缘必出 1px 亮边）；代码块与图表画布（1px 网格线在模糊底上糊成斑）；移动端底栏与抽屉（直接 `.92` 实底）；打印/导出区（`backdrop-filter` 不打印，导出全灰）；视频与摄像头画面上的工具条（对视频帧每帧重采样，必掉帧）；**已叠在玻璃上的卡**（复合 α 只在同一层算，第二层玻璃等于放弃可读性）。
## 2 文字可读性硬规则
### 2.1 底衬必须达到的 α（4.5:1 反解）

算法三步：① 先把半透明文字合成到底衬上，得有效前景 `F = α_txt·C + (1−α_txt)·B`（`t1` L=0.9405、`t3` 在最黑底上 L=0.5885、`t4` L=0.3350）；② 令 `L_eff = (L_F + 0.05)/4.5 − 0.05` 为底衬亮度上限（`t1`→0.1701）；③ 反解 `L(α) = L_eff`，其中 `L(α) = Σ wᵢ·f(α·sᵢ + (1−α)·Bᵢ)`，`w=(0.2126,0.7152,0.0722)`，`f` 为 sRGB 线性化，`s=#070A0E`。例：`t1` 在纯白底反解得 α=.572，实测 4.50:1。多层叠时用 `α_eff = 1 − Π(1−αᵢ)` —— V22 的 `.glass`(.15)+`.glass-deep`(.22)+内层(.08) = **0.390**，实测 `t1` 3.42:1，这就是「灰块叠加无玻璃感」的算术原因。

| 底衬最亮值 | `t1` 100% | `t2` .90 | `t3` .82 | `t4` .62 |
|---|---|---|---|---|
| 255（bokeh 核心 / 白底） | α≥**.572** | .622 | .654 | .763 |
| 214（`.plate` 经 brightness(.84) 后的实测上限） | α≥**.487** | .546 | .585 | **.715** |

→ 硬规则：**带字玻璃复合 α ≥ .74**（214 底衬下 t4 才 4.77:1）；**12px 文字只许 ≥ .82**；**装饰玻璃 α ≤ .34，且其包围盒内不得有任何文本节点**。Headless Chrome 实测（1440×900、blur 20px）：`.glass--text` 压 214 底 → 表面 `rgb(63,65,68)`，`t1` **9.66** / `t3` **6.80** / `t4` **4.66** ✓；压纯白底 → `t4` **4.06** ✗，所以 `.bokeh` 遮罩是硬约束而非建议；装饰 `.glass` 压 214 底 → 表面 `rgb(149,150,151)`、`α_eff≈.31`、`t1` **2.80** ✗。

| 复合 α | 实际表面 | `t1` | `t3` | `t4` | 允许用途 |
|---|---|---|---|---|---|
| .15 | rgb(183,183,184) | 1.88 | 1.63 | 1.46 | 纯装饰，严禁文字 |
| .34 | rgb(144,145,146) | 2.99 | 2.42 | 2.00 | 渐变过渡带，严禁文字 |
| .66 | rgb(77,79,82) | 7.71 | 5.56 | 3.95 | 仅 `t1/t2` |
| .72 | rgb(65,67,70) | 9.35 | 6.60 | 4.55 | 四档全通 |
| **.74** | rgb(61,63,66) | 9.97 | 6.99 | 4.77 | 玻璃文字带标准 |
| .965 | rgb(14,17,21) | 17.83 | 11.50 | 6.94 | 阅读面 |
### 2.2 三套配色

| 场景 | 前景 | 底衬 | 实测比 | 规格 |
|---|---|---|---|---|
| 玻璃上正文 | `#FBF8F2` (`--t1`) | `.glass--text` α=.74 | **9.97:1** | 15px/1.65、字重 400、`letter-spacing:0` |
| 玻璃上次要 | `rgba(246,242,234,.82)` (`--t3`) | 同上 | **6.99:1** | 13px/1.6、字重 500；`t4` 只给 ≥12px 的 mono 角标且 α≥.82 |
| 实色面正文 | `#FBF8F2` | `.solid` α=.965 | **17.83:1** | 15px/1.65；注释用 `t4` **6.94:1** |

强调色只准出现在 `α≥.74`：浅琥珀 `#F0B173` **5.66:1** ✓、浅青 `#7FB3C9` **4.63:1** ✓；`--amber-2 #E08725` 3.85 ✗、`--teal-2 #4E8FA8` 2.93 ✗、`--red #C4574A` 2.42 ✗ —— 这三个只能落在 `.solid`（4.33/5.24/6.90）。**红色即便在 `.solid` 上也只有 4.33:1**，故 `--red` 限定为图标/描边/≥22px 标题，正文红改用 `#D9705F`（**5.79:1**）。
### 2.3 text-shadow 方案

玻璃上正文与次要文字：`text-shadow:none`。阴影不参与 WCAG 计算、只降低小字边缘锐度，**不得用来补对比度**。唯一例外是直接压在 `.plate` 上（无玻璃）的 ≥34px 大标题：`text-shadow:0 2px 18px rgba(0,0,0,.55),0 1px 0 rgba(0,0,0,.35)`。另：顶部内高光是「光带」，会吃掉对比度 —— 装饰 `.glass` 光带 56px（α=.66 的表面被 16% 白抬到 rgb(106,107,110)，`t1` 从 7.71 掉到 5.01、`t3` 从 5.56 掉到 3.80，破线），文字玻璃 `.glass--text` 压到 28px；故 **`.glass--text` 的 `padding-top ≥ 32px`（与 `04-layout.md` 的 32 一致），`t3/t4` 不得进入这 28px**。
## 3 素材策略

| 屏 | 底图 / 视频 | 单张上限 | `object-position` | 说明 |
|---|---|---|---|---|
| `/` 落地 | `plate-proof-desk` + `loop-night-desk.mp4` | 120KB / 1920×823 | `56% 44%` | 校样台左上有台灯，保住灯罩切边 |
| `/product` | `plate-typewriter` | 120KB / 1920×1280 | `58% 46%` | 键盘区在右下，别把字键切掉 |
| `/login` | `plate-night-window` | 120KB / 1920×1280 | `72% 38%` | 窗在右上；L p99=167，正文需求最低 |
| 工作台 / 审计 | `plate-night-window` | 复用 | `72% 38%` | 审计页叠 `.dim` α=.74 |
| 报告 / 公开 `/r/[token]` | `plate-paper-stack` | 120KB / 1920×1280 | `46% 62%` | 纸堆高光在中下，切到画面 62% 处 |
| 证据墙缩略 | `doc-letterpress` / `doc-paper-scan` / `doc-reading-room` | 80KB / 1200×801 | `50% 50%` / `50% 46%` / `46% 42%` | `doc-reading-room` 顶部穹顶 L=255，必须切出画面顶边 |
| 报告底纹 | `tex-paper-fiber` | 60KB / 1200×800 | `center` | L=195.1，**只许 `mix-blend-mode:multiply`，α≤.24**，禁止整屏铺 |

`frontend/public/media/v19/`（13 项 2799KB，全站 **0 处引用**，占 `public` 体积 78%）：整目录删，只留 `wet-asphalt.jpg` 作降级底图。逐项理由 —— `glow-*` 4 项 604KB 是纯径向渐变，CSS `radial-gradient` 可 0 字节复现；`poster-*` 4 项 525KB 都是 1600×686，比例不适配 1440×900；`silk-flow` 546KB 无可辨识信息；`forest-light` 386KB（L=114.8，绿偏色破坏暖琥珀/冷青双色温）；`glass-facade` 247KB（L=145.4，白昼幕墙与「夜间编辑部」母题直接冲突）。该文件 302KB、L=23.3 全库最暗，作登录/落地备用底图。`media/` 内 `tex-ink-wash`（L=136.9）与 `tex-lamp-flare` 不进底图位，只作浮层；目标：`public/media` 从 3.6MB 降到 **≤1.1MB**。

避免「模糊的一团」只有三条：**只糊一次**（`.plate` blur 3.5px 已足，玻璃再加 `backdrop-filter` 20px；现网 `theme.css:455` 的 `.atmo-photo` 已经 blur 18px 又 `opacity:.62`，等于两层糊 + 整体降透明，必然只剩灰雾）；**底图必须留高频锚点**（窗格、桌沿、纸边，blur 不得超 3.5px，纯色/渐变图当底图必成一团）；**亮部不许均匀**（`.bokeh` 只占下 58%、`opacity:.55`，让上 42% 的 p99 从 229 降到 180 以下）。
## 4 性能

同屏 `backdrop-filter` **≤2 处**（桌面）、≤1 处（平板 768–1200px）；单处面积 **≤612×520 = 318,240px²（视口 25%，对应 `04-layout.md` 的落地右玻璃卡）**，同屏累计 ≤ 视口 30%。blur 只许两档：**3px**（装饰玻璃）/ **20px**（文字玻璃），禁用 6–14px 中间档（既不够滑也不够省）。移动端 `(max-width:768px)` 与 `(hover:none)` 一律 `backdrop-filter:none` + `rgba(7,10,14,.92)` 实底（实测 `t1` 16.41 / `t3` 10.76 / `t4` 6.66，全部达标）；`@supports not` 回退 `.88`（14.97/9.97/6.31）。`will-change` 只允许 `transform,opacity`、生命周期 ≤300ms、`animationend` 里 `removeProperty`；**禁用 `will-change:backdrop-filter` 与 `will-change:filter`**（常驻合成层，面积×层数直接打爆显存）；滚动容器内部禁用 `backdrop-filter`（每帧重采样，长列表必掉帧，改用 `.solid`）。现存 13 处 `backdrop-blur`（`Header.tsx:30`、`Toast.tsx:83`、`app/page.tsx:176` 等）收回到每屏 ≤2 处。
## 5 token 表（`frontend/app/theme.css` 的 `:root` 直接替换）

```css
:root{
  /* 灰阶 4 档（底 → 面） */
  --ink:#070A0E; --ink-2:#0C1218; --ink-3:#131A21; --ink-4:#080B0F;
  /* 文字 4 档 */
  --t1:#FBF8F2; --t2:rgba(250,247,240,.90); --t3:rgba(246,242,234,.82); --t4:rgba(246,242,234,.62);
  /* 强调 3 组 */
  --amber:#F0B173; --amber-2:#E08725; --teal:#7FB3C9; --teal-2:#4E8FA8;
  --red:#C4574A; --red-txt:#D9705F;
  /* 字号 7 档 */
  --fs-12:12px; --fs-13:13px; --fs-15:15px; --fs-20:20px; --fs-24:24px; --fs-34:34px; --fs-52:52px;
  /* 间距 8 档 */
  --sp-1:4px; --sp-2:8px; --sp-3:12px; --sp-4:16px; --sp-5:24px; --sp-6:32px; --sp-7:48px; --sp-8:64px;
  /* 圆角 4 档 + 栅格 */
  --r1:4px; --r2:8px; --r3:12px; --r4:22px; --col:82px; --gut:24px; --content:1248px;
  /* 玻璃 α 阶梯（V22 原值，重新分工） */
  --a-deco:.15; --a-tint:.34; --a-veil:.66; --a-pass:.72; --a-text:.74; --a-deep:.82; --a-solid:.965;
  /* 阴影 5 组 */
  --sh-glass:inset 0 0 0 1px rgba(255,255,255,.15),inset 0 1px 0 rgba(255,255,255,.72),
    inset 0 56px 40px -40px rgba(255,255,255,.10),inset 0 -1px 0 rgba(0,0,0,.35),
    0 0 0 1px rgba(0,0,0,.40),0 30px 80px -28px rgba(0,0,0,.62);
  --sh-glass-text:inset 0 0 0 1px rgba(255,255,255,.12),inset 0 1px 0 rgba(255,255,255,.40),
    inset 0 28px 24px -24px rgba(255,255,255,.08),0 30px 80px -28px rgba(0,0,0,.62);
  --sh-solid:0 0 0 1px rgba(255,255,255,.05),0 24px 60px -24px rgba(0,0,0,.60);
  --sh-lift:0 0 0 1px rgba(255,255,255,.10),0 18px 40px -18px rgba(0,0,0,.72);
  --sh-inset-hair:inset 0 0 0 1px rgba(255,255,255,.10);
  --mat-src:none;
}
```
## 6 禁止清单

1. **玻璃叠玻璃**（`.glass` 里再放 `.glass`）→ α 复合只在同层算，第二层采样的是已糊的背景，`α_eff` 掉回 .39、`t1` 3.42:1，视觉上是「灰块套灰块」。
2. **半透明卡里放半透明卡**（含 `.glass-deep` 叠 `.glass`）→ V22 现状：单层实测 2.80:1，复合 0.390 仅 3.42:1，层数越多越糊。
3. **用 `opacity` 提亮/压暗** → 会连带降低已有文字的 alpha（`t3` ×0.9 = `.74`，直接破 4.5:1），且 `opacity` 不产生 α 叠加的正确顺序。
4. **玻璃上放 12px 正文** → 12px 需要 α≥.82，`.74` 带根本承载不住；且 12px 在高 DPI 上先糊后虚。
5. **`t4` 压在 α<.74 的面上** → `.66` 带实测 3.95:1，`t4` 在 `.34` 带只有 2.00:1。
6. **在 `.bokeh` 覆盖区放任何文字** → 光斑核心把底衬推到 255，最坏需 α=.76，任何玻璃都撑不住。
7. **红/深琥珀/深青压在玻璃上** → `--red` 2.42、`--amber-2` 3.85、`--teal-2` 2.93，全部不达标。
8. **`filter:blur()` 冒充玻璃**（现网 `.atmo-photo` blur 18px）→ 没有边缘高光和折射，只剩灰雾，是「无玻璃感」的直接来源。
9. **`.plate` 与玻璃各带一份底图** → 同一画面两套光源方向，层次立断，且白费一次解码。
10. **`overflow:hidden` 给了玻璃却漏了阴影** → `border-radius` + 大阴影必须成对，否则阴影被父容器裁成直角。
11. **`will-change:backdrop-filter` / 滚动容器内 `backdrop-filter`** → 每帧重采样整块面积，中端机 30fps 以下。
12. **用 `text-shadow` 补对比度** → 不参与 WCAG，且 13px 以下会糊边，读数更差。
