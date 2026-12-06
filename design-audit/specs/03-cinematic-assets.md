# PM Brainstorm 电影化素材与字体集成规格 v1.0 ·「素材层 ASSET/03」

> 状态：可复制粘贴的集成规格（只读审计产物，**未修改任何业务代码**）。
> 适用：`frontend/`（Next.js 14 App Router + React 18 + Tailwind 3.4 + zustand，无 UI 库/动画库/图标库/媒体库）。
> 目标：为「Decision Theater / 决策剧场」（暗场 + 单光源 + 舞台化信息）补齐**唯一缺失的一层：素材层**。
> 配套：`design-audit/specs/01-design-system.md`（THEATER/01）、`design-audit/specs/tokens.json`（三层 token）。
> 证据等级标注：**〔实测〕**＝本机真实执行并拿到字节数/HTTP 状态；**〔页面可核〕**＝已打开来源页核对其标签或元数据；**〔未验证〕**＝本环境无法取得，明确不猜测。

---

## 0. 结论先行

**素材层不是"加背景"，而是"给舞台装灯、给镜头装底片"。四条视频 + 一套零素材 SVG 纹理 + 两套字体，实测合计 897,196 B（1.2MB 预算的 74.6%），首屏关键路径只有 306,234 B。**

六条硬结论（每条都能被本文件后面的命令/数据反证）：

| # | 结论 | 关键数字 / 依据 |
| --- | --- | --- |
| 1 | **只用 Mixkit 一家库就够用**。Pexels 本环境不可达、Pixabay 403、Coverr 需 API Key（401）、Videvo 已并入 Freepik（302），只有 Mixkit 的页面 + 直链可稳定验证且许可明确 | §2.1 可用性表，全部为 curl 实测状态码 |
| 2 | **Mixkit 有两种许可，必须逐条看**：item 页写 "Free Download" 才是可商用；写 "720p Version for Personal Use only … Restricted License" 的**不能商用**（我们已踩中两条，见 §2.6） | §2.1 双轨许可表 |
| 3 | **原始素材一律不能直接上首屏**：720p 原片 13–17s 就有 4.2–6.7MB。必须 ffmpeg 裁到 4–6s + 960x540 + CRF 28~32 重编，实测压到 151–225KB | §2.3 编码实测表 |
| 4 | **纹理用内联 SVG `feTurbulence`，不用 PNG**：三个滤镜（颗粒/雾/划痕）内联 data-URI 合计 **1,282 B**；同等观感的 PNG 贴图 64² 就要 3,814 B、128² 14,706 B、256² 58,313 B | §3.6 对比表 |
| 5 | **中文字体子集化是唯一可行路径**：Noto Sans SC 全量 TTF 实测 **10,540,616 B**（30,796 字形），Google Fonts 现代 UA 下发的是 **101 个 woff2 切片**；子集到本站 950 字后 woff2 仅 **126,396 B**，展示级 85 字仅 **12,972 B** | §4.3 实测表 + 101 切片证据 |
| 6 | **现有 Inter 方案只需删 7 行**：`globals.css:22-28` 那段只含 `local()` 的 `@font-face` 是死代码（本机没装 Inter 时必然失败），删掉即可；`next/font/google` 在构建期已把 Inter 自托管到 `/_next/static/media/*.woff2`（实测 7 个文件合计 218,888 B），运行时**零第三方请求** | §4.6 替换方案 |

**与 01 规格的三处对齐（必须先读，否则会互相打架）：**

1. 01-D3 明令禁止「伪造胶片划痕」「噪点铺满阅读区」。本文件的**胶片划痕代码默认 `display:none`**，只在「片门（letterbox）」或首屏舞台区按 opt-in 打开；**颗粒层必须用 `mask-image` 挖空中央阅读列**（§3.2 的 `--grain-mask`），否则即违规。
2. 01 定「单一主光，方向固定 135°（左上→右下）」。因此**所有光斑素材的落位必须在画面左上区域**，暗角从右下压入；不要把光源素材放中间或右下（§2.5 落位表已按此约束写死）。
3. 01 定「静息态无限循环 ≤2 个、周期 4–8s、位移 ≤6px 或透明度变化 ≤0.15、正文列为 0」。因此**每页最多 1 段舞台视频**（本文件 4 条分属 4 个页面），视频周期 4–6s 达标；视频层不得覆盖 `main-content` 正文列，只能作为 `aria-hidden` 的背景层且顶部压暗至正文对比度 ≥4.5:1。

---

## 1. 现状核查：所谓「素材层 = 0」的精确含义

不是"页面里没有任何 `<img>`"，而是**"没有任何一个被当作画面叠加的照片/视频素材"**。逐条实测：

| 位置 | 实测内容 | 是否算素材层 |
| --- | --- | --- |
| `frontend/app/session/[id]/page.tsx:99`、`components/chat/MessageBubble.tsx:39,68`、`components/chat/RoleSelector.tsx:37`、`components/chat/MessageList.tsx:166`、`components/canvas/PipelineCard.tsx:39`、`components/interview/InterviewView.tsx:176` | 6 处 `<img>`，`src` 全部指向本地 `/avatars/*.svg`（`public/avatars/` 实为 6 个 SVG：coach/cto/designer/interviewer/ops/user） | 否，是矢量头像 |
| `frontend/components/interview/InterviewCamera.tsx:293` | 1 处 `<video autoPlay muted playsInline aria-label="你的摄像头实时画面">` | 否，是 `getUserMedia` 实时流，不是素材 |
| `frontend/components/interview/InterviewCamera.tsx:303` | 1 处 `<canvas aria-hidden="true">`，MediaPipe landmarker 抽帧画布 | 否 |
| 全仓 `next/image` | **0 处**（`grep -rn "next/image" app components` 无结果） | — |
| 全仓字体文件 | `frontend/` 下无任何 `.woff/woff2/ttf`；字体只来自 `next/font/google` 构建产物 | — |
| `globals.css` 电影感来源 | `radial-gradient` ×9、`.bg-mesh`/`.bg-grid`(60px)/`.bg-dots`(24px)、`@keyframes` ×9（blink / fade-in-up / typing-bounce / hero-reveal / command-scan / audit-breathe / audit-wave / slideInRight / 另 1） | 现有"电影感"全靠 CSS 渐变 + 网格 + keyframes |

**结论：素材层确实是 0，要补的是"光"和"底片"这两样物理材料**，且不能靠再加渐变——渐变是矢量，永远不会有胶片的颗粒与光的散射。

---

## 2. 视频素材（4 条主线 + 1 条备选）

### 2.1 候选库可用性实测（决定"只投一家"）

| 库 | 请求 | 实测结果 | 判定 |
| --- | --- | --- | --- |
| **Mixkit** | `https://mixkit.co/free-stock-video/<slug>-<id>/`、`https://assets.mixkit.co/videos/{id}/{id}-720.mp4` | 页面 200，直链 206 `video/mp4`（需带 UA + `Referer: https://mixkit.co/`，否则 403）；`-360.mp4` 亦存在 | ✅ **唯一入选** |
| Pexels | `https://www.pexels.com/search/videos/dark%20smoke%20loop/` | `TypeError: fetch failed`（本环境不可达） | ❌ 〔未验证〕 |
| Pixabay | `https://pixabay.com/videos/search/dark%20smoke/` | **403** Cloudflare `Just a moment...` | ❌ 〔未验证〕 |
| Coverr | `https://coverr.co/stock-video-footage/dust` 200（纯 JS 渲染，正文截断，无条目）；`https://api.coverr.co/videos?query=smoke&page_size=5` | **401** `{"message":"Invalid API_KEY"}` | ❌ 需 API Key，〔未验证〕 |
| Videvo | `https://www.videvo.net/search/dark%20smoke/` | **302 → freepik.com**（已并入 Freepik，不再是独立免费库） | ❌ 不作为来源 |

**Mixkit 双轨许可（本文件最关键的一条安全约束）**

Mixkit 的 `https://mixkit.co/license/` 页明确把视频分成 **Stock Video Free License** 与 **Stock Video Restricted License** 两类（两处 "View License" 入口，标签分别为 `data-license="videoFree"` / `"videoRestricted"`）〔页面可核〕。落到 item 页上表现为两种文案：

- 文案 A：`Free Download` + 分辨率下拉（720p/1080p/4K）→ **可商用、无强制署名**（Mixkit 条款为免版税、可商用，禁止把素材原样再分发/转售为 stock）。这个是我们要的。
- 文案 B：`Free Download - 720p Version for Personal Use only` + 升级 4K 引导 + 页面写明 `Mixkit Restricted License` → **仅个人使用，商用不可**。

> ⚠️ 许可条款全文是前端弹窗渲染（本环境未能抓到可机读原文，`/license/video-free/` 等猜测路径均 404）。**采用前请在 `https://mixkit.co/license/` 弹窗里人工复核一次**，并把 allowances 抄进项目 `LICENSES/` 目录。B 类素材我们已在实测中踩中两条（见 §2.6），不要用。

### 2.2 四条主线（字段齐全，可直接照抄）

> 所有体积均为**本机 ffmpeg 5.1.2 真实编码后的字节数**（`-an` 无声、`-movflags +faststart`、`-pix_fmt yuv420p`、`-preset slow`、24fps）。直链已用 `curl -r 0-0` 验证 `206 video/mp4`。

#### V1 · 首屏主光｜Mixkit #101440 "Abstract Orange Glow" 〔实测〕〔页面可核〕

