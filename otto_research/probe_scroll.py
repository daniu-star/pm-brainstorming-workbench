import sys, json, time
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
TILE = 'article[data-qa="reptile-product-tile"]'
LDQ = TILE + ' script[type="application/ld+json"]'


def safe(pg, js, d=None):
    try:
        return pg.evaluate(js)
    except Exception:
        return d


def goto(pg, url, tries=3):
    for t in range(tries):
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=90000)
            return True
        except Exception as e:
            print(f"  goto try{t+1} fail: {str(e)[:90]}")
            pg.wait_for_timeout(3000)
    return False


def pick_page(b):
    for ctx in b.contexts:
        for pg in ctx.pages:
            try:
                u = pg.url
            except Exception:
                continue
            if "otto.de" in u:
                return pg
    for ctx in b.contexts:
        if ctx.pages:
            return ctx.pages[0]
    return b.contexts[0].new_page()


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    print("contexts:", len(b.contexts), [len(c.pages) for c in b.contexts])
    pg = pick_page(b)
    print("picked:", pg.url[:90])
    if "marke=ultimea" not in pg.url:
        ok = goto(pg, "https://www.otto.de/suche/soundbar/?marke=ultimea")
        print("goto ok:", ok)
    pg.wait_for_timeout(4000)
    print("url:", pg.url)
    prev = -1
    for i in range(30):
        n = safe(pg, f"document.querySelectorAll('{LDQ}').length", 0)
        h = safe(pg, "document.body.scrollHeight")
        print(f"[{i}] ld={n} height={h}")
        if n == prev and i > 3:
            print("  no growth")
            break
        prev = n
        safe(pg, "window.scrollTo(0, document.body.scrollHeight)")
        pg.wait_for_timeout(1600)
    print("final ld:", safe(pg, f"document.querySelectorAll('{LDQ}').length", 0))
    print("total text:", safe(pg, """() => { const m = document.body.innerText.match(/([\\d.]+)\\s*Produkte?/); return m ? m[0] : null }"""))
    print("tail text:", (safe(pg, "document.body.innerText.slice(-300)") or "").replace("\n", " | "))