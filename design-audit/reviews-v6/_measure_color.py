# -*- coding: utf-8 -*-
"""Measure colour statistics of the v18 (校样纸·红笔) screenshots. v2.

Adds: k-means palette layers, background-only analysis, L-band mass table,
accent detection (ink / red / green), and chroma-gradient readouts.
Read-only. Run: python design-audit/reviews-v6/_measure_color.py
"""
import json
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
    c = np.asarray(rgb, dtype=np.float32) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = lin @ LAB_M.T / np.array([0.95047, 1.0, 1.08883])
    eps, kap = 216 / 24389, 24389 / 27
    f = np.where(xyz > eps, np.cbrt(xyz), (kap * xyz + 16) / 116)
    return 116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])


def hexof(rgb):
    r, g, b = [int(round(min(255, max(0, v)))) for v in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def pct(a, qs):
    return {f"p{q:02d}": round(float(np.percentile(a, q)), 2) for q in qs}


def kmeans_lab(lab_pts, k=8, iters=18, seed=3):
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(lab_pts), k, replace=False)
    cen = lab_pts[idx].copy()
    for _ in range(iters):
        d = ((lab_pts[:, None, :] - cen[None, :, :]) ** 2).sum(axis=2)
        lab_id = d.argmin(axis=1)
        for j in range(k):
            m = lab_id == j
            if m.any():
                cen[j] = lab_pts[m].mean(axis=0)
    d = ((lab_pts[:, None, :] - cen[None, :, :]) ** 2).sum(axis=2)
    lab_id = d.argmin(axis=1)
    masses = np.bincount(lab_id, minlength=k) / len(lab_pts)
    order = np.argsort(-masses)
    return cen[order], masses[order]


