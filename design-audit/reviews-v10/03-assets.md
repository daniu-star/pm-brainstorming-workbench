# 03 素材审计：呈现方式与版权（只读盘点）

素材总量 5,829,908 B（media 5,760,899 / avatars 57,369 / logo 3,255 / img 8,385）。在跑素材 1.03 MB，其余 81.9% 不参与渲染。

## 一、盘点（文件名 · 字节 · 像素 · 引用位置）

**frontend/public/media/（根）**

| 文件 | 字节 | 像素 | 引用 |
|---|---|---|---|
| plate-typewriter.webp | 49,918 | 1920×1280 | HistoryDrawer.tsx:188 |
| tex-ink-wash.webp | 58,024 | 1200×720 | HistoryDrawer.tsx:188 |
| tex-paper-fiber.webp | 99,496 | 1200×800 | HistoryDrawer.tsx:188 |
| doc-letterpress.webp | 89,426 | 1200×801 | HistoryDrawer.tsx:188 |
| doc-paper-scan.webp | 172,732 | 1200×675 | 零引用 |
| doc-reading-room.webp | 136,060 | 1200×801 | 零引用 |
| plate-night-window.webp | 59,212 | 1920×1280 | 零引用 |
| plate-paper-stack.webp | 38,908 | 1920×1280 | 零引用 |
| plate-proof-desk.webp | 27,884 | 1920×823 | 零引用 |
| tex-lamp-flare.webp | 10,058 | 1200×675 | 零引用 |
| loop-night-desk.mp4 | 85,672 | 1280×720 / 8s | 零引用 |

**media/v24/（唯一在跑的底板集）**

| 文件 | 字节 | 像素 | 引用 |
|---|---|---|---|
| plate-workbench.jpg | 163,534 | 1600×1104 | 7 处：product:51、session/[id]:196、session/[id]/report:65、settings/access:83、settings/accounts:162、settings/llm:17、settings/team:149 |
| plate-audit.jpg | 178,348 | 1600×1167 | 4 处：ops:141、session/[id]/audit:538、session/[id]/interview:155、174 |
| plate-report.jpg | 72,191 | 1600×491 | 2 处：session/[id]/loop:426、r/[token]:74 |
| plate-landing.jpg | 109,368 | 1600×837 | app/page.tsx:112 |
| plate-login.jpg | 157,731 | 1600×865 | login/page.tsx:28 |
| bg-a.jpg | 245,128 | 1920×1280 | 零引用 |
| bg-b.jpg | 262,024 | 1920×1280 | 零引用 |
| bg-c.jpg | 268,919 | 1920×1440 | 零引用 |

**media/v19/（零引用，总 2,873,499 B）** city-bokeh 189,468 / 1600×1067；forest-light 395,402 / 1600×1067；glass-facade 253,902 / 1600×1200；glow-amber 157,215 / 1600×1000；glow-mint 155,412 / 1600×1000；glow-teal 153,809 / 1600×1000；glow-violet 154,396 / 1600×1000；poster-glass-tower 131,221 / 1600×686；poster-liquid 157,538 / 1600×686；poster-night-window 109,717 / 1600×686；poster-veil 140,370 / 1600×1067；silk-flow 559,208 / 1600×1067；wet-asphalt 309,382 / 1600×1067。全部零引用（theme.css:684 的「v19」只是注释）。

**media/v22/（零引用，总 593,912 B）** plate-audit 187,128 / 1400×934；plate-landing 42,682 / 1600×1067；plate-login 70,540 / 1500×1000；plate-report 190,476 / 1200×800；plate-workbench 103,086 / 1600×1200。全部零引用（theme.css:729 注释同）。

**img / avatars / logo**：noise.png 8,385 / 96×96 L（theme.css:509，位于已死 .atmo-grain 内）；avatars 11 张均 192×192、3,823–6,998 B，运行时由 icons/index.tsx:190 模板 `/avatars/${id}.jpg` 动态取，**非遗孤**，直引仅 InterviewView.tsx:176；logo mark.svg 229（layout.tsx:14、15 在用）、mark-ink.svg 229 / mark-paper.svg 229 / mark-small.svg 229 零引用（BrandMark.tsx 内联画）。

**零引用结论**：按字符串严格统计 41 文件 / 4,820,226 B；扣除 10 张运行时可达头像（54,990 B）后为 31 文件 / 4,765,236 B；再加僵引用 noise.png 8,385 → **32 文件 / 4,773,621 B**。v22、v24 两个目录没有 MANIFEST.json。

## 二、评分 0–100

