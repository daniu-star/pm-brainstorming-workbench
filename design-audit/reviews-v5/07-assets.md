# 素材组 · 可落地清单

## 三套调色方案

**A｜BR2049 琥珀—青灰**（实测：亮度 24%、饱和 46%）
深底 `#0E141A`、青灰桥 `#3A4A52`（此二为推导）、琥珀 `#E08725`、次暖 `#DE7A28`、冷点 `#1272AC`（后三取自实测）。黑位抬 12/255（纯黑换 `#0A0D10`）；gamma 1.06；饱和 ×0.92。适用：深色首屏、封面大图。[色源](https://moviebarcodes.app/?film=blade-runner-2049)

**B｜Dune 沙金—暗青**
主 `#D9A066`、高光 `#F0D2A8`、中 `#B9773F`、暗 `#4A3020`、冷 `#22302E`（补色推导）。黑位抬 20/255；gamma 1.10；饱和 ×0.88。适用：图文长页、海报墙。[色源](https://paletadecolores.org/en/movie-color-palettes/dune.html)

**C｜Arrival 灰蓝**
`#2B3030`、`#4D524E`、`#38474C`、`#1A2930`、`#AAAEAD`；实测饱和 0.187、亮度 0.342。黑位抬 24/255；gamma 1.12；饱和 ×0.78。适用：正文与图表区。[色源](https://framethrower.ai/movie-color-palettes/arrival-2016)

## 质感实现

1. **颗粒（CSS 零依赖）**：`feTurbulence type="fractalNoise" baseFrequency="0.65" numOctaves="3" stitchTiles="stitch"`，叠 `filter: contrast(170%) brightness(1000%)`、`mix-blend-mode: overlay`、透明 0.06–0.12（移动端 0.04）。文字层不叠。[实现](https://css-tricks.com/grainy-gradients/)
2. **光晕 bloom**：`UnrealBloomPass(resolution, strength, radius, threshold)`；网页取 strength 0.35–0.6、radius 0.4、threshold 0.85–0.92、smoothWidth 0.01、5 级 mip，只让高光溢出。[实现](https://threejs.org/docs/#examples/en/postprocessing/UnrealBloomPass)
3. **景深 + 暗角**：BokehPass 示例 `focus 500 / aperture 5 / maxblur 0.01`；纯 CSS 三层 `blur(0/2px/6px)`、透明度 1/0.6/0.35。暗角 `radial-gradient(ellipse at 50% 45%, transparent 38%, rgba(0,0,0,.55) 100%)`，强度 0.35–0.55。[实现](https://threejs.org/docs/#examples/en/postprocessing/BokehPass)

## 中文片名排印

- 字体：Noto Serif SC 200–900（OFL）、霞鹜文楷 3 字重（OFL）。[1](https://fonts.google.com/noto/specimen/Noto+Serif+SC) [2](https://github.com/lxgw/LxgwWenKai)
- 片名 H1：2–4 字，`clamp(56px, 7vw, 104px)`；字距 2 字 0.12em、4 字 0.06em；行高 1.15–1.25；字重 500–600。
- 副标：11–13px，全大写，字距 0.30–0.40em，行高 1.6。
- 数字：等宽 lining，字号 = H1 × 0.42–0.50，字距 0.02em。不用伪斜体与合成粗体。

## 4 个 title card 结构

1. **Se7en**：左/上贴边 8–12% 非对称；衬线混手写；抖动 3–5Hz；黑场 ≥90%。
2. **Blade Runner 2049**：居中偏下（基线 62–68%）；全大写无衬线；字距 0.18–0.25em；琥珀压深底；主标宽仅占 18–22%。
3. **Dune**：单行居中；字距 0.30em；字重 300–400；沙金 `#D9A066`；留白 ≥55%。
4. **Arrival**：极细 200–300；大字号 + 0.25em 字距；冷灰 `#AAAEAD`；置于 38–42% 高度，下压一行 11px 说明。

H1 改造：桌面取第 3 条（居中、字距 0.30em、留白 55%），移动取第 1 条（左贴边 10%）。

## 不要用

1. 青橙满屏：背景青、按钮橙、阴影全蓝，暖色占比超 10% 即廉价赛博。
2. 颗粒 + 暗角 + 电影黑边三件套全叠：颗粒 >0.15、暗角 >0.6 糊字掉对比；黑边只用于视频封面。
