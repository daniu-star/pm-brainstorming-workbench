import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    res = pg.evaluate(r"""() => {
      const arts = [...document.querySelectorAll('article[data-qa="reptile-product-tile"]')];
      const path = el => { const out=[]; let n=el; for(let i=0;i<8&&n;i++){ out.push(n.tagName.toLowerCase()+(n.id?'#'+n.id:'')+(n.className&&typeof n.className==='string'?'.'+n.className.split(/\s+/).filter(Boolean).slice(0,3).join('.'):'')); n=n.parentElement;} return out.reverse().join(' > '); };
      const sample = {};
      [0, 60, 70, 100, 119].forEach(i => {
        if (!arts[i]) return;
        const a = arts[i];
        sample[i] = {pos: a.getAttribute('data-list-position'), brand: (a.querySelector('.reptile-product-brand')||{}).innerText, path: path(a.parentElement)};
      });
      // group ancestors of all tiles
      const groups = {};
      arts.forEach(a => { const key = path(a.parentElement); groups[key] = (groups[key]||0)+1; });
      return {total: arts.length, sample, groups};
    }""")
    print(json.dumps(res, ensure_ascii=False, indent=1)[:3000])