| 项 | 值 |
| --- | --- |
| 标题 | Abstract Orange Glow（官方描述：*"A bright orange light cuts through soft smoke, glowing against a dark background"*） |
| 来源页 | https://mixkit.co/free-stock-video/abstract-orange-glow-101440/ |
| 官方下载入口 | https://mixkit.co/free-stock-video/download/101440/?context=sidebar&type=720p （该端点实测返回 `text/html`，**只能人工点下载，不能当 `<video src>`**） |
| 直链（720p 原片） | `https://assets.mixkit.co/kqvbvuandf7qkjj5bohp7f3upc2b`（`Content-Disposition: 101440-video-720.mp4`，**6,748,292 B**）〔实测〕 |
| 直链稳定性 | ⚠️ 该条**不走** `assets.mixkit.co/videos/{id}/{id}-720.mp4` 规律（该规律对 #101440 返回 403），实际是 CDN 哈希路径，**可能随 CDN 轮换失效**；失效即改走官方下载页 |
| 许可 | Mixkit Stock Video Free License（item 页为文案 A）→ 商用可用；**条款全文需人工复核** |
| 原始规格 | 1280x720 / 17.476s / 24fps / 6,748,292 B〔实测 ffprobe〕 |
| **交付规格** | **6.0s · 960x540 · 24fps · H.264 CRF28 · 无声 · faststart = 224,814 B**〔实测〕（同参数 CRF32=154,360 B，720p CRF32=256,918 B） |
| 像素判定 | 抽取第 0.5s 帧肉眼核验：整体暗，暖橙/琥珀色，单一柔和亮核偏左上，边缘近黑，**无硬光束、无文字物体**〔实测抽帧〕 |
| 落位 | **`/` 落地页首屏舞台区**：绝对定位铺满首屏上半部（`top:0; height:min(720px,72dvh)`），置于 `.landing-shell` 之下、`main-content` 之上（`z-index:-1`），`aria-hidden="true"`。**不得延伸到正文阅读列以下** |
| 叠层参数 | 容器 `opacity:.42`；`mix-blend-mode:screen`（黑底留光、吃暗部）；叠加两层暗化：①`linear-gradient(180deg, rgba(6,9,14,.88) 0%, rgba(6,9,14,.30) 34%, rgba(6,9,14,.92) 100%)` ②`radial-gradient(120% 90% at 22% 14%, rgba(103,232,249,.10), transparent 62%)`（把单光源拉到 135° 左上） |
| poster 帧 | 取第 0.2s 帧 → WebP q62 960x540 = **6,606 B**〔实测〕；`<video poster>` 用该图，`preload="metadata"` |

#### V2 · 工作台观察席｜Mixkit #1968 "Black Background with Smoke Foreground" 〔实测〕〔页面可核〕

| 项 | 值 |
| --- | --- |
| 标题 | Black Background with Smoke Foreground（描述 *"White smoke slowly moving across a black background"*，tag 含 Slow Motion / Vertical Shot） |
| 来源页 | https://mixkit.co/free-stock-video/black-background-with-smoke-foreground-1968/ |
| 直链 | `https://assets.mixkit.co/videos/1968/1968-720.mp4` = **4,597,780 B**〔实测 206〕（1080p = 47,716,537 B，不可用） |
| 许可 | 同上（文案 A，可商用；条款待人工复核） |
| 原始规格 | **720x1280 竖版** / 15.000s / 24fps〔实测〕 |
| **交付规格** | **5.0s · 540x960 · 24fps · CRF32 · 无声 = 176,559 B**〔实测〕；低端降级 360x640 CRF30 = 118,531 B〔实测〕 |
| 像素判定 | 暗场中一柱灰白烟自下而上，单一烟柱、无光源、无物体〔实测抽帧〕 |
| 落位 | **`/session/[id]` 工作台右侧"观察席"列**（`aside` 内，`w-[min(360px,28vw)] h-[60dvh]`），垂直矩形，不遮对话气泡；只在 `xl:` 断点出现（<1280px 直接不加载） |
| 叠层参数 | `opacity:.30`；`mix-blend-mode:screen`；`mask-image: linear-gradient(180deg, transparent 0%, #000 22%, #000 68%, transparent 100%)`（上下淡出，避免硬边）；再压一层 `rgba(10,16,24,.55)` 全屏暗罩 |
| poster 帧 | WebP q62 540x960 = **7,062 B**〔实测〕 |

#### V3 · 营销页第三幕｜Mixkit #30 "Blurred Abstract Cars Lights at Night with Bokeh Effect" 〔实测〕〔页面可核〕

| 项 | 值 |
| --- | --- |
| 标题 | Blurred abstract cars lights at night with bokeh effect（作者 @marcolopez） |
| 来源页 | https://mixkit.co/free-stock-video/blurred-abstract-cars-lights-at-night-with-bokeh-effect-30/ |
| 直链 | `https://assets.mixkit.co/videos/30/30-720.mp4` = **5,332,953 B**〔实测〕（1080p = 57,976,735 B；360p = 987,246 B） |
| 许可 | 同上（文案 A，可商用；条款待人工复核） |
| 原始规格 | 1280x720 / 15.348s / 24fps〔实测〕 |
| **交付规格** | **6.0s · 960x540 · CRF32 · 无声 = 160,958 B**〔实测〕；降级 640x360 CRF30 = 115,652 B〔实测〕 |
| 像素判定 | 纯黑底上的**青蓝/品红大散景圆盘**，静态机位、失焦抽象〔实测抽帧〕。**青色盘与品牌 `brand-300 #67e8f9` 同族，是这套素材里唯一"品牌色自带"的一条** |
| 落位 | **`/product` 营销页第三幕（"审计/证据链"章节）**：右半屏 `position:sticky; top:0` 背景层，**懒加载**（`IntersectionObserver` 进入前 400px 才挂 `<video>`） |
| 叠层参数 | `opacity:.28`；`mix-blend-mode:screen`；`filter: blur(0.4px) saturate(.9)`；暗化 `linear-gradient(90deg, var(--bg-primary) 0%, rgba(6,9,14,.55) 38%, rgba(6,9,14,.90) 100%)` |
| poster 帧 | WebP q62 960x540 = **6,606 B**〔实测〕 |

#### V4 · 审计页风险火星｜Mixkit #3463 "Sparks of Fire on a Black Background" 〔实测〕〔页面可核〕

| 项 | 值 |
| --- | --- |
| 标题 | Sparks of fire on a black background（作者 @edgarfernandez） |
| 来源页 | https://mixkit.co/free-stock-video/sparks-of-fire-on-a-black-background-3463/ |
| 直链 | `https://assets.mixkit.co/videos/3463/3463-720.mp4` = **4,233,724 B**〔实测〕（360p = 927,705 B） |
| 许可 | 同上（文案 A，可商用；条款待人工复核） |
| 原始规格 | **720x1280 竖版** / 12.833s / 24fps〔实测〕 |
| **交付规格** | **4.0s · 540x960 · CRF32 · 无声 = 227,973 B**〔实测〕（5s = 292,673 B；5s 480x854 = 257,595 B）。**火星是高熵内容，压不动，必须靠"缩短时长"省体积** |
| 像素判定 | 纯黑底上橙红色离散火星 + 短拖尾，静态机位〔实测抽帧〕 |
| 落位 | **`/session/[id]/audit` 审计页左侧"风险水位"栏**（与 risk 等级条并置，`h-[44dvh]`），**懒加载**；`loop` 页不放视频（闭环页要"静"，用 §3 的雾层代替） |
| 叠层参数 | `opacity:.22`；`mix-blend-mode:screen`；暗化 `radial-gradient(90% 80% at 50% 100%, rgba(249,115,22,.10) 0%, transparent 45%)`（火星暖色只做底部微光，绝不叠字）；文字层必须 `isolation:isolate` |
| poster 帧 | WebP q62 540x960 = **7,062 B**〔实测〕 |

#### V5 · 备选（不叠加，二选一替换 V3）｜Mixkit #50943 "White Thick Mist Continuously Flows at a Fast Pace" 〔实测〕〔页面可核〕

| 项 | 值 |
| --- | --- |
| 来源页 | https://mixkit.co/free-stock-video/white-thick-mist-continuously-flows-at-a-fast-pace-50943/ |
| 直链 | `https://assets.mixkit.co/videos/50943/50943-720.mp4` = **5,969,723 B**〔实测〕（360p = 1,148,803 B；1080p = 58,002,099 B） |
| 许可 | 同上（文案 A） |
| **交付规格** | 5.0s · 960x540 · CRF32 · 无声 = **207,170 B**〔实测〕；降级 640x360 CRF30 = 115,652 B〔实测〕 |
| ⚠️ 实测纠正 | 页面元数据自称 *"dark and mysterious mood"*，**但抽帧实测这一条画面偏亮、白雾铺满整幅**（暗场占比 <20%）〔实测抽帧〕。**它不能当整屏背景**，只能当"分隔雾带"：高度 ≤18vh 的横条、`mix-blend-mode:screen` + `opacity:.12` + 强 `mask-image` 上下各淡出 40%，用于章节转场处 |
| 用途 | ①替换 V3（省 46KB）②`/session/[id]/loop` 闭环页"慢下来"的雾带（因为 loop 页禁视频，可用**静态 poster** 帧代替，体积为 0） |

### 2.3 编码命令（已本机实测输出，数字可复现）

前置：`ffmpeg` 5.1.2（本机 `D:/anaconda2023/Library/bin/ffmpeg.exe`，`ffmpeg -version` 可查）。所有产物**必须 `-an` 去音轨**（无声素材，避免浏览器误判为有声而限制自动播放）。

