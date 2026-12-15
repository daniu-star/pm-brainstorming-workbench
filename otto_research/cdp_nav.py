import sys, time
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
URL = "https://www.otto.de/suche/soundbar/"


def safe(pg, js, default=None):
    try:
        return pg.evaluate(js)
    except Exception:
        return default


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = [x for x in ctx.pages if x.url.startswith("http") or x.url == "about:blank"] or ctx.pages
    pg = pg[0]
    print("current url:", pg.url)
    try:
        pg.goto(URL, wait_until="domcontentloaded", timeout=90000)
    except Exception as e:
        print("goto note:", type(e).__name__, str(e)[:120])

    for i in range(20):
        pg.wait_for_timeout(1500)
        n = safe(pg, "document.documentElement.outerHTML.length", 0)
        url = safe(pg, "location.href", "")
        print(f"[{i}] len={n} url={url}")
        if n and n > 20000:
            break

    print("FINAL TITLE:", safe(pg, "document.title", ""))
    html = pg.content()
    open("otto_research/page2.html", "w", encoding="utf-8").write(html)
    txt = safe(pg, "document.body.innerText", "") or ""
    print("TEXT LEN:", len(txt))
    print("TEXT HEAD:", txt[:1200].replace("\n", " | "))
    print("ULTIMEA count:", html.lower().count("ultimea"))
    pg.screenshot(path="otto_research/shot2.png", full_page=False)