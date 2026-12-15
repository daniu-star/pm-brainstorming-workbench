import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")


def first_tile(pg):
    return pg.evaluate(r"""() => {
      const a = document.querySelector('article[data-qa="reptile-product-tile"]');
      if (!a) return null;
      const ld = a.querySelector('script[type="application/ld+json"]');
      let d = null; try { d = ld ? JSON.parse(ld.textContent) : null } catch(e) {}
      return d ? d.name : null;
    }""")


def count(pg):
    return pg.evaluate("""() => { const m = document.body.innerText.match(/([\\d.]+)\\s*Produkte?/); return m?m[0]:null }""")


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    cands = [
        "https://www.otto.de/suche/soundbar/?p=2",
        "https://www.otto.de/suche/soundbar/?page=2",
        "https://www.otto.de/suche/soundbar/?seite=2",
        "https://www.otto.de/suche/soundbar/2/",
    ]
    base = None
    for u in cands:
        try:
            pg.goto(u, wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(3500)
            ft = first_tile(pg)
            print(u, "->", count(pg), "| first:", (ft or "")[:60], "| finalURL:", pg.url[:80])
            if base is None:
                base = ft
        except Exception as e:
            print(u, "ERR", str(e)[:80])