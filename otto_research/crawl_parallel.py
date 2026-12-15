import json, os, re, sys, time, random, threading, queue, traceback
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

OUTDIR = "otto_research/brands"
os.makedirs(OUTDIR, exist_ok=True)
ERRORS = "otto_research/crawl_errors.json"
BASE = "https://www.otto.de"
WORKERS = int(os.environ.get("WORKERS", "3"))

facets = json.load(open("otto_research/brand_facets.json", encoding="utf-8"))
todo = [f for f in facets if not os.path.exists(os.path.join(OUTDIR, f["value"] + ".json"))]
print(f"facets={len(facets)} todo={len(todo)} workers={WORKERS}", flush=True)

q = queue.Queue()
for f in todo:
    q.put(f)
lock = threading.Lock()
errs = []
done_count = [0]
t0 = time.time()

TILE = 'article[data-qa="reptile-product-tile"]'

def hydrate(pg, expect, max_steps=60, step=750):
    last, nogrow = -1, 0
    for i in range(max_steps):
        try:
            cnt = pg.evaluate("""() => new Set([...document.querySelectorAll('article[data-qa="reptile-product-tile"]')]
                .filter(a=>a.getAttribute('data-origin')!=='semantic')
                .map(a=>a.getAttribute('data-product-id'))).size""")
        except Exception:
            pg.wait_for_timeout(1200)
            continue
        if cnt >= expect:
            break
        if cnt == last:
            nogrow += 1
            if nogrow >= 6:
                break
        else:
            nogrow, last = 0, cnt
        try:
            pg.mouse.wheel(0, step)
        except Exception:
            pass
        pg.wait_for_timeout(300)

def goto(pg, url, tries=4):
    for a in range(tries):
        try:
            r = pg.goto(url, timeout=70000, wait_until="domcontentloaded")
            code = r.status if r else None
            return code
        except Exception as e:
            if "ERR_CONNECTION" in str(e) or "Timeout" in str(e):
                pg.wait_for_timeout(2500)
                continue
            raise
    return None

def extract(pg):
    html = pg.content()
    soup = BeautifulSoup(html, "html.parser")
    tiles = soup.select(TILE)
    items, seen = [], set()
    for a in tiles:
        origin = a.get("data-origin") or ""
        ld = a.find("script", attrs={"type": "application/ld+json"})
        if not ld:
            continue
        try:
            j = json.loads(ld.string or ld.get_text())
        except Exception:
            continue
        if isinstance(j, list):
            j = j[0]
        off = (j.get("offers") or [{}])[0]
        name = j.get("name") or ""
        url = j.get("url") or ""
        pid = a.get("data-product-id") or ""
        if not name or pid in seen:
            continue
        seen.add(pid)
        m = re.search(r"variationId=([^&]+)", url or "")
        agg = j.get("aggregateRating") or {}
        items.append({
            "pos": int(a.get("data-list-position") or 0),
            "productId": pid,
            "variationId": m.group(1) if m else a.get("data-variation-id"),
            "articleNumber": a.get("data-article-number"),
            "origin": origin,
            "brand": (j.get("brand") or {}).get("name"),
            "name": name,
            "url": url,
            "image": j.get("image"),
            "price": off.get("price"),
            "currency": off.get("priceCurrency", "EUR"),
            "ratingValue": agg.get("ratingValue"),
            "reviewCount": int(agg.get("reviewCount") or 0),
            "availability": (off.get("availability") or "").split("/")[-1] or None,
            "sponsored": origin == "sponsored",
        })
    real = [i for i in items if i["origin"] != "semantic"]
    uniq, s2 = [], set()
    for i in real:
        if i["productId"] not in s2:
            s2.add(i["productId"])
            uniq.append(i)
    m = re.search(r"([\d.]+)\s*Produkte?", soup.get_text(" ", strip=True))
    return {"header": (m.group(1) + " Produkte") if m else None,
            "tiles": len(tiles), "real": len(real), "unique": len(uniq)}, uniq

def work(pg, facet):
    url = f"{BASE}/suche/soundbar/?marke={facet['value']}"
    code = goto(pg, url)
    if code and code >= 400:
        goto(pg, url)
    pg.wait_for_timeout(1500)
    hydrate(pg, expect=min(int(facet["count"]), 120))
    meta, items = extract(pg)
    meta.update({"brand_value": facet["value"], "brand_label": facet["label"],
                 "facet_count": facet["count"], "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "url": url, "http": code})
    json.dump({"meta": meta, "items": items},
              open(os.path.join(OUTDIR, facet["value"] + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return meta, len(items)

def worker(wid):
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
        ctx = browser.contexts[0]
        pg = ctx.new_page()
        while True:
            try:
                f = q.get_nowait()
            except queue.Empty:
                break
            ts = time.time()
            try:
                meta, n = work(pg, f)
                with lock:
                    done_count[0] += 1
                    print(f"[{done_count[0]}/{len(todo)}] {f['label'][:22]:22s} facet={f['count']:<4} "
                          f"got={n:<4} {time.time()-ts:.0f}s", flush=True)
            except Exception as e:
                with lock:
                    errs.append({"brand": f["value"], "error": str(e)[:300]})
                    print(f"[ERR] {f['label']}: {str(e)[:120]}", flush=True)
                try:
                    pg.close()
                except Exception:
                    pass
                pg = ctx.new_page()
            time.sleep(random.uniform(0.6, 1.4))
        try:
            pg.close()
        except Exception:
            pass

th = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(WORKERS)]
for t in th:
    t.start()
for t in th:
    t.join()

json.dump(errs, open(ERRORS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"ALL DONE in {(time.time()-t0)/60:.1f} min, errors={len(errs)}", flush=True)