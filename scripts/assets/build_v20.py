# -*- coding: utf-8 -*-
"""v20「暗室 · 亮窗」五屏生成器。

方向：界面上没有「卡片」，只有几片半透明磨砂片叠在一盏背光灯前。
每往下一层，光暗一档、色温降一度、颗粒粗一分。

硬规则（来自 reviews-v6）：
  · 一屏只允许 1 个通透层（blur 16–24px）+ ≤2 个磨砂层（blur 6–10px），中间隔实色
  · 亮边只出现在光来的那一侧（左上来光 → 左上 .34 / 右下 .07）
  · 每屏必须有 L>250 的高光与 L60–200 的中间调（v18 中间调只有 2–5%）
  · 字号 6 档：12 / 13 / 15 / 21 / 34 / 52
"""
import base64
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, ".ardot", "html", "v20")
PLATES = os.path.join(ROOT, ".ardot", "assets", "v19", "plates.json")

P = json.load(io.open(PLATES, encoding="utf-8"))


def plate(name):
    return "data:image/jpeg;base64," + P[name]["b64"]


def tex():
    return "data:image/png;base64," + P["_tex"]


def noise():
    return "data:image/png;base64," + P["_noise"]


# ── 共享材质层 ────────────────────────────────────────────────
BASE = """
:root{
  --ink:#0B0E12; --ink-2:#141A20; --paper:#F4F1EA;
  --t1:#FBF9F3; --t2:rgba(250,247,240,.90); --t3:rgba(243,239,231,.70);
  --red:#C0453A; --red-lit:#E2635A; --warm:#F0B173; --cool:#7FB3C9;
  --r-s:8px; --r-m:14px; --r-l:22px;
}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1440px;height:900px;overflow:hidden;
  font-family:"Helvetica Neue",Helvetica,Arial,"Noto Sans SC",sans-serif;
  color:var(--t1);-webkit-font-smoothing:antialiased}
.serif{font-family:"Songti SC","SimSun","Noto Serif SC",serif}
.mono{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}

/* 底：摄影，但整体压成暗室，只留色温不抢光 */
.plate{position:absolute;inset:0;background-size:cover;background-position:center;
  filter:saturate(1.26) contrast(1.14) brightness(.74)}
.plate::after{content:"";position:absolute;inset:0;
  background:
    radial-gradient(1200px 760px at 14% -10%, rgba(240,177,115,.14), transparent 62%),
    radial-gradient(980px 620px at 92% 112%, rgba(127,179,201,.12), transparent 64%),
    linear-gradient(96deg, rgba(4,6,9,.95) 0%, rgba(4,6,9,.86) 24%, rgba(5,7,10,.48) 42%,
      rgba(5,7,10,.06) 58%, transparent 70%),
    linear-gradient(180deg, rgba(3,5,8,.92) 0%, rgba(3,5,8,.74) 8%, rgba(4,6,9,.34) 15%, transparent 26%),
    linear-gradient(0deg, rgba(3,5,8,.86) 0%, rgba(3,5,8,.52) 14%, transparent 34%)}
/* 高光：一道斜向光带，保证 L>250 的像素存在 */
/* 窗：一块有边界的亮窗，玻璃压在窗上才读得出「透」 */
.window{position:absolute;overflow:hidden;border-radius:2px;
  --wx:72%; --wy:30%; --ww:520px; --wh:640px;
  left:var(--wx); top:var(--wy); width:var(--ww); height:var(--wh);
  background:
    radial-gradient(120% 92% at 30% 22%, #FFFFFF 0%, #FFFCF2 18%, #FFF1D4 40%, #FFDDA6 62%, #F0AE74 82%, #C97A50 100%);
  box-shadow:
    0 0 0 1px rgba(255,246,230,.30),
    0 0 120px 40px rgba(255,226,182,.20),
    0 0 320px 120px rgba(255,196,138,.12);
  filter:saturate(1.06)}
.window::after{content:"";position:absolute;inset:0;
  background:
    linear-gradient(90deg, transparent 0 48.4%, rgba(30,20,12,.55) 48.4% 51.6%, transparent 51.6% 100%),
    linear-gradient(180deg, transparent 0 33.2%, rgba(30,20,12,.42) 33.2% 35.8%, transparent 35.8% 66.4%, rgba(30,20,12,.42) 66.4% 68.6%, transparent 68.6% 100%);
  mix-blend-mode:multiply;opacity:.55}
/* 灯：每屏主光位不同，靠 --lx/--ly 指定；灯斑落在玻璃后面才有透光 */
.lightbar{position:absolute;bottom:0;top:0;pointer-events:none;transform-origin:center;
  --x:1300px;--w:74px;--rot:0deg;
  left:calc(var(--x) - var(--w)/2);width:var(--w);transform:rotate(var(--rot));
  background:linear-gradient(90deg,
    rgba(255,236,200,0) 0%, rgba(255,238,204,.18) 8%, rgba(255,242,212,.52) 18%,
    rgba(255,252,240,.94) 42%, rgba(255,246,220,.72) 62%, rgba(255,234,196,.26) 80%,
    rgba(255,230,190,.06) 92%, rgba(255,230,190,0) 100%);
  filter:blur(5px)}
.lightbar::after{content:"";position:absolute;left:-140px;top:0;width:420px;height:900px;
  background:radial-gradient(60% 44% at 50% 46%, rgba(255,232,192,.30), transparent 72%);filter:blur(40px)}
.shaft{position:absolute;inset:0;pointer-events:none;mix-blend-mode:screen;
  --lx:70%; --ly:30%; --lr:620px;
  background:
    radial-gradient(var(--lr) calc(var(--lr) * .72) at var(--lx) var(--ly),
      rgba(255,252,242,.55) 0%, rgba(255,248,232,.42) 18%,
      rgba(255,247,232,.78) 32%, rgba(255,240,215,.38) 52%,
      rgba(255,236,206,.12) 70%, transparent 86%),
    radial-gradient(760px 540px at calc(var(--lx) + 26%) 108%, rgba(196,226,242,.20), transparent 72%),
    linear-gradient(107deg,transparent 22%,rgba(255,248,236,.08) 36%,
      rgba(255,250,240,.16) 45%,rgba(255,248,236,.04) 54%,transparent 66%)}
/* 纸纹：压在所有层之上，统一材质 */
.grain{position:absolute;inset:0;pointer-events:none;opacity:.13;mix-blend-mode:soft-light;
  background-image:url("__TEX__");background-size:420px auto}

/* 通透层：大 blur、低填充、强亮边 */
.glass{position:relative;border-radius:var(--r-l);isolation:isolate;overflow:hidden;
  background:rgba(240,238,232,.06);
  backdrop-filter:blur(7px) saturate(1.24) contrast(1.06) brightness(1.10);
  -webkit-backdrop-filter:blur(7px) saturate(1.24) contrast(1.06) brightness(1.10);
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,.34), inset 1px 0 0 rgba(255,255,255,.16),
    inset -1px -1px 0 rgba(255,244,226,.14),
    inset 0 0 0 1px rgba(255,250,240,.12),
    inset 0 0 60px 0 rgba(3,5,8,.10),
    inset 0 -46px 70px -40px rgba(3,5,8,.62),
    0 54px 120px -30px rgba(3,5,8,.86),
    0 2px 12px rgba(3,5,8,.30)}
.glass::before{content:"";position:absolute;inset:-3%;border-radius:inherit;z-index:-1;pointer-events:none;filter:blur(8px) saturate(1.36) brightness(1.12) contrast(1.05);transform:scale(1.10);
  background:
    radial-gradient(110% 92% at 16% 0%, rgba(255,246,226,.20), rgba(255,232,196,.06) 46%, transparent 76%),
    radial-gradient(150% 110% at 50% 128%, rgba(3,5,8,.34), transparent 60%),
    linear-gradient(178deg, rgba(7,10,14,.03) 0%, rgba(6,9,13,.06) 38%, rgba(5,8,12,.12) 74%, rgba(4,7,10,.20) 100%),
    var(--plate) center/cover fixed no-repeat}
.glass::after{content:"";position:absolute;inset:0;border-radius:inherit;z-index:1;pointer-events:none;
  opacity:1;
  background:
    repeating-linear-gradient(180deg, rgba(255,255,255,.016) 0 1px, rgba(255,255,255,0) 1px 7px),
    linear-gradient(104deg, transparent 30%, rgba(255,255,255,.07) 46%, transparent 64%),
    linear-gradient(180deg, rgba(6,9,13,.05) 0%, rgba(6,9,13,.09) 26%, rgba(6,9,13,.16) 58%, rgba(6,9,13,.28) 100%)}
.g-art{position:absolute;left:0;right:0;top:0;height:150px;overflow:hidden;border-radius:var(--r-l) var(--r-l) 0 0;
  -webkit-mask-image:linear-gradient(180deg,#000 0%,#000 62%,transparent 100%);
  mask-image:linear-gradient(180deg,#000 0%,#000 62%,transparent 100%)}
.g-art>i{position:absolute;inset:-6%;background:var(--plate) center/cover fixed no-repeat;
  filter:blur(3.5px) saturate(1.40) brightness(1.18) contrast(1.06);transform:scale(1.06)}
.g-art>u{position:absolute;inset:0;mix-blend-mode:screen;opacity:.5;
  background:repeating-linear-gradient(180deg, rgba(255,255,255,.05) 0 1px, rgba(255,255,255,0) 1px 6px)}
/* 磨砂层：小 blur、高频颗粒、弱亮边 */
.glass-read{background:rgba(7,10,14,.40)}
.glass-read .xs,.glass-read .mono{color:rgba(243,239,231,.80)}
.glass-read::before{background:
    radial-gradient(110% 92% at 16% 0%, rgba(255,246,226,.10), transparent 70%),
    linear-gradient(180deg, rgba(6,9,13,.24) 0%, rgba(6,9,13,.16) 40%, rgba(5,8,12,.30) 100%),
    var(--plate) center/cover fixed no-repeat !important;filter:blur(8px) saturate(1.22) brightness(.94) !important;transform:scale(1.06) !important}
.frost{position:relative;border-radius:var(--r-m);
  background:rgba(9,13,18,.30);
  backdrop-filter:blur(9px) saturate(1.02);
  -webkit-backdrop-filter:blur(9px) saturate(1.02);
  box-shadow:
    inset 1px 1px 0 rgba(255,255,255,.16),
    inset -1px -1px 0 rgba(255,255,255,.04),
    0 18px 44px -14px rgba(4,6,9,.52)}
.frost::after{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;
  background-image:url("__NOISE__");background-size:128px 128px;
  opacity:.13;mix-blend-mode:soft-light}
/* 实色：隔开两层玻璃，避免糊成灰 */
.solid{background:rgba(11,14,18,.90);border-radius:var(--r-m)}

.eyebrow{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--t3)}
.h1{font-size:52px;line-height:1.14;letter-spacing:-.012em;font-weight:600}
.h2{font-size:34px;line-height:1.24;letter-spacing:-.008em;font-weight:600}
.h3{font-size:21px;line-height:1.42;font-weight:600}
.b{font-size:15px;line-height:1.76;color:var(--t2)}
.s{font-size:13px;line-height:1.62;color:var(--t2)}
.xs{font-size:12px;line-height:1.55;color:var(--t3)}
.scrim{position:relative}
.scrim::before{content:"";position:absolute;inset:-18px -22px;pointer-events:none;z-index:-1;
  background:radial-gradient(112% 96% at 18% 30%, rgba(4,7,10,.62) 0%, rgba(4,7,10,.44) 46%, rgba(4,7,10,.10) 78%, transparent 92%)}
.rule{height:1px;background:linear-gradient(90deg,rgba(247,245,240,.20),rgba(247,245,240,.05))}
.red{color:var(--red-lit)}
.amber{color:var(--warm)}
"""