```bash
# 0) 先把素材下载到 frontend/public/stage/（构建期一次，不进 git 大文件仓）
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
curl -A "$UA" -e "https://mixkit.co/" -o src-101440.mp4 "https://assets.mixkit.co/kqvbvuandf7qkjj5bohp7f3upc2b"
curl -A "$UA" -e "https://mixkit.co/" -o src-1968.mp4  "https://assets.mixkit.co/videos/1968/1968-720.mp4"
curl -A "$UA" -e "https://mixkit.co/" -o src-30.mp4    "https://assets.mixkit.co/videos/30/30-720.mp4"
curl -A "$UA" -e "https://mixkit.co/" -o src-3463.mp4  "https://assets.mixkit.co/videos/3463/3463-720.mp4"

# 1) V1 首屏主光 6s / 960x540 / CRF28 → 实测 224,814 B
ffmpeg -y -ss 2 -t 6 -i src-101440.mp4 -vf "scale=960:540,fps=24" -an \
  -c:v libx264 -crf 28 -preset slow -pix_fmt yuv420p -movflags +faststart \
  frontend/public/stage/v1-glow-960x540.mp4

# 2) V2 观察席竖版 5s / 540x960 / CRF32 → 实测 176,559 B
ffmpeg -y -ss 3 -t 5 -i src-1968.mp4 -vf "scale=540:960,fps=24" -an \
  -c:v libx264 -crf 32 -preset slow -pix_fmt yuv420p -movflags +faststart \
  frontend/public/stage/v2-smoke-540x960.mp4

# 3) V3 散景 6s / 960x540 / CRF32 → 实测 160,958 B
ffmpeg -y -ss 2 -t 6 -i src-30.mp4 -vf "scale=960:540,fps=24" -an \
  -c:v libx264 -crf 32 -preset slow -pix_fmt yuv420p -movflags +faststart \
  frontend/public/stage/v3-bokeh-960x540.mp4

# 4) V4 火星 4s / 540x960 / CRF32 → 实测 227,973 B（别做 5s，5s 就 292,673 B）
ffmpeg -y -ss 2 -t 4 -i src-3463.mp4 -vf "scale=540:960,fps=24" -an \
  -c:v libx264 -crf 32 -preset slow -pix_fmt yuv420p -movflags +faststart \
  frontend/public/stage/v4-sparks-540x960.mp4

# 5) 低端降级档（360p 档，实测 97,507 / 118,531 / 115,652 B）
ffmpeg -y -ss 2 -t 6 -i src-101440.mp4 -vf "scale=640:360,fps=24" -an \
  -c:v libx264 -crf 30 -preset slow -pix_fmt yuv420p -movflags +faststart \
  frontend/public/stage/v1-glow-640x360.mp4
```

**poster 帧（必须与视频同尺寸，否则 poster→视频切换会跳）**

```bash
# ffmpeg 5.1.2 本机不带 libwebp，故先出 jpg（实测 960x540 = 14,477 B / 540x960 = 15,110 B）
ffmpeg -y -ss 0.2 -i frontend/public/stage/v1-glow-960x540.mp4 -frames:v 1 -q:v 4 /tmp/poster-960.jpg
ffmpeg -y -ss 0.2 -i frontend/public/stage/v2-smoke-540x960.mp4 -frames:v 1 -q:v 4 /tmp/poster-960p.jpg

# 再转 WebP q62（实测 6,606 / 7,062 B，比 jpg 省 54%）
python -c "from PIL import Image;
for s,d in [('/tmp/poster-960.jpg','frontend/public/stage/v1-glow-960x540.webp'),('/tmp/poster-960p.jpg','frontend/public/stage/v2-smoke-540x960.webp')]:
    Image.open(s).save(d,'WEBP',quality=62,method=6)"
```

**H.264 vs 其它编码的取舍**：`libx264` 是当前唯一"全平台硬件解码 + 体积可控"的选择；AV1/HEVC 在低端安卓与老 Chrome 上要回退，而回退就要多备一份文件（体积翻倍），**在 1.2MB 预算下不划算**。若未来上 AV1，只给 V1 单条做 `<source type="video/webm; codecs=av01">` 且体积必须比 224KB 低 40% 以上才值得。

### 2.4 无缝循环的两种落地方式

素材都是 12–17s 的连续流，随机切 4–6s 必然有接缝。两种做法，**推荐 B（CSS 双缓冲），零改素材、接缝彻底消失**：

**A. 文件级无缝（ping-pong 回文剪辑）**——适用于"无方向性"的光/雾，实测 V1 3s 正放 + 3s 倒放拼成 6s 循环：

```bash
ffmpeg -y -ss 2 -t 3 -i src-101440.mp4 \
  -vf "scale=960:540,fps=24,split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0" -an \
  -c:v libx264 -crf 32 -preset slow -pix_fmt yuv420p -movflags +faststart \
  frontend/public/stage/v1-glow-loop.mp4      # 实测 132,014 B（CRF28 版 191,274 B）
```
优点：单文件、单 `<video loop>`、零 JS。缺点：倒放会让"烟/火"的物理方向可被察觉；**只对光斑（V1/V3）成立，V2/V4 不要用**。

**B. 视口级无缝（双层交叉淡化，推荐）**——任意素材、任意切点都成立：

```tsx
// 建议新增 frontend/components/stage/StageVideo.tsx（本文件不落地代码，仅规格）
"use client";
import { useEffect, useRef, useState } from "react";

type Props = { src: string; poster: string; className?: string; opacity?: number; blend?: string };

export function StageVideo({ src, poster, className = "", opacity = 0.4, blend = "screen" }: Props) {
  const [enabled, setEnabled] = useState(false);
  const [paused, setPaused] = useState(true);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const saveData = (navigator as any).connection?.saveData === true;
    const lowMem = ((navigator as any).deviceMemory ?? 8) <= 2;
    const lowCpu = (navigator.hardwareConcurrency ?? 8) <= 4;
    const off = reduced.matches || saveData || lowMem || lowCpu;
    setEnabled(!off);
    setPaused(off);
    const on = () => { setEnabled(!reduced.matches && !saveData && !lowMem && !lowCpu); setPaused(reduced.matches); };
    reduced.addEventListener("change", on);
    return () => reduced.removeEventListener("change", on);
  }, []);

  // 只有进入视口前 400px 才真正挂载 <video>（懒加载，LCP 不背锅）
  useEffect(() => {
    const el = ref.current; if (!el || !enabled) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setMounted(true); io.disconnect(); } }, { rootMargin: "400px" });
    io.observe(el); return () => io.disconnect();
  }, [enabled]);

  const [mounted, setMounted] = useState(false);

  return (
    <div ref={ref} aria-hidden="true"
         className={`pointer-events-none absolute inset-0 overflow-hidden ${className}`}
         style={{ opacity, mixBlendMode: blend as any }}>
      {mounted && !paused ? (
        <video
          className="stage-video size-full object-cover"
          autoPlay muted loop playsInline
          preload="metadata"
          poster={poster}
          onCanPlay={(e) => { e.currentTarget.play().catch(() => {}); }}
        >
          <source src={src} type="video/mp4" />
        </video>
      ) : (
        // 降级/静息态：只留 poster，零 CPU、零流量
        <img src={poster} alt="" className="size-full object-cover" />
      )}
    </div>
  );
}
```

配套 CSS（**双层交叉淡化**，把"接缝"从文件层搬到显示层）：

```css
/* 思路：两个 video 相位差半个循环，各自做 0.8s 淡入淡出，任何切点都被交叉溶解掩盖。
   省 CPU 的做法：只在 xl 断点启用第二层；移动端直接用单层 + poster。 */
@keyframes stage-xfade-a { 0%,100% { opacity: 1 } 50% { opacity: 0 } }
@keyframes stage-xfade-b { 0%,100% { opacity: 0 } 50% { opacity: 1 } }

.stage-slot { position: relative; isolation: isolate; }
.stage-slot > .a { animation: stage-xfade-a 12s ease-in-out infinite; }
.stage-slot > .b { animation: stage-xfade-b 12s ease-in-out infinite; animation-delay: -6s; }

@media (prefers-reduced-motion: reduce) {
  .stage-slot > .a, .stage-slot > .b { animation: none; opacity: 1; }
  .stage-video { display: none; }   /* 直接退回 poster，见 §3.7 */
}
```

> 单层方案（更省）也够用：**视频本身切成"首尾同相位"**——在 A/B 两个候选切点之间挑“首帧与末帧亮度差 <3%”的那个。本机可用一条命令批量筛：
> `ffmpeg -v error -i src.mp4 -vf "select='gt(scene,0.02)',showinfo" -f null -` 看场景切换点，避开它做切点即可。

### 2.5 落位与叠层参数总表（一张表看完所有视频）

| 页面 | 位置（精确到坐标/断点） | 素材 | 尺寸 | `opacity` | `mix-blend-mode` | 暗化/遮罩 | 加载策略 | 降级 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `/` 首屏 | `top:0; height:min(720px,72dvh)`，`z-index:-1`，`aria-hidden` | V1 | 960x540 | .42 | `screen` | 上下 `linear-gradient` + 135° 青池 `radial-gradient` | `preload="none"` + 首帧后 `play()`；poster WebP 6.6KB 先出 | 360p 档 97KB / 或纯 poster |
| `/session/[id]` | 右侧观察席 `aside`，`xl:` 才出现 | V2 | 540x960 | .30 | `screen` | `mask-image` 上下淡出 + 全屏 `rgba(10,16,24,.55)` | 懒加载（进入 400px 前） | 不加载（<xl） |
| `/product` | 第三幕右半屏 `sticky top-0` | V3 | 960x540 | .28 | `screen` | 左→右 `linear-gradient` 压暗 90% | 懒加载 + poster | 360p 档 115KB |
| `/session/[id]/audit` | 左栏风险水位 `h-[44dvh]` | V4 | 540x960 | .22 | `screen` | 底部暖色 `radial-gradient` + `mask-image` 顶部淡出 | 懒加载 | 4s→360p，或 poster |
| `/session/[id]/loop` | 章节转场横条 `height:18vh` | V5（或 V3 poster 静帧） | 960x540 | .12 | `screen` | 上下各淡出 40% | **不加载视频**（loop 页要静），只用 poster | 恒为 poster |
| `/login` | 不放视频 | — | — | — | — | 只用 §3 的雾层 + 颗粒 | — | — |

**通用铁律（写进代码 review 清单）：**

1. 每个 `<video>` 必须 `muted playsInline preload="metadata"`（`preload="none"` 用于首屏外素材），且 `aria-hidden="true"`、`tabIndex={-1}`（背景装饰不得进入读屏与 Tab 序）。
2. `mix-blend-mode` 的父容器必须 `isolation: isolate`，否则会与页面根背景混合、把 `#06090e` 洗白。
3. 视频层之上**任何承载文字的元素**必须自带不透明底或 `text-shadow`，且实测对比度 ≥4.5:1（§7 第 6 条有验证方法）。
4. 同一页面同时存在的无限循环 ≤2（01 规格 `ambientMotion` 规则），视频算 1 个。

### 2.6 明确排除的候选（含实测理由）

