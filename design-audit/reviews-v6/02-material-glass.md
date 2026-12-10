# 02 材质工艺评审：玻璃、磨砂、通透

## 一、上一版为什么读作「AI 味」

审 `frontend/app/theme.css` 与 `frontend/components/layout/PageAtmosphere.tsx`。五个成因，逐条给证据。

**1 同质化 — 全站只有一个面值。** `theme.css:200` `.surface-quiet{background:rgba(255,255,255,.028)}` 与 `theme.css:230` `.flat{background:rgba(255,255,255,.028)}` 是同一个数；`theme.css:236` `.overlay` 直接跳到实色 `#171f28`。0.028 和 1.0 之间没有中间态，卡片只有「几乎没有」和「完全没有」两档。玻璃的层次来自面与面之间的连续差，这里被两个极端值吃掉了。

**2 无内外差异 — 没有东西可透。** `theme.css:13` `--v-card:#1a232e`、`theme.css:15` `--v-card-solid:#171f28` 全是不透明实色。玻璃的「内」必须由「外」被看见才成立；面板背后是纯色，任何半透明都退化成「掺了白的实色」。

**3 无遮挡 — 光从不穿过任何东西。** `theme.css:132` `body::before`、`theme.css:426` `html::before`、`theme.css:444` `.atmo` 三套光场全部 `position:fixed` + `z-index:-1/-2`。内容全部压在光前面，光只被「盖住」，从不被「折射」。玻璃是一次遮挡事件，不是一张壁纸。

**4 无磨砂颗粒 — 颗粒长在错的一侧。** `theme.css:490` `.atmo-grain{opacity:.34;mix-blend-mode:overlay;background-size:96px 96px}`，位于 `z-index:-1`，在文字**后面**。磨砂颗粒必须长在玻璃面上（观察者这一侧），随 blur 一起调制背后的影像。96px 平铺是「布纹」不是磨砂；磨砂颗粒的等效尺寸是 1–3px。

**5 无光向 — 三套光场互相打架。** `body::before` 主光在 `12% -12%`，冷蓝 `rgba(190,216,240,.44)`；`html::before` 又在 `12% -14%` 叠青 `rgba(99,194,222,.22)`；`PageAtmosphere.tsx` 的 `.atmo-light` 再叠第三套（主 `.40` / 副 `.26`）。三套都全屏、都 fixed、都不与任何 1px 边对齐——没有一条边知道光从哪来。

**附两条**：`theme.css:459` 用 `blur(18px)` 定材质，读作雾不读作玻璃（雾没有边，玻璃由边定义）；同处 `saturate(.92)` 去饱和，而折射应当**提升**饱和。`theme.css:4` 注释写着「no glass recipe」，实际是全站没有一处 `backdrop-filter` 落在面板上。在「校样纸·红笔」里，玻璃的天然对应物是**硫酸纸/描图纸与亚克力覆膜**，不是夜间毛玻璃。

## 二、玻璃的四层结构

| 层 | 作用 | 关键参数 | 数值区间 |
|---|---|---|---|
| L0 底 | 背景光场 / 摄影 | 两个色温源夹角、亮度比 | 夹角 ≥120°，亮度比 1.6–2.4:1 |
| L1 散射 | `backdrop-filter` | blur / saturate / brightness / 面填充 | 通透 14–24px·1.15–1.35·1.02–1.08·.06–.10；磨砂 6–10px·0.95–1.05·0.86–0.98·.14–.24 |
| L2 边与内高光 | 定义玻璃的「边」 | 1px 亮边方向、内影、外影 | 亮边 .28–.42（光来的一侧）／对侧 .06–.10；内暗 `inset 0 -1px 0` .18–.26；外影 `0 24px 64px -16px` .28–.40 |
| L3 颗粒 | 磨砂的触感 | 覆盖率、混合模式、尺寸 | 纸面 .06–.14／磨砂面 .16–.26；soft-light（纸）与 overlay（玻璃）；等效 1–3px |

三条硬规则：**blur 半径必须与「离观者的远近」同向**（越远越大），不要用 blur 分前后、用 brightness 分前后；**一个屏幕内 blur 只允许两档**，第三档一定读作脏；**亮边必须只出现在光来的那一侧**，四边同色 = 塑料壳。L1 与 L2 之间靠 `isolation:isolate` 保证颗粒不被父级混合模式吃掉。

## 三、通透与磨砂怎么共存

两者不是风格，是两个相反的透光任务。

- **通透**（大 blur 低不透明度）：`blur 16–24px` + 面填充 `.05–.09` + `saturate 1.2–1.35` + 颗粒 `≤.10` + 强亮边 `.28–.42`。用于「背后内容要看得见、但不需要读」——顶部导航、hero 上的说明卡、浮出的头像/印章、只读态面板。
- **磨砂**（小 blur 高频噪点）：`blur 6–10px` + 面填充 `.14–.24` + `saturate ≈1.0` + 颗粒 `.18–.26` + 弱亮边 `.12–.18`。用于「背后内容必须消失、但表面要有触感」——模态、抽屉、评论输入框、贴纸/标签、盖在纸上的覆膜。

