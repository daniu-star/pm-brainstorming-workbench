# 01 · 美术审计：现网 vs Ardot V22 原型

审计对象 `frontend/app/**` 与 `frontend/public/media/**`，只读。证据 = 源码逐行 + 用 PIL 复算「原型 filter 链 / 现网 filter 链」在同一张底板上的亮度分布与文字对比度（下文数值均为 1440×900 或 1440×2600 画板实测）；本机 vision 端点返回 402，观感判断只引用 `design-audit/reviews-v9/00-vlm-critique.md` 的既有截图记录作旁证，不假装看过截图。
口径说明：栅格细则、型阶、间距的量化打分见 `02-design.md`（栅格一致性 38 / 型阶 45 / 间距 30 / 组件 35），本分册只看美术四维，不重复计分。
一句话结论：现网与 V22 的差距不是「画得糙一点」，是**同一套配方里被改掉两个关键数值（底板亮度、玻璃不透明度），再在每页追加 2–5 层各页自定的遮罩**。

## 一、四维评分（0–100）

| 维度 | 分 | 一句判据 |
|---|---|---|
| 层次 | 56 | 全页最高亮度是 `.glass` 顶边那道 `inset 0 1px rgba(255,255,255,.72)`，56px 标题只是「并列的第二亮」，第一落点落在材质高光上而不在叙事开头 |
| 材质 | 49 | 玻璃读成磨砂塑料（`blur(20px) brightness(.94)` + α≥.74 底涂），照片读成被 `brightness(1.52)` 提亮的灰雾，纸墨只在 `.solid` 长文页成立 |
| 构图 | 54 | 版心 1248 与首屏三级留白读得出来，但 hero 靠 `lg:absolute` 拼位置、内容宽 26 档、断点处互相压叠（细账见 `02-design.md`），留白是「留出来的」不是「算出来的」 |
| 完成度 | 44 | 三套头部、两套玻璃、两套控件、11 档实际字号、81.9% 素材不参与渲染、整个 `.atmo*` 组件已死：这不是一个视觉系统，是四五个候选方案同时在跑 |

## 二、P0（不先动这四类，其余优化都会被盖掉）

- **P0-1 `frontend/app/theme.css:741`** 现象：`.plate` 的 `filter` 从 V22 原型的 `blur(3.5px) saturate(1.16) contrast(1.04) brightness(.84)`（`.ardot/v22src/01-landing.html`）改成 `blur(1.4px) saturate(1.18) contrast(1.16) brightness(1.52)`；同一张 `v24/plate-landing.jpg` 过这两条链，mean 47.9→72.4、p95 122→225、**3.5% 像素被烧成纯白**、std 36.5→63。
  为什么廉价：照片不再是「一间被台灯照到的屋」，而是「被手电正面打亮的素材图」——暗部整体抬高、亮部烧平，正是用户说的「雾」；`blur` 从 3.5px 放到 1.4px 后，AI 生成的夜景仍能被认成「一张 AI 生成的夜景」，而「一个房间」需要的是认不出。
- **P0-2 `frontend/app/theme.css:146` 与 `:440`** 现象：`body::before`（3 团 radial + 不透明渐变，z-index:-2）与 `html::before`（3 团 radial：左上青 `.22` / 右下暖 `.17`，z-index:-1）这两层「全局主光」被每页的 `.plate`（不透明 jpg）整片盖死（`app/page.tsx:112`、`app/product/page.tsx:51`、`app/login/page.tsx:28`、settings 四页的 `.plate--fixed`）。
  为什么廉价：主题宣称的暖金主光 `#F0B173` 在实际页面上**一次都没显示过**，暖色只剩 44px 按钮和 1px 描边；观众拿到的就是暗色 SaaS 的默认底 + 一颗橙色按钮，没有光源。
- **P0-3 `frontend/app/theme.css:1064-1070` + `app/settings/{access,accounts,llm,team}/page.tsx`（各一行 `.plate-layer`）** 现象：背景层数没有统一口径——落地页单屏 5 层（`.plate` + `.plate::after` + 内联 2 团 radial + 顶部压暗 + `.bokeh`），`/product` 0 层压暗，settings 3 层里 2 层被 `.plate-scrim` 的 `.80/.88/.94` 盖死（照片可见度不到 6%）。
  为什么廉价：同一套视觉在三个页面是四种底色；每页自己拼背景，等于每页像另一个产品。
- **P0-4 `frontend/app/page.tsx:200`（配 `:155`）** 现象：右卡 `lg:absolute lg:right-0 lg:top-[124px] lg:w-[596px]` + 内层 `h-[480px] w-[596px]`，表单 `lg:absolute lg:top-[404px] lg:w-[588px]`；1024–1236px 视口下卡左边界只有 380–636px，小于 588px 的左栏宽，卡片直接压住 textarea 与标题（1024 宽重叠 208px，1280 才勉强安全）。
  为什么廉价：v9 截图记录里「输入框右端插进审计卡左边框下方」在代码层的成因就在这里，至今未修；一屏里两个元素互相压叠，读者第一反应是「没排完」。
