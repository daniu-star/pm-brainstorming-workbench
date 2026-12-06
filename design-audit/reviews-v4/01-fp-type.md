# 01 · 字体与排版技术审计（v4）

审计对象：`.ardot/html/v3/` 下 01-home、02-workbench、03-audit、05-loop、06-library、07-settings、08-report 七页，排除 04-login。
共性事实：七页内联 `<style>` 均为 7506 bytes，MD5 前缀 `fbfabd6bf0`，七份 CSS 完全同一份。除特别标注外，下列证据对七页同时成立。

---

## ① 一句话结论

字体丑的根因不是选错风格，而是栈里前两个名字本机都没有，整站实际落在第 3 顺位的 Microsoft YaHei；再叠上 body 未设行高、700 占 86.9%、12px 承载 67.8% 字符，层级被压成「加粗 + 1px 字号差」，于是又糊又平。

---

## ② 字体观感差的五个技术原因

### 2.1 字体栈前两项空转，整站退回雅黑

`body{font-family:"Inter","PingFang SC","Microsoft YaHei",system-ui,sans-serif}`。本机 `C:\Windows\Fonts` 共 561 个文件，`^inter` 命中 0；PingFang 为 macOS 专有；用户字体目录 24 个文件全为图标字体。七页 `@font-face` 合计 0、`font-display` 0、`preload` 0、字体资产 0。雅黑成了唯一可命中项，`system-ui`（Segoe UI）排在中文之后永不生效。连带后果：拉丁也由雅黑出字，实测 `A=0.704em` 对 Segoe UI 的 `0.645em`，拉丁整体宽出约 9%，12px 英文标签又宽又钝。

### 2.2 body 从头到尾没有 line-height

27 条含 `font-size` 的规则里有 18 条同时没有 `line-height`，全部落到浏览器默认 `normal`；雅黑 `hhea` 为 ascent 2167 / descent −536 / lineGap 0、upm 2048，恒等于 1.3198。12px 中文因此只有 15.84px 行距，既不在正文 1.6–1.8，也不在标题 1.1–1.2。行高合理的仅 `.t`(15px/1.75)、`.s`(1.7)、`.note`(1.7)、`.opt .t`(1.6)、`.opt .k`(1.8)。

### 2.3 字重单极化：700 打天下

七页 `font-weight` 声明 107 条，700 占 93 条即 86.9%，400 占 14 条，500/600/800/900 全部为 0。「中文 600 被合成伪粗」在本项目不成立，因为根本没有 600，且雅黑自带 `msyhbd.ttc`（weightClass 700）真字面，700 也不触发合成。真实的病是反过来的：700 成了默认值，`.lbl`(12px/700) 与 h1(46px/700) 同字重，层级只剩字号可辨，只能不断加大加粗。

### 2.4 型阶断裂：声明 8 档，每页只用到 3–4 档，还夹 1px 步长

216 条 `font-size` 声明里 distinct 值 8 档，相邻比 `14/12=1.167`、`15/14=1.071`（既是 1 像素步长又低于 1.2），其余 1.25–1.53。那 3 条 14px 全是 01-home 内联卡片标题 `style="margin-top:6px;font-size:14px;font-weight:700;color:#F5F8FB"`，紧贴 15px 正文 1px。同时 h1 一个元素三种尺寸：01-home 内联 58px、08-report 用默认 46px、其余五页内联 30px 把 46px 压回去，而 CSS 里 `h2` 正是 30px 且七页 `h2` 实体数为 0。

### 2.5 字距与数字特性悬空

