# -*- coding: utf-8 -*-
"""Spatial anchors + palette verification for 03-color.md (read-only)."""
import os

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PROTO = os.path.join(ROOT, "design-audit", "prototype")

SHOTS = [
    ("01-landing", "ardot-v12-01-landing.png"),
    ("02-workbench", "ardot-v12-02-workbench.png"),
    ("03-audit", "ardot-v12-03-audit.png"),
    ("04-report", "ardot-v12-04-report.png"),
    ("05-login", "ardot-v12-05-login.png"),
]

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


def hex2lab(h):
    h = h.lstrip("#")
    rgb = np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)
    L, a, b = to_lab(rgb)
    return float(L), float(a), float(b)


def rel_lum(h):
    h = h.lstrip("#")
    rgb = np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64) / 255.0
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def contrast(h1, h2):
    l1, l2 = rel_lum(h1), rel_lum(h2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def composite(fg_hex, alpha, bg_hex):
    f = np.array([int(fg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)
    b = np.array([int(bg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)
    c = f * alpha + b * (1 - alpha)
    return "#" + "".join(f"{int(round(v)):02X}" for v in c)


def bbox(mask, min_frac=0.02):
    if mask.sum() < mask.size * min_frac:
        return None
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    return [int(cols[0]), int(rows[0]), int(cols[-1]), int(rows[-1])]


def main():
    print("### A. per-screen spatial anchors")
    for name, fn in SHOTS:
        p = os.path.join(PROTO, fn)
        im = Image.open(p).convert("RGB")
        a = np.asarray(im, dtype=np.float64)
        h, w, _ = a.shape
        L, A, B = to_lab(a)
        C = np.hypot(A, B)
        hue = (np.degrees(np.arctan2(B, A)) + 360) % 360
        dark = L < 30
        red = (hue >= 20) & (hue <= 45) & (C >= 40)
        mid = (L >= 55) & (L <= 85) & (C >= 6)
        whitish = (L >= 96.5)
        # per-row dark coverage to see whether a bar spans the width
        rowdark = dark.mean(axis=1)
        cols = np.where(rowdark > 0.5)[0]
        print(f"\n{name}")
        print("  dark(<30) share %.1f%%  bbox %s" % (dark.mean() * 100, bbox(dark)))
        print("  red(hue20-45,C>=40) share %.2f%%  bbox %s" % (red.mean() * 100, bbox(red)))
        print("  mid(L55-85,C>=6) share %.2f%%  bbox %s" % (mid.mean() * 100, bbox(mid)))
        print("  white(L>=96.5) share %.2f%%  bbox %s" % (whitish.mean() * 100, bbox(whitish)))
        if len(cols):
            # widest contiguous band of rows that are >50% dark
            runs, start = [], cols[0]
            for i in range(1, len(cols)):
                if cols[i] != cols[i - 1] + 1:
                    runs.append((start, cols[i - 1]))
                    start = cols[i]
            runs.append((start, cols[-1]))
            for r0, r1 in runs:
                band = dark[r0:r1 + 1]
                xr = np.where(band.any(axis=0))[0]
                print(f"  dark band rows {r0}-{r1} ({(r1-r0+1)}px) cols {xr[0]}-{xr[-1]} ({(xr[-1]-xr[0]+1)}px), fill {band.mean()*100:.0f}%")
        # paper texture: sigma inside the largest uniform patch
        pass

    print("\n### B. v18 tokens measured")
    tokens = {
        "paper": "#F6F3EA",
        "paper-2": "#EFEBDF",
        "paper-3": "#E7E2D3",
        "paper-bright": "#FBF8F0",
        "ink": "#171614",
        "ink-2": "#3D3A34",
        "ink-3": "#6E6A61",
        "ink-4": "#9A958A",
        "red": "#B3372C",
        "red-on-ink": "#EC9184",
        "green": "#2F6B4F",
        "measured-page": "#F2EEE5",
    }
    for k, v in tokens.items():
        L, aa, bb = hex2lab(v)
        print(f"  {k:14s} {v}  L*={L:5.1f}  C*={np.hypot(aa,bb):5.1f}  h={np.degrees(np.arctan2(bb,aa))%360:5.0f}  contrast-on-paper={contrast(v, '#F6F3EA')}")

    print("\n  paper ladder deltas:")
    ladder = ["#FBF8F0", "#F6F3EA", "#EFEBDF", "#E7E2D3"]
    for i in range(len(ladder) - 1):
        L1 = hex2lab(ladder[i])[0]
        L2 = hex2lab(ladder[i + 1])[0]
        print(f"   {ladder[i]} -> {ladder[i+1]}  dL* = {abs(L1-L2):.1f}")

    print("\n### C. candidate palettes (delta-L verification)")
    palettes = {
        "A 纸雾渐变 (gradient)": {
            "hi": "#FBF7EE", "mid": "#F1EADB", "lo": "#E3D9C6", "shadow": "#CFC3AC", "accent": "#B3372C",
        },
        "B 冰纸玻璃 (glass)": {
            "hi": "#FDFBF6", "frost": "#EAF1F0", "cool": "#C9D8DA", "ink": "#1B2220", "accent": "#2F6B4F",
        },
        "C 苔原自然 (natural)": {
            "paper": "#F4F0E4", "moss": "#8C9B7B", "clay": "#BFA98B", "pine": "#2F4A3B", "ink": "#1A1D19",
        },
        "D 磨砂墨玉 (frosted)": {
            "milk": "#F7F3EA", "frost": "#DCD5C7", "slate": "#6B6F6A", "ink": "#20241F", "red": "#A33B2A",
        },
    }
    for name, pal in palettes.items():
        print(f"\n  {name}")
        cs = list(pal.items())
        for k, v in cs:
            L, aa, bb = hex2lab(v)
            print(f"   {k:8s} {v}  L*={L:5.1f} C*={np.hypot(aa,bb):5.1f} h={np.degrees(np.arctan2(bb,aa))%360:5.0f}")
        # sorted lightness ladder deltas
        order = sorted(cs, key=lambda t: -hex2lab(t[1])[0])
        print("   ladder:", " -> ".join(f"{k}({hex2lab(v)[0]:.0f})" for k, v in order))
        for i in range(len(order) - 1):
            L1 = hex2lab(order[i][1])[0]
            L2 = hex2lab(order[i + 1][1])[0]
            print(f"     dL* {order[i][0]}->{order[i+1][0]} = {abs(L1-L2):.1f}")

    print("\n### D. proposed token table verification")
    # final recommendation
    final = {
        "bg-0 (paper)": "#F6F2E8",
        "bg-1 (paper raised)": "#FFFCF3",
        "bg-2 (paper sunken)": "#E8E1D1",
        "glass-1 (milk 62%)": composite("#FFFDF7", 0.62, "#C8BFAC"),
        "glass-2 (frost 52%)": composite("#FDFCF8", 0.52, "#8E8778"),
        "glass-3 (cool 44%)": composite("#DCE9EA", 0.44, "#5C6660"),
        "ink field": "#1B1A16",
    }
    for k, v in final.items():
        L, aa, bb = hex2lab(v)
        print(f"  {k:20s} {v}  L*={L:5.1f} C*={np.hypot(aa,bb):5.1f} h={np.degrees(np.arctan2(bb,aa))%360:5.0f} cr-paper={contrast(v,'#F6F2E8')}")

    texts = {
        "t1": "#1A1915",
        "t2": "#3F3C35",
        "t3": "#6B665B",
        "t4": "#8F897B",
    }
    for k, v in texts.items():
        L, aa, bb = hex2lab(v)
        print(f"  text {k} {v} L*={L:5.1f} contrast on paper {contrast(v,'#F6F2E8')} on bg1 {contrast(v,'#FFFCF3')}")

    accents = {"accent-red": "#B03A2E", "accent-pine": "#2F5C46", "state-warn": "#B4661F", "state-ok": "#3F6B4B", "state-err": "#9E3226"}
    for k, v in accents.items():
        L, aa, bb = hex2lab(v)
        print(f"  {k:12s} {v} L*={L:5.1f} C*={np.hypot(aa,bb):5.1f} contrast-on-paper {contrast(v,'#F6F2E8')}")


if __name__ == "__main__":
    main()