- **P0-5 `frontend/app/theme.css:916-932`** 现象：落地页玻璃卡用 `.glass--text`：`backdrop-filter: blur(20px) saturate(1.18) brightness(.94)` + 底涂 `rgba(20,16,13,.76)/.72/.76` + `inset 0 56px 40px -40px rgba(255,255,255,.16)` 与 `inset 0 1px rgba(255,255,255,.72)` 两道光边；V22 原型同一张卡是 `.glass`(blur 3px) + `.glass-deep`(局部加深)。
  为什么廉价：玻璃不再是「透过去看见房间」，而是「一块带描边的磨砂塑料板」——α≥.74 把背后抹成纯噪点、`brightness(.94)` 又让整块比周围暗一档，读起来像贴上去的 UI 贴纸，两道内白边还是抢第一落点的元凶。
- **P0-6 `frontend/components/layout/Chrome.tsx:54` / `app/login/page.tsx:37` / `app/r/[token]/page.tsx:77` / settings 四页无品牌条** 现象：同一条 72px 墨条写了三份——底 `rgba(6,9,13,.82)`+z40、`.90`+z30、`.86`+z20；settings 四页只有 `SettingsTabs`，没有品牌、没有 01–05 阶段轨。
  为什么廉价：一个「机构」的门楣在四处长得不一样，在最需要机构感的设置页干脆没有。

## 三、P1

- **P1-1 `frontend/app/globals.css:1` 的加载顺序 + 全站字号** 现象：`@import "./theme.css"` 排在 `@tailwind utilities` 之前，任意值类永远盖过主题类，于是 `theme.css:8-89` 声明的 `--fs-12/13/17/20/24/34/52` 只是装饰；真实字号由 `text-[Npx]` 决定，共 11 档（15px×291、13px×249、17×25、34×15、24×14、52×2、20×2，56/44/40/26 各 1）。
  为什么廉价：一套号称八级的字阶，92% 的文本挤在 13/15 两档，大字号只在 4 个 h1 出现；结构靠「碰巧」而不是靠阶。
- **P1-2 `frontend/app/login/page.tsx:47`、`frontend/app/product/page.tsx:58`** 现象：登录 `lg:grid-cols-[600px_392px] lg:gap-[144px]` 合计 1136 > 1024 视口内容宽 976，右卡在 `overflow-hidden` 根节点里被裁；工作台 `[612px_612px] gap-6` 合计 1248，1024 视口直接横向溢出。
  为什么廉价：两条最该稳的页面（登录、产品说明）在标准小平板上先崩，用户看到的是半张卡。
- **P1-3 `frontend/app/product/page.tsx:52-54`、`frontend/app/login/page.tsx:29-33`、`frontend/app/page.tsx:119-123`** 现象：工作台只有一颗 `200×200` 暖斑 `left:2% top:10%`，圆心距 h1 第二行「结论后落地」仅 74–120px（可见半径约 104px），等于把光斑压在主标题上；登录页 260px 暖斑 `left:4% top:52%` 正压左栏 POINTS 列表；落地页反过来只剩 3 颗光点且全在版心外（96% / -2% / 97%），而 V22 是 12 颗、14–88px、压在玻璃卡上。
  为什么廉价：光点从「唯一负责 L≥250 的层」退化成「版心外的装饰」——版心内只剩均匀灰，版心外两团装饰光，两头都不像有光源的房间。
- **P1-4 `frontend/app/theme.css:948`（keyframes）与 `:957`（挂载）** 现象：`v23-plate-drift` 52s 把 `.plate` 的 `scale(1.02)` 拉到 `1.09`，露出的是被放大 9% 的 AI 纹理；`v23-plate-drift` 与 `v23-float-a/b`、`v23-glow-breathe` 叠在一起，底板自己在漂。
  为什么廉价：慢漂移本该抵消「静态图」的假，现在反而周期性把 AI 纹理放大给观众看。
- **P1-5 `frontend/app/theme.css:1063`** 现象：`.plate--fixed` 只有 settings 四页在用；`app/session/[id]/page.tsx:196`、`app/session/[id]/report/page.tsx:65`、`app/session/[id]/loop/page.tsx:426`、`app/session/[id]/interview/page.tsx:155` 与 `:174`、`app/session/[id]/audit/page.tsx:538`、`app/r/[token]/page.tsx:74`、`app/ops/page.tsx:141`、`app/product/page.tsx:51` 全是页高拉伸裁切；`v24/plate-report.jpg` 仅 1600×491（3.26:1）却当长页底板，2400px 页高 cover 需放大 4.9 倍，画面只剩原图 `294/1600 = 18%` 的宽度。
  为什么廉价：同一张 `plate-workbench.jpg` 在 settings（fixed）与 product（页高）有两种截然不同的裁法；观众看到的是同一间屋子在不同页被拉成不同比例，等于没有场景。