def page(title, body, extra=""):
    import re as _re
    _m = _re.search(r"url\('([^']+)'\)", body)
    _root = (":root{--plate:url('%s')}" % _m.group(1)) if _m else ""
    return """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>%s</title><style>%s%s%s</style></head><body>%s</body></html>""" % (
        title, BASE.replace("__TEX__", tex()).replace("__NOISE__", noise()), _root, extra, body)


# ── 01 落地 ───────────────────────────────────────────────────
def landing():
    body = """
<div class="plate" style="background-image:url('__PLATE__')"></div>
<div class="lightbar" style="--x:1374px;--w:96px;--rot:-9deg"></div>
<div class="shaft" style="--lx:76%;--ly:43%;--lr:640px"></div>
<div class="grain"></div>
<div style="position:absolute;right:0;bottom:0;width:420px;height:250px;overflow:hidden;
  -webkit-mask-image:linear-gradient(200deg,transparent 0%,#000 62%);mask-image:linear-gradient(200deg,transparent 0%,#000 62%)">
  <div style="position:absolute;inset:-8%;background:url('__PLATE__') center 78%/cover;filter:saturate(1.18) contrast(1.22) brightness(.92)"></div>
</div>

<div style="position:absolute;left:96px;top:72px;right:96px;display:flex;align-items:center;gap:20px">
  <span class="mono xs" style="letter-spacing:.18em">PM BRAINSTORM</span>
  <span class="rule" style="width:56px"></span>
  <span class="xs">叠片 · 透光</span>
  <span style="flex:1"></span>
  <span class="s" style="color:var(--t2)">产品全景</span>
  <span class="s" style="color:var(--t3);margin-left:28px">登录</span>
</div>

<div style="position:absolute;left:96px;top:196px;width:600px">
  <div class="eyebrow" style="color:var(--warm)">08 席位 · 六维审计 · 可回原话</div>
  <h1 class="h1 serif" style="margin-top:26px">写代码之前，<br>先把它审一遍。</h1>
  <p class="b" style="margin-top:26px;width:520px;color:rgba(247,245,240,.80)">
    八位角色就一个产品问题连续争三轮，面试官再把讨论压成六个维度的结论。
    每一句结论都能点回它出自哪一轮、谁说的、什么时间。
  </p>
  <div style="margin-top:44px;display:flex;align-items:center;gap:22px">
    <div class="glass" style="height:56px;padding:0 26px;display:flex;align-items:center;gap:12px">
      <span class="s" style="color:var(--t2)">写下你要决定的事</span>
      <span class="mono xs" style="color:var(--t3)">↓</span>
    </div>
    <span class="xs" style="width:210px;line-height:1.5">不登录也能先看一场演示。演示只读，不写入任何会话。</span>
  </div>
</div>

<!-- 通透层：一块大玻璃，压在照片最亮的地方，能看见背后的树与光 -->
<div class="glass" style="position:absolute;right:88px;top:150px;width:520px;height:474px;padding:34px 34px 30px">
  <div style="display:flex;align-items:baseline;gap:12px">
    <span class="mono xs" style="color:var(--warm)">01</span>
    <span class="s" style="color:var(--t1);font-weight:600">这一轮在争什么</span>
    <span style="flex:1"></span>
    <span class="xs">第 2 轮 · 21:40</span>
  </div>
  <div class="rule" style="margin:20px 0 22px"></div>
  <h2 class="h3 serif" style="font-size:24px;line-height:1.46;letter-spacing:0">
    「边界要收到谁在什么时刻发现超支，<br>其余都是下游。」
  </h2>
  <div style="margin-top:20px;display:flex;align-items:center;gap:10px">
    <div style="width:34px;height:34px;border-radius:50%;overflow:hidden;
      box-shadow:0 0 0 1px rgba(255,255,255,.28)">
      <img src="@AVATAR@" style="width:100%;height:100%;object-fit:cover">
    </div>
    <div>
      <div class="s" style="color:var(--t1)">产品经理</div>
      <div class="xs">第 2 轮 · 21:40:12</div>
    </div>
  </div>
  <div class="rule" style="margin:22px 0 18px"></div>
  <div style="display:flex;gap:26px">
    <div><div class="h3 serif" style="font-size:24px">3</div><div class="xs">轮讨论</div></div>
    <div><div class="h3 serif" style="font-size:24px">27</div><div class="xs">条发言</div></div>
    <div><div class="h3 serif" style="font-size:24px">6</div><div class="xs">维结论</div></div>
    <div><div class="h3 serif" style="font-size:24px;color:var(--red)">2</div><div class="xs">维有证据</div></div>
  </div>
  <div class="rule" style="margin:20px 0 16px"></div>
  <div class="xs" style="letter-spacing:.14em">下一轮要收的口径</div>
  <div style="margin-top:12px;display:flex;flex-direction:column;gap:10px">
    <div style="display:flex;gap:12px;align-items:baseline">
      <span class="mono xs" style="color:var(--warm)">01</span>
      <span class="s" style="color:var(--t2)">超支发现的时刻，从月末提前到当天</span>
    </div>
    <div style="display:flex;gap:12px;align-items:baseline">
      <span class="mono xs" style="color:var(--warm)">02</span>
      <span class="s" style="color:var(--t2)">多租户隔离落到数据库约束，而不是应用层</span>
    </div>
  </div>
</div>

<!-- 磨砂层：小标签，贴在玻璃下方，颗粒可见 -->
<div class="frost" style="position:absolute;right:88px;top:648px;width:520px;height:92px;
  padding:20px 24px;display:flex;align-items:center;gap:18px">
  <div style="width:2px;height:44px;background:var(--red-lit)"></div>
  <div>
    <div class="s" style="color:var(--t1)">公开链接要六维全部讨论过才可生成</div>
    <div class="xs" style="margin-top:5px">「未讨论」不计入结论，也不阻断导出</div>
  </div>
</div>

<div style="position:absolute;left:96px;bottom:64px;right:96px;display:flex;align-items:flex-end;gap:64px">
  <div style="display:flex;gap:44px">
    <div><div class="xs" style="color:var(--warm)">01</div><div class="s" style="margin-top:6px">澄清</div></div>
    <div><div class="xs">02</div><div class="s" style="margin-top:6px;color:var(--t3)">提问</div></div>
    <div><div class="xs">03</div><div class="s" style="margin-top:6px;color:var(--t3)">推演</div></div>
    <div><div class="xs">04</div><div class="s" style="margin-top:6px;color:var(--t3)">审计</div></div>
    <div><div class="xs">05</div><div class="s" style="margin-top:6px;color:var(--t3)">闭环</div></div>
  </div>
  <span style="flex:1"></span>
  <span class="xs" style="max-width:280px;line-height:1.5">取自本机一次真实审计会话（4 问，v1），未做美化</span>
</div>
"""
    return page("01 落地", body.replace("__PLATE__", plate("workbench")))