**同一屏的排布法则**：一屏只允许 **1 个通透层 + ≤2 个磨砂层**；通透层放视线上方（nav / hero），磨砂层放视线近侧（modal / drawer）；两者之间必须隔一层**完全实色的纸**，否则两层 blur 叠在一起会糊成一片灰。两档的反差下限：blur 比 ≥2:1（24 vs 10），填充比 ≥2.5:1（.20 vs .08）——低于这个比值，两种材质会读作同一种。

## 四、自然感清单

1. **色温漂移**：一屏内色温跨度 ≥800K（暖 `#F5F2EC` ≈5500K，冷 `#EAF0F6` ≈7000K）；光暖则影冷、光冷则影暖。阴影不用黑，用 `rgba(60,72,88,.18)`。
2. **光衰减曲线**：任何光斑至少 3 个停靠点且尾长，`c1 0% → c2 42% → c3 72% → transparent 100%`；衰减指数取 1.4–1.8，近线性衰减的光一律读作塑料。
3. **非均匀渐变**：每个 `linear-gradient` ≥3 停靠点，停靠点**不等距**（0/38/72/100），色相偏移 ≤6°，明度偏移 ≥4%。
4. **颗粒**：三层不同尺度叠加——1px @5%、2px @3%、80px 低频斑 @2%，全部 `soft-light`；全部同角度（如 18°），不要一层横一层竖。
5. **景深**：远 `blur 10–16px` + `saturate .85`，中 `blur 2–4px`，近 `blur 0` + `saturate 1.05`；清晰度必须单调，不能中间比两头都清楚。

## 五、Ardot 静态稿里怎么伪造玻璃

`backdrop-filter` 在 Figma/Ardot 画布里不生效，必须手工拆成**六层，自下而上**：

1. **底**：摄影/纸纹位图 100%，不要再叠纯色。
2. **玻璃基色**：纸白 `#F5F2EC`（暗面 `#1A232E`），`opacity .62–.78`——比真实玻璃低 10–15%，因为静态稿没有 blur 帮忙。
3. **折射层**：把玻璃背后的对象**复制一份**，放大 `104–108%`，加图层模糊 `8–14px`，`opacity .10–.18`，裁剪到玻璃形状。这是画布里唯一能伪造 blur 的手段。
4. **磨砂颗粒**：128×128 噪点位图平铺，`opacity .10–.20`，混合模式 `Overlay`。
5. **边与内高光**：1px 描边改用**线性渐变**（左上 `rgba(255,255,255,.42)` → 右下 `rgba(255,255,255,.06)`）；再叠 1px 内阴影 `rgba(0,0,0,.20)`，`offset y=-1`。
6. **投影**：`0 24 64 -16 rgba(38,32,24,.32)` + 接触影 `0 2 6 rgba(38,32,24,.10)`。

最后在整页最上面压一层 **12% 纸纹（Multiply）**，把六层统一成同一种材质。检查项：玻璃框内必须能数出至少 3 档明度（背后物 / 玻璃基色 / 亮边），数不出就是没做成玻璃。

## 六、一条建议

**把玻璃从背景层搬到内容层**：全站只保留 1 块玻璃，且它必须遮住一个可辨认的真实对象（一张照片、一行标题、一枚印章）。没有遮挡物的半透明矩形，无论 blur 调多大，都只是「AI 味」的另一个写法。

## 七、可粘贴 CSS（供后续 HTML 验证）

```css
/* L0 底：两色温源，夹角 >120°，亮度比约 1.9:1 */
.stage {
  background:
    radial-gradient(1120px 780px at 8% -18%, #FBF7EE 0%, #F2ECE0 38%, rgba(242,236,224,.42) 72%, transparent 100%),
    radial-gradient(980px 700px at 96% 106%, #E6EDF4 0%, rgba(230,237,244,.55) 40%, transparent 100%),
    #F5F2EC;
}

/* L1 散射：通透档 */
.glass-clear {
  background: rgba(255,255,255,.07);
  backdrop-filter: blur(20px) saturate(1.28) brightness(1.05);
  -webkit-backdrop-filter: blur(20px) saturate(1.28) brightness(1.05);
}

/* L1 散射：磨砂档 */
.glass-frost {
  background: rgba(245,242,236,.19);
  backdrop-filter: blur(8px) saturate(1.02) brightness(.98);
  -webkit-backdrop-filter: blur(8px) saturate(1.02) brightness(.98);
}

/* L2 边 + 内高光 + 外影：光统一从左上来 */
.glass-clear,
.glass-frost {
  position: relative;
  isolation: isolate;
  border: 0;
  border-radius: 10px;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,.40),   /* 顶边亮 */
    inset 1px 0 0 rgba(255,255,255,.16),   /* 左边次亮 */
    inset 0 -1px 0 rgba(0,0,0,.22),        /* 底边暗 */
    inset 0 0 0 1px rgba(255,255,255,.08), /* 全周极弱线 */
    0 24px 64px -16px rgba(38,32,24,.32),  /* 主影 */
    0 2px 6px rgba(38,32,24,.10);          /* 接触影 */
}

/* L3 颗粒：长在面上，不在面后 */
.glass-frost::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  background-image: url("/img/noise.png");
  background-size: 128px 128px;
  opacity: .18;
  mix-blend-mode: soft-light;
}
```
