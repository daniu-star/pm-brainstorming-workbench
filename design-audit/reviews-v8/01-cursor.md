# V22 · 鼠标光标方案（01 · 交互与光标）

范围：`.ardot/v22src/01-05*.html`（5 屏 1440×900，grep `cursor|mix-blend` 仅命中 5 处 `.bokeh`，原型里没有光标规则）+ `frontend/app/theme.css:518-577,691-708` + `frontend/components/motion/CursorSpotlight.tsx:1-86` + `frontend/lib/interaction/index.ts:1-242`。结论：光标只存在于实现层，原型没定过，这一版正好一次定死。

## 一、现状四个硬伤（先拆「已有方案」）

1. **名字叫环，画出来是实心点**：`theme.css:545-556` `.cursor-ring` 是 6×6、`background: rgba(245,169,82,.6)`、无 `border`；`:696-701` `.cursor-hot` 只改 `border-color`（没有 `border-width/style`，死代码），背景反而降到 `.10`。热态实际是「22px 半透明实心盘」。
2. **放大走 width/height**：`:692-694` 过渡 `width,height,background-color`，`:697-698` 写 `22px` —— 每次悬停触发布局+重绘，直接违反本仓库自定的「只动 transform/opacity」（`interaction/index.ts:6`）。
3. **阻尼绑死帧率**：`CursorSpotlight.tsx:36,38` 写 `gx += (tx-gx)*0.16` / `*0.42`。60Hz 口径下等效时间常数 tau≈96ms / 31ms；120Hz 屏每帧步长减半，同样 0.16 的实际 tau 变成 ≈48ms —— 同一份代码在两块屏上手感不同，且低端机在 120Hz 上更累。
4. **光斑没有混合模式、层级还低**：`theme.css:535-540` 只是琥珀 alpha 叠一层，压在玻璃卡（`02-workbench.html:54-57` `rgba(8,11,16,.15)+backdrop-filter:blur(3px)`）上等于加了一层灰雾，读起来是「脏」不是「灯」；`:525` `z-index:60` 又低于 `BriefCard.tsx:370` 的 `z-[70]` 与 `AuthDialogHost.tsx:77` 的 `z-[80]`，一开弹窗环与光一起消失——恰是最需要指针反馈的时刻。

## 二、三个候选

### 方案①「灯下校样」（原生光标 + 光斑 + 校样环）——**选它**
- 视觉形态：系统箭头保留；260px 暖光斑（screen）+ 18px 环、1.5px 描边、琥珀 0.42；可点态环 26px / 0.72；不做任何箭头替换。
- 实现：跟随 DOM 层。两层 `position:fixed`（光斑层 z 55、环层 z 90），只写 6 个 CSS 变量，零全局 `cursor` 覆盖（仅 drag/busy 两条强制语义）。
- 优点：I-beam、caret、`grab/grabbing`、`col-resize`、`not-allowed`、`zoom-in` 全部留在 OS 手里，一个都不用自绘；只做「加光」不改字色；`prefers-reduced-motion` 直接不渲染即可合规；改动面 5 个文件。
- 致命缺点：光斑是氛围不是定位，用户无法用它判断 1px 落点 —— 所以环必须**零延迟精确**（见第五节）；`mix-blend-mode` 全屏合成在低端机有真实成本（见降级）。
- 暗底 + 玻璃卡可读性：screen 只抬亮不洗字。光斑中心把 `#070A0E` 抬到 ≈`#2D271C`，纸白正文对比度 19.8:1 → 14.9:1，仍远超 AA；透过玻璃卡时被卡的 `brightness(.96)` 压暗一档，正确读法是「灯穿过玻璃」。