`letter-spacing` 只有 4 种值：`0`×42、`.06em`×21、`.01em`×21、`.02em`×14，零处负字距。`.lbl{font-size:12px;font-weight:700;letter-spacing:.06em}` 命中的是中文标签，12px 上每字加宽 0.72px 再叠 700，是「糊」的直接来源；`.tbl .th` 的 `.06em` 实际使用 0 次。`body{font-feature-settings:"tnum" 1}` 是空转，实测雅黑 GSUB 只有 `ccmp/vert`、没有 tnum，数字等宽来自雅黑 0–9 advance 恒为 `1201/2048=0.586em`，与 tnum 无关。`-webkit-font-smoothing:antialiased` 在 Windows/Chromium 下不生效。

---

## ③ 七页字号 / 字重统计表

| 页面 | CSS 声明档数 | font-size 声明 | 实际生效字号（px） | 生效档数 | 700 : 400 | 700 占比 |
|---|---|---|---|---|---|---|
| 01-home | 8 | 37 | 12, 14, 15, 19, 24, 58 | 6 | 16 : 2 | 88.9% |
| 02-workbench | 6 | 28 | 12, 15, 30 | 3 | 12 : 2 | 85.7% |
| 03-audit | 6 | 29 | 12, 15, 19, 30 | 4 | 13 : 2 | 86.7% |
| 05-loop | 6 | 28 | 12, 15, 24, 30 | 4 | 15 : 2 | 88.2% |
| 06-library | 6 | 28 | 12, 15, 30 | 3 | 12 : 2 | 85.7% |
| 07-settings | 6 | 33 | 12, 15, 24, 30 | 4 | 13 : 2 | 86.7% |
| 08-report | 6 | 33 | 12, 15, 19, 46 | 4 | 12 : 2 | 85.7% |
| **合计** | **8** | **216** | — | **3–6/页** | **93 : 14** | **86.9%** |

补充：58px 与 46px 在「实际生效」口径下各只出现 1 次（58 仅 01-home，46 仅 08-report），其余五页的 46px 被内联 30px 覆盖；12px 承载 703/1037 字符（67.8%），15px 承载 257（24.8%）。

---

## ④ 型阶问题清单

| # | 问题 | 证据（属性 · 数值） | 处置 |
|---|---|---|---|
| 1 | 1px 步长档 | 14px 与 15px 同页共存于 01-home，比值 1.071 | 删 14px，卡片标题回落 15px/600 |
| 2 | 最小字号承载最多字 | 12px 占 67.8% 字符，叠加 700 与 `.06em` | 正文与说明上移到 16/13 两档 |
| 3 | h1 三值分裂 | 58 / 46 / 30 三种，30 与 `h2` 的 30 撞车，`h2`/`h3` 实体数 0 | h1 统一走 `--fs-h1`，删死规则 |
| 4 | 行高缺省 | 18/27 条规则无 `line-height`，落到 1.3198 | 每条字号规则写死行高 |
| 5 | 中文被加字距 | `.lbl`+0.06em、`.crumb`/`.stage .seg`+0.02em、`.s`/`.note`+0.01em | 中文一律归零 |
| 6 | 大字未做光学收紧 | 46px 与 58px 中文标题 `letter-spacing:0` | 大字取 −0.01~−0.02em |
| 7 | tnum 与字体能力不匹配 | body 与 `.num` 均声明 tnum，雅黑 GSUB 仅 `ccmp/vert` | 改 `font-variant-numeric:tabular-nums` |
| 8 | 无 token 层 | `01-home.html` 中 `--` 出现 0 次、`var(--…)` 0 处，8 档硬编码 216 次 | 建 `:root` 六档 token |
| 9 | 无弹性单位 | rem 0、`font-size:em` 0、`clamp()` 0 | 型阶改用变量 |
| 10 | 中英混排靠手打空格 | 中文与数字间空格 70 处（「第 3 题」「答 4 / 6」），宽度取雅黑 `0.296em` | 空格随字体变化，改用统一间距 |
| 11 | 标点本身干净 | 「，」37 处、半角逗号 0、「：」10 处、U+3000 全角空格 0、半角括号 0 | 无需整改 |
| 12 | 缺失观感设置 | `text-rendering`/`font-kerning`/`font-optical-sizing`/`font-synthesis`/`text-wrap`/`word-break`/`line-break`/`hyphens` 七页合计均为 0 | 补 `font-synthesis:none` 等 |

