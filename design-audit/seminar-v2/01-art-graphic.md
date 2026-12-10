# 01 · 美术 / 图形 / 艺术感 / 视觉母题

> 审计人：美术组组长（art-director）｜只读审计，未改任何代码
> 取证：`frontend/app/theme.css`（708 行全读）、`frontend/app/page.tsx`（394 行全读）、`frontend/components/layout/PageAtmosphere.tsx`、`frontend/components/canvas/*`（4 个组件）、`frontend/components/chat/MessageBubble.tsx`、`frontend/public/media/`（11 个资产 + MANIFEST）、`frontend/public/avatars/`（11 张）
> 实测：Chrome headless 对 `http://127.0.0.1:3001/` 以 1440×900 截图，按像素统计亮度与彩度；素材按 PIL 采样亮度分位

---

## 一、四维评分（0–100）

| 维度 | 分数 | 判据（一句） |
|---|---|---|
| 美术完成度 | **42** | 工程细节密度极高（44px 热区、五态、`prefers-reduced-motion`、字体子集 1.23MB→328KB），但被 9 种圆角、113 处硬编码色、6 层背景互相抵消——完成了一套组件库，没完成一个画面。 |
| 图形语言一致性 | **48** | 24/stroke-2 图标集与实拍暖调头像是自洽的，但同一个「头像」有 4 种处理、「编号」有 3 套字体、「色条」有 1/2/3px 三种语义、发丝线有 6 个值——没有任何一条规则能被复述。 |
| 艺术感 | **31** | 1440×900 落地页实测：中位亮度 17.6/255、中位彩度 8/255、暖色像素仅占 **0.6%**；hero 左 (180,420) 采样为 `rgb(33,33,34)` 纯中性灰——「一盏暖灯」在任何屏幕上都不存在。 |
| 视觉母题独特性 | **27** | 「深底 + 暖光晕 + 青色已核对 + 衬线标题 + 发丝线」是 2024–2026 年 AI 产品落地页的默认解；母题只活在注释与文案里（`frontend/app/theme.css:2` 的 `V14 THEME`、`frontend/app/login/page.tsx:33` 的「夜间编辑部」），没有一次进入画面。 |

---

## 二、背景层账本：到底几层，各自做什么，是否互相抵消

