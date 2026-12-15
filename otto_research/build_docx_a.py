import json, os, sys
sys.stdout.reconfigure(encoding="utf-8")

from docx import Document
from docx.shared import Pt, Cm, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

OUT = "deliverables"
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
    src = f"otto_research/img/ultimea/{it.get('productId')}.jpg"
    it["img"] = src if os.path.exists(src) else None

items_sorted = sorted(items, key=lambda i: (-(i["reviews"] or 0), -(i["price_f"] or 0)))
bands = [("< 100 €", 0, 100), ("100–199 €", 100, 200), ("200–299 €", 200, 300),
         ("300–499 €", 300, 500), ("500–799 €", 500, 800), ("≥ 800 €", 800, 10**9)]
band_rows = [(n, sum(1 for i in items if i["price_f"] and lo <= i["price_f"] < hi)) for n, lo, hi in bands]
top_rated = sorted([i for i in items if i["rating"]], key=lambda i: (-i["rating"], -i["reviews"]))[:6]
top_reviews = sorted(items, key=lambda i: -(i["reviews"] or 0))[:6]

DARK = RGBColor(0x1F, 0x38, 0x64)
GREY = RGBColor(0x59, 0x59, 0x59)
ACCENT = RGBColor(0xC0, 0x00, 0x1A)
FONT = "微软雅黑"

def eur(v):
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".") if v else "—"

def set_font(run, size=10.5, bold=False, color=None, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    if color is not None:
        run.font.color.rgb = color

def shade(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hexcolor)
    tcPr.append(shd)

def cell_margins(table, top=40, bottom=40, left=70, right=70):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("bottom", bottom), ("start", left), ("end", right)):
        el = OxmlElement(f"w:{k}")
        el.set(qn("w:w"), str(v))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tblPr.append(mar)

def h1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(text)
    set_font(r, 15, True, DARK)
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single"); bottom.set(qn("w:sz"), "18")
    bottom.set(qn("w:space"), "4"); bottom.set(qn("w:color"), "C0001A")
    bdr.append(bottom); pPr.append(bdr)
    return p

def h2(doc, text, color=DARK):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(5)
    r = p.add_run(text)
    set_font(r, 11.5, True, color)
    return p

def para(doc, text, size=10, color=None, bold=False, space=4, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space)
    p.paragraph_format.line_spacing = 1.35
    if align is not None:
        p.alignment = align
    r = p.add_run(text)
    set_font(r, size, bold, color)
    return p

def make_table(doc, headers, rows, widths, header_fill="1F3864", font_size=9.5, zebra=True):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    cell_margins(t)
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].width = widths[i]
        shade(hdr[i], header_fill)
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.space_before = Pt(2)
        r = p.add_run(h)
        set_font(r, font_size, True, RGBColor(0xFF, 0xFF, 0xFF))
    for ridx, row in enumerate(rows):
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].width = widths[i]
            if zebra and ridx % 2 == 1:
                shade(cells[i], "F2F5FA")
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.space_before = Pt(2)
            r = p.add_run(str(val))
            set_font(r, font_size, False, RGBColor(0x26, 0x26, 0x26))
    return t

doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21.0); sec.page_height = Cm(29.7)
sec.left_margin = Cm(1.6); sec.right_margin = Cm(1.6)
sec.top_margin = Cm(1.8); sec.bottom_margin = Cm(1.6)

style = doc.styles["Normal"]
style.font.name = FONT
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

# ---- cover ----
p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(110)
r = p.add_run("OTTO.de"); set_font(r, 13, True, ACCENT); p.alignment = WD_ALIGN_PARAGRAPH.CENTER

p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(6)
r = p.add_run("「Soundbar」类目 · ULTIMEA 品牌扫描报告")
set_font(r, 25, True, DARK); p.alignment = WD_ALIGN_PARAGRAPH.CENTER

p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(10)
r = p.add_run("商品链接 · 评论评分 · 价格 全量结构化采集")
set_font(r, 12, False, GREY); p.alignment = WD_ALIGN_PARAGRAPH.CENTER

p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(46)
r = p.add_run("— " + str(st["n"]) + " 款商品 · " + f"{st['reviews_total']}" + " 条评论 · 加权评分 " + f"{st['rating_avg']}" + " —")
set_font(r, 11, False, ACCENT); p.alignment = WD_ALIGN_PARAGRAPH.CENTER

