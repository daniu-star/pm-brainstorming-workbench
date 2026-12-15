import json, os, re, sys, time
import requests
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding="utf-8")

SRC = "otto_research/brands/ultimea.json"
OUT = "deliverables"
IMGDIR = "otto_research/img/ultimea"
os.makedirs(OUT, exist_ok=True)
os.makedirs(IMGDIR, exist_ok=True)

BASE = "https://www.otto.de"
d = json.load(open(SRC, encoding="utf-8"))
items = d["items"]
meta = d["meta"]

for it in items:
    it["abs_url"] = BASE + it["url"] if it.get("url", "").startswith("/") else it.get("url")
    it["price_f"] = float(it["price"]) if it.get("price") else None
    it["rating"] = it.get("ratingValue")
    it["reviews"] = it.get("reviewCount") or 0

# --- download images ---
def dl(it):
    if not it.get("image"):
        return
    pid = it.get("productId") or str(abs(hash(it["name"])))
    path = os.path.join(IMGDIR, f"{pid}.jpg")
    if os.path.exists(path) and os.path.getsize(path) > 500:
        it["img_path"] = path
        return
    try:
        r = requests.get(it["image"], timeout=25, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200 and len(r.content) > 400:
            open(path, "wb").write(r.content)
            it["img_path"] = path
    except Exception as e:
        print("img fail", pid, str(e)[:60])

with ThreadPoolExecutor(max_workers=8) as ex:
    list(ex.map(dl, items))

print("images:", sum(1 for i in items if i.get("img_path")), "/", len(items))

rated = [i for i in items if i["rating"]]
prices = [i["price_f"] for i in items if i["price_f"]]
stats = {
    "n": len(items),
    "rated": len(rated),
    "reviews_total": sum(i["reviews"] for i in items),
    "rating_avg": round(sum(i["rating"] * i["reviews"] for i in rated) / max(1, sum(i["reviews"] for i in rated)), 2),
    "rating_simple": round(sum(i["rating"] for i in rated) / max(1, len(rated)), 2),
    "pmin": min(prices) if prices else None,
    "pmax": max(prices) if prices else None,
    "pavg": round(sum(prices) / len(prices), 2) if prices else None,
    "sponsored": sum(1 for i in items if i["sponsored"]),
}
json.dump({"stats": stats, "meta": meta}, open(f"{OUT}/ultimea_stats.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(stats, ensure_ascii=False, indent=1))

# price bands
bands = [("< 100 €", 0, 100), ("100–199 €", 100, 200), ("200–299 €", 200, 300),
         ("300–499 €", 300, 500), ("500–799 €", 500, 800), ("≥ 800 €", 800, 10**9)]
band_rows = []
for name, lo, hi in bands:
    cnt = sum(1 for p in prices if lo <= p < hi)
    band_rows.append((name, cnt))
print("bands:", band_rows)

# --- sort: by review count desc then price ---
items_sorted = sorted(items, key=lambda i: (-(i["reviews"] or 0), -(i["price_f"] or 0)))