### 方案② 完全自定义 SVG 光标（`cursor:none` + 自绘）——**不选**
- 视觉：24×24 钢笔墨水笔尖箭头 + 1px 尾线。
- 实现：`cursor:none` 全局 + SVG 跟随 + 逐元素手势映射。
- 不选的具体理由：
  - **I-beam**：文本区必须整块切回 `cursor:text`，等于两套系统并存；`[contenteditable]` 的边界靠 DOM 判断，进 Shadow DOM / 跨 iframe 就失效。
  - **caret**：24px 图形会盖住 caret（插入符是落在点击点后 1–2px 的 1px 闪烁竖线），用户看不见「字从哪开始」。
  - **拖拽**：`grab/grabbing/col-resize/ew-resize/ns-resize/zoom-in/not-allowed/help` 8 种语义要自己映射，5 屏 40+ 控件穷举不完；漏一种就出现「光标说不能点、实际能点」。`setPointerCapture` 期间系统接管指针，自绘层会停在窗口边缘。
  - **高 DPI**：走 `cursor:url()` 时 Windows/Chromium 把光标位图钳在 32×32（200% 缩放下只剩 16 CSS px），热点只能定整数 CSS px，1px 偏差 = 2 设备像素；走 DOM 自绘则要自己处理 DPR 与缩放。
  - **触屏**：iOS 触摸不触发 `cursor`，长按还弹系统放大镜；`(hover:none)` 下整套自绘必须关掉，等于白做。
  - **性能**：每帧多一次 JS→样式→合成，丢掉合成器原生光标路径；低端 120Hz 掉帧。
  - **可达性**：Windows「指针大小与颜色」、macOS 指针缩放对自绘层无效，系统偏好被绕过。
  - **暗底 + 玻璃卡可读性**：琥珀描边箭头会糊在玻璃卡顶的 1px 白高光与内高光里（`02-workbench.html:58-64`），必须加倍深色描边才看得清，直接与「每屏一个强调色」冲突。

### 方案③「准星 + 取样框」编辑部母题——**不选（只局部保留）**
- 视觉：`cursor:url(crosshair.svg) 9 9, crosshair` 准星 + 52×34 取样框（四角 1px 直角括号），悬停正文时框住行首两字。
- 实现：混合（局部 `cursor:url` + 取样框走 DOM）。
- 优点：母题最直给（印刷裁切标记/校样角标），暗底玻璃上辨识度高于光斑。
- 致命缺点：准星语义是「瞄准取点」，而工作台 70% 的操作是读与写，常驻准星让人紧张；准星压在按钮上时 `pointer` 提示消失，可点性判断变慢；取样框在正文上盖 34px 半透明面，与玻璃卡 `backdrop-filter` 二次叠合，正文对比度 13.7:1 掉到 ≈9:1；文本区必须关 → 母题在 5 屏里只剩画布/图表，沦为局部装饰。
- 取舍：只在画布与图表拖点保留**原生** `crosshair`（`.cursor-crosshair` 3 处），不做全局、不做取样框。

**定案：方案①「灯下校样」v2。** 另外两条不是「不好看」，是「代价落在语义与可达性上」。

## 三、尺寸与配色（可直接抄的终值）

| 层 | 直径 | 描边 | 透明度 | 混合 | 备注 |
|---|---|---|---|---|---|
| 光斑 | 260px | — | 渐变心 a=.16 | `screen` | 无 blur、无 box-shadow，纯渐变 |
| 热光斑 | 300px | — | a=.06 | `screen` | 仅 point 态交叉淡入 |
| 环 | 18px | 1.5px | .42 | 无 | DPR 1 时降到 1px |
| 热环 | 26px（`scale(1.4444)`） | 1.5px | .72 + 填充 .06 | 无 | 只动 transform |

渐变：`radial-gradient(circle, rgb(240 177 115 / .16) 0%, rgb(224 135 37 / .05) 45%, transparent 72%)`；环 `rgba(240,177,115,.42)`；禁用换 `rgba(196,87,74,.50)`；文本态整层 `opacity:0`。

两种底上的实测差异（按 WCAG 相对亮度算）：
- `#070A0E`（L=.0030）：环混合后 `#72563C`，**2.75:1**；热环 `#AE8252`，**5.8:1**；屏幕混合对已饱和的 `#FBF8F2` 正文字零损伤。
- `#FBF8F2`（L=.948）：screen 把光斑中心算成 ≈`(252,252,247)`，色相只剩 ±5 通道、差值 **1.00:1**（等于看不见）；环只有 **1.30:1**。故纸白底必须切 `data-cursor-base="paper"`：光斑改 `multiply` + `rgb(224 135 37 / .10)`，环改 `#8A4B12` 0.62 → **2.9:1**，读法是铅笔校样圈。
- 现状没有大面积纸白面（纸白只作 t1 文字色，报告页是暗底 + `plate-paper-stack.webp`），paper 分支是给打印预览/导出截图留的兜底，不做也得留。

