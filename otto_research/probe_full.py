import sys, json, collections
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    pg.goto("https://www.otto.de/suche/soundbar/", wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(3500)
    pg.evaluate("window.scrollTo(0,0)")
    pg.wait_for_timeout(800)

    for i in range(140):
        pg.mouse.wheel(0, 700)
        pg.wait_for_timeout(300)
        st = pg.evaluate("""() => ({y: Math.round(scrollY), h: document.body.scrollHeight,
            n: document.querySelectorAll('article[data-qa="reptile-product-tile"]').length,
            f: document.querySelectorAll('article[data-qa="reptile-product-tile"] script[type="application/ld+json"]').length})""")
        if i % 20 == 0:
            print(i, st)
        if st["y"] + 900 >= st["h"] - 40:
            pg.wait_for_timeout(2000)
            break
    print("after first pass:", pg.evaluate("""() => ({h: document.body.scrollHeight,
        n: document.querySelectorAll('article[data-qa="reptile-product-tile"]').length,
        f: document.querySelectorAll('article[data-qa="reptile-product-tile"] script[type="application/ld+json"]').length})"""))

    # look for load-more controls
    print("buttons:", json.dumps(pg.evaluate("""() => [...document.querySelectorAll('button,a')].map(e=>e.innerText.trim()).filter(t=>t && t.length<45 && /weit|mehr|laden|Seite|nächste/i.test(t))"""), ensure_ascii=False))
    print("tail text:", (pg.evaluate("document.body.innerText.slice(-400)") or "").replace("\n", " | ")[:400])
    print("count:", pg.evaluate("""() => { const m = document.body.innerText.match(/([\\d.]+)\\s*Produkte?/); return m?m[0]:null }"""))