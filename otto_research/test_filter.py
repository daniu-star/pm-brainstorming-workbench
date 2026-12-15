import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

def safe(pg, js, d=None):
    try:
        return pg.evaluate(js)
    except Exception:
        return d

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = [x for x in ctx.pages if x.url.startswith("https://www.otto.de")][0]

    for url in ["https://www.otto.de/suche/soundbar/?marke=ultimea"]:
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print("goto note", str(e)[:100])
        for i in range(10):
            pg.wait_for_timeout(1200)
            n = safe(pg, "document.querySelectorAll('article[data-qa=\"reptile-product-tile\"]').length", 0)
            if n:
                break
        print("URL:", pg.url)
        print("TILES:", safe(pg, "document.querySelectorAll('article').length", 0))
        print("H1/COUNT:", safe(pg, """() => {
            const t = document.body.innerText;
            const m = t.match(/([\\d.,]+)\\s*Produkte?/);
            return m ? m[0] : null; }"""))
        brands = safe(pg, """() => {
            const s = new Set();
            document.querySelectorAll('article .reptile-product-brand').forEach(e=>s.add(e.innerText.trim()));
            return [...s]; }""", [])
        print("BRANDS ON PAGE:", brands)