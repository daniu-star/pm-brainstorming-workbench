import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = b.contexts[0].pages[0]
    rows = pg.evaluate(r"""() => {
      const out=[];
      document.querySelectorAll('article[data-qa="reptile-product-tile"]').forEach(a=>{
        const ld=a.querySelector('script[type="application/ld+json"]');
        let d=null; try{d=ld?JSON.parse(ld.textContent):null}catch(e){}
        out.push({pos:+(a.getAttribute('data-list-position')||0), origin:a.getAttribute('data-origin'),
                  brand:d&&d.brand?d.brand.name:null, name:d?d.name.slice(0,55):null,
                  rating: d&&d.aggregateRating?d.aggregateRating.ratingValue:null});
      });
      return out.sort((x,y)=>x.pos-y.pos);
    }""")
    import collections
    print("origin by pos range:")
    for lo, hi in [(1,10),(55,70),(80,90),(110,120)]:
        seg = [r for r in rows if lo <= r["pos"] <= hi]
        print(f"  {lo}-{hi}: ", collections.Counter(r["origin"] for r in seg))
    print()
    for r in rows:
        if 60 <= r["pos"] <= 90:
            print(f"  {r['pos']:>3} {str(r['origin'])[:10]:<10} {str(r['brand'])[:12]:<12} {r['name']}")