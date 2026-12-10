# -*- coding: utf-8 -*-
"""Verify the proposed palettes / token table numbers used in 03-color.md."""
import numpy as np

LAB_M = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)


def to_lab(rgb):
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = lin @ LAB_M.T / np.array([0.95047, 1.0, 1.08883])
    eps, kap = 216 / 24389, 24389 / 27
    f = np.where(xyz > eps, np.cbrt(xyz), (kap * xyz + 16) / 116)
    return 116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])


def rgb_of(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)


def info(h):
    L, a, b = to_lab(rgb_of(h))
    return float(L), float(np.hypot(a, b)), float((np.degrees(np.arctan2(b, a)) + 360) % 360)


def rel_lum(h):
    c = rgb_of(h) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def cr(h1, h2):
    a, b = rel_lum(h1), rel_lum(h2)
    hi, lo = max(a, b), min(a, b)
    return round((hi + 0.05) / (lo + 0.05), 2)


def comp(fg, alpha, bg):
    c = rgb_of(fg) * alpha + rgb_of(bg) * (1 - alpha)
    return "#" + "".join(f"{int(round(v)):02X}" for v in c)


def show(tag, h):
    L, C, hue = info(h)
    print(f"  {tag:26s} {h}  L*={L:5.1f}  C*={C:5.1f}  h={hue:5.0f}")


print("### 4 palettes")
PAL = {
    "A 纸雾": ["#FBF7EE", "#F2EBDD", "#E4DAC7", "#CFC2AB", "#B3372C"],
    "B 冰纸": ["#FDFBF6", "#E7EFEE", "#C9D8DA", "#1B2220", "#2F6B4F"],
    "C 苔原": ["#F4F0E4", "#BFA98B", "#8C9B7B", "#2F4A3B", "#1A1D19"],
    "D 磨砂": ["#F7F3EA", "#DCD5C7", "#6B6F6A", "#20241F", "#A33B2A"],
}
for k, vs in PAL.items():
    print(k)
    prev = None
    for v in vs:
        L, C, h = info(v)
        step = "" if prev is None else f"  dL*={abs(L-prev):.1f}"
        print(f"   {v}  L*={L:5.1f} C*={C:5.1f} h={h:5.0f}{step}")
        prev = L

print("\n### recommended 霜纸青玉")
REC = {
    "paper 纸": "#F8F4EB",
    "frost 霜玻璃": "#E2EBE6",
    "jade 青玉": "#A8B9B2",
    "ink 墨": "#1E2622",
    "cinnabar 朱砂": "#B03A2E",
}
prev = None
for k, v in REC.items():
    L, C, h = info(v)
    step = "" if prev is None else f"  dL*={abs(L-prev):.1f}"
    print(f"  {k:16s} {v}  L*={L:5.1f} C*={C:5.1f} h={h:5.0f}{step}")
    prev = L

print("\n### background three layers")
BG = {"bg-0 纸底": "#F8F4EB", "bg-1 抬起": "#FFFDF7", "bg-2 下沉": "#E9E2D2"}
for k, v in BG.items():
    show(k, v)
print("  dL* bg0->bg1", round(abs(info('#F8F4EB')[0] - info('#FFFDF7')[0]), 1))
print("  dL* bg0->bg2", round(abs(info('#F8F4EB')[0] - info('#E9E2D2')[0]), 1))

print("\n### glass three layers (composite over paper / over ink)")
P, INK = "#F8F4EB", "#1E2622"
G = {
    "glass-1 霜膜 rgba(#FCFAF3,.55)": ("#FCFAF3", 0.55),
    "glass-2 奶玻璃 rgba(#FFFDF7,.72)": ("#FFFDF7", 0.72),
    "glass-3 冷板 rgba(#D8E6E1,.44)": ("#D8E6E1", 0.44),
    "veil 墨纱 rgba(#141A17,.62)": ("#141A17", 0.62),
}
for k, (fg, al) in G.items():
    over_p = comp(fg, al, P)
    over_i = comp(fg, al, INK)
    Lp, Cp, hp = info(over_p)
    Li, Ci, hi_ = info(over_i)
    print(f"  {k}")
    print(f"     on paper -> {over_p} L*={Lp:5.1f} C*={Cp:4.1f} (dL from paper {abs(Lp-info(P)[0]):.1f})")
    print(f"     on ink   -> {over_i} L*={Li:5.1f} C*={Ci:4.1f} (dL from ink {abs(Li-info(INK)[0]):.1f})")

print("\n### text four levels on paper")
for k, v in {"t1": "#1A1915", "t2": "#3F3C35", "t3": "#6B665B", "t4": "#8A8477"}.items():
    L, C, h = info(v)
    print(f"  {k} {v} L*={L:5.1f} C*={C:4.1f} cr-paper={cr(v, '#F8F4EB')} cr-bg1={cr(v, '#FFFDF7')} cr-on-ink={cr(v, '#1E2622')}")

print("\n### accents + states")
for k, v in {
    "accent 朱砂": "#B03A2E",
    "accent 青玉": "#2E5F63",
    "state ok": "#3F6B4B",
    "state warn": "#A8661F",
    "state err": "#8F2F24",
    "state info": "#3A5F78",
}.items():
    L, C, h = info(v)
    print(f"  {k:12s} {v} L*={L:5.1f} C*={C:5.1f} h={h:5.0f} cr-paper={cr(v,'#F8F4EB')}")

print("\n### red-on-ink replacement")
for k, v in {"on-ink accent": "#E9A08F", "on-ink dim": "rgba(243,239,227,.62)"}.items():
    if v.startswith("#"):
        L, C, h = info(v)
        print(f"  {k} {v} L*={L:5.1f} C*={C:5.1f} cr-on-ink={cr(v,'#1E2622')}")
