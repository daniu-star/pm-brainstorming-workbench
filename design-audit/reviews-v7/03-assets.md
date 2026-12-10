# 03 · 素材审计（reviews-v7）

只读审计，未改动 `frontend/` 下任何业务代码。素材面＝`frontend/public/media/`（11 图＋1 视频）、`media/v19/`（13 图）、`public/img/noise.png`、`.ardot/assets/v19/plates.json`（5 底图＋2 贴图）、原型 `design-audit/prototype/v21-*.png` 五屏（1440×900）。屏号：p01 落地 / p02 工作台 / p03 审计 / p04 报告 / p05 登录。

## 一、盘点

### 1.1 media 根目录 11 个＋`img/noise.png`（12 条，816KB）
| 文件 | 尺寸 | 体积 | 来源·授权 | 用在 |
|---|---|---|---|---|
| doc-letterpress.webp | 1200×801 | 87.3KB | Commons·CC BY 3.0 | 生产 page.tsx:333、settings/accounts:160、team:148、HistoryDrawer:188 |
| doc-paper-scan.webp | 1200×675 | 168.7KB | Commons·Public domain | page.tsx:335、ops:137、settings/llm:13 |
| doc-reading-room.webp | 1200×801 | 132.9KB | Commons·Public domain | login:25、product:52、settings/access:84 |
| loop-night-desk.mp4 | 1024×576·6.0s | 83.7KB | 自产（plate-night-window 派生） | 仅 page.tsx:170；五屏 0 处 |
| plate-night-window.webp | 1920×1280 | 57.8KB | seedream 5.5·自产 | login:14、ops:135、session/[id]:158、audit:535 |
| plate-paper-stack.webp | 1920×1280 | 38.0KB | seedream 5.5·自产 | page.tsx:334、r/[token]:66、session/report:73、access:82、llm:15 |
| plate-proof-desk.webp | 1920×823 | 27.2KB | seedream 5.5·自产 | page.tsx:169（同时是视频 poster） |
| plate-typewriter.webp | 1920×1280 | 48.7KB | seedream 5.5·自产 | product:118、session/interview、accounts:160、team:148、HistoryDrawer:188 |
| tex-ink-wash.webp | 1200×720 | 56.7KB | seedream 5.5·自产 | 仅 HistoryDrawer:188 四图轮播 |
| tex-lamp-flare.webp | 1200×675 | 9.8KB | seedream 5.5·自产 | 零引用 |
| tex-paper-fiber.webp | 1200×800 | 97.2KB | seedream 5.5·自产 | HistoryDrawer:188；经 plates._tex 进 p01/p02/p04 |
| img/noise.png | 96×96 | 8.2KB | 程序化 | theme.css:495（opacity .34 overlay）、.ardot/prod.css:1 |

### 1.2 v19 库（13 个，2.8MB，2026-12-10 落盘）
| 文件 | 尺寸 | 体积 | 来源·授权 | 用在 |
|---|---|---|---|---|
| city-bokeh.jpg | 1600×1067 | 185.0KB | Commons·CC BY-SA 2.0 | p05 底板（plates.login） |
| forest-light.jpg | 1600×1067 | 386.1KB | Commons·CC BY-SA 4.0 | p03 底板（plates.audit，亮度 −10） |
| glass-facade.jpg | 1600×1200 | 248.0KB | Commons·CC0 | 零引用（全库最贴题的一张） |
| glow-amber.jpg | 1600×1000 | 153.5KB | 程序化·缺 license | 零引用（prep_v19.py:28 只声明未取用） |
| glow-mint.jpg | 1600×1000 | 151.8KB | 程序化·缺 license | 零引用 |
| glow-teal.jpg | 1600×1000 | 150.2KB | 程序化·缺 license | 零引用 |
| glow-violet.jpg | 1600×1000 | 150.8KB | 程序化·缺 license | 零引用 |
| poster-glass-tower.jpg | 1600×686 | 128.1KB | seedream·缺 license、model 空 | p01＋p02 底板（同一张复用 2 屏） |
| poster-liquid.jpg | 1600×686 | 153.8KB | seedream·缺 license | 零引用 |
| poster-night-window.jpg | 1600×686 | 107.1KB | seedream·缺 license | 零引用（与 plate-night-window 同母题重复） |
| poster-veil.jpg | 1600×1067 | 137.1KB | seedream·缺 license | plates.landing 已生成，build_v20 从未调用 |
| silk-flow.jpg | 1600×1067 | 546.1KB | Commons·CC0 | p04 底板（plates.report） |
| wet-asphalt.jpg | 1600×1067 | 302.1KB | Commons·CC BY-SA 2.0 | 零引用（p50=8.3，近全黑） |

