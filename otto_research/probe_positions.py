import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    rows = pg.evaluate(r"""() => {
      const out = [];
      document.querySelectorAll('article[data-qa="reptile-product-tile"]').forEach(a => {
        const ld = a.querySelector('script[type="application/ld+json"]');
        let d = null; try { d = ld ? JSON.parse(ld.textContent) : null } catch(e) {}
        out.push({pos: +(a.getAttribute('data-list-position')||0), brand: d && d.brand ? d.brand.name : null,
                  origin: a.getAttribute('data-origin'), url: d ? d.url : null,
                  localpos: a.getAttribute('data-local-list-position')});
      });
      return out;
    }""")
    rows.sort(key=lambda r: r["pos"])
    print("n:", len(rows))
    print("pos range:", rows[0]["pos"], rows[-1]["pos"])
    # find brand change point
    prev = None
    for r in rows:
        if r["brand"] != prev:
            print(f"  >>> brand change at pos {r['pos']}: {prev} -> {r['brand']} (origin={r['origin']})")
            prev = r["brand"]
    miss = [i for i in range(1, 121) if i not in {r["pos"] for r in rows}]
    print("missing positions:", miss[:30], "count", len(miss))
    dup = [p for p in {r["pos"] for r in rows} if sum(1 for r in rows if r["pos"] == p) > 1]
    print("dup positions:", dup[:20])