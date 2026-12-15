import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    pg.goto("https://www.otto.de/suche/soundbar/", wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(4000)
    data = pg.evaluate(r"""() => {
      const out = [];
      document.querySelectorAll('input[name="marke"]').forEach(i => {
        const wrap = i.closest('li, div.hc_facetValue, label') || i.parentElement;
        let cnt = null, lab = null;
        const c = wrap.querySelector('[data-count]');
        if (c) cnt = c.getAttribute('data-count');
        const t = wrap.querySelector('.hc_label__title, .hc_label');
        if (t) lab = t.innerText.replace(/\s+/g,' ').trim();
        out.push({value: i.value, label: lab, count: cnt});
      });
      return out;
    }""")
    print("facets:", len(data))
    for d in data[:20]:
        print(" ", d)
    json.dump(data, open("otto_research/brand_facets.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    tot = sum(int(d["count"]) for d in data if d["count"])
    print("sum of counts:", tot)