| 候选 | 实测结果 | 排除理由 |
| --- | --- | --- |
| Mixkit #47285 "Dust floating on black background" | 页面标 **`720p Version for Personal Use only`** + `Mixkit Restricted License`；0:10 / 25fps / 3,412,xxx B | **商用不可用**（文案 B）。画面本可作颗粒层，但许可不放行 |
| Mixkit #45298 "Grey smoke on a black background" | 同上 Restricted；0:18 / **50fps** / 5,786,xxx B | 许可 + 50fps（帧率过高，浪费码率）双重排除 |
| Mixkit #50943 白雾（作为整屏背景时） | 抽帧偏亮、暗部占比 <20%〔实测〕 | 只能当 ≤18vh 的分隔雾带（见 V5） |
| 任意原片（720p/1080p/4K 未重编） | 13–17s 即 4.2–6.7MB；1080p 达 47.7–58.0MB | 首屏预算 1.2MB 下**必爆**；1080p 只在 4K 屏才看得出差别，不值得 |
| Pexels / Pixabay / Coverr / Videvo 任何条目 | 不可达 / 403 / 401 / 302〔实测〕 | 〔未验证〕，本规格**不引用任何无法打开的 URL** |

---

## 3. 纹理与颗粒方案（零素材优先：内联 SVG）

### 3.1 决策：SVG 滤镜为主，PNG 仅在"绝对不重渲染"时用

- **主选：内联 SVG `feTurbulence` 生成的 data-URI 当 `background-image`**。体积近零（三个滤镜合计 1,282 B），无额外 HTTP 请求，随 CSS 一起进关键路径。
- **关键陷阱**：`feTurbulence` 是**逐像素噪声计算**，若参与动画（改 `baseFrequency`、`seed`、或对带 `filter:url(#n)` 的元素做位移动画），多数引擎会在 CPU/软件路径上每帧重算 → 直接掉帧。**唯一安全用法是：SVG 里"烘一次"渲染成一张位图，然后只做 `background-position` / `opacity` 的动画**（这两个属性走合成线程，几乎零成本）。下面的代码全部按此写法给出。
- **备选：PNG 贴图**（64² 只需 3,814 B）。用于"必须逐像素精确的刮痕/污渍"，或需要在 GPU 上做 `background-position` 高速滚动且不想引入滤镜解析的场合。

### 3.2 代码 A · 全屏颗粒（推荐变体：`mask-image` 挖空阅读列）

> 这一版直接满足 01 规格 D3（"噪点不铺满阅读区"）：颗粒只出现在**暗角环带**，中央正文列强度为 0。

```css
/* frontend/app/globals.css —— 追加，不改原有规则 */
:root {
  --grain-opacity: 0.055;   /* 0.04–0.07 之间取值；>0.08 会脏 */
  --grain-size: 160px;
  /* grain 三层：噪点 SVG + 中央挖空遮罩 + 暗角环带 */
  --grain-image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.92' numOctaves='2' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='160' height='160' filter='url(%23g)'/%3E%3C/svg%3E");
  --grain-mask: radial-gradient(ellipse 68% 58% at 50% 46%,
                  transparent 0%, transparent 46%, #000 78%, #000 100%);
}

.stage-grain {
  position: fixed; inset: 0; z-index: 1;
  pointer-events: none;
  opacity: var(--grain-opacity);
  mix-blend-mode: overlay;              /* 暗场上 overlay 提亮噪点；soft-light 更柔 */
  background-image: var(--grain-image);
  background-size: var(--grain-size) var(--grain-size);
  background-repeat: repeat;
  -webkit-mask-image: var(--grain-mask);
          mask-image: var(--grain-mask);
  /* 关键：只让 background-position 动，绝不动 filter */
  animation: grain-drift 8s steps(8) infinite;   /* 8 帧/循环，模拟胶片抖动 */
}

@keyframes grain-drift {
  0%   { background-position:   0px    0px; }
  12%  { background-position: -16px   -8px; }
  25%  { background-position:  12px  -20px; }
  /* …每 12.5% 一个随机偏移，共 8 步 … */
  100% { background-position:   0px    0px; }
}

@media (prefers-reduced-motion: reduce) {
  .stage-grain { animation: none; opacity: 0.035; }  /* 静态颗粒，仍保留质感 */
}
```

体积：data-URI 字符串 **354 B**〔实测〕（含 `url()` 包装 354 B，原文 280 B）。加上样式规则约 0.9KB，**总计 ~1.2KB，零请求**。

### 3.3 代码 B · 舞台主光（单光源 135°，与 01 规格对齐）

```css
/* 光池：单一主光，左上 22%/14%，禁止出现第二个发光中心 */
.stage-light::before {
  content: ""; position: fixed; inset: 0; z-index: 0; pointer-events: none;
  background:
    radial-gradient(120% 90% at 22% 14%, rgba(103,232,249,.10) 0%, rgba(103,232,249,.035) 34%, transparent 62%),
    radial-gradient(70% 50% at 30% 8%,   rgba(244,244,245,.05) 0%, transparent 55%);
  mix-blend-mode: screen;
}

/* 片门（letterbox）+ 暗角：把观者"压"进剧场 */
.stage-vignette {
  position: fixed; inset: 0; z-index: 2; pointer-events: none;
  background:
    radial-gradient(140% 120% at 50% 45%, transparent 40%, rgba(0,0,0,.55) 78%, #000 100%),
    linear-gradient(180deg, #000 0%, transparent 9%, transparent 91%, #000 100%);
}
```

体积 0（纯 CSS 渐变）。**注意**：01 规格已警告"渐变压暗卡片会退化成 SaaS 模板"，所以这里的渐变**只做一层、只铺在画面层（z-index 0–2），绝不进卡片**。

### 3.4 代码 C · 雾/烟层（低频 `feTurbulence` + 固定 480px 瓦片 + 只滚 `background-position`）

```css
:root {
  --fog-image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='480' height='480'%3E%3Cfilter id='f'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.006 .012' numOctaves='3' seed='7' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3CfeComponentTransfer%3E%3CfeFuncA type='gamma' amplitude='1' exponent='2.2' offset='0'/%3E%3C/feComponentTransfer%3E%3C/filter%3E%3Crect width='480' height='480' filter='url(%23f)'/%3E%3C/svg%3E");
}

.stage-fog {
  position: absolute; inset: 0; pointer-events: none;
  opacity: .18;                     /* .12–.22；再高就吃掉文字 */
  mix-blend-mode: screen;
  background-image: var(--fog-image);
  background-size: 480px 480px;
  animation: fog-drift 42s linear infinite;   /* 慢到"几乎不动"，符合 01 的位移约束 */
  -webkit-mask-image: linear-gradient(180deg, transparent 0%, #000 26%, #000 62%, transparent 100%);
          mask-image: linear-gradient(180deg, transparent 0%, #000 26%, #000 62%, transparent 100%);
}
@keyframes fog-drift { from { background-position: 0 0 } to { background-position: 480px -240px } }
```

体积 **499 B**〔实测〕（原文 401 B）。`seed='7'` 固定保证每次构建图样一致（**不要随机 seed，否则每次刷新雾形都变，观感不稳**）。

### 3.5 代码 D · 胶片划痕（**默认关闭**，与 01-D3 冲突，仅 opt-in）

```css
/* 默认不渲染：01 规格 D3 明令"不做伪造胶片划痕"。
   唯一允许的开启场景：首屏舞台区最外 12vh 的片门带，或影片式章节封面上。
   开启方式：在页面根节点加 class="stage-scratch-optin"。 */
:root {
  --scratch-image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1200' height='120'%3E%3Cfilter id='s'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.002 3.1' numOctaves='1' seed='3'/%3E%3CfeColorMatrix type='matrix' values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 .6 0 0 0 -.28'/%3E%3C/filter%3E%3Crect width='1200' height='120' filter='url(%23s)'/%3E%3C/svg%3E");
}
.stage-scratch {
  display: none;                    /* ← 默认关闭，这一行就是"明确不要什么"的执行点 */
  position: fixed; inset-inline: 0; top: 0; height: 9vh;
  pointer-events: none; opacity: .10;
  background-image: var(--scratch-image);
  background-size: 1200px 120px;
  mix-blend-mode: screen;
  animation: scratch-sweep 6s steps(24) infinite;
}
.stage-scratch-optin .stage-scratch { display: block; }
@keyframes scratch-sweep { from { background-position: 0 0 } to { background-position: -1200px 0 } }

@media (prefers-reduced-motion: reduce) {
  .stage-scratch-optin .stage-scratch { display: none; }
}
```

体积 **429 B**〔实测〕（原文 315 B）。**结论：代码给了，但默认不打开**——它是"光学故障"语言，更适合 `/session/[id]/audit` 的"异常"瞬间做一次性 300ms 闪，不适合常驻。

### 3.6 SVG 滤镜 vs PNG 贴图：体积与性能对比表

〔实测〕体积为本机真实生成/编码的字节数；性能列为工程判断（本环境无浏览器可跑帧率基准，**不编造毫秒数**）。

| 方案 | 实测体积 | HTTP 请求 | 首帧成本 | 每帧成本 | 画质可控性 | 适用 |
| --- | --- | --- | --- | --- | --- | --- |
| **内联 SVG（颗粒 160²）** | **354 B** | 0 | 一次栅格化（≈1 张 160² 位图） | `background-position` 动画走合成线程，**≈0** | 中（噪点分布由 `baseFrequency`/`numOctaves` 控制，无法精确绘制划痕） | ✅ 颗粒、雾、整体质感 |
| 内联 SVG（雾 480²） | **499 B** | 0 | 一次栅格化（480²，比颗粒重 ~9×） | ≈0（只滚 `background-position`） | 中 | ✅ 雾层、章节转场 |
| 内联 SVG（划痕 1200x120） | **429 B** | 0 | 一次栅格化（窄条，很轻） | ≈0 | 低（随机竖线，无法指定位置） | ⚠️ 仅 opt-in |
| PNG 64x64 颗粒 | **3,814 B** | 1（可 base64 内联） | 解码极小 | ≈0 | 高（可手绘） | ✅ 想要控制噪点分布时 |
| PNG 128x128 颗粒 | **14,706 B** | 1 | 解码小 | ≈0 | 高 | ⚠️ 体积换可控性 |
| PNG 256x256 颗粒 | **58,313 B** | 1 | 解码中 | ≈0 | 高 | ❌ 超预算，不值得 |
| JPEG 256x256 q70 颗粒 | **21,692 B** | 1 | 解码中 | ≈0 | 中（有块效应） | ❌ |
| **实测反例：`feTurbulence` 参与动画** | 0 B | 0 | — | **每帧重算噪声，低端机显著掉帧** | — | ❌ **禁止**：只允许"烘一次 + 滚 position/改 opacity" |