# ── 02 工作台 ─────────────────────────────────────────────────
def workbench():
    turns = [
        ("产品经理", "21:42", "先把边界收到「谁、在什么时刻发现超支」，其余都是下游。", "ops", True),
        ("前端设计师", "21:43", "同意的部分只有一条：费用占用的可见性必须在当月内解决，不能等到月末。", "designer", False),
        ("美术组", "21:44", "要一张能一眼看懂的图：额度占了多少、还剩多少、什么时候会穿。", "art", False),
        ("服务端开发", "21:44", "库层需要每个表带 tenant_id，并加数据库级约束。现在隔离靠应用层过滤，这是缺口。", "cto", False),
        ("算法组", "21:47", "指标口径要钉死在「超支的发现时刻」，不是「报表刷新时间」。", "algo", False),
    ]
    rows = []
    for name, t, txt, av, first in turns:
        rows.append("""
  <div style="display:flex;gap:14px;padding:22px 0">
    <div style="width:38px;height:38px;border-radius:50%;overflow:hidden;flex:none;
      box-shadow:0 0 0 1px rgba(255,255,255,.26)">
      <img src="@AVATAR@" style="width:100%;height:100%;object-fit:cover">
    </div>
    <div style="flex:1">
      <div style="display:flex;align-items:baseline;gap:10px">
        <span class="s" style="color:var(--t1);font-weight:600">__NAME__</span>
        <span class="xs">第 3 轮 · __T__</span>
      </div>
      <p class="b" style="margin-top:8px;color:__TXTCOL__">__TXT__</p>
    </div>
  </div>""".replace("@AVATAR@", AVSRC.get(av, "")).replace("__NAME__", name).replace("__T__", t)
        .replace("__TXTCOL__", "rgba(247,245,240,.94)" if first else "rgba(247,245,240,.72)")
        .replace("__TXT__", txt))

    body = """
<div class="plate" style="background-image:url('__PLATE__')"></div>
<div class="lightbar" style="--x:608px;--w:70px"></div>
<div class="shaft" style="--lx:46%;--ly:52%;--lr:720px"></div>
<div class="grain"></div>

<div style="position:absolute;left:56px;top:44px;display:flex;align-items:center;gap:18px">
  <span class="mono xs" style="letter-spacing:.18em">PM BRAINSTORM</span>
  <span class="rule" style="width:36px"></span>
  <span class="xs">会话 5b10a7ae · v2</span>
</div>
<div style="position:absolute;right:56px;top:38px;display:flex;align-items:center;gap:26px">
  <span class="s" style="color:var(--warm)">讨论</span>
  <span class="s" style="color:var(--t3)">审计</span>
  <span class="s" style="color:var(--t3)">报告</span>
  <span class="s" style="color:var(--t3)">闭环</span>
</div>

<!-- 左：磨砂层 244px -->
<div class="frost" style="position:absolute;left:56px;top:120px;width:244px;height:704px;padding:24px 20px">
  <div class="xs" style="color:var(--warm)">简报</div>
  <div style="display:flex;align-items:baseline;gap:8px;margin-top:10px">
    <span class="h3 serif" style="font-size:24px">3/4</span>
    <span class="xs">必填 · 缺 1 项</span>
  </div>
  <div class="rule" style="margin:18px 0"></div>
  <div style="display:flex;flex-direction:column;gap:16px">
    <div><div class="xs">目标用户</div><div class="s" style="margin-top:4px;color:var(--t1)">中小企业的财务负责人</div></div>
    <div><div class="xs">使用场景</div><div class="s" style="margin-top:4px;color:var(--t1)">月度预算审批与额度核对</div></div>
    <div><div class="xs">核心问题</div><div class="s" style="margin-top:4px;color:var(--t1)">额度占用不可见，月末才发现超支</div></div>
    <div><div class="xs" style="color:var(--red-lit)">成功标准</div><div class="s" style="margin-top:4px;color:var(--t3)">还缺这一项</div></div>
  </div>
  <div class="rule" style="margin:20px 0 18px"></div>
  <div class="solid" style="height:44px;display:flex;align-items:center;justify-content:center">
    <span class="s" style="color:var(--t1)">编辑简报</span>
  </div>
</div>

<!-- 中：通透层 660px，压在照片最亮的树影上 -->
<div class="glass" style="position:absolute;left:328px;top:120px;width:660px;height:704px;padding:30px 34px;overflow:hidden">
  <div style="display:flex;align-items:baseline;gap:12px">
    <span class="mono xs" style="color:var(--warm)">03</span>
    <span class="h3 serif" style="font-size:24px">第 3 轮</span>
    <span style="flex:1"></span>
    <span class="xs">8 位中 5 位已发言</span>
  </div>
  <div class="rule" style="margin:16px 0 4px"></div>
__ROWS__
  <!-- 墨块：本轮共识 -->
  <div class="solid" style="margin-top:18px;padding:24px 26px">
    <div class="xs" style="color:var(--warm)">本轮共识 · 3 条</div>
    <div class="s" style="margin-top:12px;color:rgba(247,245,240,.92)">01　边界收到「谁、在什么时刻发现超支」</div>
    <div class="s" style="margin-top:8px;color:rgba(247,245,240,.92)">02　指标钉死在「超支的发现时刻」</div>
    <div class="s" style="margin-top:8px;color:rgba(247,245,240,.92)">03　服务端补 tenant_id 数据库级约束</div>
  </div>
</div>

<!-- 右：磨砂层 296px，六维进度 -->
<div class="frost" style="position:absolute;left:1012px;top:120px;width:372px;height:704px;padding:26px 26px">
  <div class="xs" style="color:var(--warm)">六维</div>
  <div style="display:flex;align-items:baseline;gap:8px;margin-top:10px">
    <span class="h3 serif" style="font-size:34px">2</span>
    <span class="xs">/ 6 已讨论</span>
  </div>
  <div class="rule" style="margin:20px 0"></div>
  <div style="display:flex;flex-direction:column;gap:18px">
    <div><div style="display:flex;justify-content:space-between"><span class="s">问题有效性</span><span class="xs amber">已支撑</span></div><div style="height:2px;background:rgba(240,177,115,.5);margin-top:8px"></div></div>
    <div><div style="display:flex;justify-content:space-between"><span class="s">方案有效性</span><span class="xs amber">已支撑</span></div><div style="height:2px;background:rgba(240,177,115,.5);margin-top:8px"></div></div>
    <div><div style="display:flex;justify-content:space-between"><span class="s">技术风险</span><span class="xs red">存在缺口</span></div><div style="height:2px;background:rgba(226,99,90,.6);margin-top:8px"></div></div>
    <div><div style="display:flex;justify-content:space-between"><span class="s" style="color:var(--t3)">商业可行性</span><span class="xs">待补</span></div><div style="height:1px;background:rgba(247,245,240,.14);margin-top:8px"></div></div>
    <div><div style="display:flex;justify-content:space-between"><span class="s" style="color:var(--t3)">用户采用</span><span class="xs">待补</span></div><div style="height:1px;background:rgba(247,245,240,.14);margin-top:8px"></div></div>
    <div><div style="display:flex;justify-content:space-between"><span class="s" style="color:var(--t3)">执行风险</span><span class="xs">未讨论</span></div><div style="height:1px;background:rgba(247,245,240,.14);margin-top:8px"></div></div>
  </div>
  <div class="rule" style="margin:22px 0 18px"></div>
  <div class="xs" style="line-height:1.6">六维都没跳过，才允许结束审计。<br>缺的那一维会进报告头部。</div>
</div>
""".replace("__PLATE__", plate("workbench")).replace("__ROWS__", "".join(rows))
    return page("02 工作台", body)


