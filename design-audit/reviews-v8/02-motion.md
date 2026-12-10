# V22 · 动效规范（02）— 六效果落位与实现刻度

量法：`.ardot/v22src/01-landing.html`～`05-login.html`（各 93 行，样式全内联在 `:93` 一行，元素几何按内联 `left/top/width/height` 原值直接读出）+ `frontend/app/theme.css:69-74`（现有 4 时长 2 曲线）+ `frontend/lib/interaction/index.ts:1-242`（现有 6 个 hook，均未挂 `data-*`）。五屏固定 1440×900。审计卡实测 **596×520**（任务书写 598，源码 `width:596px;height:520px`），本文一律按源码 596。**不允许新增 npm 依赖**，全部原生 CSS + IntersectionObserver + rAF。

## 一、落位表

| # | 效果 | 落位（页面·元素·实测几何） | 不该用（元素·原因） |
|---|---|---|---|
| ① | 悬停反馈 | 工作台 170 左轨八席头像（`96,232` 起 2 列 grid，列距 18 行距 14，头像 42 / 在讲 54）；落地页 596×520 审计卡三个维度行（`748,196` 内，行距 20）；报告页 760 六维行（`96,268`，行高 20×2+1px 分隔） | 审计页三选项行（`76,306` 起 840 宽，行内已带 A/B/C 前缀 + 解释句，再浮名字是重复信息；行高 62px，2px 上移会压住下一行首字）；表单 field（高 48/56px，名字会盖住 placeholder） |
| ② | 下拉菜单 | 落地页顶栏「产品全景」折叠项（`96,0` 起 1248×72，右组 gap 28）；工作台 392 简报栏底部「编辑简报 / 进入脑暴 →」（`952,196` 内 `bottom:30`）；报告页顶栏「返回会话」 | 顶栏 01–05 五页导航（1440 下五项全可见，悬停下拉会造成「手滑即跳页」；并列关系不是层级）；登录页 登录/注册（tab 是切换，切完必须留在原地） |
| ③ | 光标聚光灯 | 落地页 596×520 玻璃审计卡外缘（光斑压在 `::after`，文字 `z-index:2` 之上）；工作台 392×592 简报栏（radius 22）；报告页 440×392 实色结论卡的 28px padding 区；登录 440×520 玻璃卡 | 报告页结论卡正文区（实底 `rgba(7,10,14,.965)` 叠 14% 暖光，正文对比度从 13.7:1 掉到 4.1:1）；审计页 34px 题干与三选项（题干是全屏最需读的一行，光斑过境即发灰）；任何 `input/textarea`（与 I-beam、caret 打架）；八席 42px 头像（240px 光斑一次盖 3 个） |
| ④ | 滚动渐显 | 落地页 h1 与副文（`96,176` 起 588 宽）、表单块（`96,520`）；审计页三选项整块（`76,306`）；报告页六维列表逐条（`96,268` 起每 61px 一条）；登录左主张三条 bullet | 工作台 620 对话列（消息流式追加，一次可能进 3 条，逐条渐显与 typing 动画抢时间轴）；审计页选项内部的单个 A/B/C（渐显期间点击会 miss，选项必须「出现即可点」）；固定顶栏与 806 底部操作条（常驻视口，渐显等于每次刷新闪一下） |
| ⑤ | 倾斜卡片 | 报告页 440×392 结论卡（max 3°）；登录 440×520 玻璃卡（max 2.4°）；落地页 596×520 审计卡（max 2°）；工作台 392 简报栏（max 2°） | 审计页三选项行（840 宽，3° 绕中心 → 半宽 420×sin3° ≈ 22px 横向位移，落点偏移远超 8px 点击容差，容易选错并直接提交）；任何 `input`（光标随卡片漂移）；下拉菜单项（项在动就点不中）；<200px 宽或 <44px 高的目标（短边上倾斜表现为抖动） |
| ⑥ | 磁吸按钮 | 落地页「提交问题，进入澄清」（44px 高）与顶栏「登录」；报告页「生成公开链接 / 导出 Markdown」（44px）；登录整宽「登录」；工作台底部「进入脑暴 →」 | 八席头像（列距 18、行距 14，8px 位移会让相邻头像外框重叠 2px）；页脚五段流程（项间距 36px，8px 会与文字打架）；`input`（输入时光标必须绝对稳）；菜单项（项位移即误点） |

## 二、统一动效刻度

六个时长 token（`--m-5` 只做延迟，不做过渡时长）：

