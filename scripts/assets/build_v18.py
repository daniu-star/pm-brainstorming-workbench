# -*- coding: utf-8 -*-
"""Build the v18 (「校样纸 · 红笔」强化版) prototype HTML.

Takes the v17 sources, injects: paper texture, one ink mass per screen,
one red surface per screen, real photographs / avatars (inlined as data URI),
then writes the inlined HTML back to .ardot/html/v17/.

Usage: python scripts/assets/build_v18.py
"""
from __future__ import annotations

import base64
import io
import os
import re
import shutil

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, ".ardot", "html", "v17")
BAK = os.path.join(ROOT, ".ardot", "html", "v17src")

MEDIA = os.path.join(ROOT, "frontend", "public", "media")
AVATARS = os.path.join(ROOT, "frontend", "public", "avatars")

COMMON_CSS = """
  /* ── v18 强化：纸纹 / 墨块 / 印章 / 红面 ── */
  body{background-color:var(--paper);background-repeat:repeat;
    background-image:linear-gradient(rgba(246,243,234,.90),rgba(246,243,234,.90)),url("__TEX__");
    background-size:auto,540px auto}
  .ink{background:var(--ink);color:#F3EFE3}
  .ink .k{color:rgba(243,239,227,.5);font-size:12px;letter-spacing:.16em}
  .ink em,.ink .r{color:#EC9184;font-style:normal}
  .ink .dimt{color:rgba(243,239,227,.62)}
  .stamp{display:inline-block;border:2px solid var(--red);color:var(--red);
    padding:6px 12px;font-size:12px;letter-spacing:.22em;transform:rotate(-5deg)}
  .stamp.on-ink{border-color:#EC9184;color:#EC9184}
  .ph{position:relative;overflow:hidden;background:var(--paper-3)}
  .ph img{width:100%;height:100%;object-fit:cover;display:block;filter:grayscale(.3) contrast(1.05)}
  .ph .cap{position:absolute;left:0;right:0;bottom:0;padding:6px 8px;font-size:11px;
    color:rgba(255,255,255,.86);background:linear-gradient(transparent,rgba(23,22,20,.72))}
"""