# ── 03 审计 ───────────────────────────────────────────────────
def audit():
    body = """
<div class="plate" style="background-image:url('__PLATE__')"></div>
<div class="lightbar" style="--x:300px;--w:66px"></div>
<div class="shaft" style="--lx:35%;--ly:49%;--lr:660px"></div>
<div class="grain"></div>

<div style="position:absolute;left:80px;top:52px;right:80px;display:flex;align-items:center;gap:18px">
  <span class="mono xs" style="letter-spacing:.18em">PM BRAINSTORM</span>
  <span class="rule" style="width:36px"></span>
  <span class="xs">审计 · 03/06</span>
  <span style="flex:1"></span>
  <span class="xs" style="color:var(--warm)">已答 3/6</span>
  <span class="xs" style="margin-left:26px;color:var(--t3)">六维 3/6</span>
</div>

<!-- 通透层：题干在一整块玻璃上，背后是林间光 -->
<div class="glass glass-read" style="position:absolute;left:80px;top:132px;width:852px;height:610px;
  padding:52px 56px;display:flex;flex-direction:column">
  <div style="display:flex;align-items:baseline;gap:14px">
    <span class="mono xs" style="color:var(--red-lit)">维 03</span>
    <span class="xs">技术风险 · 第 3 问</span>
  </div>
  <h2 class="serif" style="font-size:34px;line-height:1.5;margin-top:26px;letter-spacing:0;
    color:rgba(247,245,240,.96)">「多租户隔离只做了应用层，<br>数据库层没有任何约束」——<br>这个缺口靠什么堵住？</h2>
  <p class="s" style="margin-top:24px;width:600px;color:var(--t3)">
    回答只写一句。写不出「怎么堵」，就选「这个缺口我认下」，它会进报告头部。
  </p>
  <div style="flex:1"></div>
  <!-- 选项：选中项是墨块，其余是细线 -->
  <div style="display:flex;flex-direction:column;gap:10px">
    <div class="solid" style="height:58px;display:flex;align-items:center;gap:16px;padding:0 22px;
      box-shadow:inset 0 0 0 1px rgba(240,177,115,.30)">
      <span class="mono xs" style="color:var(--warm)">B</span>
      <span class="s" style="color:var(--t1)">已经在做，只是没写进设计文档</span>
      <span style="flex:1"></span>
      <span class="xs" style="color:var(--warm)">已选</span>
    </div>
    <div style="height:58px;display:flex;align-items:center;gap:16px;padding:0 22px;
      border-bottom:1px solid rgba(247,245,240,.14)">
      <span class="mono xs">A</span><span class="s" style="color:var(--t2)">加一道数据库级约束，并为每张表补 tenant_id</span>
    </div>
    <div style="height:58px;display:flex;align-items:center;gap:16px;padding:0 22px;
      border-bottom:1px solid rgba(247,245,240,.14)">
      <span class="mono xs">C</span><span class="s" style="color:var(--t2)">这个缺口我认下，写进报告</span>
    </div>
  </div>
</div>

<!-- 右：磨砂层，回答之后 -->
<div class="frost" style="position:absolute;left:964px;top:132px;width:396px;height:610px;padding:32px 30px">
  <div class="xs" style="color:var(--warm)">回 答 之 后</div>
  <div class="rule" style="margin:20px 0 26px"></div>
  <div style="display:flex;flex-direction:column;gap:26px">
    <div><div style="display:flex;gap:12px"><span class="mono xs" style="color:var(--warm)">01</span>
      <span class="s" style="color:var(--t1)">写进「技术风险」这一维，并生成一条能点回原话的引用</span></div></div>
    <div><div style="display:flex;gap:12px"><span class="mono xs" style="color:var(--warm)">02</span>
      <span class="s" style="color:var(--t1)">缺口进入报告头部，公开链接暂不开放</span></div></div>
    <div><div style="display:flex;gap:12px"><span class="mono xs" style="color:var(--warm)">03</span>
      <span class="s" style="color:var(--t1)">六维都没跳过，才允许结束审计</span></div></div>
  </div>
  <div class="rule" style="margin:34px 0 24px"></div>
  <div class="xs" style="line-height:1.66">本机审计 9631078a<br>会话 5b10a7ae · v2 · 审计 v1<br>已答 3 / 6 · 六维 3 / 6</div>
  <div style="flex:1"></div>
  <div class="solid" style="margin-top:26px;height:52px;display:flex;align-items:center;justify-content:center">
    <span class="s" style="color:rgba(247,245,240,.5)">还差 3 题才能结束</span>
  </div>
</div>

<div style="position:absolute;left:80px;bottom:56px;display:flex;gap:10px;align-items:center">
  <span class="mono xs">维 01</span><span style="width:26px;height:2px;background:rgba(240,177,115,.7)"></span>
  <span class="mono xs">02</span><span style="width:26px;height:2px;background:rgba(240,177,115,.7)"></span>
  <span class="mono xs">03</span><span style="width:26px;height:2px;background:rgba(240,177,115,.7)"></span>
  <span class="mono xs" style="color:var(--t3)">04</span><span style="width:26px;height:2px;background:rgba(247,245,240,.16)"></span>
  <span class="mono xs" style="color:var(--t3)">05</span><span style="width:26px;height:2px;background:rgba(247,245,240,.16)"></span>
  <span class="mono xs" style="color:var(--t3)">06</span><span style="width:26px;height:2px;background:rgba(247,245,240,.16)"></span>
</div>
""".replace("__PLATE__", plate("audit"))
    return page("03 审计", body)