| # | 层 | 位置 | z-index | 职责 | 实际结局 |
|---|---|---|---|---|---|
| 0 | `html` 实底 `#111a22` | `frontend/app/theme.css:79` | — | 兜底 | 被 #1 的不透明底盖住，不可见 |
| 1 | `html::before`，4 段渐变（青 0.22 / 琥珀 0.17 / 暗蓝 0.55 / 不透明线性底） | `frontend/app/theme.css:426-438` | -1 | 「全局空气层」 | 不透明底把 #2 整个埋掉 |
| 2 | `body::before`，4 段渐变（冷白 0.44 + 琥珀 0.11 + 青 0.12 + 不透明线性底） | `frontend/app/theme.css:132-143` | **-2** | 「一盏主光 + 一处冷边光」 | **100% 被 #1 遮死**：z-index -2 先于 -1 绘制，而 #1 最后一层是 `linear-gradient(178deg,#0b1119,#0a1017,#060a0f)` 全不透明 → 这层是纯死代码 |
| 3 | `.atmo-photo` 照片底板，`opacity .62` + `blur(18px)` + 遮罩渐隐 | `frontend/app/theme.css:451-464`、`PageAtmosphere.tsx:45-47` | -1 | 把照片「当材」 | 18px 模糊后只剩一团灰，色温全失 |
| 4 | `.atmo-media` 环境视频（仅落地页） | `frontend/app/theme.css:479-489`、`frontend/app/page.tsx:170` | -1 | hero 慢推 | `opacity .5` × `blur(1px)` × veil 0.68 → 只剩运动噪声 |
| 5 | `.atmo-light` 主光（screen 混合，0.40） | `PageAtmosphere.tsx:60-65` | -1 | 「一盏暖灯」 | 渐变中心落在视口外左上角（`inset:-20%` 后 14% 处 ≈ x=-6px），落到画面里已衰减到 0.1 以下 |
| 6 | `.atmo-light-2` 副光（screen，0.26×0.72） | `PageAtmosphere.tsx:66-71` | -1 | 冷边光 | 同上，且青、琥珀两色在 screen 下混成灰蓝 |
| 7 | `.atmo-veil` 压暗，最暗 0.68 | `PageAtmosphere.tsx:72-81`、`frontend/app/theme.css:477` | -1 | 保正文对比 | 把 #5/#6 的暖光一并压掉：暖 → 灰 |
| 8 | `.atmo-grain` 噪点，`opacity .34` + `overlay`，96px 平铺 | `frontend/app/theme.css:490-498` | -1 | 胶片颗粒 | 均值 127.7 的中灰噪点用 overlay 混合＝给整画面加 3.4% 的灰，进一步去彩度 |
| 9 | `.landing-grid` 72px 白线 3% | `frontend/app/globals.css:75-84`、`frontend/app/page.tsx`（无，仅 login 用） | 0 | 版面网格 | 只在登录页出现，首页没有 → 网格语言不进首页 |
| 10 | `body` 上的 `.bg-grid` 60px 白线 2.5% | `frontend/app/globals.css:56-61` | 0 | 「工作台底纹」 | 只在 6 个**报错态**挂载（`frontend/app/session/[id]/page.tsx:108,139,292`、`interview/page.tsx:137,153,168`）——正常态反而没有 |
| 11 | `.cursor-atmos` 240px 暖光斑 + 6px 环，z 60 | `frontend/app/theme.css:522-556`、`CursorSpotlight.tsx:81-84` | 60 | 指针光 | 第三个「暖光源」，与 #5/#6 不同色不同位 |

**结论：6 层固定全屏层（#1/#2/#3/#4/#5/#6/#7/#8 里的 6 个 fixed）+ 一层网格 + 一处指针光。**
其中 **#2 是 0 收益的死层**（被 #1 完全遮死），**#1 的青色径向光与 #5/#6 的 screen 光同屏竞争**，**#7 的 0.68 压暗把 #5 的暖光吃掉**，**#8 的 overlay 颗粒再减一次彩度**。四层大气叠出来的最终结果是一条均匀的蓝灰雾：这是「互相抵消」的精确含义——任何单层删掉，画面几乎不变。

---

## 三、暗部与色温：给实值

| 指标 | 实测（1440×900 落地页） | 判读 |
|---|---|---|
| 亮度分位 | p1=9.4 / p5=10.4 / p25=13.4 / **p50=17.6** / p75=24.2 / p95=41.4 | 中位 17.6/255≈6.9%，**不是黑，是抬升的蓝灰** |
| 真正黑（lum<8） | 仅 **0.4%** 像素 | 全站几乎没有一块真正的黑 |
| 彩度 | 均值 9.4 / 中位 8.0（/255 ≈ 3.7%） | 低到接近无彩，暖冷都不成立 |
| 色相分布 | 暖 0.6% / 冷 40.7% / 中性 58.6% | 「暖灯」是 0.6% 的角落污渍 |
| 左上「主光」象限均值 | `rgb(19,22,26)` | 蓝占优 |
| 右下副光象限均值 | `rgb(15,21,27)` | 同样蓝占优 |
| hero 左侧阅读区 | `rgb(33,33,34)` | **R=G=B，彩度 0**：照片被模糊成中性灰 |

CSS 侧的「黑」也没给足：`--v-bg: rgba(13,19,26,0.72)`（`frontend/app/theme.css:10`）本身就是半透明，`--v-bg-lo: rgba(6,10,14,0.98)`（`:12`）几乎不用，页面真正的底是 `#0b1119→#060a0f`（`:437`）——但上面压着 0.62 的照片和 0.68 的 veil，所以**写进 CSS 的黑，渲染出来是 `rgb(19,22,26)` 到 `rgb(33,33,34)`**。