- 契合度 52：母题是「审计／决策／证据」，最贴合的真材（阅览室、活字盘、纸堆、校样台）全躺在零引用区；在跑的 5 张底板被 blur+提亮后读不出校样台、打字机、夜窗，只剩「任意深色房间」，母题靠文案硬撑。
- 真实性 20：v24 底板归一化 Laplacian 均值 2.87–5.90（plate-report 2.87、plate-landing 3.07、plate-workbench 3.88），Wikimedia 纪实图（doc-letterpress 15.92、doc-reading-room 22.99、doc-paper-scan 31.22）为其 3–10 倍；无传感器颗粒、无 EXIF、无作者，属过平滑／疑似生成物。
- 使用方式 30：8 张在跑图里 5 张被 3 处以上复用（plate-workbench 7 次）；白字处实测对比 3.40:1（plate-login、plate-landing 左侧 p95=230/175）；全站 filter 把色阶跨度压掉 18%/18%/41%。
- 版权与来源 15：在跑的 5 张 v24 底板 0 MANIFEST、0 许可、0 作者、0 溯源；有完整 CC/PD 记录的 13 个 v19+3 个 doc 文件全部零引用，署名义务在任何界面都不存在（全站无 attribution 字样）。
- **总分 29/100**。

## 三、问题清单

**P0-1** `media/v24/*.jpg`（5 张，全站在用）· 页面：product:51、login:28、app/page.tsx:112、audit:538、loop:426 · 现象：v24 目录无 MANIFEST，无 origin/LICENSE/author/sha256，商用风险敞口 681,172 B 且是唯一铺满全站的图层 · 改法：补 `media/v24/MANIFEST.json` 逐图记 origin/license/author/source/sha256；不可追溯的整张替换为自拍或已授权图。
**P0-2** `plate-login.jpg` · 页面：login/page.tsx:28 · 现象：左侧文字区 p95=230/255，经 brightness(1.52)+左侧遮罩 0.46 后有效底明度 139，白字对比仅 3.40:1，13px 小字不合格 · 改法：先压后放字——同层遮罩提到 0.72 并在 x<38% 追加线性暗化，或换暗部 p95≤70 的图。
**P0-3** `plate-workbench.jpg` · 页面：product:51、session/[id]:196、session/[id]/report:65、settings×4:83/162/17/149 · 现象：一张图 7 处复用，且 report 页打 `data-plate="report"`（theme.css:970 存有该变体）却挂 workbench 图，语义与滤镜错配 · 改法：按路由拆 4 张（工作台／报告／设置／产品各一），data-plate 与文件名一一对齐。
**P0-4** `plate-report.jpg` · 页面：session/[id]/loop:426、r/[token]:74 · 现象：1600×491（3.26:1 横幅）被当整页背景 `background-size:cover`，1440×900 下横向裁掉约 49% 构图，DPR2 再上采 2× · 改法：换 ≥1920×1280 的 16:10 图，或改为区块级横幅而非全屏底板。
**P0-5** 32 个弃置文件 4,773,621 B · 页面：无 · 现象：v19 全 13、v22 全 5、v24/bg-a/b/c、media 的 doc-paper-scan/doc-reading-room/plate-night-window/plate-paper-stack/plate-proof-desk/tex-lamp-flare、loop-night-desk.mp4、logo 三份变体、noise.png 均不参与渲染，占素材 81.9% · 改法：整目录移除或移出 public（不进构建）。
**P0-6** `components/layout/PageAtmosphere.tsx` · 页面：全站零挂载（仅自身文件出现）· 现象：该组件定义了 atmo-photo/atmo-media/atmo-grain 全套，theme.css:455–520 与之配套；组件不挂则 4 张 plate*.webp、mp4、noise.png 与 18px 模糊光晕全部死路，「照片只当材」的意图从未生效 · 改法：要么在 layout.tsx 挂上并接入 MANIFEST 语义，要么删组件＋删 CSS（theme.css:455–520、509）＋删对应素材。