`screen` 而不是 `plus-lighter`：暗底中心两者只差 6–8 通道（240 vs 削顶 247），感知收益为零；纸白底 plus-lighter 三通道各自相加**立刻削到 255**，出硬边、丢色相；`plus-lighter` Firefox <101 还要 `@supports` 兜底，Chrome 上与 `backdrop-filter` 同屏会被拆成独立合成组（卡快照与整页不同源，卡边界出现一圈亮度硬边）。环不用任何 blend —— 1.5px 描边过 screen 在纸白上直接消失。

## 四、状态机

属性全部挂 `<html>`（单点写，DOM 里不散 class）：`data-cursor`、`data-cursor-base="ink|paper"`、`data-cursor-lite="0|1"`；元素级只多一个 `data-cursor-lock="native"`（iframe / `<video>` / PDF / 摄像头画面）。

| 状态 | 命中规则 | `data-cursor` | 系统 cursor | 环 | 光斑 | 过渡 |
|---|---|---|---|---|---|---|
| 默认 | 其余 | `default` | `auto` | 18 / 1.5 / .42 | 260 a=.16 | 200ms |
| 可点 | `a,button,[role=button],[role=tab],summary,label,[tabindex]:not([tabindex="-1"])` | `point` | 不改（元素自带 pointer） | 26 / 1.5 / .72 + 填充 .06 | 热光斑 300 a=.06 交叉淡入 | 140ms |
| 文本 | `input:not([type=range]),textarea,select,[contenteditable=true],[role=textbox]` | `text` | `text`（原生 I-beam） | 整层 `opacity:0`，坐标继续记、渲染停 | 同左，全关 | 120ms 淡出 |
| 拖拽 | `[draggable=true],[data-cursor-drag]` 或 pointerdown 后 180ms | `drag` | `html[data-cursor="drag"] *{cursor:grabbing!important}` | 34 / 1.0 / .55 | 300 a=.28 | 160ms |
| 禁用 | `[disabled],[aria-disabled=true]` | `blocked` | 不改（元素或遮罩自带 not-allowed） | 18 / 1.5 / `rgba(196,87,74,.5)` | 0 | 120ms |
| 加载 | `[aria-busy=true],[data-loading]` | `busy` | `html[data-cursor="busy"] *{cursor:progress!important}` | 18 / 1.0 / .5 | 260 a=.12 + 2.4s breathe（±.15） | 180ms；reduced-motion 静态 .12 |

每个状态只写 6 个变量：`--cx`、`--cy`、`--aura-o`、`--aura-s`、`--ring-o`、`--ring-s`；颜色切换与 breathe 放在 `theme.css` 的 `html[data-cursor="…"]` 规则里，不进 JS（避免 React 每帧重渲染）。

## 五、跟随算法

- **两通道**：光斑 `tau=90ms` 指数阻尼；环 **0 阻尼**，精确等于 `clientX/clientY`（环是精度通道，插值会让「落点=环心」不成立）。
- **帧率无关**：`k = 1 - Math.exp(-dt / tau)`。60Hz → k=.169，120Hz → k=.088，时间常数同为 90ms，两屏手感一致；`dt` 取 rAF 时间戳并钳到 ≤48ms（防止后台切回跳变）。
- **不慢一帧**：`pointermove` 只记坐标 + 排一次 rAF（该 rAF 在本次 paint 前执行，环写的就是本帧事件坐标）；环不做插值；`pointerdown` 再强制 snap 一次。高速移动用 `event.getCoalescedEvents()` 的最后一个样本写环，避免快速画圈时落后一帧的折线。
- **单帧一次写**：两层在同一 rAF 内写 `transform: translate3d(x,y,0) translate(-50%,-50%)`，不读布局；停帧判据 `|target-glow| < 0.5px`。
- **120Hz**：时间常数已吸收差异；额外让 `will-change:transform` 只在悬停期间保留，idle 8s 后移除，避免长驻合成层。
- **低端降级**：`deviceMemory<=4 || hardwareConcurrency<=4` → `data-cursor-lite="1"`：光斑 200px、a=.12、`mix-blend-mode:normal`、去掉热光斑层；运行中 30 帧均值 >22ms 也切到 lite，写一次不来回跳。
- **`prefers-reduced-motion: reduce`**：两层 `display:none` 且不挂 `pointermove`（沿用现状 `CursorSpotlight.tsx:16`），状态只由原生 cursor 表达。
- **`(hover:none)` / `pointer:coarse` / `pointerType==="touch"`**：不渲染、move 直接 return（触控笔按 fine 保留）。
- **复位**：`pointerleave`、`pointercancel`、window `blur`、`visibilitychange:hidden`、`fullscreenchange` 全部 `opacity:0` 并把 current 置为 target，再入场不扫光。