---

## 四、问题清单

### P0（结构性，改版前必须先动）

1. **`body::before` 是一层被完全遮死的死代码。** `frontend/app/theme.css:132-143` 设 `z-index:-2`，`frontend/app/theme.css:426-438` 设 `z-index:-1` 且最后一层是不透明 `linear-gradient(178deg,#0b1119 0%,#0a1017 46%,#060a0f 100%)`——负 z-index 按 -2→-1 绘制，`html::before` 的实底把 `body::before` 的 0.44 冷白光 **100% 覆盖**。这层「一盏主光」从未上过屏。

2. **暖光在渲染层不存在。** `PageAtmosphere.tsx:60-71` 的两处 screen 光，经 `veil` 0.58–0.72（`PageAtmosphere.tsx:75-79`）与 `blur(18px)` 照片（`frontend/app/theme.css:458-459`）后，实测暖色像素 **0.6%**、hero 区 `rgb(33,33,34)`。设计说明里的「一盏暖灯」是零证据主张。

3. **暗部不够黑。** 中位亮度 17.6/255，lum<8 只占 0.4%。成因是三层同时抬亮：照片 0.62（`frontend/app/theme.css:458`）+ veil 最暗 0.68（`PageAtmosphere.tsx:79`）+ 噪点 overlay 0.34（`frontend/app/theme.css:493-494`）。`--v-bg` 写成半透明（`frontend/app/theme.css:10`）让任何「实底」都不成立。

4. **摄影素材是「遮」不是「用」。** 11 个 media 资产里：`tex-lamp-flare.webp` **零引用**（全仓 grep 无 /media 引用）；`tex-ink-wash.webp`、`tex-paper-fiber.webp` 只出现在 `frontend/components/HistoryDrawer.tsx:188` 的 4 图轮播里；其余全部以 `opacity .5–.92` + `blur` + veil 铺底。观者一次也看不清任何一张照片——素材投入（含 MANIFEST 里 6 条 AI 生成 prompt）与观感收益之间没有因果。

5. **海报卡自我遮挡 42%。** `frontend/app/page.tsx:66-74`：300/360px 图 + 底部 `rgba(8,12,17,0.62)→rgba(8,12,17,0.96)` 的黑渐变，标题压在 0.96 那一端。图像的可用面积只剩顶部约 58%，而最需要读的文字在最黑处——图退化为色块，字退化为白线。

### P1（系统失序）

6. **强调色三义互抢。** 全仓 `--v-amber` 96 处、`--v-teal` 155 处、`--v-sage` 32 处、`--v-danger` 51 处。`frontend/app/theme.css:4` 明写 `one accent per screen`，而落地页一屏就是 14 处青（`frontend/app/page.tsx:202,207,220,354,363,379` 等）。琥珀同时承担「灯光 / 警告 / 决策 / 风险 / 过期」五种语义。

7. **硬编码色 113 处绕过 token。** 最高频 `#e0a49c` **42 次**（非 token，token 里 danger 是 `#f79b8d`）；`#031014` 9 次、`#04121a` 4 次、`#120e08` 1 次（`frontend/app/theme.css:267`）——「墨上色」有三个值。青色也是两套：token `#63c2de`（`frontend/app/theme.css:37`）与硬编码 `rgba(78,143,168,…)` 66 处 / 33 个文件。

8. **圆角 9 种值，token 只定义 3 个。** `frontend/app/theme.css:56-58` 定义 6/8/12；实际使用 `rounded-[4px]` **78 次**（不在刻度里）、6px 21 次、8px 9 次、12px 5 次，另有 3/7/10/14/18px 各 1 次。主刻度被最常用的 4px 架空。