def _data_uri(path: str, width: int, height: int | None = None, quality: int = 82) -> str:
    im = Image.open(path).convert("RGB")
    w = min(width, im.width)
    h = int(im.height * w / im.width) if not height else height
    if height:  # cover crop
        scale = max(width / im.width, height / im.height)
        im = im.resize((max(width, int(im.width * scale)), max(height, int(im.height * scale))), Image.LANCZOS)
        left = (im.width - width) // 2
        top = (im.height - height) // 2
        im = im.crop((left, top, left + width, top + height))
    else:
        im = im.resize((w, int(im.height * w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def inline(html: str) -> str:
    """Replace __IMG:name|w|h__ tokens with data URIs."""

    def repl(m: re.Match) -> str:
        name, w, h = m.group(1), int(m.group(2)), m.group(3)
        path = os.path.join(AVATARS if name in AVATAR_NAMES else MEDIA,
                            name + (".jpg" if name in AVATAR_NAMES else ".webp"))
        return _data_uri(path, w, int(h) if h else None)

    return re.sub(r"__IMG:([a-z0-9\-_]+)\|(\d+)(?:\|(\d+))?__", repl, html)


AVATAR_NAMES = {
    "ops", "designer", "art", "cto", "client_dev", "algo", "qa", "user",
    "coach", "moderator", "interviewer",
}

# ───────────────────────────── 01 落地 ─────────────────────────────
LANDING_CSS = """
  .stage h1 em{background:linear-gradient(180deg,transparent 56%,rgba(179,55,44,.17) 56%,
    rgba(179,55,44,.17) 93%,transparent 93%);padding:0 .06em}
  .evidence{display:flex;gap:14px;padding:0 40px 20px;align-items:flex-end}
  .evidence .ph{width:216px;height:134px}
  .evnote{margin-left:auto;max-width:352px;text-align:right}
  .evnote .k{font-size:12px;letter-spacing:.16em;color:var(--ink-4);margin-bottom:8px}
  .evnote p{font-size:13px;line-height:1.7;color:var(--ink-3);margin-bottom:14px}
  .runfoot.ink{border:0;padding:16px 40px}
  .runfoot.ink .l{color:rgba(243,239,227,.82)}
  .runfoot.ink .l span+span{color:#EC9184}
  .runfoot.ink .mono{color:rgba(243,239,227,.5)}
"""

LANDING_BODY_OLD = """  <div class="runfoot">
    <div class="l"><span>取自本机一次真实审计会话（4 问，v1）</span><span>未做美化</span></div>
    <div class="mono">01 / 05</div>
  </div>"""

LANDING_BODY_NEW = """  <div class="evidence">
    <div class="ph"><img src="__IMG:doc-letterpress|432|268__" alt=""><div class="cap">产品经理 · 第 2 轮 · 21:31</div></div>
    <div class="ph"><img src="__IMG:plate-paper-stack|432|268__" alt=""><div class="cap">服务端开发 · 第 3 轮 · 21:44</div></div>
    <div class="ph"><img src="__IMG:doc-paper-scan|432|268__" alt=""><div class="cap">测试组 · 第 3 轮 · 21:47</div></div>
    <div class="evnote">
      <div class="k">证 据 来 源</div>
      <p>报告里的每一句结论都能点回原话：角色、轮次、时间。没有出处的话不进结论。</p>
      <div class="stamp">校样 · 未上线</div>
    </div>
  </div>

  <div class="runfoot ink">
    <div class="l"><span>取自本机一次真实审计会话（4 问，v1）</span><span>未做美化</span></div>
    <div class="mono">01 / 05</div>
  </div>"""

# ─────────────────────────── 02 工作台 ───────────────────────────
WORKBENCH_CSS = """
  .ava{background:none;border:0;overflow:hidden;width:36px;height:36px}
  .ava img{width:100%;height:100%;object-fit:cover;filter:grayscale(.15)}
  .consensus.ink{margin:16px 0 2px;padding:18px 22px 20px;border-top:0}
  .consensus.ink h4{color:rgba(243,239,227,.5)}
  .consensus.ink li{color:#EDE7D8}
  .consensus.ink li em{color:#EC9184}
  .canvas .emptybox{position:relative;margin-top:18px;border:1px dashed var(--rule);padding:22px 16px 18px;text-align:center}
  .canvas .emptybox .stamp{margin-top:14px}
"""

WORKBENCH_BODY_OLD = """    <div class="consensus">"""
WORKBENCH_BODY_NEW = """    <div class="consensus ink">"""

WORKBENCH_EXTRA_TURNS = """      <div class="turn">
        <div class="ava"><img src="__IMG:cto|72|72__" alt=""></div>
        <div>
          <div class="who"><b>服务端开发</b><span>第 3 轮 · 21:44</span></div>
          <div class="txt">隔离可以在库层补：每张表带 <mark>tenant_id</mark>，策略挂在数据库上。上线前跑一次跨租户查询对拍，能查出来的就是真缺口。</div>
        </div>
      </div>
      <div class="turn">
        <div class="ava"><img src="__IMG:algo|72|72__" alt=""></div>
        <div>
          <div class="who"><b>算法组</b><span>第 3 轮 · 21:47</span></div>
          <div class="txt">指标口径要定死：「超支发现时点」按事件发生到财务看到的小时数算，别看报表刷新时间，那两个数差三倍。</div>
        </div>
      </div>
"""

WORKBENCH_AVATARS = [
    ('<div class="ava">产</div>', '<div class="ava"><img src="__IMG:ops|72|72__" alt=""></div>'),
    ('<div class="ava">前</div>', '<div class="ava"><img src="__IMG:designer|72|72__" alt=""></div>'),
    ('<div class="ava">测</div>', '<div class="ava"><img src="__IMG:qa|72|72__" alt=""></div>'),
    ('<span class="avs"><i></i><i></i><i></i><i></i><i></i></span>',
     '<span class="avs">'
     '<i style="background:url(__IMG:art|48|48__) center/cover"></i>'
     '<i style="background:url(__IMG:cto|48|48__) center/cover"></i>'
     '<i style="background:url(__IMG:algo|48|48__) center/cover"></i>'
     '<i style="background:url(__IMG:client_dev|48|48__) center/cover"></i>'
     '<i style="background:url(__IMG:user|48|48__) center/cover"></i></span>'),
]

# ──────────────────────────── 03 审计 ────────────────────────────
AUDIT_CSS = """
  .qmeta b{background:var(--red);color:#FBF8F0;padding:3px 9px;letter-spacing:.18em}
  .opt.picked{background:var(--ink);border-color:var(--ink)}
  .opt.picked .txt{color:#F1ECDE}
  .opt.picked .code{color:rgba(241,236,222,.56)}
  .opt.picked .dot{border-color:#EC9184;background:#EC9184;box-shadow:inset 0 0 0 3px var(--ink)}
  .opts{gap:10px}
  .qwrap{display:flex;flex-direction:column;justify-content:center;flex:1;min-height:0}
  .after{margin-top:38px;width:100%;max-width:940px;border-top:1px solid var(--rule);
    padding-top:18px;display:grid;grid-template-columns:repeat(3,1fr);gap:16px 22px}
  .after .k{grid-column:1/-1;font-size:12px;letter-spacing:.14em;color:var(--ink-4);margin-bottom:2px}
  .after .row{font-size:13px;line-height:1.6;color:var(--ink-3);display:flex;gap:9px}
  .after .row i{font-style:normal;color:var(--red);font-size:12px;padding-top:2px;flex:none}
"""

# ──────────────────────────── 04 报告 ────────────────────────────
REPORT_CSS = """
  .verdict .sheet{background:var(--ink);color:#F3EFE3;padding:30px 34px 28px;position:relative}
  .verdict .sheet .kicker{color:#EC9184;margin-bottom:14px}
  .verdict .sheet h1{color:#F6F2E6;margin-bottom:14px}
  .verdict .sheet .concl{color:rgba(243,239,227,.8)}
  .verdict .sheet .cite{color:#EC9184}
  .verdict .sheet .stamp{position:absolute;right:26px;top:26px}
  .verdict .gaps{margin-top:20px}
"""

REPORT_BODY_OLD = """      <div class="kicker">结 论</div>
      <h1 class="serif">六维里两维有证据支撑，<br>一维存在缺口，两维还没有证据。</h1>
      <p class="concl">方案在单店场景成立，但把「对账时间下降」当作主指标时，同批门店只跑通、没跑到承诺值<span class="cite">[1]</span>。技术侧真正的风险不是性能，而是隔离只在应用层<span class="cite">[2]</span>。</p>"""

REPORT_BODY_NEW = """      <div class="sheet">
        <div class="kicker">结 论</div>
        <div class="stamp on-ink">本 报 告 不 完 整</div>
        <h1 class="serif">六维里两维有证据支撑，<br>一维存在缺口，两维还没有证据。</h1>
        <p class="concl">方案在单店场景成立，但把「对账时间下降」当作主指标时，同批门店只跑通、没跑到承诺值<span class="cite">[1]</span>。技术侧真正的风险不是性能，而是隔离只在应用层<span class="cite">[2]</span>。</p>
      </div>"""

# ──────────────────────────── 05 登录 ────────────────────────────
LOGIN_CSS = """
  .center{display:grid;grid-template-columns:472px 1fr;gap:64px;align-items:center;
    padding:0 72px;flex:1;min-height:0}
  .panel{max-width:472px}
  .shot{position:relative;height:600px}
  .shot .ph{width:100%;height:100%}
  .shot .stamp{position:absolute;right:18px;top:18px;background:rgba(246,243,234,.9)}
  .shot .cap{position:absolute;left:18px;bottom:16px;font-size:12px;letter-spacing:.04em;
    color:rgba(255,255,255,.82)}
"""

LOGIN_BODY_OLD = """      <p class="footnote">我们只用邮箱做登录与报告通知，不发营销邮件。</p>
    </div>
  </div>"""

LOGIN_BODY_NEW = """      <p class="footnote">我们只用邮箱做登录与报告通知，不发营销邮件。</p>
    </div>

    <div class="shot">
      <div class="ph"><img src="__IMG:doc-reading-room|760|1200__" alt=""></div>
      <div class="stamp">未 登 录 · 只 读</div>
      <div class="cap">演示报告：六维状态、结论、三条引用 · 不需要账号</div>
    </div>
  </div>"""

SCREENS = {
    "01-landing": (LANDING_CSS, LANDING_BODY_OLD, LANDING_BODY_NEW),
    "02-workbench": (WORKBENCH_CSS, WORKBENCH_BODY_OLD, WORKBENCH_BODY_NEW),
    "03-audit": (AUDIT_CSS, None, None),
    "04-report": (REPORT_CSS, REPORT_BODY_OLD, REPORT_BODY_NEW),
    "05-login": (LOGIN_CSS, LOGIN_BODY_OLD, LOGIN_BODY_NEW),
}


def main() -> int:
    os.makedirs(BAK, exist_ok=True)
    tex = _data_uri(os.path.join(MEDIA, "tex-paper-fiber.webp"), 540)
    for slug, (css, old, new) in SCREENS.items():
        path = os.path.join(SRC, slug + ".html")
        html = io.open(path, encoding="utf-8", newline="").read()
        bak = os.path.join(BAK, slug + ".html")
        if not os.path.exists(bak):
            shutil.copyfile(path, bak)
        if "── v18 强化" not in html:
            html = html.replace("</style>", css + COMMON_CSS + "</style>", 1)
        if old and new:
            assert old in html, "markup anchor missing in " + slug
            html = html.replace(old, new, 1)
        if slug == "03-audit":
            anchor = '  <div class="footbar">'
            assert anchor in html, "footbar anchor missing"
            block = ("    <div class=\"after\">\n"
                     "      <div class=\"k\">回 答 之 后</div>\n"
                     "      <div class=\"row\"><i>01</i>写进「技术风险」这一维，并生成一条能点回原话的引用</div>\n"
                     "      <div class=\"row\"><i>02</i>缺口进入报告头部，公开链接暂不开放</div>\n"
                     "      <div class=\"row\"><i>03</i>六维都没跳过，才允许结束审计</div>\n"
                     "    </div>\n\n")
            html = html.replace(anchor, block + anchor, 1)
        if slug == "02-workbench":
            anchor = '    <div class="consensus ink">'
            assert anchor in html, "consensus anchor missing"
            html = html.replace(anchor, WORKBENCH_EXTRA_TURNS + anchor, 1)
            for a, b in WORKBENCH_AVATARS:
                assert a in html, "avatar anchor missing: " + a[:30]
                html = html.replace(a, b, 1)
        html = html.replace("__TEX__", tex)
        html = inline(html)
        io.open(path, "w", encoding="utf-8", newline="").write(html)
        print("%-14s html=%6.1f KB" % (slug, len(html.encode("utf-8")) / 1024))
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
