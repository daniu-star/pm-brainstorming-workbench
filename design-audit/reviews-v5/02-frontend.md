# 前端组 · 渲染与实现

## 结论与评分 10/20

八页共用 127/139 条相同规则与同一套 8 层全屏渐变，视觉方向成立、静态渲染成本可控；但 85.7% 的字节是逐页重复的 base64 字体，零 token、零响应式、零动效，属高保真静态稿而非可交付前端。（行号写法 01:89 = 01-home.html 第 89 行）

## 五维表

| 维度 | 分 | 依据 |
|---|---|---|
| 渲染成本 | 3/4 | 全静态、无 blur 与混合模式；代价是 8 层全屏合成 |
| 可维护性 | 2/4 | 127 条规则重复 8 次、0 变量、11 处选择器重复定义 |
| 可迁移性 | 2/4 | 固定 1440×900，迁移需缩放壳加重排 |
| 动效可实现性 | 2/4 | 图层可独立驱动，现状仅 2 条 hover |
| 资源体积 | 1/4 | 1.08MB，字体 0.92MB，99 子集 0 复用 |

## 问题 6 条

1. 字体吃掉 85.7%。八页 1.08MB 中 base64 占 0.92MB（01:89–184 共 12 个 @font-face）；全站 99 个 woff2 子集，跨页复用 0 个，每页重下 65–115KB；gzip 仅降到 0.76MB（71%），woff2 已压缩，包体救不回来。
2. 单屏 103–174KB，gzip 后 73–125KB；真正内容只有约 21KB（16KB CSS 加 5KB 标记），其余全是字体。
3. 八层全屏渐变。01:6–13 八个 inset:0 图层，DPR2 下单层 4.2M px，八层约 33.5M px 混合；.grain（01:14）以 4px 网点平铺 81,000 次，出摩尔纹而非颗粒。
4. 无 token 层。30 个硬编码 hex、52 处 rgba/页、0 个 var(--)；22 种 margin-top 值、每页 185 个 px 字面量；11 个选择器二次定义（.btn/.t/.s/.lead）。
5. 内联 style 181 处、81 个唯一串、100 处重复；margin-top 出现 99 次（6px×16、4px×14）；12 处内联写死 width/height。
6. 落不回真前端。01:3 定宽 1440×900 加 overflow:hidden，无 viewport meta、0 条 @media、0 个 script/img/svg；grid 直写 864px 432px。

## 改法 6 条

1. 字体改 3–4 个静态 woff2（Noto Sans SC 400/500，可选 Serif 700），走 next/font/local；删逐页 unicode-range 切片，每页省约 90KB 且跨页共享缓存。
2. 背景合成单个 BackgroundFX 组件，改单元素多重 background-image（base + grade + vignette 三层即可）；grain 换 feTurbulence SVG data-URI（约 200B），删 4px 网点。
3. 建 :root 变量层 --bg/--ink/--accent/--space/--radius/--shadow，30 个 hex 与 52 处 rgba 收成约 12 个语义值，对接 tailwind.config 的 extend。
4. 内联清零：margin-top 收成六档（4/6/8/12/22/34）改 .stack 工具类，font-size:15px×11 复用 .t，100 处重复串自然消失。
5. 画布用 aspect-ratio:16/10 加 max-width 容器，内层 transform:scale 缩放；864px/432px 改 grid-cols-[1.75fr_1fr]。
6. 动效把 hover 的 filter 换 transform 加 box-shadow（只走合成层）；视差交给 GSAP ScrollTrigger 驱动 atmos 的 translate3d，只碰 transform/opacity。

## 电影感的技术边界 3 条

1. CSS 能做：多层 radial-gradient 承担光衰与色温、vignette、1px 轮廓光、渐变柔光、遮幅。成本近零，一次栅格，不占帧。
2. CSS 做不到：真实 bloom 与 halation、景深虚化、逐帧颗粒（换噪点图会整屏重绘）、色差、镜头呼吸。
3. 折中：文字页留静态调色，仅首屏上 canvas/WebGL 后处理（+150–300KB JS，每帧 GPU）；性价比最高的是预渲染 4K 噪点贴图加 mix-blend-mode:overlay。
