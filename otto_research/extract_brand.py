import sys, json, time, re, os
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

TILE_SEL = 'article[data-qa="reptile-product-tile"]'


def safe(pg, js, d=None):
    try:
        return pg.evaluate(js)
    except Exception:
        return d


def load_all(pg, max_rounds=40):
    """Scroll to bottom repeatedly until tile count stops growing."""
    last = -1
    stable = 0
    for i in range(max_rounds):
        n = safe(pg, f"document.querySelectorAll('{TILE_SEL}').length", 0) or 0
        total = safe(pg, """() => { const m = document.body.innerText.match(/([\\d.]+)\\s*Produkte?/); return m ? parseInt(m[1].replace(/\\./g,'')) : null }""")
        if total and n >= total:
            break
        if n == last:
            stable += 1
        else:
            stable = 0
        if stable >= 4:
            break
        last = n
        safe(pg, "window.scrollBy(0, Math.floor(window.innerHeight*0.9))")
        try:
            pg.mouse.wheel(0, 1200)
        except Exception:
            pass
        pg.wait_for_timeout(700)
    safe(pg, "window.scrollTo(0, document.body.scrollHeight)")
    pg.wait_for_timeout(1200)
    return safe(pg, f"document.querySelectorAll('{TILE_SEL}').length", 0)


EXTRACT_JS = r"""
() => {
  const out = [];
  document.querySelectorAll('article[data-qa="reptile-product-tile"]').forEach(a => {
    const ld = a.querySelector('script[type="application/ld+json"]');
    let data = null;
    if (ld) { try { data = JSON.parse(ld.textContent); } catch(e) {} }
    const q = s => { const e = a.querySelector(s); return e ? e.innerText.trim() : null; };
    const img = a.querySelector('picture img');
    out.push({
      productId: a.getAttribute('data-product-id'),
      variationId: a.getAttribute('data-variation-id'),
      articleNumber: a.getAttribute('data-article-number'),
      origin: a.getAttribute('data-origin'),
      brand_tile: q('.reptile-product-brand'),
      title_tile: q('.reptile-product-title'),
      rating_text: q('.reptile-rating'),
      price_tile: q('.reptile-pricing-item'),
      availability: (() => { const e = a.querySelector('[data-testid="AvailabilityText"]'); return e ? e.innerText.trim() : null; })(),
      sponsored: !!a.querySelector('ofc-sponsored-tag-v1'),
      image: img ? img.getAttribute('src') : null,
      ld: data
    });
  });
  return out;
}
"""


def run(url, out_json, label):
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
        ctx = b.contexts[0]
        pg = [x for x in ctx.pages if x.url.startswith("https://www.otto.de")][0]
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=90000)
        except Exception as e:
            print("goto note:", str(e)[:120])
        for _ in range(12):
            pg.wait_for_timeout(1000)
            if safe(pg, f"document.querySelectorAll('{TILE_SEL}').length", 0):
                break
        total_txt = safe(pg, """() => { const m = document.body.innerText.match(/([\\d.]+)\\s*Produkte?/); return m ? m[0] : null }""")
        n = load_all(pg)
        rows = safe(pg, EXTRACT_JS, []) or []
        # dedupe by ld url or productId
        seen, uniq = set(), []
        for r in rows:
            key = (r.get("ld") or {}).get("url") or r.get("variationId")
            if key in seen:
                continue
            seen.add(key)
            uniq.append(r)
        meta = {"label": label, "url": pg.url, "total_text": total_txt,
                "tiles_loaded": n, "rows": len(rows), "unique": len(uniq),
                "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        json.dump({"meta": meta, "items": uniq}, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps(meta, ensure_ascii=False))
        return uniq


if __name__ == "__main__":
    url = sys.argv[1]
    out = sys.argv[2]
    label = sys.argv[3] if len(sys.argv) > 3 else "brand"
    run(url, out, label)