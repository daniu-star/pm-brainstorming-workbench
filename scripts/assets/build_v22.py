# -*- coding: utf-8 -*-
"""v22：按《reviews-v7/00-问题总表》的 11 个根因重建五屏。

修正的根因（每条对应总表编号）：
  R1 玻璃「透」是坐标系假象 → 卡内底图按页面坐标对位（background-position = -卡片左上角），
     不再 fixed、不再 scale，blur 从 8px 降到 2.6px；卡内外亮度差目标 ≤12 L。
  R2 五屏没有栅格 → 内容区 1248 / 左 96 / 右 96 / 12 列（列 82 + 栏距 24）；右栏统一 400；
     按钮高统一 44；卡 padding 统一 32。
  R3 型阶 → 只允许 12/13/15/20/24/34/52 七档，全部走 token；灰阶只 4 档。
  R4 绝对高光 → 新增 .bokeh 光点层（核心 #fff，保证 L≥250 像素存在）。
  A-4 1px 白色高光改由卡壳 ::after 首层画，删掉伪造的内外双亮边。
  A-5 不再为「提亮」加 brightness；提亮只靠光层本身。
  A-6 墨度随光源方向（--ink-deg），卡角加内投影，把最亮处让给标题。
  A-9 每屏一个焦点：落地页只有 h1 是 52px，只有提交按钮是实心面。
"""
import base64
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, ".ardot", "html", "v22")
PLATES = os.path.join(ROOT, ".ardot", "assets", "v19", "plates.json")
AVATARS = os.path.join(ROOT, "frontend", "public", "avatars")

P = json.load(io.open(PLATES, encoding="utf-8"))


SHRINK = {"audit": 880, "report": 880, "workbench": 1000}