- **P1-6 `frontend/app/theme.css:458-529` + `frontend/components/layout/PageAtmosphere.tsx`** 现象：`.atmo/.atmo-photo/.atmo-light/.atmo-veil/.atmo-media/.atmo-grain` 约 70 行与整个组件零 import（连带 `public/img/noise.png` 也不加载）；`theme.css:258-337` 第一套 `.v-btn-primary/.v-btn-ghost/.v-btn-quiet/.v-field`、`:207 .surface-quiet`、`:1013 .v-btn-amberline`、`:1050 .v-field-warm` 全部零引用；`globals.css` 还留第二套色板与 `.bg-mesh/.bg-grid/.landing-*/command-*`。
  为什么廉价：仓库里同时躺着 3–4 版视觉，每次改动只往最新一份叠加、旧的不删——「AI 味」的另一半不是画得丑，是没有唯一答案。

## 四、P2

- **P2-1 `frontend/app/page.tsx:114-116`** 现象：内联 `radial-gradient(760px_460px_at_97%_92%, rgba(240,177,115,.20),…)` 与 `radial-gradient(620px_380px_at_4%_97%, rgba(240,177,115,.12),…)` 两颗对角暖斑。
  为什么廉价：与 `theme.css:745` 的注释「no symmetric corner glows: those read as a template, not a room」正面冲突——注释在说不要，代码在做，这正是模板感的来源。
- **P2-2 `app/page.tsx`（4 处）、`app/login/page.tsx`（2 处）、`app/product/page.tsx`（1 处）** 现象：直接写 `border-[rgba(255,255,255,0.10)]`，而令牌 `--v-line-soft` 就是同一数值。
  为什么廉价：发丝线无法集中调，各页线明度读起来不一致就源于此；「发丝线分区」这条母题还没成立就已经先碎了。
- **P2-3 `frontend/components/HistoryDrawer.tsx:186-191`** 现象：1200–1920px 的 `plate-typewriter / tex-paper-fiber / tex-ink-wash / doc-letterpress` 被塞进 `size-[56px] object-cover opacity-80 saturate-[0.5]` 的缩略图，且与会话内容无关（`rowIndex % 4` 轮换）。
  为什么廉价：历史列表变成一排四张相同的模糊装饰图，像占位符；用户无法从「缩略图」读出任何语义。
- **P2-4 `frontend/app/theme.css:934-1000`** 现象：`v23-plate-drift`(52s)、`v23-float-a/b`、`v23-glow-breathe` 挂在 settings 已被 `.plate-scrim`（`.80/.88/.94`）盖死的那两层上。
  为什么廉价：动画照跑、画面零收益，持续 GPU 消耗；这也说明动画是「按规范实现」而不是「按可见性实现」。
- **P2-5 `frontend/app/theme.css:930`** 现象：`.glass--text` 的 `@supports` 回退是 `rgba(7,10,14,.92)` 不透明块，而 `theme.css:875-901` 的 `[data-reveal]` 靠透明度入场。
  为什么廉价：不支持 `backdrop-filter` 的环境里玻璃会先变成纯黑块再淡入，回退路径比正路更重、更廉价。
- **P2-6 `frontend/app/session/[id]/interview/page.tsx:155` 与 `:174`** 现象：同页渲染两次 `v24/plate-audit.jpg`，两个不透明 `.plate` 后一层永远看不见；settings 的 `.bokeh` 写 `opacity:0.3` 再被 `.plate-scrim` 盖死。
  为什么廉价：这类「叠了但看不见」的层在 10 个页面里反复出现，是背景层没有 owner 的直接证据。

## 五、素材盘点（`frontend/public/media/`）

总量 5,760,899 B（另 avatars 54KB / logo 4KB / img 8KB）。**在跑 1.03MB，81.9% 不参与渲染**（字节与逐条引用见 `03-assets.md`，此处只判美术可用性）。

