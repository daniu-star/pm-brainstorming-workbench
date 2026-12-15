import sys, json, time, re
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

URL = "https://www.otto.de/suche/soundbar/"

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
    ctx = b.new_context(
        locale="de-DE",
        timezone_id="Europe/Berlin",
        viewport={"width": 1440, "height": 2400},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    )
    pg = ctx.new_page()
    try:
        resp = pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
        print("STATUS:", resp.status if resp else None)
        print("FINAL URL:", pg.url)
        pg.wait_for_timeout(4000)
        print("TITLE:", pg.title())
    except Exception as e:
        print("NAV ERR", type(e).__name__, e)

    html = pg.content()
    open("otto_research/page_raw.html", "w", encoding="utf-8").write(html)
    print("HTML LEN:", len(html))
    print("BODY TEXT HEAD:", pg.inner_text("body")[:1200].replace("\n", " | "))
    pg.screenshot(path="otto_research/shot_recon.png", full_page=False)

    # quick probes
    probes = {
        "ultimea_occurrences": html.lower().count("ultimea"),
        "has_dataprod": html.count("data-product-id"),
        "has_findProduct": html.count("findProduct") ,
        "jsonld": html.count("application/ld+json"),
    }
    print("PROBES:", json.dumps(probes, ensure_ascii=False))
    b.close()