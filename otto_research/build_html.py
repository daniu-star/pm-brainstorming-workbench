import json, os, sys, glob, html as H
sys.stdout.reconfigure(encoding="utf-8")

MODE = sys.argv[1] if len(sys.argv) > 1 else "single"
OUT = "deliverables"
BASE = "https://www.otto.de"

def eur(v):
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".") if v else "—"

def stars(v):
    if not v:
        return '<span class="nors">暂无评分</span>'
    full = int(v)
    half = 1 if v - full >= 0.5 else 0
    s = "★" * full + ("⯪" if half else "") + "☆" * (5 - full - half)
    return f'<span class="st">{s}</span>'

def card(i):
    img = i.get("img_rel") or ""
    ad = '<span class="ad">AD</span>' if i.get("sponsored") else ""
    rating = f'<b>{i["rating"]:.1f}</b>' if i.get("rating") else '<span class="mut">—</span>'
    return f'''<article class="card" data-name="{H.escape(i['name'].lower())}" data-brand="{H.escape((i.get('brand') or '').lower())}"
  data-price="{i.get('price_f') or 0}" data-rating="{i.get('rating') or 0}" data-reviews="{i.get('reviews') or 0}">
  <a class="thumb" href="{i['abs_url']}" target="_blank" rel="noopener">
    <img loading="lazy" src="{img}" alt="{H.escape(i['name'][:60])}">
    {ad}
  </a>
  <div class="body">
    <div class="brand">{H.escape(i.get('brand') or '—')}</div>
    <a class="ttl" href="{i['abs_url']}" target="_blank" rel="noopener" title="{H.escape(i['name'])}">{H.escape(i['name'])}</a>
    <div class="row">
      <div class="price">{eur(i.get('price_f'))}</div>
      <div class="rate">{stars(i.get('rating'))}<span class="cnt">{rating} · {i.get('reviews') or 0} 条</span></div>
    </div>
  </div>
</article>'''

def build_single():
    d = json.load(open("otto_research/brands/ultimea.json", encoding="utf-8"))
    st = json.load(open(f"{OUT}/ultimea_stats.json", encoding="utf-8"))["stats"]
    items = d["items"]
    for it in items:
        it["abs_url"] = BASE + it["url"] if it.get("url", "").startswith("/") else it.get("url")
        it["price_f"] = float(it["price"]) if it.get("price") else None
        it["rating"] = it.get("ratingValue")
        it["reviews"] = it.get("reviewCount") or 0
        it["img_rel"] = f"img_ultimea/{it['productId']}.jpg"
    items = sorted(items, key=lambda i: (-(i["reviews"] or 0), -(i["price_f"] or 0)))
    title = "ULTIMEA · Soundbar 品牌扫描"
    sub = "OTTO.de 搜索词 soundbar ｜ 评论评分 · 价格 · 商品链接"
    meta = d["meta"]
    bands = [("< 100 €", 0, 100), ("100–199 €", 100, 200), ("200–299 €", 200, 300),
             ("300–499 €", 300, 500), ("500–799 €", 500, 800), ("≥ 800 €", 800, 10**9)]
    band_rows = [(n, sum(1 for i in items if i["price_f"] and lo <= i["price_f"] < hi)) for n, lo, hi in bands]
    return title, sub, meta, st, items, band_rows

def build_all():
    files = sorted(glob.glob("otto_research/brands/*.json"))
    brands, allitems = [], []
    for fn in files:
        d = json.load(open(fn, encoding="utf-8"))
        m, its = d["meta"], d["items"]
        for it in its:
            it["abs_url"] = BASE + it["url"] if it.get("url", "").startswith("/") else it.get("url")
            it["price_f"] = float(it["price"]) if it.get("price") else None
            it["rating"] = it.get("ratingValue")
            it["reviews"] = it.get("reviewCount") or 0
            it["img_rel"] = f"img_brands/{it['productId']}.jpg"
            it["brand_label"] = m.get("brand_label")
        brands.append({"value": m["brand_value"], "label": m["brand_label"], "items": its, "meta": m})
        allitems.extend(its)
    brands.sort(key=lambda b: (-len(b["items"]), b["label"] or ""))
    rated = [i for i in allitems if i["rating"]]
    prices = [i["price_f"] for i in allitems if i["price_f"]]
    st = {"n": len(allitems), "brands": len(brands), "rated": len(rated),
          "reviews_total": sum(i["reviews"] for i in allitems),
          "rating_avg": round(sum(i["rating"] * max(i["reviews"], 1) for i in rated) / max(1, sum(max(i["reviews"], 1) for i in rated)), 2),
          "pmin": min(prices) if prices else None, "pmax": max(prices) if prices else None,
          "pavg": round(sum(prices) / len(prices), 2) if prices else None}
    meta = {"url": "https://www.otto.de/suche/soundbar/", "ts": brands[0]["meta"]["ts"], "header": "446 Produkte"}
    return "Soundbar 全品牌扫描", "OTTO.de 搜索词 soundbar ｜ 按品牌分类 · 评论评分 · 价格 · 首图", meta, st, brands, None