### 1.3 plates.json（1453KB，7 键）
5 张 1440×900 JPEG q74（prep_v19.py:16 定 W,H=1440,900；:31 q74）＋2 张贴图：landing 87.6KB（poster-veil，**死图**）/ workbench 124.9KB（poster-glass-tower→p01＋p02）/ audit 231.2KB（forest-light→p03）/ report 347.7KB（silk-flow→p04）/ login 117.2KB（city-bokeh→p05）/ _tex 165.0KB（512×512） / _noise 16.2KB（128×128）。
内联成本：五屏 HTML 合计 3132KB，其中 98% 是 base64；01-landing.html 644KB（630KB base64）、04-report.html 848KB；同一张 166KB 底图在 p01 内联两次（build_v20.py:285 的 `plate("workbench")` 用于 `.plate` 与 `inset:-8%` 放大层）。

### 1.4 被使用 / 零引用
- 26 个文件：15 个进渲染或生产（57.7%），11 个零引用（42.3%）。
- 零引用体积 1,601,799B / 3,694,592B = 43.4%（1.56MB）。
- 只看 v19：4/13 进五屏（30.8%），9/13 零引用（69.2%）——母题库的大头没上屏。
- 五屏实际底板只有 4 张源图：poster-glass-tower 复用 2 屏，forest-light、silk-flow、city-bokeh 各 1 屏。

## 二、评分（0–100）

| 维度 | 分 | 依据 |
|---|---|---|
| 与主题契合度（玻璃/通透/自然） | 32 | 字面「玻璃」只有 2 张，其中 glass-facade（CC0、1600×1200）零引用；五屏 2/5 靠同一张 AI 玻璃塔；p04 底板是与母题无关的和服绣片；「自然光」只剩 forest-light 1 张 |
| 真实感（非 AI 感） | 43 | 4 张 AI 底板 8×8 平坦块占 31.9–57.6%、边缘能量 39.1–128.1，真照 doc-letterpress 仅 2.3% / 383.6，差距 20 倍；silk-flow 文物照被视觉复核读作「塑料缎面」，玻璃塔 mullion 间距不匀 |
| 可用率 | 45 | 57.7% 文件被引用，但「被引用≠可辨」：p03 底板被 scrim 压到只能读出「flat dark gradient」，p04「no photographic image legible」，仅 p05 照片可辨；plates.json 1/7 体积从未上屏 |
| 版权合规清晰度 | 38 | 根 MANIFEST 11/11 齐全；v19 仅 5/13 有 license、4 张 poster 的 `model` 为空（v19/MANIFEST.json:102）；进渲染的 2 张 CC BY-SA＋生产 1 张 CC BY 3.0 全部无署名，`frontend/app`＋`frontend/components` 内 0 处来源 UI |

## 三、问题清单