# ── 04 报告 ───────────────────────────────────────────────────
def report():
    dims = [
        ("问题有效性", "已支撑", "边界收到「谁在什么时刻发现超支」，可判定成败", "warm"),
        ("方案有效性", "已支撑", "同批门店跑通，但只降 18%，低于承诺的 40%", "warm"),
        ("技术风险", "存在缺口", "多租户隔离依赖应用层过滤，缺数据库级约束", "red"),
        ("商业可行性", "待补", "定价还没定，续费率假设没有证据", "mute"),
        ("用户采用", "待补", "只有 12 位用户的访谈，样本偏小", "mute"),
        ("执行风险", "未讨论", "上线后的回滚演练还没做", "mute"),
    ]
    rows = []
    for name, st, txt, tone in dims:
        c = {"warm": "var(--warm)", "red": "var(--red-lit)", "mute": "var(--t3)"}[tone]
        rows.append("""
  <div style="display:flex;gap:26px;padding:18px 0;border-bottom:1px solid rgba(247,245,240,.10)">
    <span class="s" style="width:126px;color:var(--t1);flex:none">%s</span>
    <span class="xs" style="width:74px;color:%s;flex:none;padding-top:2px">%s</span>
    <span class="s" style="flex:1;color:rgba(247,245,240,.62)">%s</span>
  </div>""" % (name, c, st, txt))

    body = """
<div class="plate" style="background-image:url('__PLATE__')"></div>
<div class="lightbar" style="--x:286px;--w:64px"></div>
<div class="shaft" style="--lx:33%;--ly:52%;--lr:680px"></div>
<div class="grain"></div>

<div style="position:absolute;left:76px;top:48px;right:76px;display:flex;align-items:center;gap:20px">
  <span class="mono xs" style="letter-spacing:.18em">PM BRAINSTORM</span>
  <span class="rule" style="width:36px"></span>
  <span class="xs">报告 · 5b10a7ae · 六维 6/6 · v1</span>
</div>

<!-- 通透层：结论在一块大玻璃上 -->
<div class="glass glass-read" style="position:absolute;left:76px;top:118px;width:812px;height:704px;padding:44px 46px">
  <div class="xs" style="color:var(--red-lit)">结 论</div>
  <h2 class="serif" style="font-size:34px;line-height:1.5;margin-top:18px;letter-spacing:0;
    color:rgba(247,245,240,.97)">本报告不完整：<br>两维有证据，一维有缺口，两维还没有证据。</h2>
  <p class="s" style="margin-top:22px;width:660px;color:rgba(247,245,240,.64)">
    方案在单店场景成立，但把「对账时间下降」当作主指标时，同批门店只跑通、没跑到承诺值。
    技术侧真正的风险不是性能，而是隔离只在应用层。
  </p>
  <div class="rule" style="margin:28px 0 6px"></div>
  <div style="display:flex;gap:26px;padding:14px 0;border-bottom:1px solid rgba(247,245,240,.14)">
    <span class="xs" style="width:126px;flex:none;color:var(--t3)">维度</span>
    <span class="xs" style="width:74px;flex:none;color:var(--t3)">状态</span>
    <span class="xs" style="flex:1;color:var(--t3)">判据</span>
  </div>
__ROWS__
  <div class="rule" style="margin:26px 0 18px"></div>
  <div style="display:flex;gap:16px">
    <div class="solid" style="padding:16px 18px;flex:1">
      <div class="xs" style="color:var(--t3)">引用 [1]</div>
      <div class="s" style="margin-top:6px;color:rgba(247,245,240,.8)">「同批门店跑通了对账，但对账时间只降了 18%。」</div>
      <div class="xs" style="margin-top:8px;color:var(--warm)">产品经理 · 第 2 轮 · 21:31</div>
    </div>
    <div class="solid" style="padding:16px 18px;flex:1">
      <div class="xs" style="color:var(--t3)">引用 [2]</div>
      <div class="s" style="margin-top:6px;color:rgba(247,245,240,.8)">「隔离只在应用层，库层没有约束。」</div>
      <div class="xs" style="margin-top:8px;color:var(--warm)">服务端开发 · 第 3 轮 · 21:44</div>
    </div>
  </div>
</div>

<!-- 右：磨砂层 -->
<div class="frost" style="position:absolute;left:924px;top:118px;width:440px;height:704px;padding:34px 30px">
  <div class="xs" style="color:var(--warm)">三 个 缺 口</div>
  <div class="rule" style="margin:18px 0 24px"></div>
  <div style="display:flex;flex-direction:column;gap:24px">
    <div><div class="mono xs" style="color:var(--warm)">01</div>
      <div class="s" style="margin-top:6px;color:var(--t1)">多租户隔离</div>
      <div class="xs" style="margin-top:5px;line-height:1.6">缺一条数据库级约束，上线前必须补一次威胁建模。</div></div>
    <div><div class="mono xs" style="color:var(--warm)">02</div>
      <div class="s" style="margin-top:6px;color:var(--t1)">定价与续费</div>
      <div class="xs" style="margin-top:5px;line-height:1.6">没有定价实验，也没有续费率证据，商业可行性无法判定。</div></div>
    <div><div class="mono xs" style="color:var(--warm)">03</div>
      <div class="s" style="margin-top:6px;color:var(--t1)">回滚演练</div>
      <div class="xs" style="margin-top:5px;line-height:1.6">未做，执行风险处于「未讨论」。</div></div>
  </div>
  <div class="rule" style="margin:30px 0 22px"></div>
  <div class="xs" style="line-height:1.66">报告只对讨论过的内容负责。<br>「未讨论」不阻断导出，<br>它只说明这一维还没有证据。</div>
  <div style="flex:1"></div>
  <div class="solid" style="margin-top:24px;height:50px;display:flex;align-items:center;justify-content:center">
    <span class="s" style="color:var(--t1)">导出 Markdown</span>
  </div>
  <div style="margin-top:12px;display:flex;align-items:center;gap:8px">
    <span style="width:6px;height:6px;border-radius:50%;background:var(--red-lit)"></span>
    <span class="xs" style="color:var(--red-lit)">1 维未讨论 · 本报告不完整</span>
  </div>
</div>

<!-- 印章：旋转的实心红章，压在玻璃右下 -->
<div style="position:absolute;right:96px;bottom:64px;transform:rotate(-7deg);
  border:2px solid rgba(226,99,90,.62);border-radius:6px;padding:9px 18px;
  background:rgba(11,14,18,.34)">
  <span class="mono" style="font-size:13px;letter-spacing:.16em;color:rgba(226,99,90,.9)">本 报 告 不 完 整</span>
</div>
""".replace("__PLATE__", plate("report")).replace("__ROWS__", "".join(rows))
    return page("04 报告", body)