if MODE == "single":
    title, sub, meta, st, items, band_rows = build_single()
    brands, band_rows_all = None, band_rows
else:
    title, sub, meta, st, brands, _ = build_all()
    items = None

CSS = """
:root{--red:#D4001A;--navy:#12213F;--ink:#1a1a1a;--mut:#7a8494;--bg:#F4F6F9;--line:#E3E8EF;--gold:#F5A623}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"HarmonyOS Sans SC","PingFang SC","Microsoft YaHei",-apple-system,sans-serif;background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased}
.wrap{max-width:1440px;margin:0 auto;padding:0 40px 80px}
header{background:linear-gradient(135deg,#12213F 0%,#1D3567 55%,#274B8F 100%);color:#fff;padding:56px 0 44px;position:relative;overflow:hidden}
header::after{content:"";position:absolute;right:-120px;top:-120px;width:460px;height:460px;border-radius:50%;background:radial-gradient(circle,rgba(212,0,26,.55),transparent 68%)}
header .in{max-width:1440px;margin:0 auto;padding:0 40px;position:relative;z-index:2}
.logo{font-size:13px;letter-spacing:.32em;font-weight:800;color:#FF5A6E;margin-bottom:16px}
h1{font-size:44px;line-height:1.2;font-weight:800;letter-spacing:-.5px}
h1 span{color:#FF8A9B}
.sub{margin-top:14px;font-size:15px;color:#C3D0E6}
.chips{display:flex;flex-wrap:wrap;gap:10px;margin-top:26px}
.chip{background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.18);padding:8px 15px;border-radius:100px;font-size:12.5px;color:#E4EBF7}
.chip b{color:#fff;font-weight:700}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:16px;margin:-34px 0 0;position:relative;z-index:5}
.kpi{background:#fff;border-radius:16px;padding:22px 22px 20px;box-shadow:0 8px 26px rgba(18,33,63,.09);border:1px solid var(--line)}
.kpi .k{font-size:11.5px;color:var(--mut);letter-spacing:.06em;font-weight:600}
.kpi .v{font-size:31px;font-weight:800;color:var(--navy);margin-top:8px;letter-spacing:-1px;font-variant-numeric:tabular-nums}
.kpi .v small{font-size:14px;font-weight:600;color:var(--mut);margin-left:3px}
.kpi.hl{background:linear-gradient(135deg,#D4001A,#FF3B2F);border:0}
.kpi.hl .k{color:rgba(255,255,255,.8)}.kpi.hl .v{color:#fff}
section{margin-top:52px}
h2{font-size:21px;font-weight:800;color:var(--navy);display:flex;align-items:center;gap:12px;margin-bottom:8px}
h2::before{content:"";width:5px;height:22px;background:var(--red);border-radius:3px}
.lead{color:var(--mut);font-size:13.5px;line-height:1.85;margin-bottom:22px;max-width:1000px}
.bars{background:#fff;border-radius:16px;padding:26px 28px;border:1px solid var(--line)}
.bar{display:grid;grid-template-columns:96px 1fr 54px;align-items:center;gap:16px;margin-bottom:13px;font-size:13px}
.bar .t{color:#40506B;font-weight:600;font-variant-numeric:tabular-nums}
.bar .track{height:9px;background:#EEF1F6;border-radius:100px;overflow:hidden}
.bar .fill{height:100%;background:linear-gradient(90deg,#274B8F,#D4001A);border-radius:100px;transition:width .8s}
.bar .n{text-align:right;font-weight:800;color:var(--navy);font-variant-numeric:tabular-nums}
.toolbar{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin:18px 0 22px;position:sticky;top:0;background:var(--bg);padding:12px 0;z-index:20;border-bottom:1px solid var(--line)}
input[type=search],select{font-family:inherit;font-size:13.5px;padding:11px 16px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink);outline:none}
input[type=search]{flex:1;min-width:240px}
input[type=search]:focus,select:focus{border-color:var(--navy);box-shadow:0 0 0 3px rgba(39,75,143,.1)}
.count{font-size:12.5px;color:var(--mut);margin-left:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(258px,1fr));gap:18px}
.card{background:#fff;border-radius:14px;overflow:hidden;border:1px solid var(--line);display:flex;flex-direction:column;transition:.22s}
.card:hover{transform:translateY(-3px);box-shadow:0 14px 30px rgba(18,33,63,.13);border-color:#C9D3E3}
.thumb{display:block;position:relative;aspect-ratio:1/1;background:#FAFBFD;overflow:hidden}
.thumb img{width:100%;height:100%;object-fit:contain;padding:14px;transition:.32s}
.card:hover .thumb img{transform:scale(1.05)}
.ad{position:absolute;top:10px;left:10px;background:var(--red);color:#fff;font-size:9.5px;font-weight:800;letter-spacing:.08em;padding:3px 7px;border-radius:4px}
.body{padding:14px 15px 16px;display:flex;flex-direction:column;gap:7px;flex:1}
.brand{font-size:10.5px;font-weight:800;letter-spacing:.11em;color:var(--red);text-transform:uppercase}
.ttl{font-size:12.6px;line-height:1.5;color:#25303F;text-decoration:none;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;min-height:56px}
.ttl:hover{color:var(--red)}
.row{display:flex;align-items:flex-end;justify-content:space-between;gap:8px;margin-top:auto;padding-top:6px;border-top:1px dashed #EDF0F5}
.price{font-size:18px;font-weight:800;color:var(--navy);letter-spacing:-.4px;font-variant-numeric:tabular-nums}
.rate{text-align:right;font-size:10.5px;color:var(--mut);line-height:1.5}
.st{color:var(--gold);font-size:11.5px;letter-spacing:-1px;display:block}
.rate b{color:var(--navy);font-size:11.5px}
.mut{color:#C2C9D4}.nors{color:#C2C9D4;font-size:10px}
.bhead{display:flex;align-items:baseline;gap:14px;margin:44px 0 18px;padding-bottom:10px;border-bottom:2px solid var(--navy)}
.bhead h3{font-size:17px;font-weight:800;color:var(--navy)}
.bhead .c{font-size:12px;color:#fff;background:var(--navy);padding:2px 9px;border-radius:100px;font-weight:700}
.bhead .p{font-size:12px;color:var(--mut);margin-left:auto;font-variant-numeric:tabular-nums}
.nav{position:fixed;right:18px;top:50%;transform:translateY(-50%);background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 10px;max-height:70vh;overflow:auto;width:150px;font-size:11.5px;box-shadow:0 10px 30px rgba(0,0,0,.1);z-index:50}
.nav a{display:block;color:#4A586E;text-decoration:none;padding:3.5px 6px;border-radius:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nav a:hover{background:#EEF2F8;color:var(--red)}
footer{margin-top:64px;padding-top:26px;border-top:1px solid var(--line);font-size:11.5px;color:var(--mut);line-height:2}
.hide{display:none!important}
@media print{.toolbar,.nav{display:none}body{background:#fff}.card{break-inside:avoid}}
"""