---

## ⑤ 两套可落地的中文 + 拉丁字体栈

共同原则：拉丁族名排在中文之前；名字必须本机已装或已 `@font-face` 声明；每档字号配死行高与字距；字重只用三档且都要求真字面。

### 方案 A · 现代克制（思源黑 + Inter）

| 角色 | 字号 | 行高 | 行高(px) | 字距 | 字重 |
|---|---|---|---|---|---|
| Display | 56 | 1.10 | 61.6 | -0.02em | 700 |
| H1 | 36 | 1.18 | 42.5 | -0.01em | 700 |
| H2 | 26 | 1.25 | 32.5 | 0 | 600 |
| H3 | 20 | 1.40 | 28.0 | 0 | 600 |
| Body | 16 | 1.75 | 28.0 | 0 | 400 |
| Small | 13 | 1.70 | 22.1 | 0 | 400 |

相邻比 1.231 / 1.250 / 1.300 / 1.385 / 1.556，全部 ≥1.2，共 6 档。

```css
@font-face{
  font-family:"Inter";font-style:normal;font-weight:100 900;font-display:swap;
  src:url("/fonts/inter-sub.woff2") format("woff2");
  unicode-range:U+0020-007E,U+00A0,U+2000-206F;
}
@font-face{
  font-family:"Noto Sans SC";font-style:normal;font-weight:100 900;font-display:swap;
  src:url("/fonts/nsc-sub.woff2") format("woff2");
  unicode-range:U+0020-007E,U+00A0,U+2000-206F,U+3000-303F,U+4E00-9FFF,U+FF00-FFEF;
}
/* 度量兼容回退面：雅黑实测 ascent 105.8% / descent 26.2% / line-gap 0，防 CLS */
@font-face{
  font-family:"CJK Fallback";src:local("Microsoft YaHei");
  size-adjust:100%;ascent-override:105.8%;descent-override:26.2%;line-gap-override:0%;
}

:root{
  --font-sans:"Inter","Segoe UI","Helvetica Neue","Noto Sans SC","CJK Fallback","PingFang SC","Microsoft YaHei",sans-serif;
  --fs-display:56px;--lh-display:1.10;--ls-display:-0.02em;--fw-display:700;
  --fs-h1:36px;     --lh-h1:1.18;     --ls-h1:-0.01em;     --fw-h1:700;
  --fs-h2:26px;     --lh-h2:1.25;     --ls-h2:0;           --fw-h2:600;
  --fs-h3:20px;     --lh-h3:1.40;     --ls-h3:0;           --fw-h3:600;
  --fs-body:16px;   --lh-body:1.75;   --ls-body:0;         --fw-body:400;
  --fs-small:13px;  --lh-small:1.70;  --ls-small:0;        --fw-small:400;
}
body{
  font-family:var(--font-sans);font-size:var(--fs-body);line-height:var(--lh-body);
  letter-spacing:var(--ls-body);font-weight:var(--fw-body);
  font-variant-numeric:tabular-nums;font-synthesis:none;
  -webkit-font-smoothing:auto;-moz-osx-font-smoothing:auto;
}
.display{font-size:var(--fs-display);line-height:var(--lh-display);letter-spacing:var(--ls-display);font-weight:var(--fw-display)}
h1{font-size:var(--fs-h1);line-height:var(--lh-h1);letter-spacing:var(--ls-h1);font-weight:var(--fw-h1)}
h2{font-size:var(--fs-h2);line-height:var(--lh-h2);letter-spacing:var(--ls-h2);font-weight:var(--fw-h2)}
h3{font-size:var(--fs-h3);line-height:var(--lh-h3);letter-spacing:var(--ls-h3);font-weight:var(--fw-h3)}
.small{font-size:var(--fs-small);line-height:var(--lh-small);letter-spacing:var(--ls-small);font-weight:var(--fw-small)}
```

