import sys, json, collections
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    stats = pg.evaluate(r"""() => {
      const arts = [...document.querySelectorAll('article[data-qa="reptile-product-tile"]')];
      const ld = arts.filter(a => a.querySelector('script[type="application/ld+json"]')).length;
      const brands = {};
      arts.forEach(a => { const e = a.querySelector('.reptile-product-brand'); const b = e ? e.innerText.trim() : '(empty)'; brands[b]=(brands[b]||0)+1; });
      const ids = new Set(arts.map(a=>a.getAttribute('data-product-id')));
      const positions = arts.map(a=>+a.getAttribute('data-list-position')).filter(Boolean);
      return {n: arts.length, withLd: ld, brands, uniqueIds: ids.size,
              maxPos: Math.max(...positions, 0), minPos: Math.min(...positions, 9999),
              countText: (document.body.innerText.match(/([\d.]+)\s*Produkte?/)||[null])[0],
              scrollH: document.body.scrollHeight, winH: window.innerHeight, y: window.scrollY};
    }""")
    print(json.dumps(stats, ensure_ascii=False, indent=1)[:1500])