def render():
    o = [f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">',
         f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{H.escape(title)} · OTTO</title>',
         f'<style>{CSS}</style></head><body>']
    o.append(f'''<header><div class="in">
<div class="logo">OTTO.DE · CATEGORY SCAN</div>
<h1>{H.escape(title.split(" · ")[0])}<span> · {H.escape(title.split(" · ")[-1])}</span></h1>
<div class="sub">{H.escape(sub)}</div>
<div class="chips">
  <div class="chip">来源 <b>{H.escape(meta.get("url") or "")}</b></div>
  <div class="chip">采集时间 <b>{H.escape(meta.get("ts") or "")}</b></div>
  <div class="chip">页面显示 <b>{H.escape(str(meta.get("header") or "—"))}</b></div>
</div></div></header><div class="wrap">''')

    o.append('<div class="kpis">')
    kp = [("商品数", f'{st["n"]}', "款"), ("品牌数", f'{st.get("brands", 1)}', "个") if st.get("brands") else None,
          ("价格区间", f'{eur(st["pmin"]).split(" ")[0][:-3]}–{eur(st["pmax"]).split(" ")[0][:-3]}', "€"),
          ("平均价格", f'{eur(st["pavg"]).split(" ")[0][:-3]}', "€"),
          ("加权平均评分", f'{st["rating_avg"]}', "/ 5"),
          ("累计评论", f'{st["reviews_total"]}', "条")]
    for k in kp:
        if not k:
            continue
        cls = ' hl' if k[0] == "加权平均评分" else ''
        o.append(f'<div class="kpi{cls}"><div class="k">{k[0]}</div><div class="v">{k[1]}<small>{k[2]}</small></div></div>')
    o.append('</div>')

    if MODE == "single":
        o.append('<section><h2>价格结构分布</h2>'
                 '<div class="lead">ULTIMEA 的价格带呈「纺锤偏左」：100–299 € 两档合计 40 款，占 56%；'
                 '500 € 以上仅 11 款，承担品牌形象与高端旗舰角色。</div><div class="bars">')
        mx = max(c for _, c in band_rows_all)
        for n, c in band_rows_all:
            o.append(f'<div class="bar"><div class="t">{n}</div><div class="track"><div class="fill" style="width:{c/mx*100:.0f}%"></div></div><div class="n">{c}</div></div>')
        o.append('</div></section>')
        o.append(f'<section><h2>全部商品 · {st["n"]} 款</h2>'
                 '<div class="lead">按评论数降序排列。点击商品卡可直达 OTTO 商品页；价格取页面结构化数据，部分为「ab（起售价）」。</div>')
        o.append('''<div class="toolbar">
<input type="search" id="q" placeholder="搜索商品名称…">
<select id="sort">
<option value="rev">评论数 ↓</option><option value="pl">价格 ↑</option><option value="ph">价格 ↓</option>
<option value="rh">评分 ↓</option></select>
<div class="count" id="cnt"></div></div>''')
        o.append('<div class="grid" id="grid">')
        for i in items:
            o.append(card(i))
        o.append('</div></section>')
    else:
        o.append(f'<section><h2>品牌概览 · {st["brands"]} 个品牌</h2>'
                 '<div class="lead">OTTO.de 搜索词 <b>soundbar</b> 的品牌筛选面板共 118 个品牌；'
                 f'本报告收录其中 {st["brands"]} 个品牌的 {st["n"]} 款商品，按商品数降序排列，每个品牌独立成章。</div></section>')
        o.append('<div class="nav"><b style="display:block;padding:0 6px 8px;color:#12213F">品牌索引</b>')
        for b in brands:
            o.append(f'<a href="#b-{b["value"]}">{H.escape(b["label"] or b["value"])} ({len(b["items"])})</a>')
        o.append('</div>')
        o.append('''<div class="toolbar">
<input type="search" id="q" placeholder="搜索品牌或商品名称…">
<select id="sort">
<option value="rev">评论数 ↓</option><option value="pl">价格 ↑</option><option value="ph">价格 ↓</option>
<option value="rh">评分 ↓</option></select>
<div class="count" id="cnt"></div></div>''')
        for b in brands:
            ps = [i["price_f"] for i in b["items"] if i["price_f"]]
            o.append(f'<div class="bhead" id="b-{b["value"]}"><h3>{H.escape(b["label"] or b["value"])}</h3>'
                     f'<span class="c">{len(b["items"])} 款</span>'
                     f'<span class="p">{eur(min(ps)) if ps else "—"} – {eur(max(ps)) if ps else "—"}</span></div>')
            o.append('<div class="grid">')
            for i in sorted(b["items"], key=lambda x: (-(x["reviews"] or 0), -(x["price_f"] or 0))):
                o.append(card(i))
            o.append('</div>')

    o.append(f'''<footer>
数据来源：OTTO.de 搜索结果页（{H.escape(meta.get("url") or "")}）｜采集时间 {H.escape(meta.get("ts") or "")}<br>
价格取页面 JSON-LD 结构化数据 <code>offers.price</code>，部分商品显示为 ab（起售价）；评分为 OTTO 商品页星级均值（1–5）；评论数为页面显示的评价条数。<br>
数据为采集时点快照，商品价格与库存可能随时变动，请以 OTTO 页面实时信息为准。本报告仅用于市场研究，不构成购买建议。
</footer></div>''')

    o.append('''<script>
const q=document.getElementById('q'),sort=document.getElementById('sort'),cnt=document.getElementById('cnt');
function apply(){
  const kw=(q.value||'').trim().toLowerCase();
  let vis=0;
  document.querySelectorAll('.grid').forEach(g=>{
    const cards=[...g.children];
    cards.forEach(c=>{
      const ok=!kw||c.dataset.name.includes(kw)||c.dataset.brand.includes(kw);
      c.classList.toggle('hide',!ok); if(ok)vis++;
    });
    const s=sort.value;
    cards.sort((a,b)=>{
      if(s==='pl')return a.dataset.price-b.dataset.price;
      if(s==='ph')return b.dataset.price-a.dataset.price;
      if(s==='rh')return b.dataset.rating-a.dataset.rating||b.dataset.reviews-a.dataset.reviews;
      return b.dataset.reviews-a.dataset.reviews;
    }).forEach(c=>g.appendChild(c));
  });
  if(cnt)cnt.textContent=vis+' 款商品';
  document.querySelectorAll('.bhead').forEach(h=>{
    const g=h.nextElementSibling;
    if(g&&g.classList.contains('grid')){
      const n=[...g.children].filter(c=>!c.classList.contains('hide')).length;
      h.style.display=n?'flex':'none';
    }
  });
}
if(q){q.addEventListener('input',apply);sort.addEventListener('change',apply);apply();}
</script></body></html>''')
    return "".join(o)

fn = "OTTO_ULTIMEA_Soundbar_报告.html" if MODE == "single" else "OTTO_Soundbar_全品牌报告.html"
open(os.path.join(OUT, fn), "w", encoding="utf-8").write(render())
print("html written:", fn, os.path.getsize(os.path.join(OUT, fn)) // 1024, "KB")