| 编号 | 问题 | 证据（文件/尺寸/行号） | 为什么错 | 替代素材（检索词或生成提示词） |
|---|---|---|---|---|
| P0-1 | 玻璃母题只由 1 张 AI 图承担 | poster-glass-tower.jpg 1600×686 / 128.1KB 同时铺 p01＋p02；glass-facade.jpg 1600×1200 / 248.0KB 零引用 | 母题广度＝0，两屏重复即暴露同一张图 | Commons `glass stairwell tower interior`、`curtain wall reflection dusk`，出 2 张 2400×1500 真照 |
| P0-2 | 五屏没有任何绝对高光，玻璃读成灰塑料 | 五屏 L≥250 像素＝0 个，max＝249；p99 分别为 218.7 / 203.5 / 192.9 / 171.9 / 177.2；build_v20.py:10 自定规则「每屏必须有 L>250 的高光」 | 磨砂＝把点状光源糊成一片；没有 250 就没有「光穿过」 | 3 张 f/1.4 点光 bokeh 层，hi250 0.5–2%、edge 150–600 |
| P0-3 | 素材在暗底被压成灰 | plate-night-window L=54.1 → ×0.62 over #0d131a → 37.7 → veil .62 → **24.2**；plate-proof-desk 47.7 → 33.8 → **21.6**（theme.css:451-461 opacity .62＋blur 18px；PageAtmosphere.tsx:75-79 veil 梯度）；p95 182 落地约 69；p05 实测 54.9% 像素 <L30、mean L 39.0 | 素材亮度损失 55%，只剩雾 | meanL 70–90、p05≥40 的底板，或 veil 降到 .40 |
| P0-4 | 用错图：silk-flow 是博物馆和服 | v19/MANIFEST.json:154 标题为 Kosode 小袖（江户 19 世纪，东京国立博物馆），546.1KB / 1600×1067，p04 底板 | 报告页要「流动丝绸」，拿到的是平铺绣片，还被读成廉价 AI 缎面 | `backlit sheer curtain sunbeams dust` 实拍，p50 90–130 |
| P0-5 | 无图内水印，但署名义务全部未履行 | forest-light（CC BY-SA 4.0）、city-bokeh（CC BY-SA 2.0）已进 p03/p05；doc-letterpress（CC BY 3.0）在生产页；全仓 0 处「CC BY／署名／素材来源」UI | 署名缺失即侵权风险，SA 还要求衍生图同授权 | 加 `credits` 页＋alt 带作者；或全换 CC0 |
| P1-6 | 压缩率两极：AI 底板压烂、真照超重 | plate-paper-stack 1920×1280 仅 38.0KB＝**0.13 bpp**，8×8 块 51.9% 方差<0.75；plate-proof-desk 0.14 bpp / 57.6%；plate-typewriter 0.16 / 52.2%；对照 doc-letterpress 0.74 / 2.3%、silk-flow 2.55 bpp、forest-light 1.81 bpp | 暗部色带＋块状，真实感先崩；另一边源图 2.5bpp 白付带宽 | AI 底板重导 q82 / 0.5bpp（≤120KB），v19 源图压到 q78 |
| P1-7 | 分辨率与用法不匹配 | 1920×1280 被 blur(18px)＋opacity .62 使用；plate-proof-desk 边缘能量 29.0 → 渲染后 **0.2**，细节损失 >99%（theme.css:451-461） | 为 18px 模糊买 2.46MP 的细节，全是浪费 | 底板降到 1280×800，预算挪给高光层 |
| P1-8 | 色温不统一 | 五屏 R−B：p05 −3.6、p02 +2.2、p01 +7.8、p03 +9.8、p04 **+14.2**，跨度 17.8；p04 均值 R62.9/G56.6/B48.7 偏暖，p05 R38.5/G38.9/B42.1 冷且 B>R | 五屏不是一套系统，冷暖各说各话 | 全库统一 R−B 落 +2…+10，暖图白平衡拉 −200K |
| P1-9 | AI 生成痕迹：无微纹理 | 4 张 AI 底板 8×8 平坦块 31.9–57.6%、边缘能量 39.1–128.1；真照 doc-letterpress 边缘 383.6、平坦 2.3% | 平滑渐变＋零颗粒＝合成感，磨砂一糊就是塑料 | 生成词补 `visible fiber, 35mm grain, no smooth gradient`，或换实拍 |
| P1-10 | 视频没进五屏，且元数据与文件不符 | loop-night-desk.mp4 仅 frontend/app/page.tsx:170 使用；五屏 HTML `<video>` 0 处；MANIFEST.json:55-56 写 `seconds:8`、`resolution:1280x720`，ffprobe 实测 6.0s / 1024×576 / 20fps / 111kbps / 85,672B | 素材成本付了，原型不体现；元数据不可信即无法验收 | 重制 1600×900·8s·24fps ≤600KB，元数据用 ffprobe 回填 |
| P1-11 | base64 内联把体积放大 | 五屏 HTML 3132KB，base64 占 98%；01-landing 644KB 内联同图 2 次（166KB×2）；04-report 848KB | 单屏 0.5–0.85MB，原型无法外发 | 底图改外链或 q68，单屏 HTML ≤120KB |
| P1-12 | plates.landing 是死图 | prep_v19.py:20 生成 landing←poster-veil 87.6KB；build_v20.py:285 用的是 `plate("workbench")` | 1/7 的 plates.json 体积从未上屏，p01 也失去一层「纱」 | 删 landing 键，或改回 poster-veil 做半透明罩层 |
| P1-13 | 五屏里 3 屏照片不可辨 | p03 3×3 区域亮度 68.0/86.5/67.8/61.6/50.2/77.3/36.0/44.5/47.6，视觉复核为「flat dark gradient」；p04「no photographic image legible」；仅 p05 可辨 | 素材投入换不到观感，等于没用 | 降 veil、p95 提到 ≥205、保留 1 处可辨主体 |
| P2-14 | 授权元数据缺口 | v19 8/13 无 license 字段（glow-* 4 张、poster-* 4 张），`"model": ""`（v19/MANIFEST.json:102）；根 MANIFEST 11/11 齐全 | 已上屏的 AI／程序化图无法证明来源 | 补 `model`、`license`、`generated_at`、`seed` |
| P2-15 | 命名与内容不符 | doc-paper-scan 实为 1880 年德国书封蓝金大理石纹纸（MANIFEST.json:27），非「纸张扫描」；poster-night-window 107.1KB 与 plate-night-window 57.8KB 同母题 | 检索与复用时必挑错文件 | 改名 `tex-marble-1880`、`plate-rain-window` |
| P2-16 | 零引用资产 1.56MB | tex-lamp-flare 9.8KB；glow-amber 153.5 / mint 151.8 / teal 150.2 / violet 150.8（四张边缘能量全为 50.0）；wet-asphalt 302.1KB（p50=8.3）；glass-facade 248.0KB | 仓库变重，选材时被误导 | 移出 `public/` 到 `design-audit/assets/unused/` |
| P2-17 | 候选少落 1 张 | scout.py:35 列 `water-surface`，v19 只落 5/6 | 水面／折射母题直接缺失 | 补 `water surface ripple macro` 1600×1067 |