# ── 05 登录 ───────────────────────────────────────────────────
def login():
    body = """
<div class="plate" style="background-image:url('__PLATE__')"></div>
<div class="lightbar" style="--x:1210px;--w:72px"></div>
<div class="shaft" style="--lx:78%;--ly:50%;--lr:620px"></div>
<div class="grain"></div>

<div style="position:absolute;left:88px;top:64px">
  <span class="mono xs" style="letter-spacing:.18em">PM BRAINSTORM</span>
  <span class="xs" style="margin-left:18px">登录 · 05</span>
</div>

<div style="position:absolute;left:88px;top:250px;width:520px">
  <h1 class="h1 serif" style="line-height:1.16">登录，<br>接着上次的审。</h1>
  <p class="b" style="margin-top:24px;width:440px;color:rgba(247,245,240,.72)">
    登录后会保存你的会话、审计报告与闭环记录。不登录也能先看一场只读演示。
  </p>
  <div style="margin-top:44px;display:flex;align-items:center;gap:14px">
    <div class="glass" style="height:52px;padding:0 20px;display:flex;align-items:center">
      <span class="s" style="color:var(--t3)">先看一场演示（只读）</span>
    </div>
    <span class="xs" style="width:150px;line-height:1.5">不需要账号</span>
  </div>
</div>

<!-- 通透层：登录卡，背后是城市散景，光斑透过玻璃可见 -->
<div class="glass glass-read" style="position:absolute;right:88px;top:158px;width:470px;height:584px;padding:44px 42px">
  <div class="xs" style="color:var(--warm)">登录决策台</div>
  <h2 class="h3 serif" style="font-size:24px;margin-top:14px">邮箱</h2>
  <div style="margin-top:14px;height:52px;display:flex;align-items:center;padding:0 4px;
    border-bottom:1px solid rgba(247,245,240,.28)">
    <span class="s" style="color:var(--t3)">you@company.com</span>
  </div>
  <div class="solid" style="margin-top:22px;height:52px;display:flex;align-items:center;justify-content:center">
    <span class="s" style="color:var(--t1)">发送验证码</span>
  </div>
  <div class="xs" style="margin-top:14px;line-height:1.6">验证码 10 分钟内有效。收不到就检查垃圾箱，或改用密码登录。</div>
  <div class="rule" style="margin:30px 0 22px"></div>
  <div style="display:flex;flex-direction:column;gap:14px">
    <div style="display:flex;justify-content:space-between"><span class="s" style="color:var(--t2)">用密码登录</span><span class="xs">已注册账号</span></div>
  </div>
  <div style="flex:1"></div>
  <div class="xs" style="line-height:1.6;color:var(--t3)">只用邮箱做登录与报告通知，不发营销邮件。</div>
</div>

<!-- 磨砂层：小票签 -->
<div class="frost" style="position:absolute;right:88px;top:772px;width:470px;height:76px;padding:16px 22px;
  display:flex;align-items:center;gap:14px">
  <span style="width:6px;height:6px;border-radius:50%;background:var(--warm)"></span>
  <div>
    <div class="xs" style="color:var(--t3)">未登录 · 只读</div>
    <div class="s" style="margin-top:3px;color:var(--t1)">演示报告：六维状态、结论、三条引用</div>
  </div>
</div>
""".replace("__PLATE__", plate("login"))
    return page("05 登录", body)