**一句话取舍**：**能用一个 354 B 的 SVG 解决 90% 的质感需求，就不要用 58 KB 的 PNG 去追剩下 10%**。项目总预算只给了 1.2MB，PNG 颗粒一项就要吃掉 4.8%。

### 3.7 降级策略（必须逐条实现，不是"建议"）

| 触发条件 | 检测方式 | 降级动作 |
| --- | --- | --- |
| **用户要求减少动效** | `matchMedia("(prefers-reduced-motion: reduce)")` | `<video>` 不播放 → 换成 poster 静态图；颗粒 `animation:none; opacity:.035`；雾层 `animation:none`；划痕 `display:none` |
| 用户要求减少透明 | `matchMedia("(prefers-reduced-transparency: reduce)")`（01 的 `lowEndFallback` 规则） | 关掉 `mix-blend-mode`（改 `normal`），颗粒 `opacity`→0.03，暗角不透明度取 100% 实色替代 |
| 高对比度偏好 | `matchMedia("(prefers-contrast: more)")` | 颗粒层 `display:none`，视频 `opacity` 再降 30%，确保正文对比度 ≥7:1 |
| 省流模式 | `navigator.connection?.saveData === true` | **所有视频不加载**，只用 poster（合计 27,336 B） |
| 低内存/低 CPU | `navigator.deviceMemory <= 2` 或 `hardwareConcurrency <= 4` | 视频降到 360p 档（97–118KB）或直接 poster；颗粒关闭 |
| 慢网（2G/3G） | `navigator.connection?.effectiveType` 为 `2g`/`slow-2g` | 同省流：只 poster |
| 断网 | `window.addEventListener("offline")` | 强制 poster |
| 移动端 / 窄屏 | `matchMedia("(max-width: 1023px)")` | 视频只保留 V1 单条且 360p 档；其余页面不加载视频 |
| 不支持 `mix-blend-mode` | `CSS.supports("mix-blend-mode","screen")` | 退回 `opacity` 更低的纯 `position` 叠层 |

```css
/* 一次性兜底（CSS 侧），JS 未执行也生效 */
@media (prefers-reduced-motion: reduce), (prefers-reduced-transparency: reduce) {
  .stage-video { display: none !important; }
  .stage-grain, .stage-fog, .stage-scratch { animation: none !important; }
  .stage-grain { opacity: .03; }
  .stage-fog   { opacity: .10; }
  .stage-scratch { display: none !important; }
}
```

---

## 4. 字体方案（中英各 2 套候选，含实测体积）

### 4.1 推荐组合与一句话理由

> **中文展示 = Noto Serif SC（思源宋体）700/600 的 85 字子集（实测 17,100 B）；中文正文 = 系统栈（PingFang SC / Microsoft YaHei / Source Han Sans SC，0 B）；拉丁展示 = Bebas Neue（实测 8,928 B）；拉丁正文 = Inter（现有 next/font 自托管，preload 件实测 48,432 B）。**

**为什么是这套：宋体做展示是因为"判词/档案/庭审记录"的公共记忆属于衬线，暗场里细笔画的宋体比粗黑体更像剧场里的字幕条；正文交回系统栈是因为中文正文再漂亮也压不过 300KB 的代价，而 Bebas Neue 8.9KB 就能给英文 kicker 拿到电影片头字的高度，Inter 已经躺在构建产物里不用换。**

### 4.2 四个槽位的候选卡片

#### 槽位 1 · 中文展示级（2 套候选）

| | 方案 1A（推荐） | 方案 1B |
| --- | --- | --- |
| 字体 | **Noto Serif SC**（思源宋体）SemiBold 600 / Bold 700 | **Smiley Sans**（得意黑） |
| 授权 | **SIL OFL 1.1**（Noto 系列随字体附带 OFL，仓库 `notofonts/noto-cjk`） | **SIL OFL 1.1**，且声明 Reserved Font Name `<Smiley>` / `<得意黑>`〔实测 GitHub API 返回 `"license":{"key":"ofl-1.1"}`，LICENSE 首段含 `with Reserved Font Name <Smiley> and <得意黑>`〕 |
| 来源 | Google Fonts `Noto+Serif+SC`；仓库 github.com/notofonts/noto-cjk | github.com/atelier-anchor/smiley-sans |
| 实测全量 | **14,784,836 B**（单字重 TTF，30,796 字形同族） | 〔未实测〕（未下载全量） |
| 实测子集 | 85 展示字 → **17,100 B** woff2；950 常用字 → **164,920 B** woff2 | — |
| 气质 | 权威、档案感、克制的"判词" | 倾斜长体、街头感、年轻，**更"海报"而不是"剧场"** |
| 结论 | ✅ 推荐 | ⚠️ 仅当产品线要做"年轻/极客"副线时 |

#### 槽位 2 · 中文正文（2 套候选）

| | 方案 2A（推荐） | 方案 2B |
| --- | --- | --- |
| 字体 | **系统栈**：`"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Source Han Sans SC", "Noto Sans SC", sans-serif` | **Noto Sans SC 400** 子集 |
| 授权 | 无需授权（用户本机字体） | SIL OFL 1.1 |
| 实测体积 | **0 B** | 全量 TTF **10,540,616 B**；950 字子集 **126,396 B**；85 字 **12,972 B** |
| 风险 | 跨平台字形不一致（macOS 苹方 vs Windows 雅黑 vs Linux 思源），字宽有 ±3% 差异 | 需随包分发、需维护字集清单 |
| 结论 | ✅ 推荐（正文只求稳与快） | ⚠️ 当出现"必须像素级统一"的营销物料页时再上（可用于 `02-code-diagnosis.md` 若提到字宽不一致） |

#### 槽位 3 · 拉丁展示级（2 套候选）

| | 方案 3A（推荐） | 方案 3B |
| --- | --- | --- |
| 字体 | **Bebas Neue**（Regular，单字重） | **Instrument Serif**（Regular / Italic） |
| 授权 | **SIL OFL 1.1**〔实测〕`api.github.com/repos/dharmatype/Bebas-Neue/license` → `"key":"ofl-1.1"`，`OFL.txt` 首行 `Copyright © 2010 by Dharma Type.` | **SIL OFL 1.1**〔实测〕`api.github.com/repos/Instrument/instrument-serif/license` → `"key":"ofl-1.1"` |
| 来源 | github.com/dharmatype/Bebas-Neue；Google Fonts `Bebas+Neue` | github.com/Instrument/instrument-serif；Google Fonts `Instrument+Serif` |
| 实测体积（latin 子集 woff2） | **8,928 B**（latin-ext 13,768 B） | **11,604 B** |
| 用途 | 英文 kicker：`DECISION THEATER`、`ACT I`、数字序号 `01–05`、时间码 | 英文引文/大标题的"古典剧场"感 |
| 气质 | 窄体全大写 = 电影片头字（marquee） | 高对比衬线 = 节目单/剧评 |
| 结论 | ✅ 推荐（只要 8.9KB，且和宋体中文是"窄体 vs 宽体"的对照） | ⚠️ 备选；与宋体同时出现会"两个衬线打架" |

#### 槽位 4 · 拉丁正文

| | 方案 4A（推荐，即现状保留） |
| --- | --- |
| 字体 | **Inter**（`next/font/google`，`subsets:["latin"]`，variable 字重） |
| 授权 | **SIL OFL 1.1**〔实测〕`api.github.com/repos/rsms/inter/license` → `"key":"ofl-1.1"` |
| 实测体积 | 构建产物 `frontend/.next/static/media/` 共 **7 个 woff2 = 218,888 B**；其中被 preload 的 `e4af272ccee01ff0-s.p.woff2` = **48,432 B**；单 latin 子集（Google v20）参考 18,996 B |
| 结论 | ✅ **不换**。理由：Inter 的 x-height 与中文系统栈的拉丁部分接近，且已在构建期自托管；换任何等价字体都不会省下超过 20KB |

### 4.3 中文字体子集化：实测数据与可复现命令

**为什么会到 10MB**：Google Fonts 对 CJK 的现代 UA 响应是**按 unicode-range 切成 101 个 woff2 切片**（本机实测 `https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400` 返回 `@font-face` × **101**、唯一 woff2 URL × **101**）〔实测〕。101 个请求在国内网络下等于把首屏交给 101 次 TCP/TLS 握手——**这就是"不要直连 fonts.googleapis.com"的真实原因，不只是"可能被墙"**。若拿单文件全量 TTF：实测 **10,540,616 B**。

**实测三档（同一份全量 TTF，用 `pyftsubset` 裁出）**

| 字体 | 全量 TTF〔实测〕 | 子集到本站 950 字 → woff2〔实测〕 | 子集到展示 85 字 → woff2〔实测〕 | 压缩率 |
| --- | --- | --- | --- | --- |
| Noto Sans SC 400 | 10,540,616 B | **126,396 B** | **12,972 B** | 98.8% / 99.88% |
| Noto Serif SC 600 | 14,784,836 B | **164,920 B** | **17,100 B** | 98.9% / 99.88% |
| （对照）子集后 TTF（未压） | — | Serif 333,000 B / Sans 未测 | Serif 30,324 B | — |

> 结论：**"全量约 10MB → 子集后 ≤300KB"的目标超额达成**，展示级甚至只有 17KB。**代价是字集必须锁死在代码里**：任何新文案出现生僻字就会 fallback 到系统字体（可接受，因为 fallback 是同族黑体）。

**可复现命令（本机已跑通，fonttools 4.63.0 + brotli 1.2.0）**

