import json, os, re, sys, time, random
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

OUT = "otto_research/soundbar_sorted"
os.makedirs(OUT, exist_ok=True)
BASE = "https://www.otto.de/suche/soundbar/"
SORTS = ["topseller", "preis-aufsteigend", "preis-absteigend", "hoechste-reduzierung", "neuheiten", "bewertung"]
TILE = 'article[data-qa="reptile-product-tile"]'

def goto(pg, url, tries=4):
    for a in range(tries):
        try:
            r = pg.goto(url, timeout=70000, wait_until="domcontentloaded")
            return r.status if r else None
        except Exception as e:
            if "ERR_CONNECTION" in str(e) or "Timeout" in str(e):
                pg.wait_for_timeout(2500)
                continue
            raise
    return None

def hydrate(pg):
    prev = -1
    for i in range(55):
        try:
            n = pg.evaluate("""[...document.querySelectorAll('article[data-qa="reptile-product-tile"]')].filter(a=>a.querySelector('script[type="application/ld+json"]')).length""")
        except Exception:
            pg.wait_for_timeout(1000)
            continue
        if n >= 120:
            break
        try:
            pg.mouse.wheel(0, 800)
        except Exception:
            pass
        pg.wait_for_timeout(230)
    pg.wait_for_timeout(600)

def extract(pg):
    soup = BeautifulSoup(pg.content(), "html.parser")
    tiles = soup.select(TILE)
    items, seen = [], set()
    for a in tiles:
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
        agg = j.get("aggregateRating") or {}
        pid = a.get("data-product-id") or ""
        if not pid or pid in seen or not j.get("name"):
            continue
        seen.add(pid)
        items.append({
            "pos": int(a.get("data-list-position") or 0),
            "productId": pid,
            "origin": a.get("data-origin") or "",
            "brand": (j.get("brand") or {}).get("name") or "",
            "name": j.get("name"),
            "url": j.get("url"),
            "image": j.get("image"),
            "price": off.get("price"),
            "currency": off.get("priceCurrency", "EUR"),
            "ratingValue": agg.get("ratingValue"),
            "reviewCount": int(agg.get("reviewCount") or 0),
        })
    return items, len(tiles)

def main():
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
        pg = b.contexts[0].new_page()
        for name in SORTS:
            url = BASE if name == "topseller" else f"{BASE}?sortiertnach={name}"
            best = None
            for attempt in range(3):
                try:
                    goto(pg, url)
                    pg.wait_for_timeout(2200)
                    hydrate(pg)
                    items, ntiles = extract(pg)
                    if best is None or len(items) > len(best[0]):
                        best = (items, ntiles)
                    if len(items) >= 115:
                        break
                except Exception as e:
                    print("retry", name, str(e)[:80], flush=True)
                    pg.wait_for_timeout(2500)
            items, ntiles = best
            json.dump({"sort": name, "url": url, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "tiles": ntiles, "n": len(items), "items": items},
                      open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            print(f"{name:22s} tiles={ntiles:3d} items={len(items):3d}", flush=True)
            time.sleep(random.uniform(1.0, 2.0))
        pg.close()

if __name__ == "__main__":
    main()