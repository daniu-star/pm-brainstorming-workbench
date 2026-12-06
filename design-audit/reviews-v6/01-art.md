# v10 美术评审

## 一、核对

五行渐变、grain .55/overlay/160px、`#212A33`、`#0C1116` 与 `01-home.html:7-15` 吻合，三错：

- 07 第 6 层是 `.bar i` 的 `linear-gradient(#4E8FA8,#8FC9DB)`，01 无；氛围恒 5。
- 降层只在渲染：`.aur`/`.fill` 为 `display:none`，`.edge` 被 `.matte` 盖死，3 死层留 DOM。
- 正文冷白：`.t{color:#E9EFF5}` 压过 `#E8E3D8`。

## 二、问题

**1 颗粒压正文**｜证据 `.grain{opacity:.55;z-index:3;background-size:160px}` 1:1｜后果 笔画被逐像素调制，暗部 ±33%，5.625 行留缝。

**2 遮幅切品牌行**｜证据 `.matte.t{height:26px}` 压 `.top{height:56px}`，`.quad` y=20–36｜后果 品牌标丢 37.5%，字帽削 2–3px。

**3 卡片不透光且自造光源**｜证据 `.card{#212A33}` 对主光区 `#3F4C59`（L=.07）只 L=.02，卡/底 1.34–1.68:1；投影 80px/.92 出 `#010305`｜后果 卡面读作洞，卡脚更黑。

**4 色相塌缩**｜证据 v9 主/副光差 36°，v10 差 14°（H211 对 H197）｜后果 冷部单片蓝灰。

**5 色板与光层失控**｜证据 27 hex、29 rgba、13 灰阶，`#54D9EA` 落 3 处；`backdrop-filter` 0、`filter` 仅 `brightness(1.07)`｜后果 层级靠 6/255 微差，三景零分层。

## 三、v10 对 v9

净判**变好，只赢在光、输在读**。升：光比 1.55→4.6、青色退场、暗角零界 62%→46%。降：颗粒 `.05`→`.55` 升到 z-index:3、文件 +44.7%、加 2×26px 遮幅。

## 四、只改三处

1. `.atmos .grain{opacity:.14;mix-blend-mode:soft-light;z-index:0;background-size:320px}`｜验收 σ≤6/255。
2. `.page{padding:26px 56px 0}`｜验收 `.quad` 遮挡 0px。
3. `.card{background:rgba(163,190,219,.10);backdrop-filter:blur(12px)}` 删大阴影｜验收 卡 L ≥.09、卡/底 ≥2.2:1。
