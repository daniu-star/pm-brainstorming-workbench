import sys, json
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")


def safe(pg, js, d=None):
    try:
        return pg.evaluate(js)
    except Exception:
        return d


with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
    ctx = b.contexts[0]
    pg = ctx.pages[0]

    links = safe(pg, r"""() => Array.from(document.querySelectorAll('a')).map(a=>a.getAttribute('href')||'').filter(h=>/page|seite|pagination|p=/i.test(h)).slice(0,30)""", [])
    print("PAGINATION LINKS:")
    for l in links:
        print("  ", l[:160])

    btns = safe(pg, """() => Array.from(document.querySelectorAll('button,[role=button],.oc-button')).map(b=>(b.innerText||'').trim()).filter(t=>t && t.length<50)""", [])
    print("BUTTONS:", json.dumps(list(dict.fromkeys(btns))[:40], ensure_ascii=False))

    pag = safe(pg, r"""() => { const el = document.querySelector('[class*="pagination"], nav[aria-label*="Seite"], [data-qa*="pagination"]'); return el ? el.outerHTML.slice(0,1500) : null }""")
    print("PAGINATION HTML:", (pag or "")[:1200])

    # count tiles + their positions
    print("tiles:", safe(pg, """() => document.querySelectorAll('article[data-qa="reptile-product-tile"]').length"""))
    print("last tile pos:", safe(pg, """() => { const a = document.querySelectorAll('article[data-qa=\\"reptile-product-tile\\"]'); const l=a[a.length-1]; return l ? (l.getAttribute('data-list-position')+'|'+l.getAttribute('data-origin')) : null }"""))