| 分组 | 体量 | 上线引用 | 美术判定 |
|---|---|---|---|
| `v24/` 5 张 plate | 681KB | 落地/工作台/登录/报告 4 张铺满 14 处 | 唯一在跑的底板；比例 1.37–3.26，其中 `plate-report` 3.26:1 不适合长页 |
| `v24/bg-a·b·c` | 776KB | 0 | 1920×1280 的备用底，零引用，占体量 13% |
| `v22/` 5 张 | 594KB | 0 | 唯一 1.33–1.50 比例的整页底板（1400×934 / 1600×1067 / 1500×1000 / 1200×800 / 1600×1200），**V22 批准原型那套，反而没上线** |
| `v19/` 13 张 | 2.87MB | 0 | 整目录废弃，占体量 50% |
| 根目录 12 个 | 约 840KB | 4 张作 56px 缩略图 | 7 个零引用（`doc-paper-scan` `doc-reading-room` `plate-night-window` `plate-paper-stack` `plate-proof-desk` `tex-lamp-flare` `loop-night-desk.mp4`） |

尺寸 / 裁切的三处硬伤：
(1) `plate-report.jpg` 1600×491 当长页底板，放大 4.9 倍、只剩 18% 宽度，等于把一张横条图糊成一片；
(2) 同一张 `plate-workbench.jpg` 在 settings 是视口 fixed 裁切（正确）、在 product/session 是页高拉伸裁切（错），一图两裁；
(3) `HistoryDrawer.tsx:188` 把 1920px 大图当 56px 缩略图，`saturate-[0.5]` + `opacity-80` 后又与内容无关，纯占位质感。
另有 `img/noise.png` 只在死掉的 `.atmo-grain` 里被引用；`v19` 与 `v22` 连注释都指向旧版本（`theme.css:684` 与 `:729`）——素材盘没有版本策略，只有目录堆叠。

## 六、三条最该动的手术

1. **把光还给一处光源**：`theme.css:741` 改为 `filter: blur(3.2px) saturate(1.10) contrast(1.06) brightness(.82)`；删掉 `:146` 的 `body::before` 与 `:440` 的 `html::before` 两个死层，把主光统一写进 `.plate::after` 第一条 `radial-gradient(1180px 760px at 88% -12%, rgba(240,177,115,.26), transparent 54%)` 并加 `mix-blend-mode: screen`。
   判据：只看 filter 链，同图 p95 由 225 回到 ≤150、截断像素 3.5%→0；再算上全部遮罩与光斑后，左栏文字区 p95 由 83 回到 ≤45（V22 原型在同一张图上实测 25.6 mean / 32.5 p95），13px 小字 `≥4.5:1` 的像素由 80% 回到 ≥95%。
2. **把玻璃改回玻璃**：`theme.css:916-932` 的 `.glass--text` 底涂 α `.76/.72/.76 → .54/.50/.58`，`backdrop-filter: blur(20px) saturate(1.18) brightness(.94)` → `blur(12px) saturate(1.14)`，删 `inset 0 56px 40px -40px rgba(255,255,255,.16)` 与 `inset 0 1px rgba(255,255,255,.72)` 两道光边，只留 `inset 0 0 0 1px rgba(255,255,255,.10)`；然后与 `.glass` 合并成一份配方，`.glass--deep` 只许调 backdrop 亮度。
   判据：正文对比度仍 ≥4.5:1，而卡片顶边不再抢第一落点。
3. **把位置算出来、把门楣收成一条**：删 `page.tsx:155` 与 `:200` 的三处 `lg:absolute`，hero 改 `lg:grid lg:grid-cols-[588px_1fr] lg:gap-[48px]`，卡去掉 `h-[480px] w-[596px]` 让它自撑；`product/page.tsx:58` 的 `[612px_612px]` → `[minmax(0,612px)_minmax(0,612px)]`；`login/page.tsx:47` → `[minmax(0,600px)_392px] gap-[min(9vw,144px)]`；settings 四页挂 `<Chrome current="05">`、删 `login/page.tsx:37` 与 `r/[token]/page.tsx:77` 的自建 header，全站只留 `Chrome.tsx:54` 的 `.82 / z-40` 一份。
   判据：1024 宽下三处布局不再重叠或裁切，全站头部只剩一个实现。

## 七、最狠的判断

**不能。这套视觉现在支撑不了「可信的审计机构」，而且它最缺的不是更好看的效果，是一个能被验证的光源。**

「审计机构」的可信度在画面上只来自三件可被验证的物理事实：光从哪来（一处台灯、一条窗缝）、纸是什么手感（能翻动的案卷、有压痕的表格）、谁在判定（编号、签章、手迹）。现网把这三条全部换成了概率分布的产物——`brightness(1.52)` 提亮的 AI 夜景（3.5% 像素烧白）、`blur(20px)` 抹成不透明板的玻璃、`.plate-scrim .94` 直接压成纯黑（连动画都盖在看不见的层上）。观众读到的是「又一个暗色 SaaS」，不是「有人在夜里核过这份方案」。**当一处光都不肯指认时，六维审计的可信度就只剩文案里「已核对」三个字**；这条不修，任何排版与配色优化都只是在给一张没有光源的照片描边。