info = [
    ("数据来源", "OTTO.de 搜索结果页（搜索词 soundbar + 品牌筛选 Ultimea）"),
    ("来源链接", meta["url"]),
    ("采集时间", meta["ts"] + "（北京时间）"),
    ("页面显示", meta["header"]),
    ("去重后商品数", f"{st['n']} 款（页面 tile {meta.get('tiles')} 个，剔除推荐位后 {meta.get('real')} 个）"),
]
t = doc.add_table(rows=0, cols=2)
t.alignment = WD_TABLE_ALIGNMENT.CENTER
for k, v in info:
    cells = t.add_row().cells
    cells[0].width = Cm(3.6); cells[1].width = Cm(13.4)
    p0 = cells[0].paragraphs[0]; p0.paragraph_format.space_after = Pt(3)
    r0 = p0.add_run(k); set_font(r0, 9.5, True, DARK)
    p1 = cells[1].paragraphs[0]; p1.paragraph_format.space_after = Pt(3)
    r1 = p1.add_run(v); set_font(r1, 9.5, False, RGBColor(0x40, 0x40, 0x40))

doc.add_page_break()

# ---- 1 summary ----
h1(doc, "一、结论速览")
para(doc, "本次以 OTTO.de 搜索词 soundbar 为入口，通过品牌筛选面板定位 ULTIMEA（facet 值 ultimea），"
          "抓取该品牌下全部在售商品的标题、链接、首图、售价、星级与评论数，去重后合计 "
          f"{st['n']} 款。", 10, GREY, space=8)

sum_rows = [
    ("在售商品数", f"{st['n']} 款"),
    ("价格区间", f"{eur(st['pmin'])} — {eur(st['pmax'])}"),
    ("平均价格", eur(st["pavg"])),
    ("加权平均评分（按评论数）", f"{st['rating_avg']} / 5.0"),
    ("简单平均评分", f"{st['rating_simple']} / 5.0"),
    ("累计评论数", f"{st['reviews_total']} 条"),
    ("已有评分商品", f"{st['rated']} 款（{st['rated']/st['n']*100:.0f}%）"),
    ("暂无评分商品", f"{st['n']-st['rated']} 款"),
    ("广告位商品", f"{st['sponsored']} 款"),
]
make_table(doc, ["指标", "数值"], sum_rows, [Cm(7.0), Cm(10.0)], font_size=10)

h2(doc, "核心解读")
for txt in [
    "① 价格双轨：近六成商品（32 款）定价在 200 € 以下，承担走量任务；同时以 Skywave X100、X90 等 1,000 € 级杜比全景声旗舰拉升品牌天花板，形成「入门引流 + 高端立形象」的完整价格阶梯。",
    "② 口碑扎实但集中：加权评分 4.48 分处于类目偏上，677 条评论高度集中在少数爆款（Aura S4T Pro 单款 68 条），长尾商品评论普遍不足 5 条，新品冷启动仍是主要问题。",
    "③ 评分空白面大：72 款中 33 款（46%）尚无任何评分，说明该品牌在 OTTO 的上架速度快于口碑沉淀速度，选品时需重点区分「已验证爆款」与「未验证新品」。",
    "④ 类目纯度提示：搜索结果中混入 2 款投影仪（Apollo P40、DLP-Beamer）与 1 款蓝牙音箱（BS-2 Pro），系搜索语义带入，非 Soundbar 品类，已在明细中标注。",
]:
    para(doc, txt, 9.8, RGBColor(0x33, 0x33, 0x33), space=5)

# ---- 2 price ----
h1(doc, "二、价格结构分布")
make_table(doc, ["价格带", "商品数", "占比", "代表产品"],
           [(n, f"{c} 款", f"{c/st['n']*100:.0f}%",
             (sorted([i for i in items if i["price_f"] and lo <= i["price_f"] < hi],
                     key=lambda x: -x["reviews"])[0]["name"][:34] + "…")
             if any(i["price_f"] and lo <= i["price_f"] < hi for i in items) else "—")
            for n, c, (lo, hi) in [(n, c, (lo, hi)) for (n, lo, hi), (_, c) in zip(bands, band_rows)]],
           [Cm(3.4), Cm(2.6), Cm(2.4), Cm(8.6)], font_size=9.5)
para(doc, "价格带呈现明显的「纺锤偏左」形态：100–199 € 与 200–299 € 两档合计 40 款，占全部商品的 56%，"
          "是 ULTIMEA 的主战场；500 € 以上仅 11 款，属于形象与利润型产品。", 9.8, GREY, space=4)

