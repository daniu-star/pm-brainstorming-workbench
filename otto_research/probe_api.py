import sys, json, time
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

seen = []


def on_response(resp):
    try:
        url = resp.url
        ct = (resp.headers or {}).get("content-type", "")
        if "json" in ct and "otto.de" in url:
            seen.append({"url": url, "status": resp.status, "ct": ct})
    except Exception:
        pass


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = ctx.pages[0]
    pg.on("response", on_response)
    pg.goto("https://www.otto.de/suche/soundbar/?marke=ultimea", wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(3000)
    for i in range(8):
        pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        pg.wait_for_timeout(1500)
        n = pg.evaluate("document.querySelectorAll('article[data-qa=\\\"reptile-product-tile\\\"]').length")
        print(f"[{i}] tiles={n}")
    print("\n=== JSON RESPONSES ===")
    for s in seen:
        print(f"{s['status']} {s['url'][:170]}")
    json.dump(seen, open("otto_research/json_calls.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)