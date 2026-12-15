import sys, json, time, os, random
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from otto_collect import collect, goto

sys.stdout.reconfigure(encoding="utf-8")

BASE = "https://www.otto.de/suche/soundbar/?marke={}"
OUTDIR = "otto_research/brands"
os.makedirs(OUTDIR, exist_ok=True)

facets = json.load(open("otto_research/brand_facets.json", encoding="utf-8"))
done = set()
for f in os.listdir(OUTDIR):
    if f.endswith(".json"):
        done.add(f[:-5])

todo = [f for f in facets if f["value"] not in done]
print(f"brands total={len(facets)} done={len(done)} todo={len(todo)}", flush=True)

errors = []
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    for i, f in enumerate(todo, 1):
        val, label, cnt = f["value"], f["label"], f.get("count")
        t0 = time.time()
        try:
            meta, items = collect(pg, BASE.format(val))
            meta.update({"brand_value": val, "brand_label": label, "facet_count": cnt,
                         "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
            json.dump({"meta": meta, "items": items}, open(f"{OUTDIR}/{val}.json", "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            print(f"[{i}/{len(todo)}] {label:<22} facet={cnt:<4} got={len(items):<4} {time.time()-t0:.0f}s",
                  flush=True)
        except Exception as e:
            print(f"[{i}/{len(todo)}] {label} FAILED {type(e).__name__} {str(e)[:90]}", flush=True)
            errors.append({"brand": val, "err": str(e)[:200]})
            try:
                pg.goto("about:blank")
            except Exception:
                pass
        time.sleep(random.uniform(1.2, 2.4))

json.dump(errors, open("otto_research/crawl_errors.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("DONE errors=", len(errors), flush=True)