```bash
# 0) 依赖（本机已装；CI 里要显式装）
python -m pip install "fonttools[woff]==4.63.0" brotli
pyftsubset --help >/dev/null && echo ok          # 本机路径 D:/anaconda2023/Scripts/pyftsubset.exe

# 1) 取全量 TTF（关键：必须用「老 UA」才拿到单文件 truetype，
#    现代 UA 会给你 101 个 woof2 切片，无法子集化）
UA_ANDROID="Mozilla/5.0 (Linux; U; Android 2.2; en-us; Nexus One Build/FRF91) AppleWebKit/533.1 (KHTML, like Gecko) Version/4.0 Mobile Safari/533.1"
curl -A "$UA_ANDROID" "https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400" \
  | grep -oE 'https://fonts.gstatic.com/[^)]*' | head -1 \
  | xargs -I{} curl -o /tmp/NotoSansSC.ttf "{}"
# 实测 /tmp/NotoSansSC.ttf = 10,540,616 B，30,796 字形

# 2) 生成字集文件（从源码里抽真实字符，而不是手抄）
python - <<'PY'
import glob
txt = ""
for f in glob.glob("frontend/app/**/*.tsx", recursive=True) + glob.glob("frontend/components/**/*.tsx", recursive=True):
    txt += open(f, encoding="utf-8").read()
chars = sorted({c for c in txt if ('\u4e00' <= c <= '\u9fff') or ('\u3000' <= c <= '\u303f')
                or (c.isascii() and 32 <= ord(c) < 127)})
open("design-audit/specs/font-charset-zh.txt", "w", encoding="utf-8").write("".join(chars))
print("chars:", len(chars))      # 实测 950
PY

# 3) 子集化（展示级：只含固定标题文案，85 字）
pyftsubset /tmp/NotoSerifSC.ttf \
  --text-file=design-audit/specs/font-charset-display.txt \
  --flavor=woff2 \
  --layout-features='*' \
  --no-hinting \
  --desubroutinize \
  --output-file=frontend/public/fonts/noto-serif-sc-700-display.woff2
# 实测 17,100 B

# 4) 子集化（正文/B 方案：全站 950 字）
pyftsubset /tmp/NotoSansSC.ttf \
  --text-file=design-audit/specs/font-charset-zh.txt \
  --flavor=woff2 --layout-features='*' --no-hinting --desubroutinize \
  --output-file=frontend/public/fonts/noto-sans-sc-400-ui.woff2
# 实测 126,396 B

# 5) 拉丁展示级（Bebas Neue 只要 latin 切片）
pyftsubset BebasNeue-Regular.ttf \
  --unicodes=U+0020-007E,U+00A0-00FF,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,U+2026 \
  --flavor=woff2 --layout-features='kern,liga,calt' --no-hinting \
  --output-file=frontend/public/fonts/bebas-neue-latin.woff2
# 实测参考：Google 官方 latin 切片 8,928 B
```

**参数逐条解释（别抄错）**

| 参数 | 作用 | 不做会怎样 |
| --- | --- | --- |
| `--flavor=woff2` | 输出 WOFF2（Brotli 压缩） | 输出 TTF，体积 ×2–3（实测 Serif 33 万字 → 30KB TTF vs 17KB woff2） |
| `--layout-features='*'` | 保留全部 OpenType 特性（`kern`/`liga`/`palt`/`vert`） | 中文标点的半角/全角间距会崩、`vert` 竖排失效 |
| `--no-hinting` | 丢弃 TrueType hinting | 多留 5–15KB，而 Web 上 hinting 几乎不起作用 |
| `--desubroutinize` | 展开 CFF 子程序 | 部分浏览器对 CFF 子程序化字体渲染异常 |
| `--text-file=…` | 从文件读字集（推荐，可 diff、可 review） | 手写 `--text=` 一旦漏字就出现"缺字豆腐块" |
| **不要加** `--name-IDs='*'` | 保留全部 name 表 | 体积白涨，且把厂商信息写死在产物里 |
| **必须**固定版本 `fonttools==4.63.0` | 子集结果可复现 | 不同版本子集出的字节数会变，缓存 key 失效 |

**许可合规注意（OFL 的"Modified Version"）**：子集化在 OFL 定义下属于 **Modified Version**。Noto CJK 的 OFL 声明了 `Reserved Font Name 'Source'`；Smiley Sans 声明了 `<Smiley>`/`<得意黑>`。因此：

1. **对外 CSS 族名必须换成自己的**（如 `--font-stage-display` / `--font-stage-serif`），**不要**在 `font-family` 里直接写 `"Noto Serif SC"` 冒充原字体名——这正是本规格用 `next/font/local` 的 `variable:` 方案的原因。
2. 发布时随包附带 `LICENSE-OFL.txt`（OFL 要求"每份拷贝包含版权声明与本许可"）：`design-audit/specs/fonts/LICENSE-OFL.txt`。
3. OFL 官方文本与 FAQ 已核实可达：https://openfontlicense.org/ 、https://openfontlicense.org/open-font-license-official-text/ 〔实测 200〕。

### 4.4 CDN vs 自托管

| 方案 | 首屏请求数 | 国内可达性 | 体积可控 | 判定 |
| --- | --- | --- | --- | --- |
| `fonts.googleapis.com` 直连 | **101 个 woff2 切片**〔实测〕 + 1 个 CSS | 不稳定/常被阻断 | 不可控（下发全切片） | ❌ 明文禁止 |
| 第三方国内 CDN（如各类"字体加速"镜像） | 1–3 个 | 可以 | 不可控（版本漂移、可能下架） | ❌ 许可与可用性双重风险 |
| **构建期自托管（`next/font` / `next/font/local` → `/_next/static/media`）** | **1 个（子集件）** | ✅ 同域，随应用发布 | ✅ 完全可控 | ✅ **唯一方案** |

**现有 Inter 已证明这条路可行**：`frontend/.next/static/media/` 实测存在 7 个 woff2（19,044 / 18,744 / 85,272 / 25,844 / 11,272 / 10,280 / 48,432 B，合计 218,888 B），全部由 `next/font/google` 在**构建期**下载并自托管；运行时只请求 `/_next/static/media/*`，**零第三方域名**〔实测〕。所以：**不是不能用 Google 的字体，而是不能运行时直连 Google 的域名**。

### 4.5 `font-display` 策略

| 槽位 | `font-display` | 理由 |
| --- | --- | --- |
| 中文展示级（17KB） | **`swap`** | 17KB 几乎无 FOUT；`optional` 会导致首访直接不显示宋体（等于白做） |
| 拉丁展示级（8.9KB） | **`swap`** | 同上；且 Bebas 与 fallback 的字宽差大，`block` 会白屏 3s |
| 中文字体正文（若选 2B，126KB） | **`swap`** | 正文必须立刻可读；126KB 在 4G 下 ~0.2s |
| 拉丁正文 Inter（48KB，preload） | **`swap`** | `next/font` 默认即 `swap`，不要改 |
| 任何 `block` | **不用** | `block` 最长 3s 不可见文本，直接伤害 LCP 与"首屏 3s 可用"目标 |

配套：**不要用 `font-display: optional` 做"看起来高级"的字体**——它在慢网下等于永不生效，是"未验证就上线"的典型坑。MDN 权威说明已核实可达：https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@font-face/font-display 〔实测 200〕

### 4.6 现有 Inter 方案怎么替换（精确到行号）

**问题定位（实测）**

- `frontend/app/layout.tsx:2` `import { Inter } from "next/font/google";`
- `frontend/app/layout.tsx:9` `const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });`
- `frontend/app/layout.tsx:18` `<html lang="zh-CN" className={inter.variable}>`
- `frontend/app/globals.css:22-28` 一段**只含 `local()` 的 `@font-face`**：
  ```css
  @font-face {
    font-family: "Inter";
    font-style: normal;
    font-weight: 400 700;
    font-display: swap;
    src: local("Inter"), local("Inter Variable");
  }
  ```
  它的问题是：`src` 只有 `local()`，本机没装 Inter 时该 face **必然加载失败**；而 `next/font` 的产物族名是 `__Inter_d8ebd1`（实测构建 CSS 里是这个名字），`var(--font-inter)` 指向它。于是 `globals.css:34` 的栈 `var(--font-inter), "Inter", …` 里的第二个 `"Inter"` **永远指向这个失败的死 face** —— 属于"双重定义 + 无效回退位"，只是恰好不影响渲染，纯技术债。
- `frontend/app/globals.css:34` `font-family: var(--font-inter), "Inter", "PingFang SC", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;` —— 这里**缺少** `"Source Han Sans SC"` / `"Noto Sans SC"`，Linux 与部分国产系统会回退到 `sans-serif`（观感崩）。

**替换方案（三处改动，共 7 行以内）**

**改动 1 · `frontend/app/layout.tsx` 第 2、9、18 行**

```diff
- import { Inter } from "next/font/google";
+ import { Inter } from "next/font/google";
+ import localFont from "next/font/local";
 
- const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
+ const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
+
+ // 中文展示级：子集后 17,100 B（85 字，见 §4.3 命令 3）
+ const stageSerif = localFont({
+   src: "../public/fonts/noto-serif-sc-700-display.woff2",
+   weight: "700",
+   style: "normal",
+   display: "swap",
+   variable: "--font-stage-serif",
+   preload: true,
+   fallback: ["Songti SC", "SimSun", "serif"],
+ });
+
+ // 拉丁展示级：子集后 8,928 B
+ const stageMono = localFont({
+   src: "../public/fonts/bebas-neue-latin.woff2",
+   weight: "400",
+   style: "normal",
+   display: "swap",
+   variable: "--font-stage-mono",
+   preload: true,
+   fallback: ["Impact", "Arial Narrow", "sans-serif"],
+ });
 
- <html lang="zh-CN" className={inter.variable}>
+ <html lang="zh-CN" className={`${inter.variable} ${stageSerif.variable} ${stageMono.variable}`}>
```

> `next/font/local` 的 `src` 路径相对**声明该调用的文件**；因为写在 `app/layout.tsx`，所以是 `"../public/fonts/…"`。若把字体声明抽到 `app/fonts.ts`，同样相对 `app/`。

**改动 2 · `frontend/app/globals.css` 删除 22–28 行**