| 项 | 取值 |
|---|---|
| 真字面 | Inter 100–900 可变；`NotoSansSC-VF.ttf` 实测 `fvar` wght 100–900。500/600 均为真字面，`font-synthesis:none` 兜住回退伪粗 |
| 全量体积（实测） | `NotoSansSC-VF.ttf` = 17,773,244 B（16.95 MiB），不可直出 |
| 体积预算 | 子集 woff2 目标 ≤110 KB（约 600 字的七页去重集，VF 单文件含全轴）；Inter 子集目标 ≤18 KB。子集字节以构建产物实测为准，此处为上限 |
| 加载策略 | `<link rel="preload" as="font" type="font/woff2" href="/fonts/nsc-sub.woff2" crossorigin>` + `font-display:swap` + `unicode-range` 分区，拉丁面与中文面互不重复下载 |
| 许可 | Noto Sans SC 为 SIL OFL 1.1（nameID 13 实测：「This Font Software is licensed under the SIL Open Font License, Version 1.1.」），Inter 为 SIL OFL 1.1。商用与嵌入免授权费，义务是保留版权声明 |

### 方案 B · 编辑部宋体（思源宋 + Source Serif）

| 角色 | 字号 | 行高 | 行高(px) | 字距 | 字重 |
|---|---|---|---|---|---|
| Display | 60 | 1.08 | 64.8 | -0.02em | 500 |
| H1 | 40 | 1.15 | 46.0 | -0.015em | 500 |
| H2 | 28 | 1.30 | 36.4 | 0 | 500 |
| H3 | 21 | 1.45 | 30.5 | 0 | 600 |
| Body | 16 | 1.80 | 28.8 | 0 | 400 |
| Small | 13 | 1.70 | 22.1 | 0 | 400 |

相邻比 1.231 / 1.313 / 1.333 / 1.429 / 1.500，全部 ≥1.2，共 6 档。中文标题压到 500 而非 700，靠尺度对比立层级。

```css
@font-face{
  font-family:"Source Serif 4";font-style:normal;font-weight:200 900;font-display:swap;
  src:url("/fonts/ss4-sub.woff2") format("woff2");
  unicode-range:U+0020-007E,U+00A0,U+2000-206F;
}
@font-face{
  font-family:"Noto Serif SC";font-style:normal;font-weight:200 900;font-display:swap;
  src:url("/fonts/nserif-sub.woff2") format("woff2");
  unicode-range:U+0020-007E,U+00A0,U+2000-206F,U+3000-303F,U+4E00-9FFF,U+FF00-FFEF;
}
@font-face{
  font-family:"CJK Serif Fallback";src:local("Songti SC"),local("SimSun");
  size-adjust:100%;ascent-override:105.8%;descent-override:26.2%;line-gap-override:0%;
}

:root{
  --font-editorial:"Source Serif 4",Georgia,"Noto Serif SC","CJK Serif Fallback","Songti SC","SimSun",serif;
  --fs-display:60px;--lh-display:1.08;--ls-display:-0.02em;--fw-display:500;
  --fs-h1:40px;     --lh-h1:1.15;     --ls-h1:-0.015em;    --fw-h1:500;
  --fs-h2:28px;     --lh-h2:1.30;     --ls-h2:0;           --fw-h2:500;
  --fs-h3:21px;     --lh-h3:1.45;     --ls-h3:0;           --fw-h3:600;
  --fs-body:16px;   --lh-body:1.80;   --ls-body:0;         --fw-body:400;
  --fs-small:13px;  --lh-small:1.70;  --ls-small:0;        --fw-small:400;
}
body{
  font-family:var(--font-editorial);font-size:var(--fs-body);line-height:var(--lh-body);
  letter-spacing:var(--ls-body);font-weight:400;
  font-variant-numeric:tabular-nums;font-synthesis:none;
  -webkit-font-smoothing:auto;
}
h1{font-size:var(--fs-h1);line-height:var(--lh-h1);letter-spacing:var(--ls-h1);font-weight:var(--fw-h1)}
h2{font-size:var(--fs-h2);line-height:var(--lh-h2);letter-spacing:var(--ls-h2);font-weight:var(--fw-h2)}
h3{font-size:var(--fs-h3);line-height:var(--lh-h3);letter-spacing:var(--ls-h3);font-weight:var(--fw-h3)}
```