AVS = {
    "OPS": os.path.join(ROOT, "frontend", "public", "avatars", "ops.jpg"),
    "DESIGNER": os.path.join(ROOT, "frontend", "public", "avatars", "designer.jpg"),
    "ART": os.path.join(ROOT, "frontend", "public", "avatars", "art.jpg"),
    "CTO": os.path.join(ROOT, "frontend", "public", "avatars", "cto.jpg"),
    "ALGO": os.path.join(ROOT, "frontend", "public", "avatars", "algo.jpg"),
    "QA": os.path.join(ROOT, "frontend", "public", "avatars", "qa.jpg"),
    "CLIENT_DEV": os.path.join(ROOT, "frontend", "public", "avatars", "client_dev.jpg"),
    "USER": os.path.join(ROOT, "frontend", "public", "avatars", "user.jpg"),
}

AVSRC = {}


def _load_avatars():
    for k, p in AVS.items():
        if os.path.exists(p):
            b = base64.b64encode(open(p, "rb").read()).decode()
            AVSRC[k.lower()] = "data:image/jpeg;base64," + b


_load_avatars()


def avatars():
    out = {}
    for k, p in AVS.items():
        if os.path.exists(p):
            b = base64.b64encode(open(p, "rb").read()).decode()
            out["__AV_%s__" % k] = "data:image/jpeg;base64," + b
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    av = avatars()
    pages = {
        "01-landing": landing(),
        "02-workbench": workbench(),
        "03-audit": audit(),
        "04-report": report(),
        "05-login": login(),
    }
    for slug, html in pages.items():
        for k, v in av.items():
            html = html.replace(k, v)
        p = os.path.join(OUT, slug + ".html")
        io.open(p, "w", encoding="utf-8").write(html)
        print("%-14s %6d KB" % (slug, os.path.getsize(p) // 1024), flush=True)


if __name__ == "__main__":
    main()