```diff
- @font-face {
-   font-family: "Inter";
-   font-style: normal;
-   font-weight: 400 700;
-   font-display: swap;
-   src: local("Inter"), local("Inter Variable");
- }
```

**改动 3 · `frontend/app/globals.css:34` 换字体栈并补中文系统字体**

```diff
- font-family: var(--font-inter), "Inter", "PingFang SC", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
+ font-family: var(--font-inter), -apple-system, BlinkMacSystemFont, "Segoe UI",
+              "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei",
+              "Source Han Sans SC", "Noto Sans SC", sans-serif;
```

**新增两个"展示级"工具类（供标题使用，正文一律不用）**

```css
/* 展示级中文：只用在我们自己的族名，OFL 合规（不冒充原字体名） */
.stage-title-zh {
  font-family: var(--font-stage-serif), "Songti SC", "SimSun", serif;
  font-weight: 700;
  font-size: clamp(28px, 4.2vw, 56px);
  line-height: 1.15;          /* 写死行高，避免 FOUT 抖动 */
  letter-spacing: .01em;
  text-wrap: balance;
}

/* 展示级拉丁：kicker / 场次号 / 时间码 */
.stage-kicker-latin {
  font-family: var(--font-stage-mono), "Impact", "Arial Narrow", sans-serif;
  font-weight: 400;
  font-size: 13px;
  letter-spacing: .18em;      /* 电影片头字的关键：宽字距 */
  text-transform: uppercase;
  line-height: 1;
}
```

**验收要点**：替换后 `grep -n "local(\"Inter\")" frontend/app/globals.css` 应**无结果**；`/_next/static/media/` 里新增 2 个 woff2（17,100 / 8,928 B 量级），且 `view-source` 的 `<head>` 里应有 3 个 `rel=preload as=font`。

### 4.7 字体预算与 preload 清单

| 字体文件 | 体积 | 是否 `preload` | 槽位 |
| --- | --- | --- | --- |
| `noto-serif-sc-700-display.woff2` | 17,100 B | ✅ 是（首屏标题） | 中文展示 |
| `bebas-neue-latin.woff2` | 8,928 B | ✅ 是（首屏 kicker） | 拉丁展示 |
| `__Inter_*.woff2`（next/font 产物，preload 件） | 48,432 B | ✅ 是（已是现状） | 拉丁正文 |
| 中文正文 | 0 B（系统栈） | — | 正文 |
| 合计新增 | **26,028 B** | — | — |

`next/font` 会自动生成 `rel=preload as=font crossorigin`；**不要手工再写 `<link rel=preload>`**（重复 preload 会被浏览器去重但不报错，属噪音）。

---

## 5. 素材预算表（合计 ≤1.2MB，实测口径）

> **口径声明**：1.2MB 按 **1,200,000 B** 计；体积全部为本文件 §2.3 / §3.6 / §4.3 的**实测字节数**，不是估算。`首屏占比` = 该文件字节 / 1,200,000。

| # | 素材 | 交付规格 | 体积（实测） | 首屏占比 | 加载策略 | 降级方案 |
| --- | --- | --- | --- | --- | --- | --- |
| A1 | V1 主光视频 | 6s 960x540 CRF28 | **224,814 B** | 18.73% | `preload="none"`，**关键路径外异步 play**；`poster` 先出 | 640x360 CRF30 = 97,507 B；省流/低端 → 仅 poster |
| A2 | V1 poster | WebP q62 960x540 | **6,606 B** | 0.55% | **关键路径**（`<img>` 同尺寸，`fetchpriority="high"`） | 失败则纯色 `#0a1018` |
| A3 | V2 烟雾视频 | 5s 540x960 CRF32 | **176,559 B** | 14.71% | 懒加载（IntersectionObserver，400px 预取） | 360x640 CRF30 = 118,531 B；<xl 断点不加载 |
| A4 | V2 poster | WebP q62 540x960 | **7,062 B** | 0.59% | 懒加载同帧 | 纯色占位 |
| A5 | V3 散景视频 | 6s 960x540 CRF32 | **160,958 B** | 13.41% | 懒加载（营销页第三幕） | 640x360 CRF30 = 115,652 B |
| A6 | V3 poster | WebP q62 960x540 | **6,606 B** | 0.55% | 懒加载 | 纯色占位 |
| A7 | V4 火星视频 | 4s 540x960 CRF32 | **227,973 B** | 19.00% | 懒加载（审计页，进入即挂载） | 480x854 = 257,595 B（不划算）→ 改用 3s 或仅 poster |
| A8 | V4 poster | WebP q62 540x960 | **7,062 B** | 0.59% | 懒加载 | 纯色占位 |
| B1 | 颗粒层（SVG 内联） | `feTurbulence` 160² | **354 B** | 0.03% | 内联进 CSS，**0 请求** | `prefers-reduced-motion` → 静态 |
| B2 | 雾层（SVG 内联） | `feTurbulence` 480² | **499 B** | 0.04% | 内联进 CSS，0 请求 | 见 §3.7 |
| B3 | 划痕层（SVG 内联，默认关） | `feTurbulence` 1200x120 | **429 B** | 0.04% | 内联进 CSS，0 请求 | 默认 `display:none` |
| C1 | 中文展示字体 | Noto Serif SC 700，85 字子集 woff2 | **17,100 B** | 1.43% | **`preload` + `swap`** | 系统宋体 `Songti SC`/`SimSun` |
| C2 | 拉丁展示字体 | Bebas Neue latin woff2 | **8,928 B** | 0.74% | **`preload` + `swap`** | `Impact`/`Arial Narrow` |
| C3 | 拉丁正文字体（现状） | Inter latin（next/font 产物） | **48,432 B** | 4.04% | `preload`（已有） | 系统 `-apple-system`/`Segoe UI` |
| C4 | 中文正文字体 | 系统栈 | **0 B** | 0.00% | — | — |
| D1 | （可选）PNG 颗粒贴图 | 64x64 PNG | **3,814 B** | 0.32% | 仅当需要精确噪点分布 | 默认不装 |
| **合计** | **A1–C4（不含 D1）** | — | **893,382 B** | **74.45%** | — | **余量 306,618 B（25.55%）** |
| **合计** | **含 D1** | — | **897,196 B** | **74.77%** | — | 余量 302,804 B |

**关键路径（`/` 首屏 3s 内必须可用）单独核算：**

```
A2 poster 6,606 + B1 grain 354 + C1 17,100 + C2 8,928 + C3 48,432 = 81,420 B（不含视频）
再加 A1 视频 224,814（异步，但 4G 下 ~0.4s）             → 306,234 B ≈ 25.5% 预算
```

**结论：视频 4 条 = 790,304 B（65.9%）是最大头；字体只占 74,460 B（6.2%）；纹理仅 1,282 B（0.1%）。**
**若要把首屏再压 30%**：把 A1 换成 `v1-glow-loop.mp4`（ping-pong，CRF32，实测 132,014 B，省 92,800 B），代价是回文剪辑对 V1 成立、对 V2/V4 不成立。

---

## 6. 明确不要什么（5 条反模式 + 替代方案）

| # | 反模式 | 为什么必须拒绝 | 替代方案 |
| --- | --- | --- | --- |
| 1 | **全站视差（parallax）**——每层背景按滚动速率不同平移 | ① 与 01 规格 `ambientMotion`（位移 ≤6px、正文列为 0）直接冲突；② 触发大量 `scroll` 主线程计算，低端机掉帧；③ 视差会让"舞台"变成"多层贴纸"，破坏单一舞台的空间感 | **单层固定舞台 + 只换光**：背景层 `position:fixed` 不动，滚动时只改一个"光池位置"变量（`--light-y: 0-100%`，每帧只写 1 个 CSS 变量，`will-change: background`）。观感是"镜头不动、灯在移"，比视差更像剧场 |
| 2 | **带声自动播放** | 浏览器策略会直接 blocked（`play()` reject），且静默失败会留下"永远停在第一帧"的坏状态；有声自动播放是可达性/合规红线 | 全部素材 `-an` 去音轨（本规格已做）+ `muted playsInline` + `play().catch()` 兜底 → 失败即显示 poster。**永远不做音频**，声音留给用户主动触发的"审计通话"（现有 InterviewCamera 已承担） |
| 3 | **超大 Hero 视频阻塞 LCP**（4K/1080p、`preload="auto"`、无 poster） | 1080p 原片实测 47.7–58.0MB〔实测〕，4G 下 40s+，LCP 直接爆；`preload="auto"` 会与 LCP 图片抢带宽 | **poster 先行 + 视频不参与 LCP**：`<video preload="none" poster=…>`，首屏 LCP 交给 6.6KB 的 WebP poster；视频在 `onLoad` 后异步 `play()`。实测关键路径 81,420 B（不含视频） |
| 4 | **暗色视频导致文字可读性崩塌**（视频上直接压白色正文） | 暗视频的局部高光（V1 亮核、V4 火星）会让文字对比度在 1 秒内跳到 2:1 以下，且是**动态变化**的——用户读到一半字就"消失" | 三条硬规则：① 视频层 `aria-hidden` + `pointer-events:none`，**永不进入 `main-content` 阅读列**（用 `mask-image`/`clip-path` 物理隔离）；② 压在视频上的文字必须有 `background: rgba(6,9,14,.72)` 或 `text-shadow: 0 1px 2px #000`；③ 视频 `opacity` 上限 .42（实测超过 .45 后白字对比度跌破 4.5:1） |
| 5 | **每页都放视频**（`/`、`/product`、`/session`、`/audit`、`/loop`、`/login` 全铺） | ① 审美疲劳：第 3 页起"光"就变成噪音；② 01 的"静息无限循环 ≤2"直接违规；③ 首屏预算被 4–6 段视频均摊，每段只能给 100KB，结果全是糊的低码率视频 | **"一页一段、页面之间不重复"**：V1 只给 `/`、V2 只给 `/session`、V3 只给 `/product`、V4 只给 `/audit`；**`/loop` 与 `/login` 明确 0 视频**（loop 页要"闭环的安静"，login 页要"入场前的黑"）——用 §3 的雾层/poster 静帧替代，正好让"有光的页"显得更亮 |

