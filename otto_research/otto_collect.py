import sys, json, time, os
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

TILE = 'article[data-qa="reptile-product-tile"]'
LDQ = TILE + ' script[type="application/ld+json"]'


def safe(pg, js, d=None):
    try:
        return pg.evaluate(js)
    except Exception:
        return d


def goto(pg, url, tries=3):
    for t in range(tries):
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=90000)
            return True
        except Exception as e:
            print(f"   goto retry {t+1}: {str(e)[:80]}", flush=True)
            pg.wait_for_timeout(3000)
    return False


def hydrate(pg, max_steps=90, step=750):
    pg.wait_for_timeout(1200)
    pg.evaluate("window.scrollTo(0,0)")
    pg.wait_for_timeout(500)
    stable = 0
    last = -1
    for i in range(max_steps):
        pg.mouse.wheel(0, step)
        pg.wait_for_timeout(300)
        st = safe(pg, """() => ({y: Math.round(window.scrollY), h: document.body.scrollHeight,
              f: document.querySelectorAll('article[data-qa="reptile-product-tile"] script[type="application/ld+json"]').length})""", {}) or {}
        y, h, filled = st.get("y", 0), st.get("h", 0), st.get("f", 0)
        stable = stable + 1 if filled == last else 0
        last = filled
        if y + 900 >= h - 40:
            pg.wait_for_timeout(1500)
            if stable >= 1:
                break
    return safe(pg, f"document.querySelectorAll('{LDQ}').length", 0)


EXTRACT_JS = r"""
() => {
  const out = [];
  document.querySelectorAll('article[data-qa="reptile-product-tile"]').forEach(a => {
    const ld = a.querySelector('script[type="application/ld+json"]');
    let d = null; try { d = ld ? JSON.parse(ld.textContent) : null } catch(e) {}
    if (!d) return;
    const q = s => { const e = a.querySelector(s); return e ? e.innerText.trim() : null; };
    const img = a.querySelector('picture img');
    const off = Array.isArray(d.offers) ? d.offers[0] : d.offers;
    out.push({
      pos: +(a.getAttribute('data-list-position') || 0),
      productId: a.getAttribute('data-product-id'),
      variationId: a.getAttribute('data-variation-id'),
      articleNumber: a.getAttribute('data-article-number'),
      origin: a.getAttribute('data-origin'),
      brand: (d.brand && d.brand.name) || q('.reptile-product-brand'),
      name: d.name || q('.reptile-product-title'),
      url: d.url || null,
      image: (img && img.getAttribute('src')) || d.image || null,
      price: off ? off.price : null,
      currency: off ? off.priceCurrency : null,
      priceText: q('.reptile-pricing-item'),
      uvpText: (() => { const t = q('.reptile-pricing-item') || ''; const m = t.match(/UVP[^\n]*/); return m ? m[0] : null; })(),
      ratingValue: d.aggregateRating ? d.aggregateRating.ratingValue : null,
      reviewCount: d.aggregateRating ? d.aggregateRating.reviewCount : null,
      ratingText: q('.reptile-rating'),
      availability: (() => { const e = a.querySelector('[data-testid="AvailabilityText"]'); return e ? e.innerText.trim() : null; })(),
      sponsored: !!a.querySelector('ofc-sponsored-tag-v1'),
      topInfo: (() => { const e = a.querySelector('.reptile-top-info'); return e ? e.innerText.replace(/\n/g,' / ') : null; })()
    });
  });
  return out;
}
"""


def collect(pg, url):
    if url.split("?")[0] not in pg.url and url not in pg.url:
        goto(pg, url)
    else:
        goto(pg, url)
    pg.wait_for_timeout(2200)
    hydrate(pg)
    rows = safe(pg, EXTRACT_JS, []) or []
    header = safe(pg, r"""() => { const m = document.body.innerText.match(/([\d.]+)\s*Produkte?/); return m ? m[0] : null }""")
    real = [r for r in rows if r.get("origin") != "semantic"]
    seen, uniq = set(), []
    for r in real:
        k = r.get("productId") or r.get("url")
        if not k or k in seen:
            continue
        seen.add(k)
        uniq.append(r)
    uniq.sort(key=lambda r: r.get("pos") or 0)
    return {"header": header, "tiles": len(rows), "real": len(real), "unique": len(uniq)}, uniq


def main():
    url, out, label = sys.argv[1], sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else "query")
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
        pg = b.contexts[0].pages[0]
        meta, items = collect(pg, url)
        meta.update({"label": label, "url": url, "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
        json.dump({"meta": meta, "items": items}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps(meta, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()