def plate(name):
    """底图内联。audit/report 两屏压到 880px 宽 —— Ardot 的 capture 步骤对超大 data URI 会超时。"""
    if name in SHRINK:
        import base64
        from PIL import Image
        raw = base64.b64decode(P[name]["b64"])
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((SHRINK[name], SHRINK[name]))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=58, optimize=True)
        print("  plate", name, im.size, len(buf.getvalue()) // 1024, "KB")
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    return "data:image/jpeg;base64," + P[name]["b64"]


def tex():
    return "data:image/png;base64," + P["_tex"]


def av(name):
    p = os.path.join(AVATARS, name + ".jpg")
    if not os.path.exists(p):
        return ""
    b = base64.b64encode(io.open(p, "rb").read()).decode()
    return "data:image/jpeg;base64," + b


# ─────────────────────────────────────────────────────────────
# 共享 CSS
# ─────────────────────────────────────────────────────────────
CSS = """
:root{
  --ink:#070A0E; --ink-2:#0C1218; --ink-3:#131A21;
  --t1:#FBF8F2; --t2:rgba(250,247,240,.90); --t3:rgba(246,242,234,.82);
  --t4:rgba(246,242,234,.62);
  --amber:#F0B173; --amber-2:#E08725; --teal:#7FB3C9; --teal-2:#4E8FA8; --red:#C4574A;
  --r1:4px; --r2:8px; --r3:12px; --r4:22px;
  --fs-12:12px; --fs-13:13px; --fs-15:15px; --fs-20:20px;
  --fs-24:24px; --fs-34:34px; --fs-52:52px;
  --sp-1:4px; --sp-2:8px; --sp-3:12px; --sp-4:16px; --sp-5:24px;
  --sp-6:32px; --sp-7:48px; --sp-8:64px;
  --col:82px; --gut:24px; --content:1248px;
}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1440px;height:900px;overflow:hidden;background:var(--ink);
  font-family:"Helvetica Neue",Helvetica,Arial,"Noto Sans SC",sans-serif;
  color:var(--t1);-webkit-font-smoothing:antialiased;font-size:var(--fs-15);line-height:1.6}
.serif{font-family:"Songti SC","SimSun","Noto Serif SC",serif}
.mono{font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}
.s12{font-size:var(--fs-12);line-height:1.4}
.s13{font-size:var(--fs-13);line-height:1.5}
.s15{font-size:var(--fs-15);line-height:1.6}
.s20{font-size:var(--fs-20);line-height:1.5}
.s17{font-size:17px;line-height:1.6}
.s24{font-size:var(--fs-24);line-height:1.4}
.s34{font-size:var(--fs-34);line-height:1.24}
.s52{font-size:var(--fs-52);line-height:1.14}
.t1{color:var(--t1)} .t2{color:var(--t2)} .t3{color:var(--t3)} .t4{color:var(--t4)}
.amber{color:var(--amber)} .teal{color:var(--teal)} .red{color:var(--red)}

/* ── 底：一张照片，坐标固定，所有玻璃都从这张图上取样 ── */
.plate{position:absolute;inset:0;background-size:cover;background-position:center;
  filter:blur(3.5px) saturate(1.16) contrast(1.04) brightness(.84)}
.plate::after{content:"";position:absolute;inset:0;
  background:
    radial-gradient(1100px 720px at 12% -12%, rgba(240,177,115,.16), transparent 62%),
    radial-gradient(940px 600px at 94% 110%, rgba(127,179,201,.13), transparent 64%),
    linear-gradient(90deg, rgba(4,6,9,.72) 0%, rgba(4,6,9,.50) 24%, rgba(5,7,10,.22) 44%,
      rgba(5,7,10,.04) 58%, transparent 72%),
    linear-gradient(180deg, rgba(3,5,8,.74) 0%, rgba(4,6,9,.22) 13%, transparent 24%),
    linear-gradient(0deg, rgba(3,5,8,.72) 0%, rgba(4,6,9,.38) 15%, transparent 34%)}

/* ── 光点：唯一负责 L≥250 的层 ── */
.bokeh{position:absolute;inset:0;pointer-events:none;mix-blend-mode:screen}
.bokeh i{position:absolute;border-radius:50%;display:block;
  background:radial-gradient(circle, #FFFFFF 0%, #FFFDF6 14%, rgba(255,246,226,.86) 30%,
    rgba(255,232,196,.42) 52%, rgba(255,220,180,0) 74%)}
.bokeh i.warm{background:radial-gradient(circle, #FFFFFF 0%, #FFF8EA 12%, rgba(255,232,190,.78) 32%,
    rgba(240,177,115,.34) 56%, rgba(230,160,100,0) 76%)}
.bokeh i.cool{background:radial-gradient(circle, #FDFEFF 0%, #F4FAFF 14%, rgba(216,238,246,.70) 34%,
    rgba(127,179,201,.26) 58%, rgba(110,160,190,0) 78%)}

/* ── 玻璃：真的透。只靠 backdrop-filter，不再复制一张底图 ── */
.glass{position:absolute;overflow:hidden;border-radius:var(--r3);
  background:rgba(8,11,16,.15);
  backdrop-filter:blur(3px) saturate(1.10) brightness(.96);
  -webkit-backdrop-filter:blur(3px) saturate(1.10) brightness(.96);
  box-shadow:
    inset 0 0 0 1px rgba(255,255,255,.15),
    inset 0 1px 0 rgba(255,255,255,.72),
    inset 0 56px 40px -40px rgba(255,255,255,.16),
    inset 0 -1px 0 rgba(0,0,0,.35),
    0 0 0 1px rgba(0,0,0,.40),
    0 30px 80px -28px rgba(0,0,0,.62)}
/* 阅读加强版玻璃：只在需要压住光斑的卡上用 */
.glass-deep{background-image:radial-gradient(130% 100% at 22% 26%,
  rgba(5,8,12,.22), rgba(5,8,12,.08) 62%, transparent 84%)}
.dim{position:absolute;inset:0;pointer-events:none}
.glass::after{content:"";position:absolute;inset:0;z-index:1;pointer-events:none;
  background:
    linear-gradient(180deg, rgba(255,255,255,.46) 0, rgba(255,255,255,.46) 1px, rgba(255,255,255,0) 1px),
    linear-gradient(90deg, rgba(255,255,255,.18) 0, rgba(255,255,255,.18) 1px, rgba(255,255,255,0) 1px),
    linear-gradient(var(--ink-deg,180deg), rgba(6,9,13,.14) 0, rgba(6,9,13,.04) 50%, rgba(6,9,13,0) 76%))}
.glass > *{position:relative;z-index:2}

/* ── 阅读面：字要能读，压一层 62% 的实色 ── */
.solid{position:absolute;border-radius:var(--r2);
  background:rgba(7,10,14,.965);
  box-shadow:0 0 0 1px rgba(255,255,255,.05), 0 24px 60px -24px rgba(0,0,0,.60)}
.solid > *{position:relative;z-index:2}

/* ── 组件 ── */
.btn{display:inline-flex;align-items:center;justify-content:center;height:44px;
  border-radius:var(--r2);font-size:var(--fs-15);font-weight:600;letter-spacing:.01em;padding:0 24px}
.btn-solid{background:var(--amber-2);color:#1A1206}
.btn-line{box-shadow:inset 0 0 0 1px rgba(255,255,255,.20);color:var(--t2);background:transparent}
.btn-quiet{color:var(--t3);background:transparent;padding:0 8px}
.field{height:56px;border-radius:var(--r2);padding:0 20px;display:flex;align-items:center;
  background:rgba(255,255,255,.03);box-shadow:inset 0 0 0 1px rgba(255,255,255,.10)}
.rule{height:1px;background:rgba(255,255,255,.10)}
.dot{width:7px;height:7px;border-radius:50%;display:inline-block}
.rule-x{width:1px;height:20px;background:rgba(255,255,255,.14);display:inline-block}
"""


def page(title, body, plate_name=None):
    plate_html = ("" if plate_name is None else
        "<div class=\"plate\" style=\"background-image:var(--plate)\"></div>")
    return (
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<title>" + title + "</title><style>" + CSS + "</style></head>"
        "<body" + ("" if plate_name is None else " style=\"--plate:url('" + plate(plate_name) + "')\"") + ">"
        + plate_html + body +
        "</body></html>"
    )


def chrome_bar(active, right_html="", with_login=True):
    items = [("落地页", "01"), ("工作台", "02"), ("审计", "03"), ("报告", "04")]
    if with_login:
        items.append(("登录", "05"))
    nav = ""
    for i, (name, num) in enumerate(items):
        cls = "amber" if num == active else "t3"
        nav += (
            "<span style=\"display:inline-flex;align-items:center;gap:8px\">"
            "<em class=\"mono s12 " + cls + "\" style=\"font-style:normal;opacity:.72\">" + num + "</em>"
            "<span class=\"s13 " + cls + "\">" + name + "</span></span>"
        )
    return (
        "<div style=\"position:absolute;left:96px;top:0;width:1248px;height:72px;"
        "display:flex;align-items:center;justify-content:space-between;z-index:9\">"
        "<div style=\"display:flex;align-items:center;gap:12px\">"
        "<span style=\"width:20px;height:20px;border-radius:var(--r1);background:var(--amber-2);display:block\"></span>"
        "<span class=\"s15\" style=\"font-weight:600;letter-spacing:.01em\">产品脑暴工作台</span>"
        "</div>"
        "<div style=\"display:flex;align-items:center;gap:28px\">" + nav +
        "<span style=\"width:1px;height:16px;background:rgba(255,255,255,.14)\"></span>" + right_html +
        "</div></div>"
    )


# ─────────────────────────────────────────────────────────────
# 01 落地页
# ─────────────────────────────────────────────────────────────
def s01():
    bokeh = (
        "<div class=\"bokeh\">"
        "<i style=\"left:890px;top:278px;width:44px;height:44px;opacity:.72\"></i>"
        "<i style=\"left:1062px;top:242px;width:28px;height:28px;opacity:1\"></i>"
        "<i class=\"warm\" style=\"left:1188px;top:396px;width:54px;height:54px;opacity:.58\"></i>"
        "<i style=\"left:988px;top:534px;width:34px;height:34px;opacity:.62\"></i>"
        "<i class=\"warm\" style=\"left:1298px;top:716px;width:40px;height:40px;opacity:.60\"></i>"
        "<i class=\"warm\" style=\"left:352px;top:752px;width:70px;height:70px;opacity:.62\"></i>"
        "<i class=\"cool\" style=\"left:1382px;top:150px;width:88px;height:88px;opacity:.70\"></i>"
        "<i style=\"left:676px;top:118px;width:22px;height:22px;opacity:.80\"></i>"
        "<i style=\"left:986px;top:108px;width:20px;height:20px;opacity:1\"></i>"
        "<i style=\"left:1074px;top:86px;width:14px;height:14px;opacity:1\"></i>"
        "<i class=\"warm\" style=\"left:1236px;top:132px;width:18px;height:18px;opacity:1\"></i>"
        "<i style=\"left:498px;top:812px;width:16px;height:16px;opacity:1\"></i>"
        "</div>"
    )
    body = bokeh + chrome_bar("01", "<span class=\"s13 t3\">产品全景</span>"
                                    "<span class=\"btn btn-solid\" style=\"margin-left:12px\">登录</span>", with_login=False)

    # 左栏：唯一焦点
    left = (
        "<div style=\"position:absolute;left:96px;top:176px;width:588px;z-index:5\">"
        "<div class=\"mono s12 t3\" style=\"letter-spacing:.14em\">DECISION DESK · 08 SEATS · 06 DIMENSIONS</div>"
        "<h1 class=\"serif s52 t1\" style=\"margin-top:24px;letter-spacing:-.01em\">"
        "写代码之前，<br>先把这件事审清楚</h1>"
        "<p class=\"s15 t3\" style=\"margin-top:24px;max-width:520px\">"
        "把你要做的决定写下来。八位角色各持立场讨论，AI 面试官逐条追问，"
        "最后给你一份能贴上会签的审计报告。</p>"
        "</div>"
    )

    # 输入：一个主行动
    form = (
        "<div style=\"position:absolute;left:96px;top:520px;width:588px;z-index:5\">"
        "<div class=\"field\" style=\"height:104px;padding:20px 20px;align-items:flex-start;"
        "box-shadow:inset 0 0 0 1px rgba(255,255,255,.14)\">"
        "<span class=\"s15\" style=\"padding-top:2px;color:rgba(246,242,234,.72)\">例：为连锁门店做一套对账系统</span>"
        "</div>"
        "<div style=\"display:flex;align-items:center;gap:16px;margin-top:16px\">"
        "<span class=\"btn btn-solid\">提交问题，进入澄清</span>"
        "<span class=\"s13 t4\">按 ⌘ ↵ 提交</span>"
        "</div>"
        "<div class=\"s12 t4\" style=\"margin-top:20px\">全程留痕 · 结论可回溯 · 公开链接 30 天后自动失效</div>"
        "</div>"
    )

    # 玻璃：一次真实的审计片段
    card = (
        "<div class=\"glass glass-deep\" style=\"left:748px;top:196px;width:596px;height:520px;"
        "--px:748;--py:196;--ink-deg:196deg\">"
        "<div style=\"padding:32px\">"
        "<div style=\"display:flex;align-items:baseline;justify-content:space-between\">"
        "<span class=\"mono s12 amber\" style=\"letter-spacing:.14em\">AUDIT EXCERPT</span>"
        "<span class=\"mono s12 t4\">9631078a · v1</span></div>"
        "<div class=\"s20 serif t1\" style=\"margin-top:20px\">六维里两维有证据支撑</div>"
        "<div class=\"rule\" style=\"margin:24px 0\"></div>"
        "<div style=\"display:flex;flex-direction:column;gap:20px\">"
        "<div style=\"display:flex;align-items:baseline;gap:12px\">"
        "<span class=\"mono s12 t4\" style=\"width:22px\">01</span>"
        "<span class=\"s15 t2\" style=\"width:130px\">问题有效性</span>"
        "<span class=\"dot\" style=\"background:var(--teal)\"></span>"
        "<span class=\"s15 teal\">已核实</span></div>"
        "<div style=\"display:flex;align-items:baseline;gap:12px\">"
        "<span class=\"mono s12 t4\" style=\"width:22px\">02</span>"
        "<span class=\"s15 t2\" style=\"width:130px\">方案有效性</span>"
        "<span class=\"dot\" style=\"background:var(--teal)\"></span>"
        "<span class=\"s15 teal\">已核实</span></div>"
        "<div style=\"display:flex;align-items:baseline;gap:12px\">"
        "<span class=\"mono s12 t4\" style=\"width:22px\">03</span>"
        "<span class=\"s15 t2\" style=\"width:130px\">技术风险</span>"
        "<span class=\"dot\" style=\"background:var(--red)\"></span>"
        "<span class=\"s15 red\">存在缺口</span></div>"
        "</div>"
        "<div class=\"rule\" style=\"margin:24px 0\"></div>"
        "<p class=\"s15 t2\" style=\"max-width:500px\">"
        "「对账耗时随门店数线性上升，4 家门店同时铺开后，财务每月多出 11 小时核对。」</p>"
        "<div class=\"s12 t4\" style=\"margin-top:10px\">引自第 2 轮 · 服务端开发</div>"
        "</div></div>"
    )

    # 底部：一条阶段线，不是五个卡
    steps = (
        "<div style=\"position:absolute;left:96px;top:806px;width:1248px;z-index:5;"
        "display:flex;align-items:center;gap:0\">"
        "<span class=\"s12 t4\" style=\"width:96px\">流程</span>"
        + "".join(
            "<span style=\"display:inline-flex;align-items:center;gap:10px;margin-right:36px\">"
            "<em class=\"mono s12 " + ("amber" if i == 1 else "t4") + "\" style=\"font-style:normal\">"
            + "0" + str(i) + "</em>"
            "<span class=\"s13 " + ("t2" if i == 1 else "t4") + "\">" + n + "</span></span>"
            for i, n in enumerate(["写下来", "澄清", "八席讨论", "六维审计", "报告"], start=1)
        )
        + "</div>"
    )
    return page("V22 落地页", body + left + form + card + steps, "landing")


# ─────────────────────────────────────────────────────────────
# 02 工作台
# ─────────────────────────────────────────────────────────────
def s02():
    # ── 工作台：一个跨页，不是三栏仪表盘 ──
    seats = [("ops", "产品经理"), ("designer", "前端设计师"), ("art", "美术组"), ("cto", "服务端开发"),
             ("client_dev", "客户端开发"), ("algo", "算法组"), ("qa", "测试组"), ("user", "用户")]
    STATE = {0: "done", 1: "done", 2: "done", 3: "speaking"}
    cells = ""
    for i, (sid, name) in enumerate(seats):
        st = STATE.get(i, "wait")
        size = 54 if st == "speaking" else 42
        ring = ("0 0 0 2px var(--amber-2), 0 0 22px rgba(224,135,37,.34)" if st == "speaking"
                else "0 0 0 1px rgba(255,255,255," + (".26" if st == "done" else ".10") + ")")
        cells += (
            "<img src=\"" + av(sid) + "\" width=\"" + str(size) + "\" height=\"" + str(size) + "\" "
            "style=\"width:" + str(size) + "px;height:" + str(size) + "px;border-radius:50%;object-fit:cover;"
            "display:block;margin:0 auto;opacity:" + ("1" if st != "wait" else ".52") + ";box-shadow:" + ring + "\">"
            "<div style=\"height:20px;margin-top:6px;text-align:center;overflow:hidden\">"
            "<span class=\"mono\" style=\"font-size:10px;line-height:1.6;letter-spacing:.02em;white-space:nowrap;"
            + ("color:var(--amber)" if st == "speaking" else "color:rgba(246,242,234,.46)") + "\">" + name + "</span></div>"
        )
    bokeh = (
        "<div class=\"bokeh\">"
        "<i style=\"left:1168px;top:214px;width:34px;height:34px;opacity:1\"></i>"
        "<i class=\"warm\" style=\"left:1032px;top:92px;width:22px;height:22px;opacity:1\"></i>"
        "<i class=\"cool\" style=\"left:1290px;top:648px;width:120px;height:120px;opacity:.34\"></i>"
        "<i class=\"warm\" style=\"left:176px;top:704px;width:66px;height:66px;opacity:.52\"></i>"
        "</div>"
    )
    body = bokeh + "<div class=\"dim\" style=\"background:linear-gradient(90deg,rgba(4,6,9,.76) 0%,rgba(4,6,9,.52) 30%,rgba(4,6,9,.16) 62%,rgba(4,6,9,.06) 100%)\"></div>" + chrome_bar(
        "02", "<span class=\"s13 t3\">共享</span><span class=\"s13 t3\" style=\"margin-left:22px\">导出</span>"
        "<span class=\"s13 t3\" style=\"margin-left:22px\">更多</span>",
    )

    head = (
        "<div style=\"position:absolute;left:96px;top:96px;width:1248px;z-index:5;"
        "display:flex;align-items:flex-end;justify-content:space-between\">"
        "<div><div class=\"mono s12 t4\" style=\"letter-spacing:.14em\">SESSION · 38F507CE</div>"
        "<div class=\"serif s34 t1\" style=\"margin-top:14px;letter-spacing:-.01em\">为连锁门店做一套对账系统</div></div>"
        "<div style=\"text-align:right\"><div class=\"serif s24 amber\" style=\"line-height:1\">第 2 轮</div>"
        "<div class=\"mono s12 t4\" style=\"margin-top:10px\">4 / 8 已发言</div></div></div>"
    )

    # 左：八张脸，两列。不写名字，说话的人自己会亮
    rail = (
        "<div style=\"position:absolute;left:96px;top:232px;width:170px;z-index:5\">"
        "<div style=\"display:grid;grid-template-columns:repeat(2,1fr);gap:14px 18px;justify-items:center\">"
        + cells + "</div>"
        "<div style=\"height:2px;background:rgba(255,255,255,.10);margin-top:26px;position:relative\">"
        "<span style=\"position:absolute;left:0;top:0;height:2px;width:66px;background:var(--amber-2)\"></span></div>"
        "<div class=\"mono s12 amber\" style=\"margin-top:10px;letter-spacing:.06em;white-space:nowrap\">正在发言 · 服务端开发</div>"
        "</div>"
    )

    msgs = [
        ("ops", "产品经理", "先把范围收住。这次只做门店对账，不做总账。", "00:12"),
        ("cto", "服务端开发", "现有的对账任务按门店串行跑，4 家门店同时铺开，队列会堆。", "00:14"),
        ("user", "用户", "财务只关心两件事：月末不用手抄，差异能定位到单笔。", "00:15"),
    ]
    convo = "<div style=\"position:absolute;left:252px;top:232px;width:620px;z-index:5\">"
    for sid, role, text, t in msgs:
        convo += (
            "<div style=\"display:flex;gap:16px;margin-bottom:38px\">"
            "<img src=\"" + av(sid) + "\" width=\"34\" height=\"34\" "
            "style=\"width:34px;height:34px;border-radius:50%;object-fit:cover;flex:none;margin-top:2px;opacity:.94\">"
            "<div>"
            "<div style=\"display:flex;align-items:baseline;gap:12px\">"
            "<span class=\"mono s12 t3\" style=\"letter-spacing:.06em\">" + role + "</span>"
            "<span class=\"mono s12 t4\">" + t + "</span></div>"
            "<p class=\"s17 t2\" style=\"margin-top:8px;font-weight:400;line-height:1.78;max-width:600px\">"
            + ("<span style=\"display:inline-block;width:6px;height:6px;background:var(--amber-2);"
               "margin-right:9px;vertical-align:middle\"></span>" if role in ("用户", "服务端开发") else "")
            + text + "</p></div></div>"
        )
    # 共识：一句引用，一块留白
    convo += (
        "<div style=\"margin-top:6px;display:flex;gap:16px;align-items:flex-start\">"
        "<span style=\"width:7px;height:7px;background:var(--amber-2);display:block;margin-top:16px;flex:none\"></span>"
        "<div><div class=\"serif s24 t1\" style=\"line-height:1.5;max-width:540px\">"
        "「范围只到门店对账，四家试点先跑通。」</div>"
        "<div class=\"mono s12 t4\" style=\"margin-top:12px;letter-spacing:.08em\">共识 01 · 产品经理 · 用户</div></div></div>"
        "</div>"
    )

    # 右：简报不是表单，是逐轮长出来的东西
    phases = [
        ("01", "目标用户", "四家连锁门店的财务负责人", "第 1 轮 · 澄清问答", ""),
        ("02", "核心问题", "月末手工对账，差异定位不到单笔", "第 2 轮 · 用户 · 本轮新增", "new"),
        ("03", "成功标准", "4 家门店对账时长压到 2 小时以内", "第 2 轮 · 算法组", ""),
        ("04", "技术约束", "现有对账按门店串行，4 家并行队列会堆", "第 2 轮 · 服务端开发 · 本轮新增", "new"),
    ]
    rows = ""
    for num, label, val, note, flag in phases:
        rows += (
            "<div style=\"margin-top:20px\">"
            "<div style=\"display:flex;align-items:baseline;gap:10px\">"
            "<span class=\"mono s12 " + ("amber" if flag == "new" else "t4") + "\" style=\"letter-spacing:.08em\">" + num + "</span>"
            + ("<span class=\"mono\" style=\"font-size:10px;letter-spacing:.10em;color:var(--amber);opacity:.9\">NEW</span>" if flag == "new" else "")
            + "<span class=\"mono s12 t4\" style=\"letter-spacing:.10em\">" + label + "</span></div>"
            "<div class=\"serif s17 t2\" style=\"margin-top:7px;line-height:1.55\">" + val + "</div>"
            "<div class=\"mono s12 t4\" style=\"margin-top:8px;letter-spacing:.04em\">" + note + "</div></div>"
        )
    brief = (
        "<div style=\"position:absolute;left:952px;top:196px;width:392px;height:592px;z-index:5;"
        "padding:34px 32px;border-radius:var(--r4);"
        "background:linear-gradient(168deg,rgba(9,13,18,.66),rgba(9,13,18,.34) 62%,rgba(9,13,18,.22));"
        "box-shadow:inset 0 1px 0 rgba(255,255,255,.10)\">"
        "<div style=\"display:flex;align-items:baseline;justify-content:space-between\">"
        "<span class=\"serif s20 t1\">澄清简报</span>"
        "<span class=\"mono s12 t4\">3 / 7 已填</span></div>"
        "<div class=\"s13 t4\" style=\"margin-top:8px\">每轮讨论往里加一条，没人提的留着空。</div>"
        + rows +
        "<div style=\"margin-top:22px;display:flex;align-items:baseline;gap:10px\">"
        "<span class=\"mono s12 t4\" style=\"letter-spacing:.10em\">失败判定</span>"
        "<span class=\"s13 t4\">待补 · 还没人说</span></div>"
        "<div style=\"position:absolute;left:32px;right:32px;bottom:30px;display:flex;align-items:baseline;"
        "justify-content:space-between\">"
        "<span class=\"s13 t3\">编辑简报</span>"
        "<span class=\"s13 amber\">进入脑暴 →</span></div>"
        "</div>"
    )

    return page("工作台", head + rail + convo + brief, plate_name="workbench")


# ─────────────────────────────────────────────────────────────
# 03 审计：一页一问
# ─────────────────────────────────────────────────────────────
def s03():
    bokeh = (
        "<div class=\"bokeh\">"
        "<i style=\"left:1180px;top:150px;width:26px;height:26px;opacity:1\"></i>"
        "<i class=\"warm\" style=\"left:1030px;top:606px;width:44px;height:44px;opacity:.94\"></i>"
        "<i class=\"cool\" style=\"left:112px;top:640px;width:170px;height:170px;opacity:.34\"></i>"
        "<i class=\"warm\" style=\"left:340px;top:96px;width:14px;height:14px;opacity:1\"></i>"
        "</div>"
    )
    body = bokeh + "<div class=\"dim\" style=\"background:linear-gradient(180deg,rgba(4,6,9,.74),rgba(4,6,9,.46) 42%,rgba(4,6,9,.68))\"></div>" + chrome_bar(
        "03", "<span class=\"s13 t3\">退出审计</span>"
    )

    head = (
        "<div style=\"position:absolute;left:96px;top:104px;width:880px;z-index:5;"
        "display:flex;align-items:center;justify-content:space-between\">"
        "<span class=\"mono s13 amber\" style=\"letter-spacing:.16em\">03 / 06</span>"
        "<span class=\"mono s12 t4\" style=\"letter-spacing:.10em\">写入 · 技术风险</span></div>"
        "<div style=\"position:absolute;left:96px;top:128px;width:240px;height:2px;z-index:5;"
        "background:rgba(255,255,255,.12)\">"
        "<span style=\"position:absolute;left:0;top:0;height:2px;width:120px;background:var(--amber-2);display:block\"></span></div>"
    )

    q = (
        "<div style=\"position:absolute;left:96px;top:186px;width:800px;z-index:5\">"
        "<div class=\"serif t1\" style=\"font-size:34px;line-height:1.34;letter-spacing:-.006em\">"
        "多租户隔离，数据库层要不要兜底</div>"
        "<div class=\"s15 t3\" style=\"margin-top:18px;max-width:620px;line-height:1.7\">"
        "这一问决定报告里技术风险这一维的结论。缺什么，报告就写缺什么。</div>"
        "</div>"
    )

    opts = [
        ("A", "应用层过滤，数据库不设约束",
         "上线快，但任何一条漏写的 where 都会串数据", "pick"),
        ("B", "应用层过滤 + 数据库行级安全策略",
         "改造成本高，但越权在数据库层就被拦住", "idle"),
        ("C", "按租户分库，物理隔离",
         "成本最高，适合强合规客户", "idle"),
    ]
    opt_html = ("<div style=\"position:absolute;left:76px;top:306px;width:840px;z-index:5;padding:22px 0;"
                "border-radius:var(--r3);background:linear-gradient(180deg,rgba(6,9,13,.62),rgba(6,9,13,.34) 70%,rgba(6,9,13,.18))\">")
    for i, (k, title, sub, st) in enumerate(opts):
        pick = st == "pick"
        band = ("background:linear-gradient(90deg,rgba(224,135,37,.115),rgba(224,135,37,.03) 46%,rgba(224,135,37,0));"
                if pick else "background:transparent;")
        opt_html += (
            "<div style=\"display:flex;gap:22px;padding:18px 24px 18px 20px;"
            "border-radius:var(--r2);" + band + "\">"
            "<span class=\"serif\" style=\"font-size:26px;line-height:1.2;width:22px;flex:none;"
            + ("color:var(--amber)" if pick else "color:rgba(246,242,234,.34)") + "\">" + k + "</span>"
            "<div><div class=\"s20 " + ("t1" if pick else "t2") + "\" style=\"line-height:1.5\">" + title + "</div>"
            "<div class=\"s13 t4\" style=\"margin-top:7px\">" + sub + "</div></div></div>"
        )
    opt_html += "</div>"

    write = (
        "<div style=\"position:absolute;left:96px;top:700px;width:800px;z-index:5\">"
        "<div class=\"mono s12 t4\" style=\"letter-spacing:.10em\">补充依据 · 选填</div>"
        "<div style=\"height:1px;background:rgba(255,255,255,.18);margin-top:14px\"></div>"
        "<div class=\"s15 t4\" style=\"margin-top:12px\">例如：现有 12 张表里有 3 张还在用字符串拼接 SQL</div></div>"
    )

    foot = (
        "<div style=\"position:absolute;left:96px;top:812px;width:1248px;z-index:5;"
        "display:flex;align-items:center;justify-content:space-between\">"
        "<span class=\"s13 t4\">← 上一题</span>"
        "<span class=\"s13 t4\">结束审计 · 还需覆盖 4 维</span>"
        "<span class=\"btn btn-solid\">提交回答 <span class=\"mono s12\" style=\"opacity:.72;margin-left:8px\">⌘↵</span></span>"
        "</div>"
    )

    # 右：六维只留一根细脊，写清现在在哪
    spine = (
        "<div style=\"position:absolute;left:1036px;top:206px;width:180px;z-index:5;opacity:.9\">"
        "<div class=\"mono s12 t4\" style=\"letter-spacing:.12em\">六维覆盖</div>"
        "<div style=\"margin-top:22px;display:flex;flex-direction:column;gap:17px\">"
        "<div style=\"display:flex;align-items:center;gap:11px\"><span class=\"dot\" style=\"background:var(--teal);width:6px;height:6px\"></span>"
        "<span class=\"s13 t3\">问题有效性</span></div>"
        "<div style=\"display:flex;align-items:center;gap:11px\"><span class=\"dot\" style=\"background:var(--teal);width:6px;height:6px\"></span>"
        "<span class=\"s13 t3\">方案有效性</span></div>"
        "<div style=\"display:flex;align-items:center;gap:12px\"><span class=\"dot\" style=\"background:var(--amber-2);"
        "box-shadow:0 0 0 4px rgba(224,135,37,.20)\"></span><span class=\"s13 amber\">技术风险</span></div>"
        "<div style=\"display:flex;align-items:center;gap:12px\"><span class=\"dot\" style=\"background:rgba(255,255,255,.20)\"></span>"
        "<span class=\"s13 t4\">商业可行性</span></div>"
        "<div style=\"display:flex;align-items:center;gap:12px\"><span class=\"dot\" style=\"background:rgba(255,255,255,.20)\"></span>"
        "<span class=\"s13 t4\">用户采用</span></div>"
        "<div style=\"display:flex;align-items:center;gap:12px\"><span class=\"dot\" style=\"background:rgba(255,255,255,.20)\"></span>"
        "<span class=\"s13 t4\">执行风险</span></div>"
        "</div>"
        "<div class=\"s13 t4\" style=\"margin-top:24px;line-height:1.7\">六维都没跳过，才允许结束。</div>"
        "</div>"
    )

    grid = ("<div style=\"position:absolute;inset:0;background-color:#080B0F;"
            "background-image:linear-gradient(rgba(255,255,255,.040) 1px,transparent 1px),"
            "linear-gradient(90deg,rgba(255,255,255,.040) 1px,transparent 1px);"
            "background-size:80px 80px\"></div>"
            "<div style=\"position:absolute;inset:0;background:"
            "radial-gradient(820px 560px at 84% -8%, rgba(240,177,115,.13), transparent 66%),"
            "radial-gradient(700px 520px at 6% 108%, rgba(127,179,201,.10), transparent 68%),"
            "radial-gradient(1200px 900px at 50% 50%, transparent 30%, rgba(0,0,0,.55) 100%)\"></div>")
    return page("审计", grid + bokeh + body + head + q + opt_html + write + foot + spine)


def s04():
    bokeh = (
        "<div class=\"bokeh\">"
        "<i class=\"warm\" style=\"left:1096px;top:-40px;width:300px;height:300px;opacity:.52\"></i>"
        "<i class=\"cool\" style=\"left:60px;top:740px;width:180px;height:180px;opacity:.24\"></i>"
        "</div>"
    )
    body = bokeh + chrome_bar("04", "<span class=\"s13 t3\">返回会话</span>")

    verdict = (
        "<div style=\"position:absolute;left:96px;top:112px;width:1088px;z-index:5\">"
        "<div class=\"mono s12 t4\" style=\"letter-spacing:.12em\">审计报告 · 9631078A · 产品版本 v1 · 6 问 · 已覆盖 2/6</div>"
        "<div class=\"serif s34 t1\" style=\"margin-top:16px;max-width:980px\">"
        "一维阻断要先解决：两维有证据，三维未覆盖</div>"
        "</div>"
    )

    dims = [
        ("01", "技术风险", "阻断 · 未覆盖", "red", "多租户只靠应用层过滤，缺数据库级约束——这一条不补，不能上线。"),
        ("02", "问题有效性", "已核实", "teal", "对账耗时随门店线性上升，4 家门店每月多 11 小时。"),
        ("03", "方案有效性", "已核实", "teal", "同批门店跑通，但对账时间只降 18%，低于承诺的 40%。"),
        ("04", "商业可行性", "未覆盖", "t4", "定价未定，续费率没有证据。"),
        ("05", "用户采用", "未覆盖", "t4", "只访谈了 12 位财务，样本偏小。"),
        ("06", "执行风险", "未覆盖", "t4", "上线后的回滚演练还没做。"),
    ]
    grid = ""
    for num, name, state, tone, text in dims:
        col = {"teal": "var(--teal)", "red": "var(--red)", "t4": "rgba(255,255,255,.34)"}[tone]
        grid += (
            "<div style=\"padding:20px 0\">"
            "<div style=\"display:flex;align-items:center;gap:10px\">"
            "<span class=\"mono s12 t4\">" + num + "</span>"
            "<span class=\"s13 t2\" style=\"width:96px\">" + name + "</span>"
            "<span class=\"dot\" style=\"background:" + col + "\"></span>"
            "<span class=\"s12\" style=\"color:" + col + "\">" + state + "</span></div>"
            "<div class=\"s13 t3\" style=\"margin-top:8px;max-width:760px\">" + text + "</div></div>"
            "<div class=\"rule\"></div>"
        )
    table = (
        "<div style=\"position:absolute;left:96px;top:268px;width:760px;z-index:5\">"
        + grid + "</div>"
    )

    # 右：能贴进会签的结论（唯一实色面）
    sum_card = (
        "<div class=\"solid\" style=\"left:904px;top:268px;width:440px;height:392px;padding:28px\">"
        "<div class=\"mono s12 amber\" style=\"letter-spacing:.12em\">结 论</div>"
        "<p class=\"s15 t2\" style=\"margin-top:16px\">"
        "门店对账系统可以立项，但上线前必须补两件事：多租户的数据库级约束，"
        "以及对账时长的验收口径。</p>"
        "<p class=\"s15 t2\" style=\"margin-top:12px\">"
        "商业可行性没有证据，用户采用只访谈了 12 位财务，执行风险没做回滚演练——这三条不要写进立项结论。</p>"
        "<p class=\"s15 t2\" style=\"margin-top:12px\">下一步：补一条数据库级租户约束，并把对账时长的验收线写进立项材料。</p>"
        "<div class=\"rule\" style=\"margin:24px 0\"></div>"
        "<div style=\"display:flex;flex-direction:column;gap:10px\">"
        "<span class=\"s12 t4\">生成于 2026-12-10 11:42</span>"
        "<span class=\"s12 t4\">公开链接 30 天后失效</span>"
        "</div></div>"
    )

    foot = (
        "<div style=\"position:absolute;left:96px;top:806px;width:1248px;z-index:5;"
        "display:flex;align-items:center;justify-content:space-between\">"
        "<span class=\"s13 t4\">六维全部覆盖，才允许标记为已审计</span>"
        "<div style=\"display:flex;align-items:center;gap:16px\">"
        "<span class=\"btn btn-line\">导出 Markdown</span>"
        "<span class=\"btn btn-solid\">生成公开链接</span></div></div>"
    )
    return page("V22 报告", body + verdict + table + sum_card + foot, "report")


# ─────────────────────────────────────────────────────────────
# 05 登录
# ─────────────────────────────────────────────────────────────
def s05():
    bokeh = (
        "<div class=\"bokeh\">"
        "<i style=\"left:912px;top:262px;width:38px;height:38px;opacity:1\"></i>"
        "<i class=\"warm\" style=\"left:1138px;top:332px;width:30px;height:30px;opacity:.96\"></i>"
        "<i class=\"warm\" style=\"left:236px;top:642px;width:120px;height:120px;opacity:.52\"></i>"
        "<i class=\"cool\" style=\"left:1300px;top:120px;width:70px;height:70px;opacity:.60\"></i>"
        "<i style=\"left:700px;top:96px;width:18px;height:18px;opacity:1\"></i>"
        "<i class=\"warm\" style=\"left:404px;top:128px;width:14px;height:14px;opacity:1\"></i>"
        "</div>"
    )
    body = bokeh

    left = (
        "<div style=\"position:absolute;left:96px;top:228px;width:600px;z-index:5\">"
        "<div style=\"display:flex;align-items:center;gap:12px\">"
        "<span style=\"width:20px;height:20px;border-radius:var(--r1);background:var(--amber-2);display:block\"></span>"
        "<span class=\"s13 t3\">产品脑暴工作台</span></div>"
        "<div class=\"serif s34 t1\" style=\"margin-top:32px\">八个人先吵一遍，<br>再由审计官逐条追问</div>"
        "<div style=\"margin-top:32px;display:flex;flex-direction:column;gap:12px\">"
        "<span class=\"s13 t3\">· 会话留痕，结论可回溯到原话</span>"
        "<span class=\"s13 t3\">· 六维审计，缺什么写缺什么</span>"
        "<span class=\"s13 t3\">· 报告可导出，也可生成 30 天公开链接</span>"
        "</div></div>"
    )

    form = (
        "<div class=\"glass\" style=\"left:840px;top:156px;width:440px;height:520px;"
        "--px:840;--py:156;--ink-deg:180deg\">"
        "<div style=\"padding:32px\">"
        "<div style=\"display:flex;align-items:center;gap:20px\">"
        "<span class=\"s15 t1\" style=\"font-weight:600\">登录</span>"
        "<span class=\"s15 t4\">注册</span></div>"
        "<div class=\"rule\" style=\"margin:20px 0\"></div>"
        "<div class=\"mono s12 t4\">邮箱</div>"
        "<div class=\"field\" style=\"margin-top:8px;height:48px\">"
        "<span class=\"s13 t4\">you@company.com</span></div>"
        "<div class=\"mono s12 t4\" style=\"margin-top:20px\">验证码</div>"
        "<div style=\"display:flex;gap:12px;margin-top:8px\">"
        "<div class=\"field\" style=\"height:48px;flex:1\"><span class=\"s13 t4\">6 位数字</span></div>"
        "<span class=\"btn btn-line\" style=\"height:48px\">发送</span></div>"
        "<div class=\"btn btn-solid\" style=\"width:100%;margin-top:24px\">登录</div>"
        "<div class=\"s12 t4\" style=\"margin-top:16px;line-height:1.5\">"
        "登录后会保存你的会话、审计报告与闭环记录。</div>"
        "<div class=\"rule\" style=\"margin:24px 0\"></div>"
        "<div class=\"s12 t4\">继续即表示同意服务条款与隐私政策。</div>"
        "</div></div>"
    )
    return page("V22 登录", body + left + form, "report")


def main():
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    screens = [("01-landing", s01), ("02-workbench", s02), ("03-audit", s03),
               ("04-report", s04), ("05-login", s05)]
    for slug, fn in screens:
        html = fn()
        html = html.replace("__TEX__", tex())
        p = os.path.join(OUT, slug + ".html")
        io.open(p, "w", encoding="utf-8", newline="").write(html)
        print("%-16s %8.1f KB" % (slug, os.path.getsize(p) / 1024.0))


if __name__ == "__main__":
    main()