9. **设计系统原语 0 采用。** `.surface` / `.surface-quiet` / `.flat` / `.rule` / `.section-title` / `.divider` 在 `frontend/app`、`frontend/components` 中 **全部 0 次引用**（仅 `.overlay` 1 次）。同时 135 个裸 `<button>` 对 12 处 `.v-btn`——token 层写完了，组件层没接。

10. **发丝线 6 个值。** `rgba(206,224,242,0.42/0.28/0.52)`（`frontend/app/theme.css:16-18`）+ `rgba(206,224,242,0.26)`（`frontend/components/chat/MessageBubble.tsx:63`）+ `rgba(110,125,139,0.40)`（`frontend/components/canvas/CanvasPanel.tsx:229`）+ `rgba(214,228,242,0.18)`（`frontend/app/theme.css:364`）。「发丝线」是母题里最该只有一个值的元素。

11. **头像 4 种处理，注释与实现不符。** `frontend/components/chat/MessageBubble.tsx:60` 注释写「外圈用角色色做细环」，`MessageBubble.tsx:63` 实现是固定灰 `rgba(206,224,242,0.26)`；而 `frontend/lib/types.ts:49` 早已把所有角色色压成同一个 `#8b98a5`——八个角色在视觉上完全一样。另外 landing 26px 无环（`frontend/app/page.tsx:258-266`）、消息 40px 灰环、流水卡 20px 无环（`frontend/components/canvas/PipelineCard.tsx:39-44`）、面试官 1px 红框（`frontend/components/chat/MessageBubble.tsx:38`）。

12. **编号 3 套字体。** landing `08/06/05` 用 `font-mono` 24px（`frontend/app/page.tsx:238`）；工作流 `01–05` 用 `font-mono` 15px 青（`page.tsx:363`）；六维 `01–06` 用 sans 13px 灰（`frontend/components/audit/DimensionRail.tsx:67-68`）。`frontend/app/theme.css:185-190` 专门定义了衬线 tabular 的 `.num`，只被用 4 次。

13. **色条 3 种权重 3 种含义。** 1px stage-track（`frontend/app/theme.css:361-364`，阶段）、2px 消息左条（`frontend/components/chat/MessageBubble.tsx:95`，角色）、3px 流水卡顶条（`frontend/components/canvas/PipelineCard.tsx:24`，角色色）——同一条竖/横线的三种读法没有全局规则。

14. **「AI 味」的第一来源是网格玻璃。** 60px 白线 2.5%（`frontend/app/globals.css:56-61`）+ 72px 白线 3%（`globals.css:75-84`）+ `backdrop-blur` **13 处**。深色哑光本不需要玻璃，一加就落回「AI SaaS 模板」。

15. **「AI 味」的第二来源是渐变雾。** 全站 6 层固定渐变，写法高度同构：`radial-gradient(1200px 700px at 12% -14%, rgba(99,194,222,0.22), transparent 62%)`（`frontend/app/theme.css:434`）、`(1040px 640px at 96% 108%, rgba(245,169,82,0.17), transparent 62%)`（`:435`）、`(1600px 900px at 50% 122%, rgba(24,35,48,0.55), transparent 72%)`（`:436`）。实测彩度 8/255——六层雾等于零层雾。

16. **无意义装饰仍在仓库里存活。** `.command-scan` 1px 扫描线（`frontend/app/globals.css:111-121`，0 引用）、`.film-frame::after` 115° 白光（`globals.css:144-150`，0 引用）、`.landing-vignette`（`globals.css:86-91`，0 引用）、`.bg-dots`（`globals.css:63-66`，0 引用）、`tex-lamp-flare.webp`（0 引用）。

### P2（可延后）

17. **衬线没进正文体系。** `frontend/app/theme.css:122-129` 只把衬线给 `h1/.v-display`，而 `frontend/app/page.tsx:347` 的 34px 二级标题是 sans——同一页两种标题血统。