# ---- 3 rating ----
h1(doc, "三、评分与口碑")
h2(doc, "3.1 评分最高的商品（按星级与评论数排序）")
rows = [(i["name"][:44], f"{i['rating']:.1f} ★", f"{i['reviews']} 条", eur(i["price_f"])) for i in top_rated]
make_table(doc, ["产品", "评分", "评论数", "价格"], rows, [Cm(9.4), Cm(2.2), Cm(2.4), Cm(3.0)], font_size=9)

h2(doc, "3.2 评论数最多的商品（口碑沉淀最好）")
rows = [(i["name"][:44], f"{i['rating']:.1f} ★" if i["rating"] else "—", f"{i['reviews']} 条", eur(i["price_f"])) for i in top_reviews]
make_table(doc, ["产品", "评分", "评论数", "价格"], rows, [Cm(9.4), Cm(2.2), Cm(2.4), Cm(3.0)], font_size=9)

# ---- 4 detail ----
doc.add_page_break()
h1(doc, "四、全部商品明细")
para(doc, "下表按评论数降序排列。首图为 OTTO 商品主图（i.otto.de），点击链接可直达商品页。",
     9.5, GREY, space=6)

t = doc.add_table(rows=1, cols=6)
t.style = "Table Grid"
t.alignment = WD_TABLE_ALIGNMENT.CENTER
t.autofit = False
cell_margins(t, 30, 30, 50, 50)
w = [Cm(0.9), Cm(2.5), Cm(8.4), Cm(2.4), Cm(1.5), Cm(1.5)]
heads = ["#", "首图", "产品名称", "价格", "评分", "评论"]
hdr = t.rows[0].cells
for i, h in enumerate(heads):
    hdr[i].width = w[i]
    shade(hdr[i], "1F3864")
    p = hdr[i].paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(h); set_font(r, 8.5, True, RGBColor(0xFF, 0xFF, 0xFF))

for idx, i in enumerate(items_sorted, 1):
    cells = t.add_row().cells
    for j in range(6):
        cells[j].width = w[j]
        if idx % 2 == 0:
            shade(cells[j], "F2F5FA")
    p = cells[0].paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(str(idx)); set_font(r, 8, False, GREY)

    p = cells[1].paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if i["img"]:
        run = p.add_run()
        run.add_picture(i["img"], width=Cm(2.2))
    else:
        set_font(p.add_run("—"), 8, False, GREY)

    p = cells[2].paragraphs[0]
    r = p.add_run(i["name"]); set_font(r, 7.8, False, RGBColor(0x1A, 0x1A, 0x1A))
    if i["sponsored"]:
        r2 = p.add_run("  [AD]"); set_font(r2, 7, True, ACCENT)

    p = cells[3].paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run(eur(i["price_f"])); set_font(r, 8, True, DARK)

    p = cells[4].paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f"{i['rating']:.1f}" if i["rating"] else "—"); set_font(r, 8, False, RGBColor(0x33, 0x33, 0x33))

    p = cells[5].paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(str(i["reviews"])); set_font(r, 8, False, GREY)

# ---- appendix ----
doc.add_page_break()
h1(doc, "五、附录：商品直达链接")
para(doc, "为便于复制传播，此处单独列出全部商品链接（与上表一一对应）。", 9.5, GREY, space=6)
for idx, i in enumerate(items_sorted, 1):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2.5)
    p.paragraph_format.line_spacing = 1.15
    r = p.add_run(f"{idx:>2}. ")
    set_font(r, 8, True, ACCENT)
    r = p.add_run(f"{i['name'][:60]}  ")
    set_font(r, 8, False, RGBColor(0x1A, 0x1A, 0x1A))
    r = p.add_run(i["abs_url"])
    set_font(r, 7, False, RGBColor(0x05, 0x63, 0xC1))

p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(24)
r = p.add_run("说明：价格取自页面 JSON-LD 结构化数据 offers.price，部分商品显示为 ab（起售价）；"
              "评分为 OTTO 商品页星级均值（1–5）；评论数为页面显示的评价条数；数据为采集时点快照，可能随商品变动。")
set_font(r, 8, False, GREY)

doc.save(f"{OUT}/OTTO_ULTIMEA_Soundbar_报告.docx")
print("docx written:", os.path.getsize(f"{OUT}/OTTO_ULTIMEA_Soundbar_报告.docx"), "bytes")