## 四、下一批素材清单

| 编号 | 用途（屏/区域） | 类型 | 规格 | 检索词或生成提示词 | 验收标准 |
|---|---|---|---|---|---|
| N-01 | p02 工作台左栏背景（替换 AI 塔） | 照片 | 2400×1500 WebP ≤180KB | Commons `glass stairwell tower interior`、`curtain wall reflection dusk` | p95≥205、hi250 0.3–1.2%、edge 700–2500、竖梃偏差 ≤0.5px/100px |
| N-02 | p01 hero 上缘点光层 | 照片 | 1920×1200 ≤120KB | `bokeh string lights f/1.4 dark background` | hi250 ≥0.8%、edge 150–600、暗部 >60% 像素 <L40 |
| N-03 | p03 审计层叠反射 | 照片 | 1600×1200 ≤140KB | `double glazing layered reflections overcast` | p05≥55、mid 35–55%、R−B +2…+10 |
| N-04 | p04 报告逆光薄纱（替换和服） | 照片 | 1920×1080 ≤200KB | `backlit sheer curtain sunbeams dust` | p50 90–130、hi250 ≥0.4%、edge 400–1200 |
| N-05 | p05 登录夜窗雨滴 | 照片 | 1600×900 ≤110KB | `rain on window city bokeh night 50mm` | meanL 55–75、p05≥25、<L30 占比 ≤35%、R−B −6…+2 |
| N-06 | p02/p04 面板底木纹 | 纹理 | 1024×1024 可平铺 ≤90KB | `oak desk raking light macro` | 平铺接缝差值 ≤2、edge 250–700 |
| N-07 | p04 报告 multiply 纸纤维 | 纹理 | 1024×1024 ≤80KB | `uncoated paper fiber macro raking light` | meanL 190–215、edge 250–600、8×8 平坦 ≤8% |
| N-08 | 全局磨砂微观层 | 纹理 | 512×512 ≤30KB | `frosted glass micro scratch` | 标准差 6–14、接缝差 ≤1.5、无可见重复周期 |
| N-09 | p01/p02 光斑叠加 | 图形 | 1024×1024 PNG ≤40KB | 生成 `single warm tungsten lamp flare through dirty glass, black background, no objects` | 中心 L≥245、半径 1/3 处 ≥90、无硬边 |
| N-10 | p01 hero 环境视频 | 视频 | 1600×900·8s·24fps ≤600KB | `slow push-in on rain-streaked window, no shake, no text` | 首帧 p95≥190、码率 500–800kbps、首末帧 SSIM ≥0.95 |
| N-11 | 替换 plates.json 五张底板 | 照片＋图形 | 2880×1800 WebP q82 ≤400KB/张 | 由 N-01/02/04/05 裁切 | 8×8 平坦 ≤10%、p95≥200、R−B 统一 +2…+10 |
| N-12 | p04 报告底玻璃折射 | 照片 | 1600×900 ≤120KB | `prism caustics on plaster wall` | 色相跨度 ≥60°、hi250 0.2–1% |
| N-13 | p03 玻璃水痕宏观层 | 照片 | 1600×1000 ≤100KB | `raindrops on glass macro backlit` | hi250 0.3–1%、edge 900–2000 |

## 五、结论

现有 26 个文件 3.5MB（另加 plates.json 1.45MB 内联底图）只够撑 1.5 屏：玻璃母题靠 1 张 AI 塔复用 2 屏、五屏 L≥250 归零、43.4% 体积零引用、3 张 CC 图无署名，视觉上的「玻璃／通透／自然」还没有被素材证明。
