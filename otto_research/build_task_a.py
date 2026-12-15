import json, os, shutil, sys
sys.stdout.reconfigure(encoding="utf-8")

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

OUT = "deliverables"
IMG_DST = os.path.join(OUT, "img_ultimea")
os.makedirs(IMG_DST, exist_ok=True)

d = json.load(open("otto_research/brands/ultimea.json", encoding="utf-8"))
items = d["items"]
meta = d["meta"]
st = json.load(open(f"{OUT}/ultimea_stats.json", encoding="utf-8"))["stats"]

BASE = "https://www.otto.de"
for it in items:
    it["abs_url"] = BASE + it["url"] if it.get("url", "").startswith("/") else it.get("url")
    it["price_f"] = float(it["price"]) if it.get("price") else None
    it["rating"] = it.get("ratingValue")
    it["reviews"] = it.get("reviewCount") or 0
    pid = it.get("productId") or "p"
    src = f"otto_research/img/ultimea/{pid}.jpg"
    if os.path.exists(src):
        dst = os.path.join(IMG_DST, f"{pid}.jpg")
        if not os.path.exists(dst):
            shutil.copy(src, dst)
        it["img"] = f"img_ultimea/{pid}.jpg"

items_sorted = sorted(items, key=lambda i: (-(i["reviews"] or 0), -(i["price_f"] or 0)))
bands = [("< 100 €", 0, 100), ("100–199 €", 100, 200), ("200–299 €", 200, 300),
         ("300–499 €", 300, 500), ("500–799 €", 500, 800), ("≥ 800 €", 800, 10**9)]
band_rows = [(n, sum(1 for i in items if i["price_f"] and lo <= i["price_f"] < hi)) for n, lo, hi in bands]
top_rated = sorted([i for i in items if i["rating"]], key=lambda i: (-i["rating"], -i["reviews"]))[:8]
top_reviews = sorted(items, key=lambda i: -(i["reviews"] or 0))[:8]

def eur(v):
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".") if v else "—"

def rating_str(i):
    return f"{i['rating']:.1f} ★（{i['reviews']} 条）" if i["rating"] else f"—（{i['reviews']} 条）" if i["reviews"] else "暂无评分"

# ---------------- Markdown ----------------
md = []
md.append("# OTTO.de「Soundbar」类目 · ULTIMEA 品牌扫描报告\n")
md.append(f"**数据来源**：OTTO.de 搜索结果页 <https://www.otto.de/suche/soundbar/?marke=ultimea>（搜索词 `soundbar` + 品牌筛选 `Ultimea`）  ")
md.append(f"**采集时间**：{meta['ts']}（北京时间） | **页面显示**：{meta['header']}  ")
md.append(f"**采集结果**：识别到 **{st['n']} 款** ULTIMEA 商品（去重后），其中 {st['rated']} 款已有评分、{sum(1 for i in items if i['reviews'])} 款已有评论。\n")
md.append("---\n")
md.append("## 一、结论速览\n")
md.append("| 指标 | 数值 |")
md.append("|---|---|")
md.append(f"| ULTIMEA 在售商品数 | **{st['n']}** 款 |")
md.append(f"| 价格区间 | **{eur(st['pmin'])} – {eur(st['pmax'])}** |")
md.append(f"| 平均价格 | {eur(st['pavg'])} |")
md.append(f"| 加权平均评分（按评论数） | **{st['rating_avg']} / 5.0** |")
md.append(f"| 累计评论数 | {st['reviews_total']} 条 |")
md.append(f"| 有评分商品占比 | {st['rated']}/{st['n']}（{st['rated']/st['n']*100:.0f}%） |")
md.append(f"| 广告位商品 | {st['sponsored']} 款 |")
md.append("")
md.append("**解读**：ULTIMEA 在 OTTO 的 Soundbar 类目里走「低价走量 + 少量高端」的双轨策略——"
          f"近六成商品集中在 200 € 以下（{band_rows[0][1]+band_rows[1][1]} 款），同时用 1000 € 以上的旗舰杜比全景声机型拉高品牌形象；"
          f"口碑面加权评分 {st['rating_avg']} 分，属于类目内偏上水平，但仍有 {st['n']-st['rated']} 款新品尚未积累评分。\n")