18. **字号阶梯 6 级被 11 处 arbitrary 值打散。** `frontend/app/theme.css:47-53` 定义 13/15/20/24/34/52；实际另有 11/14/16/17/26/44/46/52px 等直接写死。

19. **圆点 4 种尺寸。** 5px（`frontend/app/theme.css:384`）、1.5px×2（`frontend/components/canvas/CanvasPanel.tsx:277`、`CanvasToolbar.tsx:15`）、`animate-pulse` 14 处。状态点在暗底上还应是「最小的实心块」，现在成了装饰。

20. **视频层是纯噪声成本。** `loop-night-desk.mp4` 85KB 自动播放（`frontend/app/page.tsx:170`），最终以 `opacity .5` 叠在 veil 0.68 下；reduced-motion 时 `display:none`（`frontend/app/theme.css:514`）——即「有动效的机器看到噪声，无动效的机器看到更少」。

21. **两套青在打架。** `frontend/tailwind.config.ts:26-27` 的 `brand.300 #67e8f9 / brand.400 #22d3ee` 与 `frontend/app/theme.css:37` 的 `--v-teal #63c2de` 不是一个色；旧青仍在 `frontend/app/globals.css:106,118,133,154` 使用。

22. **阴影是灰雾发生器。** `--sh-1/2/3` 的 24/48/80px 扩散（`frontend/app/theme.css:25-27`）在哑光深底上只产生灰边；而唯一该有阴影的 `.overlay` 只被用 1 次。

23. **素材占位色未落地。** `frontend/public/media/PLACEHOLDER.md` 为 10 张图给了主色，但代码里没有任何 `background-color` 承接——这份文档目前是给人看的，不是给渲染用的。

---

## 五、关键判断：「夜间编辑部」是否成立

**不成立。** 三条硬证据：

1. **母题的两个要件在渲染层都缺席**：暖灯 0.6% 像素、中位彩度 8/255（第三节）。一个母题如果只有注释里有、屏上没有，它不是母题，是命名。
2. **「深底」不深**：中位亮度 17.6/255、真正黑只占 0.4%。既不是夜，也不是纸——是雾。
3. **可替换性检验失败**：把 logo 与文案换成任意 AI SaaS，整套视觉不动。27 分的独特性不是苛刻，是它确实没有辨识物——**没有一件「只有这个产品会有」的图形**（红笔、校样章、缺口叉、审稿批注，一个都没有）。

### 替代方向：「校样纸 · 红笔」

**立论（一句）**：这个产品的产物是「一份被审过的稿」，不是「一个深夜的房间」——所以画面应该是**纸**，唯一的彩色应该是**审稿红**。

这不是换一种 mood，是把视觉从「氛围」改成「文档系统」：光的逻辑交给纸的反射，强调的逻辑交给批注。它同时干掉 AI 味（深底 + 光晕 + 玻璃 + 网格）和母题缺席（红笔批注是产品动作本身）。

**三条硬规则**：

- **R1 · 地面只有一个颜色。** 全站底层 `#f4f1ea`（纸），上层只允许 `#fffdf8` 与 `#e9e4d6` 两档；**禁止**任何渐变、`backdrop-blur`、`box-shadow` 扩散、视频、网格、噪点。分区靠 1px `#1a1a1a` 横线——全站只有这一个线宽、一个线色。
- **R2 · 强调色只有一个，且只用在判定上。** 校样红 `#c62b2b` **仅**允许出现在三处：审计判定结论、缺口标记、未验证数字。按钮 / 链接 / 焦点 / 图标 / hover / 边框一律墨黑 `#1a1a1a`。红色出现即代表「这里有话要说」，任何装饰性使用视为缺陷。
- **R3 · 层级只靠字号 + 横线，不靠盒子。** 六级字号 52 / 34 / 24 / 17 / 15 / 13，行高固定 1.7；数字一律衬线 tabular（`theme.css:185` 的 `.num` 升为唯一数字体）；圆角只有 0 与 2px 两种；**删除所有卡片容器**，内容直接落在纸上，用横线切段。