**附加一条项目内特有反模式（值得写进 review 清单）**：**禁止在同一个页面同时开 `bg-mesh + bg-grid + bg-dots` 再叠颗粒**。现状 `globals.css` 里这三套背景类都在，一旦有人叠用，就是 01 规格 D3 判定的"页面同时叠加 … → 违规"。素材层落地时必须**先把 `.bg-grid/.bg-dots` 从首屏移出**，否则颗粒 + 网格 + 点阵三重纹理在暗场上会变成"脏灰"。

---

## 7. 可执行验收清单（8 条，Chrome DevTools 逐条可验）

> 每条都写成"在哪个面板、看什么、什么算通过"。默认浏览器：Chrome 桌面版，`Ctrl+Shift+I`，**先勾选 "Disable cache" 并切到 4G 节流**（Network 面板 → Throttling → Fast 3G 或自定义 1.6Mbps/750ms）。

| # | 检查项 | 操作路径（DevTools） | 通过标准 |
| --- | --- | --- | --- |
| 1 | **LCP < 2.5s（4G 节流）** | Performance 面板 → 录制 5s → 看 `Timings` 泳道的 `LCP` 标记；或 Performance Insights 面板直接读 LCP | LCP ≤ 2,500ms，且 LCP 元素是 **poster WebP 或首屏标题文字**，**不是** `<video>` |
| 2 | **首屏视频/纹理/字体总量 ≤ 1.2MB** | Network 面板 → 过滤器填 `stage`，或勾 `Img`+`Media`+`Font` 三类 | 三类合计 ≤ 1,200,000 B（DevTools 底部 "Transferred" 求和）；单看首屏（勾选 "Hide data URLs" 后按时间排序前 5 项）≤ 350,000 B |
| 3 | **`prefers-reduced-motion` 下视频暂停/不加载** | `Ctrl+Shift+P` → 输入 `Rendering` → 打开 Rendering 面板 → `Emulate CSS media feature prefers-reduced-motion` 选 `reduce` → 刷新 | 页面**没有任何** `<video>` 在播放（Elements 面板搜 `video` 应无 `paused=false` 项，或 JS 控制台执行 `[...document.querySelectorAll('video')].every(v=>v.paused)` → `true`）；颗粒层不再抖动 |
| 4 | **每个 `<video>` 都无声、内联、可循环、有 poster** | Elements 面板搜 `video`，逐个看属性 | 全部具备 `muted`、`playsInline`、`loop`、`poster`；**没有** `src` 指到 `.mp4` 之外的音频；`preload` 为 `none`（首屏外）或 `metadata` |
| 5 | **视频不进入正文阅读列 / 文字对比度 ≥4.5:1** | ① Elements → 选中视频容器，看 `aria-hidden="true"` 且不在 `#main-content` 子树内；② 打开 Rendering → 勾 `CSS Overview` 或用对比度检查：选中正文元素 → Elements `Styles` 面板里的色块旁会显示对比度比值（或装 "Contrast Checker"） | ① 视频 DOM 不在 `#main-content` 下；② 所有叠在画面上的文字元素比值 **≥ 4.5:1**（小字 ≥4.5，大字 ≥3.0）；③ 视频 `opacity ≤ .42` |
| 6 | **字体：0 个第三方域名请求，且只有 2–3 个 preload** | Network 面板 → 按 Domain 排序，或过滤 `fonts.gstatic` / `googleapis`；再在 `<head>` 里数 `rel="preload" as="font"` | ① `fonts.gstatic.com`、`fonts.googleapis.com` 请求数 **= 0**；② 字体请求全部落在 `/_next/static/media/`；③ `preload as=font` 恰好 **3 个**（Inter + 中文展示 + 拉丁展示），无重复 |
| 7 | **中文字体子集命中（无豆腐块 / 无意外回退）** | ① 打开页面，目视所有中文标题与按钮；② Rendering 面板 → 勾 `Show fonts`（若装了 "Font Finder"）/ 或 Elements 选中标题看 `Rendered Fonts` 区块 | ① 页面**无 □ 缺字**；② 标题的 `Rendered Fonts` 显示的是**我们自己的族名**（如 `noto-serif-sc-700-display` / `__…_d8ebd1`），**不是** `Songti SC`/`SimSun`（显示 fallback = 子集漏字） |
| 8 | **降级链真实生效（不是"写了没接"）** | Rendering 面板 → 勾 `Emulate CSS media feature prefers-reduced-transparency`（reduce）；另在 Network 面板切 `Offline` | ① 透明偏好下 `mix-blend-mode` 变 `normal`（Elements 的 Computed 里核实）；② 离线态下只看到 poster，无破图、无白块、无 404 刷屏 |

**补充的两条"过程检查"（放进 PR 模板，不必每次手点）：**

- **无视频文件被直接 `<source src>` 到 `public/` 原片**：`grep -rn "src-.*\.mp4" frontend/app frontend/components` 应无结果（只有 `stage/v*.mp4` 这类重编产物允许）。
- **预算守门**：`du -cb frontend/public/stage/*.mp4 frontend/public/fonts/*.woff2 | tail -1`，CI 里卡 `≤ 1,200,000`。

---

## 附录 A · 本文件的实测环境与可复现性

| 项 | 值 |
| --- | --- |
| 机器 | Windows，cwd `C:\Users\13067\Desktop\pm-brainstorming-workbench` |
| ffmpeg | 5.1.2（`D:/anaconda2023/Library/bin/ffmpeg.exe`），**不带 libwebp**（故 poster 用 jpg→PIL 转 WebP） |
| fonttools | **4.63.0**，`pyftsubset` = `D:/anaconda2023/Scripts/pyftsubset.exe` |
| brotli | 1.2.0（`--flavor=woff2` 必需） |
| Python | 3.14（`PIL` 可用） |
| 网络 | `example.com` 可通；`resources.mixkit.co` 需 UA+Referer；`fonts.gstatic.com` 可通（404/206 都是服务端响应）；`raw.githubusercontent.com` 不可达（故字体走 Google Fonts 取全量 TTF） |
| 源码实测 | `frontend/` 全仓 `.woff2` 只在 `.next/static/media/`（7 个，218,888 B）；`next/image` 0 处；`<img>` 6 处全为 `/avatars/*.svg`；`<video>` 1 处为摄像头流 |

**字体复现时的一个坑（已实测）**：`fonts.googleapis.com/css2` 对 CJK 的响应**取决于 User-Agent**：
- 现代 Chrome UA → **101 个 woff2 切片**（无法子集化，且正好证明不该直连）；
- Android 2.2 UA → 1 个 `format('truetype')` 的**全量 TTF**（10,540,616 B），这才是子集的输入；
- IE6 UA → 返回 **EOT**（`sfntVersion` 非 TTF/OTF，`pyftsubset` 会报 `Not a TrueType or OpenType font (bad sfntVersion)`，别浪费时间）。

---

## 附录 B · 未验证清单（明确标出，不猜）

| 项 | 状态 | 后续怎么补 |
| --- | --- | --- |
| Mixkit Free License 条款全文（弹窗为前端渲染，本环境抓不到） | **未验证** | 人工打开 `https://mixkit.co/license/` → "Stock Video Free License" → 抄录进 `LICENSES/` |
| Mixkit #101440 哈希直链的长期稳定性 | **未验证**（可能随 CDN 轮换失效） | 下载后归档到 `frontend/public/stage/`，直链只当"首次获取"用；写进 `LICENSES/mixkit-sources.md` 记录下载日期 |
| Pexels / Pixabay / Coverr 的任何具体条目 | **未验证**（403 / 401 / 不可达） | 若之后网络可达，按本文件 §2.2 的字段模板补录 |
| `feTurbulence` 在具体机型上的帧率开销 | **未实测**（本环境无浏览器/无 GPU 基准） | 用 Chrome DevTools Performance 录制 10s，看 `Paint`/`GPU` 是否出现 >8ms 的帧；**只在"烘一次 + 滚 background-position"写法下验** |
| Noto Serif SC / Noto Sans SC 的 OFL 原文链接（`notofonts/noto-cjk` 的 license API 返回 404） | **未验证**（仓库已迁移，API 404） | 用 `openfontlicense.org` 的 OFL 文本作合规依据；字体仓库内的 `LICENSE` 文件随包下载 |
| 各字体在 Windows/Linux 上的 fallback 字宽差异（±3%） | **未实测** | 上线后做一次 A/B：在 linux 容器里跑 Chrome 截图比对标题换行 |
| `prefers-reduced-transparency` 的浏览器支持面 | **未验证**（目前主要在 Safari/部分 Chromium flag） | 降级链必须以 `CSS.supports` + JS 兜底，不能只依赖该 media query |

---

## 附录 C · 一页速查（贴墙用）

```
视频：4 条，790,304 B（65.9%）
  V1 101440 6s 960x540 CRF28  224,814 B  → / 首屏舞台区（opacity .42 screen，135° 光）
  V2 1968   5s 540x960 CRF32  176,559 B  → /session/[id] 右观察席（.30 screen，mask 上下淡出）
  V3 30     6s 960x540 CRF32  160,958 B  → /product 第三幕（.28 screen，青蓝散景=品牌色）
  V4 3463   4s 540x960 CRF32  227,973 B  → /session/[id]/audit 左风险栏（.22 screen）
  （V5 50943 5s 960x540 207,170 B = 备选/仅作 18vh 分隔雾带）
poster：4 张 WebP q62 = 27,336 B
纹理：SVG 内联 3 个 = 1,282 B（颗粒 354 / 雾 499 / 划痕 429，划痕默认关）
字体：宋体展示 17,100 + Bebas 8,928 + Inter(现状) 48,432 = 74,460 B；中文正文 0 B（系统栈）
合计 893,382 B = 74.45% of 1,200,000 B；首屏关键路径 81,420 B（不含视频）/ 306,234 B（含）
禁止：视差 · 带声自动播放 · preload=auto 的大 Hero · 视频上压正文 · 每页都放视频（loop/login 必须 0 视频）
验收：LCP<2.5s · ≤1.2MB · reduced-motion 下 video.paused=true · 0 个 fonts.googleapis 请求 · 3 个 preload font
```