| token | 值 | 语义 | 分配给 |
|---|---|---|---|
| `--m-1` | 90ms | 退隐 | ① 离场半程 |
| `--m-2` | 140ms | 小反馈 | ① 名字浮出、② 菜单收起、③ 光斑淡出、⑥ 回位 |
| `--m-3` | 220ms | 入场 / 回正 | ② 菜单展开、⑤ 回正、⑥ 吸附 |
| `--m-4` | 320ms | 内容渐显 | ④ 全部 |
| `--m-5` | 500ms | 停留（纯延迟） | ② 的 dwell |
| `--m-6` | 640ms | 场景级（只跑一次） | 首屏 h1 → 审计卡首帧序列 |

三个 easing：

| token | 值 | 分配 |
|---|---|---|
| `--e-out` | `cubic-bezier(.22,.61,.36,1)` | ①③④⑥ 默认出场（与 `theme.css:73` 现有 `--ease-out` 同值，直接别名） |
| `--e-in` | `cubic-bezier(.55,.06,.68,.19)` | ①② 的离场、③ 淡出（加速离开，别拖） |
| `--e-glide` | `cubic-bezier(.16,1,.3,1)` | ② 面板滑入、⑤ 回正、⑥ 回位（长距离只用它） |

**enter/exit 关系**：出场时长 = 入场 × 0.64 后向下取到 10ms（220→140、320→200 不进制故取 140）。硬规则：退场永不快于入场、永不加延迟；唯一例外是 ②，500ms 是「停留」不是「退场」，500ms 之后退场仍只用 140ms。`--e-glide` 的 y 控制点 1 必须是 1.0，禁止用 y>1 做回弹——回弹只许出现在 ⑤ 的 0.6° 以内，且不用于任何按钮。

## 三、每条效果的实现规格

| 效果 | 触发条件 | 属性 / CSS 变量 / `data-*` | 极值 | lerp · rAF | 廉价感判定线 |
|---|---|---|---|---|---|
| ① | 宿主 `pointerenter` 即显、`pointerleave` 即隐；键盘 `:focus-visible` 同权 | `.m-label{opacity:0;transform:translate3d(0,2px,0)}` → `[data-motion-hover="on"] .m-label{opacity:1;transform:none}`；兄弟 `[data-peer-dim]` 降到 `.45`；`data-motion="hover"`、`data-label-for="seat-server"`、`aria-describedby` | 位移 2px、opacity 1→.45 | 无 lerp（纯 CSS）；不挂 rAF | 位移 >6px、时长 >240ms、退隐低于 .35（读成禁用）、名字离元素 >8px |
| ② | trigger `pointerenter` 开；trigger+panel 的 `pointerleave` 起 **500ms** 计时；计时内回到任一区即取消；`Esc` 立即关（0ms）；panel `focus-within` 保持 | panel `opacity 0→1`、`translate3d(0,-6px,0)→0`；`aria-expanded` 翻转；`data-motion="menu"`、`data-state="open\|closing\|closed"` | 位移 6px（上限 12px）、不缩放 | 无 lerp；不挂 rAF（`setTimeout` + state 驱动） | 出现 >260ms（像卡住）、dwell >800ms（像失灵）、<200ms（斜线路径必丢）、位移 >12px 或带 scale 弹跳 |
| ③ | 宿主 `[data-spot]` 的 `pointermove` 写 `--mx/--my`（px，相对宿主；rect 只在 `pointerenter` 与 `resize/scroll` 时缓存，**不在 move 里算**） | 光斑层 `opacity:var(--spot-o,0)`（上限 .14）+ `radial-gradient(240px 240px at var(--mx) var(--my), rgba(240,177,115,.14), transparent 70%)`；细环 6px 用 `transform:scale(3.67)` 到 22px；`data-spot` | 半径 240px、opacity .14、环 6→22px | 光斑 .16 / 环 .42；rAF 在 `\|Δ\|>0.3px` 时续订，否则退订 | 半径 >320px（成雾）、opacity >.20（正文对比度跌破 4.5:1）、lerp ≥.40（甩尾）、move 里 `getBoundingClientRect()`（强制布局） |
| ④ | `IntersectionObserver`，`threshold:.12`、`rootMargin:"0px 0px -12% 0px"`，命中一次即 `disconnect()` | `.reveal{opacity:0;transform:translate3d(0,12px,0)}` → `.reveal-in{opacity:1;transform:none}`；`transition-delay:calc(var(--i,0)*60ms)`；`data-reveal="up"`、`data-reveal-index="0..4"` | 位移 12px（上限 24px） | 无 lerp；不挂 rAF | 位移 >24px、时长 >400ms、stagger >80ms（第 6 条要等 480ms）、进出都动（回滚重放） |
| ⑤ | 宿主 `pointermove`：`px=(e.clientX-rect.left)/rect.width-.5`、`py` 同理，`ry=px*6deg`、`rx=-py*6deg`（`maxDeg=3` 时即 ±3°） | `transform:perspective(900px) rotateX(var(--rx,0deg)) rotateY(var(--ry,0deg))`；子内容不 `translateZ`、不设 `transform-style:preserve-3d`；`data-tilt="3"` | 3°（硬上限 4°）、位移 0px（不与 translate 叠加） | .12；rAF 在 `\|Δ\|>0.05deg` 时续订 | >6°（文字边缘打架）、>5px 叠加位移、回正 >400ms、任何 overshoot、perspective <600px（鱼眼） |
| ⑥ | 单个委托的 `window` `pointermove`，判宿主 rect 中心 64px 半径 | `transform:translate3d(var(--dx,0px),var(--dy,0px),0)`，`pull=min(1,1-dist/reach)*strength`；`data-magnet`；`--mag-strength:6px`、`--mag-radius:64px` | 6px 目标 / 8px 上限、半径 64px（上限 96px） | .18；rAF 在 `\|Δ\|>0.05px` 时续订 | >12px、半径 >96px（离老远就动）、有回弹过冲、文字随按钮位移（文字须在内层不裁切） |