| 项 | 取值 |
|---|---|
| 真字面 | `NotoSerifSC-VF.ttf` 实测 `fvar` wght 200–900；Source Serif 4 为 200–900 可变，500/600 皆真字面 |
| 全量体积（实测） | `NotoSerifSC-VF.ttf` = 25,129,160 B（23.96 MiB） |
| 体积预算 | 子集 woff2 目标 ≤130 KB（宋体同字符集比黑体大 15%–25%）；Source Serif 4 子集目标 ≤22 KB。零字节路径：macOS Songti SC 与 Windows SimSun 已在 `local()` 回退面兜底 |
| 加载策略 | 同方案 A：preload + `font-display:swap` + `unicode-range` 分区，正文面优先、Display 面延后 |
| 许可 | Noto Serif SC 为 SIL OFL 1.1（nameID 13 实测同上），Source Serif 4 为 SIL OFL 1.1 |

---

## ⑥ 只改三处

1. **`body` 规则（七页各 1 处）**：`font-family` 换成 `--font-sans` 并把 `system-ui` 提到中文族名之前；补 `font-size:16px;line-height:1.75;letter-spacing:0`；删掉空转的 `-webkit-font-smoothing:antialiased` 与 `font-feature-settings:"tnum" 1`；补 `font-variant-numeric:tabular-nums` 与 `font-synthesis:none`。
2. **`:root` 六档 token 替换 27 条字号规则**：把 12/14/15/19/24/30/46/58 八档共 216 条声明收敛为 56/36/26/20/16/13 六档，每条写死行高与字距；删除 h1 上的 `font-size:30px` 与 `58px` 内联覆盖。
3. **`.lbl` 字距归零（七页各 1 处）**：`letter-spacing:.06em` 改 `0`，同时把 `.crumb`/`.stage .seg` 的 `.02em` 归零，删除使用 0 次的 `.tbl .th`，`.brand-en` 的 `.06em` 仅保留给纯拉丁大写标签。

---

## ⑦ 验收断言（6 条）

| # | 断言 | 判定口径（现状为失败线） |
|---|---|---|
| 1 | 字体可命中 | 每页 `@font-face` ≥2、`font-display:swap` ≥2；排在中文族名之前的拉丁族名要么已被声明，要么 `document.fonts.check('16px Inter')` 为 true |
| 2 | 字号档数 | 每页实际生效字号 ≤6 档；全站 distinct = 6；升序相邻比全部 ≥1.2；14 与 15 同页共存即失败 |
| 3 | 字重分布 | 每页 700 声明占比 ≤25%（现状 86.9%）；每页至少出现 1 次 500 或 600；无 800/900 |
| 4 | 行高完备 | 含 `font-size` 的规则中缺 `line-height` 的条数 = 0（现状 18/27）；正文行高 1.6–1.8，标题 1.08–1.25 |
| 5 | 字号分布 | ≤12px 承载字符占比 ≤15%（现状 67.8%）；最小字号 ≥13px；正文 16px 承载占比 ≥50% |
| 6 | 字距与数字 | 中文元素上 `letter-spacing>0` 的规则数 = 0；≥36px 标题字距 ≤0；`font-feature-settings:"tnum"` 在无 tnum 特性的字体上出现次数 = 0 |
