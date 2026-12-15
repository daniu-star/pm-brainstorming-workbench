import sys, json, re
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = [x for x in ctx.pages if x.url.startswith("https://www.otto.de")][0]

    # 1. brand facets
    facets = pg.evaluate("""() => {
      const out = [];
      document.querySelectorAll('input[name="marke"]').forEach(i => {
        let label = '';
        const lab = i.closest('label') || i.parentElement;
        if (lab) label = lab.innerText.trim().replace(/\\s+/g,' ');
        out.push({value: i.value, label, count: i.dataset.count || null});
      });
      return out;
    }""")
    print("BRAND FACETS:", len(facets))
    for f in facets[:60]:
        print("  ", f)

    # 2. first article html
    art = pg.evaluate("""() => {
      const a = document.querySelector('article');
      return a ? a.outerHTML : null;
    }""")
    open("otto_research/article_sample.html", "w", encoding="utf-8").write(art or "")
    print("ARTICLE SAMPLE LEN:", len(art or ""))

    # 3. how does filter apply - look for form actions / links with marke
    forms = pg.evaluate("""() => Array.from(document.forms).map(f => ({action: f.action, method: f.method, cls: f.className})).slice(0,5)""")
    print("FORMS:", json.dumps(forms, ensure_ascii=False)[:600])

    # 4. total count text
    print("RESULT COUNT:", pg.evaluate("""() => { const el = document.querySelector('[data-testid*="result"], .searchResultHeader, header h1'); return el ? el.innerText.slice(0,200) : null }"""))
    print("URL:", pg.url)