三条横切机制：rect 一律缓存（`pointerenter` + passive `resize/scroll` 失效重算）；全站只允许一个 `requestAnimationFrame` 循环 + 一个 `Set<fn>`，空闲即停；`will-change:transform` 只在交互期挂，`pointerleave` 后 `removeProperty`。

## 四、降级与可访问性

- **`prefers-reduced-motion: reduce`**：③⑤⑥ 直接不挂监听、不渲染 `.cursor-atmos`；④ 首帧即 `.reveal-in`（内容永不隐形）；①② 保留但只切 opacity 且时长压到 1ms。注意 `globals.css:327-336` 现有 `transition-duration:1ms!important` 会把 ① 的 .45 退隐一起打掉，改成只作用于 `[data-motion]`。
- **`(hover:none)` 触屏**：① 名字常显（复用 `globals.css:307-312` 的 `.touch-reveal`）；② 菜单改 `click` 展开、点外关、无 500ms 停留；③⑤⑥ 全关（`display:none` + 不挂 pointer 监听）。
- **键盘聚焦**：`:focus-visible` 与 hover 同权（① 名字浮出、② 菜单 `focus-within` 保持、`Esc` 0ms 关）；⑤⑥ 不因焦点触发（焦点移动时卡片不能动，否则 tab 时整页在晃）；tab 顺序不因动效改变。
- **`document.hidden`**：`visibilitychange` 时 `cancelAnimationFrame` 并清空定时器；回前台把 `current` 直接设成 `target`（不补间），避免一次跳 2000px。
- **低端机**：`navigator.hardwareConcurrency<=4 || navigator.deviceMemory<=2` 时只留 ①②④，关 ③⑤⑥；降级判据只读一次，不进 rAF。
- **动效不能是唯一信息载体**：① 名字同时进 `aria-label`；② 开合有 `aria-expanded`；④ 首帧前内容必须可读（JS 失败时用 `@media (scripting:none)` 强制 `.reveal{opacity:1;transform:none}`）；③⑤⑥ 不承载任何信息，关掉不损失语义。

## 五、性能预算

- **只许动** `transform / opacity / filter`；`filter` 只许静态（如 `.plate` 的 `blur(3.5px)`），**禁止补间 blur 半径**（每帧重算模糊，30fps 掉帧）。
- **禁止过渡**：`width / height / top / left / right / bottom / margin / padding / box-shadow / border-radius / background-position`。现网违规：`theme.css:692-696` 的 `.cursor-ring` 过渡了 `width/height/border-color`，改 `transform:scale()`（22/6=3.67）+ `opacity`；`theme.css:657-663` 的 `.spot-card::after` 已合规，照抄即可。
- **每帧 JS 预算**：单次 rAF 回调 ≤0.5ms；全页动效合计 ≤2.0ms/帧（16.7ms 的 12%）；每帧每元素最多 1 次 style 写；同帧最多 12 个元素被写（八席 + 4 张卡）。
- **禁止在 rAF / `pointermove` 里 `getBoundingClientRect()`**（强制同步布局），rect 在 `pointerenter` 与 passive `resize/scroll` 时缓存。
- **合成层**：③⑤⑥ 宿主临时挂 `will-change:transform`，同屏 ≤3 个，交互结束移除。

## 六、实现骨架