**P1-7** `theme.css:741` `.plate{filter:blur(1.4px) saturate(1.18) contrast(1.16) brightness(1.52)}` · 页面：全站底板 · 现象：先整体提亮 52% 再靠 ::after 层层压暗，实测色阶跨度压缩 18%（workbench/audit）、41%（login），暗部 p5 只剩 17/10/39，读感为灰雾而非「一间房间」 · 改法：brightness ≤1.12、blur ≤0.6px，明度交给 scrim 而非拉伸；暗部 L≤18 才算合格底板。
**P1-8** `avatars/*.jpg` · 页面：InterviewView.tsx:176、DiscussionRoster.tsx:56 · 现象：11 张统一 192×192，无 srcset；InterviewView 渲染 md:size-36=144px（DPR2 需 288px、DPR3 需 432px），实为 1.5–2.25× 上采；DiscussionRoster 44px 圆框内 `<img width={36} height={36}>` 与容器不符 · 改法：出 288/432 两档 WebP，`srcset`+`sizes` 三档；属性值与 class 尺寸对齐（44/44）。
**P1-9** `HistoryDrawer.tsx:188` · 页面：components/HistoryDrawer.tsx:188 · 现象：用 4 张 1920px 照片（typewriter/paper-fiber/ink-wash/letterpress）按 `rowIndex % 4` 当 56px 会话缩略图，第 1/5/9 个会话同图；`opacity-80 saturate-[0.5]` 再抹成灰块，1920→56 为 34× 下采，语义信息为 0 · 改法：缩略位改序号/首字母色块（零字节），照片不参与列表身份。
**P1-10** `doc-letterpress.webp` · 页面：HistoryDrawer.tsx:188 · 现象：全库唯一带 `CC BY 3.0 / VIGNERON / Wikimedia` 记录的实拍图，被用在装饰性缩略图且未署名，许可要求落空 · 改法：移除，或在帮助/关于页加署名块并保留 MANIFEST 链接。

**P2-11** `logo/mark-ink.svg`、`mark-paper.svg`、`mark-small.svg` · 页面：无 · 现象：三份 229 B 同 viewBox 但 path 比例各不同（mark-small 是 3/5 起笔），零引用，真源是 BrandMark.tsx 内联 SVG，三份「副本」互不一致，改一处必漂移 · 改法：只留 mark.svg 作为 favicon，其余二份删除，比例以 BrandMark 为准。
**P2-12** `v19/silk-flow.jpg`、`city-bokeh.jpg` · 页面：无 · 现象：MANIFEST 记 CC BY-SA 2.0，零引用；一旦被复用即触署名＋同许可义务，而 UI 无 attribution 位 · 改法：删除，或迁入非 public 的 archive 并补署名位。
**P2-13** `v24/bg-a.jpg`、`bg-b.jpg`、`bg-c.jpg` · 页面：无 · 现象：三张 1920 底板 776,071 B 零引用，命名无语义（a/b/c），与 plate 系列职责重叠 · 改法：删除，不做无命名的备选池。
**P2-14** `v22/*.webp` 5 张 · 页面：无 · 现象：与 v24 同名不同裁切（plate-audit 1400×934 vs 1600×1167），仅 theme.css:729 注释指向 `.ardot/html/v22`，版本考古留在 public 里 · 改法：删除，原型图归 .ardot 目录。

## 四、增删建议

**删（共 4,773,621 B）**：`media/v19/` 全 13；`media/v22/` 全 5；`media/v24/bg-a.jpg`、`bg-b.jpg`、`bg-c.jpg`；`media/doc-paper-scan.webp`、`doc-reading-room.webp`、`plate-night-window.webp`、`plate-paper-stack.webp`、`plate-proof-desk.webp`、`tex-lamp-flare.webp`；`loop-night-desk.mp4`；`logo/mark-ink.svg`、`mark-paper.svg`、`mark-small.svg`；`img/noise.png`（PageAtmosphere 不上则一并删）。

**补 A｜审计证据底板**（现 0 张，需 4 张：工作台／审计／报告／落地各一）。拍摄：公文案卷、校样台、档案柜侧面，45° 单光源俯拍，无主体无文字。验收阈值：暗部亮度 ≤18（8bit 均值）、暗部占比 ≥45%、整图 p95 ≤70、Laplacian 均值 ≥12（保真实颗粒）、左侧 38% 宽度为低纹理可承载文字区（该区 p95 ≤60）、1600×1000 起、WebP ≤120 KB、随附 MANIFEST（license/author/source/sha256）。
**补 B｜决策痕迹纸纹**（1–2 张，作 multiply 叠加）。扫描真实纸纤维/打孔/骑缝，p50 200–230，无网点无渐变环。验收：1200×800、≤60 KB、叠加后白字对底 ≥7:1、暗部不出现周期性摩尔纹。
**补 C｜角色头像 11 张重出**。同一机位、同一色温、同一 3/4 侧光，背景 #0B0F17，半身。验收：288×288 与 432×432 两档 WebP、单张 ≤14 KB、`srcset` 三档、面部中心对齐圆框 1:1 裁切、11 张色温差 ≤150K。

## 五、最狠的一条

这套素材把「证据」和「装饰」的位置彻底装反了：全库仅有的三张有许可、有真实传感器细节的实拍（Laplacian 15.92 / 22.99 / 31.22）被压进 56px 的会话缩略图里当灰块；而真正铺满每一个页面的 5 张 v24 底板（Laplacian 2.87–5.90，真实照片的 1/4–1/6）既无来源也无许可。一个以「结论保留出处」为卖点的审计产品，把自己的背景层做成了全站唯一一处无法追溯出处的东西。