## 六、禁止清单

1. 禁止 `cursor:none` 后自绘箭头 —— 丢 I-beam 与 caret，语义矩阵自绘不全（方案②）。
2. 禁止在 `input / textarea / select / [contenteditable] / [role=textbox]` 上显示环或光斑 —— 18px 环会压住 1px 插入符，光斑在输入框里抬高首字亮度。
3. 禁止用 `width/height` 过渡放大环（`theme.css:692` 现存此错），只允许 `transform: scale()` + `opacity`。
4. 禁止给环加 `mix-blend-mode`；blend 只给光斑层，且 alpha 上限 .18。
5. 禁止在 `iframe`、`<video>` 全屏、PDF 预览、摄像头采集层上残留 —— 这些区域收不到父页 `pointermove`，光斑会冻在边界：用 `data-cursor-lock="native"` + `fullscreenchange` 隐藏。
6. 禁止把光斑层抬到 `z-[70]` / `z-[80]` 弹窗之上（遮罩会把光压成灰雾，且 blend 需重采样整页）：光斑层 55、环层 90。
7. 禁止在 `html` 上无条件写 `cursor`（会让全站继承成手型）：只允许 drag / busy 两条 `* {cursor:…!important}`。
8. 禁止把光标层放进任何带 `transform / filter / backdrop-filter` 的容器 —— fixed 的包含块会变成该容器，坐标全错。
9. 禁止给环心做「避开箭头」的偏移 —— 箭头本体在热点右下约 20px，环心必须=热点，否则点击精度骗人。
10. 禁止在 `prefers-reduced-motion` 下保留呼吸/跟随动画（呼吸也算动效）。

## 七、落地清单

| 文件 | 动作 | 职责 |
|---|---|---|
| `frontend/components/motion/CursorAura.tsx` | 新建，删 `CursorSpotlight.tsx` | 只渲染两层 fixed：`.cursor-glow-layer`（base + hot 两枚光斑，前者挂 `mix-blend-mode:screen`）、`.cursor-ring-layer`（一枚环）；`aria-hidden` + `pointer-events:none`；`data-cursor` 由 hook 写 |
| `frontend/lib/interaction/cursor.ts` | 新建 | 纯函数：`resolveCursorState(target)`、`isEditableTarget`、`isDragHandle`、`applyCursorState(root,state)`、`CURSOR_STATE` 六态常量；无 React，可直接表驱动单测 |
| `frontend/lib/interaction/index.ts` | 修改 | 加 `useCursorAura({tauGlow:90})`、`useCursorIntent()`（pointermove→`data-cursor`）、`useCursorLite()`；把 `approach()`（`:31`）升级为 `approachByTime(cur,target,tau,dt)`，其余 hook 不动 |
| `frontend/app/theme.css` | 修改 | 删 `:522-556` 与 `:691-701` 旧块；新增「光标 v2」段：变量、`html[data-cursor=…]` 六态、lite、paper、`prefers-reduced-motion`、`(hover:none)` |
| `frontend/app/layout.tsx` | 修改 | `:7` import 换 `CursorAura`，`:50` 组件名同步 |

- CSS 变量（6 个，沿用 `--mx/--my/--spot-on` 短名习惯）：`--cx`、`--cy`、`--aura-o`、`--aura-s`、`--ring-o`、`--ring-s`。
- Hook 名与现有风格对齐（`usePointerFine / useSpotlight / useTilt / useMagnetic / useInViewOnce / useHoverIntent`）：`useCursorAura`、`useCursorIntent`、`useCursorLite`。
- 数据属性三个 + 一个元素级：`data-cursor`、`data-cursor-base`、`data-cursor-lite`、`data-cursor-lock`。
- 验收口径：DevTools 截图量环外径（device px 应为 36/52/68 @DPR2）；Performance 面板确认每帧只有 2 次 `transform` 写入、0 次 layout；120Hz 与 60Hz 各录 10 秒，光斑尾迹时间常数差 ≤5%。
