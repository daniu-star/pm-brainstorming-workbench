import sys, json, time
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    # reset to top
    pg.evaluate("window.scrollTo(0,0)")
    pg.wait_for_timeout(1200)

    def stats():
        return pg.evaluate(r"""() => {
          const arts = [...document.querySelectorAll('article[data-qa="reptile-product-tile"]')];
          const filled = arts.filter(a => a.querySelector('script[type="application/ld+json"]'));
          return {slots: arts.length, filled: filled.length, y: Math.round(window.scrollY), h: document.body.scrollHeight};
        }""")

    print("start", stats())
    y = 0
    for i in range(120):
        pg.mouse.wheel(0, 700)
        pg.wait_for_timeout(400)
        y += 700
        if i % 5 == 0:
            print(i, stats())
        s = stats()
        if s["y"] + 900 >= s["h"] - 50:
            pg.wait_for_timeout(2500)
            print("bottom", stats())
            break
    print("final", stats())