**反面清单（看到即打回）**：

- 深色底 + 暖光晕（现 `frontend/app/theme.css:132-143`、`:426-438` 的整套写法）
- 任何 fixed 全屏渐变层（现 6 层）
- `backdrop-blur`（13 处）、`bg-grid` / `landing-grid`（`globals.css:56-84`）
- 「夜窗 / 纸堆 / 打字机 / 阅览室」氛围摄影（11 张 media 里 9 张）
- 圆点脉冲、扫描线、玻璃反光条（`.command-scan`、`animate-pulse` 14 处）
- 半透明实底（`--v-bg: rgba(13,19,26,0.72)` 这类「看起来像实底」的值）
- 硬编码色（`#e0a49c` 42 处这类，改版时必须归零）

---

## 六、素材增删

**该删（4 项）**

| 资产 | 理由 |
|---|---|
| `tex-lamp-flare.webp` | 零引用；且「暖光斑」正是要删的那套语言 |
| `frontend/public/media/loop-night-desk.mp4`（85KB） | 0.5 opacity × veil 0.68 下只有噪声；省掉它换一次首屏 |
| `plate-night-window.webp` 作为**底板** | 只保留其一：如果保留摄影，就只留 `plate-proof-desk.webp`（唯一带「校样」语义的）。夜窗是通用氛围 |
| `frontend/app/globals.css:111-155` 的 `.command-scan` / `.film-frame::after` / `.film-rule` / `.landing-vignette` | 0 引用的死装饰，先删再说 |

**该补（4 类，具体到画什么）**

1. **一枚「审稿标记」图形系统（SVG，非位图）**：缺口叉 ✕、待验证问号 ?、已核对勾 ✓、需复核双圈 ◎ —— 四种，统一 16px 网格、1.5px 线宽、只用红与墨两色。这是全站唯一需要「图形设计」的资产，也是母题的落点。落点：`frontend/components/audit/`、`frontend/components/canvas/`。
2. **一条「批注引线」组件**：从正文某段引到右栏判定的一条 1px 折线 + 端点方点。目前「结论可回溯到原话」只有文案（`frontend/app/page.tsx:210`），没有图形。
3. **一张真实纸纹（仅 1 张，且必须真材质）**：`tex-paper-fiber.webp` 现为 AI 生成（MANIFEST.json:145-147），均值 194.9、p5 171.6——太亮太白，只能当 multiply 底。改补一张真实未涂布纸的斜射光微距，压到 ≤4% 不透明度；**只此一张，不再叠第二张纹理**。
4. **八席位不再是「八张人像」，改成「八个铅字块」**：用现有字体子集（`frontend/public/fonts/NotoSerifSC-600.subset.woff2`）排八个姓名块，字号 13px、1px 描边、悬停浮出职责——把「头像」从摄影资产降级为排版资产，同时解决 P1-11 的四套处理。

**不该补**：不要再生成任何「夜晚 / 台灯 / 雨窗 / 打字机」的照片。这套 prompt（见 `frontend/public/media/MANIFEST.json:68,81,94,107`）已经把画面推到了「任何 AI 产品都能用」的均值上，再加只会更像模板。

---

## 七、给下一棒的三条不可退让

1. 改版第一步不是调色，是**删层**：`frontend/app/theme.css:426-438` 或 `:132-143` 二者只能留一个，且必须去掉其中的不透明线性底。
2. 任何新颜色必须先落进 `frontend/app/theme.css:8-75` 的 `:root`，硬编码 hex 从 113 降到 0 之前不谈「视觉系统」。
3. 验收用数字，不用形容词：暖色像素 **≥25%**（或按 R1 改为纸色 ≥70%）、真正黑/白主色占比可测、强调色在任意一屏出现 **≤3 次**且全部落在判定上。