```ts
// frontend/lib/motion/types.ts
export type Capability = { fine: boolean; reduced: boolean; lowEnd: boolean; hidden: boolean };
export function useCapability(): Capability;
/** 全局单例调度：fn 返回 false 即自动退订 */
export function useRafLoop(): (fn: (dt: number) => boolean) => () => void;

export function useHoverLabel<T extends HTMLElement>(o?: { enter?: number; exit?: number }): { ref: React.RefObject<T>; active: boolean };
export function useDwellMenu<T extends HTMLElement, P extends HTMLElement>(o?: { dwell?: number }): {
  triggerRef: React.RefObject<T>; panelRef: React.RefObject<P>;
  open: boolean; state: "closed" | "open" | "closing"; close: () => void;
};
export function useObjectSpotlight<T extends HTMLElement>(o?: { radius?: number; damping?: number }): React.RefObject<T>;
export function useRevealOnce<T extends HTMLElement>(o?: { index?: number; y?: number }): { ref: React.RefObject<T>; inView: boolean };
export function useTiltCard<T extends HTMLElement>(o?: { maxDeg?: number; damping?: number }): { ref: React.RefObject<T>; leaving: boolean };
export function useMagnetic<T extends HTMLElement>(o?: { strength?: number; radius?: number; damping?: number }): React.RefObject<T>;
```

```css
/* frontend/app/motion.css —— 只放 token 与选择器，逻辑全部在 hook 里 */
:root{
  --m-1:90ms; --m-2:140ms; --m-3:220ms; --m-4:320ms; --m-5:500ms; --m-6:640ms;
  --e-out:cubic-bezier(.22,.61,.36,1); --e-in:cubic-bezier(.55,.06,.68,.19); --e-glide:cubic-bezier(.16,1,.3,1);
  --mag-strength:6px; --mag-radius:64px; --tilt-max:3deg;
}
/* ① */
[data-motion="hover"] .m-label{opacity:0;transform:translate3d(0,2px,0);transition:opacity var(--m-2) var(--e-out),transform var(--m-2) var(--e-out)}
[data-motion-hover="on"] .m-label{opacity:1;transform:none}
[data-peer-dim]{transition:opacity var(--m-2) var(--e-out)}
[data-motion-hover="on"] [data-peer-dim]:not([data-motion-hover="on"]){opacity:.45}
/* ② */
.m-panel{opacity:0;transform:translate3d(0,-6px,0);transition:opacity var(--m-3) var(--e-glide),transform var(--m-3) var(--e-glide)}
[data-state="open"]>.m-panel{opacity:1;transform:none}
[data-state="closing"]>.m-panel{opacity:0;transform:translate3d(0,-6px,0);transition-duration:var(--m-2);transition-timing-function:var(--e-in)}
/* ③ */
[data-spot]{position:relative;isolation:isolate}
[data-spot]::after{content:"";position:absolute;inset:0;pointer-events:none;border-radius:inherit;
  background:radial-gradient(240px 240px at var(--mx,50%) var(--my,50%),rgba(240,177,115,.14),transparent 70%);
  opacity:var(--spot-o,0);transition:opacity var(--m-2) var(--e-out)}
/* ④ */
.reveal{opacity:0;transform:translate3d(0,12px,0);transition:opacity var(--m-4) var(--e-out),transform var(--m-4) var(--e-out);transition-delay:calc(var(--i,0)*60ms)}
.reveal-in{opacity:1;transform:none}
/* ⑤⑥ */
[data-tilt]{transform:perspective(900px) rotateX(var(--rx,0deg)) rotateY(var(--ry,0deg));transition:transform var(--m-3) var(--e-glide)}
[data-magnet]{transform:translate3d(var(--dx,0px),var(--dy,0px),0);transition:transform var(--m-3) var(--e-glide)}
@media (prefers-reduced-motion:reduce){
  [data-motion],[data-tilt],[data-magnet]{transition-duration:1ms!important}
  .reveal,.reveal-in{opacity:1;transform:none;transition:none}
}
@media (hover:none){
  [data-tilt],[data-magnet]{transform:none!important}
  .m-label{opacity:1!important;transform:none!important}
}
@media (scripting:none){.reveal{opacity:1;transform:none}}
```

**新建文件**（11 个）：`frontend/app/motion.css`、`frontend/lib/motion/{types,useCapability,useRafLoop,useHoverLabel,useDwellMenu,useObjectSpotlight,useRevealOnce,useTiltCard,useMagnetic,index}.ts`、`frontend/components/motion/{HoverLabel,DwellMenu,TiltCard,MagneticButton}.tsx`。
**改动**：`frontend/app/theme.css:68-74` 补 `--m-*` 别名、`:692-696` 的 `.cursor-ring` 去掉 width/height 过渡；`frontend/lib/interaction/index.ts` 改为 `export * from "@/lib/motion"` 保留 `layout.tsx`、`page.tsx`、`NavButtons.tsx` 等 5 处既有 import；`frontend/app/layout.tsx` 引入 `motion.css`。
