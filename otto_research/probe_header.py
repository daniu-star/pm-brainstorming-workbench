import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    info = pg.evaluate(r"""() => {
      const sect = document.querySelector('#reptile-search-result');
      const head = sect ? sect.innerText.slice(0, 400) : null;
      const h1 = document.querySelector('h1') ? document.querySelector('h1').innerText : null;
      const cnt = [...document.querySelectorAll('*')].filter(e => e.children.length===0 && /Produkte/.test(e.textContent||'')).slice(0,5).map(e=>e.textContent.trim()+' :: '+e.tagName+'.'+(e.className||''));
      return {head, h1, cnt, semanticCount: document.querySelectorAll('article[data-origin="semantic"]').length,
              total: document.querySelectorAll('article[data-qa="reptile-product-tile"]').length};
    }""")
    print(json.dumps(info, ensure_ascii=False, indent=1)[:2500])