md.append("## 二、价格结构\n")
md.append("| 价格带 | 商品数 | 占比 |")
md.append("|---|---:|---:|")
for n, c in band_rows:
    md.append(f"| {n} | {c} | {c/st['n']*100:.0f}% |")
md.append("")
md.append("## 三、评分口碑\n")
md.append("### 评分最高的商品\n")
md.append("| 产品 | 评分 | 评论数 | 价格 |")
md.append("|---|---:|---:|---:|")
for i in top_rated:
    md.append(f"| [{i['name'][:52]}]({i['abs_url']}) | {i['rating']:.1f} ★ | {i['reviews']} | {eur(i['price_f'])} |")
md.append("")
md.append("### 评论数最多的商品（口碑沉淀最好）\n")
md.append("| 产品 | 评分 | 评论数 | 价格 |")
md.append("|---|---:|---:|---:|")
for i in top_reviews:
    md.append(f"| [{i['name'][:52]}]({i['abs_url']}) | {rating_str(i)} | {i['reviews']} | {eur(i['price_f'])} |")
md.append("")
md.append("## 四、全部商品明细（按评论数降序）\n")
md.append("| # | 首图 | 产品 | 价格 | 评分 | 评论数 | 链接 |")
md.append("|---:|---|---|---:|---:|---:|---|")
for idx, i in enumerate(items_sorted, 1):
    img = f"![{i['name'][:20]}]({i['img']})" if i.get("img") else "—"
    rt = f"{i['rating']:.1f}" if i["rating"] else "—"
    md.append(f"| {idx} | {img} | {i['name'].replace('|','/')} | {eur(i['price_f'])} | "
              f"{rt} | {i['reviews']} | [查看商品]({i['abs_url']}) |")
md.append("")
md.append("---")
md.append("*说明：价格取自页面结构化数据（JSON-LD `offers.price`），部分商品为「ab（起售价）」；"
          "评分为 OTTO 商品页星级均值 1–5；评论数为页面显示的评价条数。数据为采集时点快照。*\n")

open(f"{OUT}/OTTO_ULTIMEA_Soundbar_报告.md", "w", encoding="utf-8").write("\n".join(md))
print("md written")

# ---------------- XLSX ----------------
wb = Workbook()
ws = wb.active
ws.title = "ULTIMEA商品明细"
head = ["#", "产品名称", "品牌", "价格(EUR)", "评分", "评论数", "商品链接", "首图链接", "是否广告位", "库存/时效", "产品ID"]
ws.append(head)
thin = Side(style="thin", color="DDDDDD")
for idx, i in enumerate(items_sorted, 1):
    ws.append([idx, i["name"], i.get("brand"), i["price_f"], i["rating"], i["reviews"],
               i["abs_url"], i["image"], "是" if i["sponsored"] else "", i.get("availability"), i.get("productId")])
hdr_fill = PatternFill("solid", fgColor="1F3864")
for c in ws[1]:
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = hdr_fill
    c.alignment = Alignment(horizontal="center", vertical="center")
widths = [5, 62, 12, 12, 8, 9, 58, 46, 10, 26, 14]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w
for row in ws.iter_rows(min_row=2):
    row[0].alignment = Alignment(horizontal="center")
    row[3].number_format = '#,##0.00'
    row[4].number_format = '0.0'
    row[6].font = Font(color="0563C1", underline="single")
    ws.cell(row=row[0].row, column=7).hyperlink = row[6].value
ws.freeze_panes = "A2"
ws.auto_filter.ref = ws.dimensions

ws2 = wb.create_sheet("汇总")
ws2.append(["指标", "数值"])
rows2 = [("品牌", "ULTIMEA"), ("搜索词", "soundbar"), ("来源链接", meta["url"]),
         ("采集时间", meta["ts"]), ("商品数", st["n"]), ("价格下限", st["pmin"]), ("价格上限", st["pmax"]),
         ("平均价格", st["pavg"]), ("加权平均评分", st["rating_avg"]), ("累计评论数", st["reviews_total"]),
         ("有评分商品数", st["rated"]), ("广告位商品数", st["sponsored"])]
for r in rows2:
    ws2.append(list(r))
for c in ws2[1]:
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = hdr_fill
ws2.column_dimensions["A"].width = 18
ws2.column_dimensions["B"].width = 70
wb.save(f"{OUT}/OTTO_ULTIMEA_Soundbar_数据.xlsx")
print("xlsx written")