def measure(name, path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    rgb = np.asarray(im, dtype=np.float32)
    L, A, B = to_lab(rgb)
    C = np.sqrt(A**2 + B**2)
    hue = (np.degrees(np.arctan2(B, A)) + 360.0) % 360.0
    fL, fA, fB, fC, fh = (x.ravel() for x in (L, A, B, C, hue))

    # --- hue buckets on chromatic mass (C>=8)
    cm = fC >= 8
    bins = np.arange(0, 361, 30)
    cnt, _ = np.histogram(fh[cm], bins=bins)
    hue_pct = {f"{bins[i]}-{bins[i+1]}": round(float(cnt[i]) / max(cm.sum(), 1) * 100, 1) for i in range(12)}

    # --- chroma / lightness quantiles
    Lq = pct(fL, [5, 10, 25, 50, 75, 90, 95])
    Cq = pct(fC, [5, 25, 50, 75, 95, 99])

    # --- L band mass (10-unit bands)
    bands = {}
    for lo in range(0, 100, 10):
        m = ((fL >= lo) & (fL < lo + 10)).mean() * 100
        if m >= 0.5:
            bands[f"{lo}-{lo+10}"] = round(float(m), 1)

    # --- dominant colour + flatness
    flat = rgb.reshape(-1, 3)
    med_rgb = np.median(flat, axis=0)
    dE = np.sqrt(((flat - med_rgb) ** 2).sum(axis=1))
    flat_share = float((dE < 8).mean() * 100)
    dead = float(((fC < 5.0) & (fL > 85.0)).mean() * 100)

    # --- background-only mask: uniform 16x16 blocks (no text/edges)
    bh, bw = h // 16, w // 16
    blk = L[: bh * 16, : bw * 16].reshape(bh, 16, bw, 16).transpose(0, 2, 1, 3)
    bstd = blk.reshape(bh, bw, -1).std(axis=2)
    bg_mask_blocks = bstd < 1.2
    bgm = np.repeat(np.repeat(bg_mask_blocks, 16, axis=0), 16, axis=1)
    bgm = np.pad(bgm, ((0, h - bgm.shape[0]), (0, w - bgm.shape[1])), constant_values=False)
    bgL, bgB = L[bgm], B[bgm]
    bg_share = float(bgm.mean() * 100)
    bg_Lq = pct(bgL, [5, 50, 95]) if bgL.size else {}
    bg_Bq = pct(bgB, [5, 50, 95]) if bgB.size else {}
    # vertical gradient inside background-only pixels (row means)
    rowL = np.array([L[y][bgm[y]].mean() if bgm[y].any() else np.nan for y in range(h)])
    ok = ~np.isnan(rowL)
    if ok.sum() > 10:
        yy = np.arange(h)[ok]
        slope = float(np.polyfit(yy, rowL[ok], 1)[0] * 100)
        grad = float(rowL[ok][-1] - rowL[ok][0])
    else:
        slope, grad = float("nan"), float("nan")

    # --- palette layers via k-means in LAB (subsample)
    step = max(1, len(fL) // 60000)
    pts = np.stack([fL[::step], fA[::step], fB[::step]], axis=1)
    cen, mass = kmeans_lab(pts, k=8)
    layers = []
    for c, m in zip(cen, mass):
        Lv, Av, Bv = c
        lin = (np.array([Lv, Av, Bv]))
        # back to sRGB
        fy = (Lv + 16) / 116
        fx = Av / 500 + fy
        fz = fy - Bv / 200
        xyz = np.where(
            fy**3 > 216 / 24389,
            np.array([fx, fy, fz]) ** 3,
            (116 * np.array([fx, fy, fz]) - 16) / (24389 / 27),
        )
        xyz = xyz * np.array([0.95047, 1.0, 1.08883])
        m2 = np.linalg.inv(LAB_M)
        lrgb = m2 @ xyz
        lrgb = np.clip(lrgb, 0, 1)
        srgb = np.where(lrgb <= 0.0031308, 12.92 * lrgb, 1.055 * np.power(lrgb, 1 / 2.4) - 0.055)
        layers.append(
            {
                "hex": hexof(srgb * 255),
                "L": round(float(Lv), 1),
                "C": round(float(np.hypot(Av, Bv)), 1),
                "hue": round(float((np.degrees(np.arctan2(Bv, Av)) + 360) % 360), 0),
                "mass": round(float(m) * 100, 1),
            }
        )

    # --- accents
    ink = float((fL < 35).mean() * 100)
    # brick red: hue 25-55, C>=25
    red = float((((fh >= 22) & (fh <= 58)) & (fC >= 25)).mean() * 100)
    green = float((((fh >= 100) & (fh <= 175)) & (fC >= 18)).mean() * 100)
    # any cool pixels at all (hue 200-300, C>=8)
    cool = float((((fh >= 190) & (fh <= 310)) & (fC >= 8)).mean() * 100)
    warm = float((((fh >= 20) & (fh < 110)) & (fC >= 8)).mean() * 100)

    # --- texture
    tex_share = float((bstd > 3.0).mean() * 100)
    tex_med = float(np.median(bstd))

    # --- how many distinct L levels does the eye get? (bands >=2% mass)
    levels = [k for k, v in bands.items() if v >= 2.0]

    # --- region grid 8x5 medians
    cellL = np.array(
        [[float(np.median(L[r * h // 5:(r + 1) * h // 5, c * w // 8:(c + 1) * w // 8])) for c in range(8)] for r in range(5)]
    )
    cellC = np.array(
        [[float(np.median(C[r * h // 5:(r + 1) * h // 5, c * w // 8:(c + 1) * w // 8])) for c in range(8)] for r in range(5)]
    )

    return {
        "screen": name,
        "size": [w, h],
        "median_rgb": hexof(med_rgb),
        "Lq": Lq,
        "Cq": Cq,
        "L_range_p05_p95": round(Lq["p95"] - Lq["p05"], 1),
        "L_range_p25_p75": round(Lq["p75"] - Lq["p25"], 1),
        "bands": bands,
        "levels_2pct": len(levels),
        "hue_pct": {k: v for k, v in hue_pct.items() if v > 0.5},
        "chromatic_share": round(float(cm.mean() * 100), 1),
        "warm_share": round(warm, 2),
        "cool_share": round(cool, 2),
        "dead_neutral": round(dead, 1),
        "flat_share": round(flat_share, 1),
        "bg_share": round(bg_share, 1),
        "bg_Lq": bg_Lq,
        "bg_Bq": bg_Bq,
        "bg_slope_per100": round(slope, 2),
        "bg_grad_total": round(grad, 2),
        "ink_share": round(ink, 2),
        "red_share": round(red, 3),
        "green_share": round(green, 3),
        "texture_share": round(tex_share, 1),
        "texture_med": round(tex_med, 2),
        "layers": layers,
        "gridL": [[round(float(v), 1) for v in row] for row in cellL],
        "gridC": [[round(float(v), 1) for v in row] for row in cellC],
    }


def main():
    res = []
    for name, fn in SHOTS:
        p = os.path.join(PROTO, fn)
        if not os.path.exists(p):
            print("MISSING", p)
            continue
        res.append(measure(name, p))

    out = os.path.join(os.path.dirname(__file__), "_measure.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)

    for r in res:
        print("=" * 74)
        print(r["screen"], r["size"], "median", r["median_rgb"])
        print(" Lq:", r["Lq"], " range05-95:", r["L_range_p05_p95"], " range25-75:", r["L_range_p25_p75"])
        print(" Cq:", r["Cq"])
        print(" Lbands:", r["bands"], " levels(>=2%):", r["levels_2pct"])
        print(" hue%:", r["hue_pct"], " chromatic%:", r["chromatic_share"])
        print(" warm%:", r["warm_share"], " cool%:", r["cool_share"], " dead-neutral%:", r["dead_neutral"], " flat<8%:", r["flat_share"])
        print(" bg-only: share%", r["bg_share"], "Lq", r["bg_Lq"], "b*", r["bg_Bq"], "gradient", r["bg_grad_total"], "slope", r["bg_slope_per100"])
        print(" ink%:", r["ink_share"], " red%:", r["red_share"], " green%:", r["green_share"], " texture:", r["texture_share"], "/", r["texture_med"])
        print(" layers:")
        for L in r["layers"]:
            print(f"   {L['hex']}  L={L['L']:5.1f} C={L['C']:5.1f} h={L['hue']:5.0f}  {L['mass']:5.1f}%")
        print(" gridL:")
        for row in r["gridL"]:
            print("   ", row)
    print("\nwrote", out)


if __name__ == "__main__":
    main()
