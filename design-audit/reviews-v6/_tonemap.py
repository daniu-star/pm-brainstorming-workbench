# -*- coding: utf-8 -*-
"""ASCII tone map + red anchors + paper-texture sigma (read-only)."""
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


def main():
    for name, fn in SHOTS:
        p = os.path.join(PROTO, fn)
        im = Image.open(p).convert("RGB")
        a = np.asarray(im, dtype=np.float64)
        h, w, _ = a.shape
        L, A, B = to_lab(a)
        C = np.hypot(A, B)
        hue = (np.degrees(np.arctan2(B, A)) + 360) % 360

        # red anchors (brick red family), report as bands
        red = (hue >= 18) & (hue <= 48) & (C >= 35)
        ys, xs = np.where(red)
        print("=" * 70)
        print(name, f"{w}x{h}", "red px %.2f%%" % (red.mean() * 100))
        if len(ys):
            # cluster by row gaps
            order = np.argsort(ys)
            ys2, xs2 = ys[order], xs[order]
            groups, start = [], 0
            for i in range(1, len(ys2)):
                if ys2[i] - ys2[i - 1] > 6:
                    groups.append((start, i - 1))
                    start = i
            groups.append((start, len(ys2) - 1))
            groups.sort(key=lambda g: -(g[1] - g[0]))
            for g0, g1 in groups[:5]:
                gy, gx = ys2[g0:g1 + 1], xs2[g0:g1 + 1]
                print(f"  red band x {gx.min():4d}-{gx.max():4d}  y {gy.min():4d}-{gy.max():4d}  n={len(gy)}")

        # ASCII tone map 40 x 15
        GW, GH = 40, 15
        chars = []
        for r in range(GH):
            row = ""
            for c in range(GW):
                ys_ = slice(r * h // GH, (r + 1) * h // GH)
                xs_ = slice(c * w // GW, (c + 1) * w // GW)
                Lm = np.median(L[ys_, xs_])
                Cm = np.median(C[ys_, xs_])
                if Lm < 30:
                    row += "#"
                elif Lm < 55:
                    row += "%"
                elif Lm < 80:
                    row += "+"
                elif Lm < 90:
                    row += "-"
                else:
                    row += "."
            chars.append(row)
        print("  tone map ( . =L>90  - =80-90  + =55-80  % =30-55  # =<30 )")
        for r, row in enumerate(chars):
            print(f"  y{r*60:4d} |{row}|")

        # paper texture sigma: largest uniform paper patch (L>92, C<8), 96x96 tiles
        paper = (L > 92) & (C < 9)
        best = None
        for ty in range(0, h - 96, 48):
            for tx in range(0, w - 96, 48):
                t = paper[ty:ty + 96, tx:tx + 96]
                if t.mean() > 0.97:
                    s = float(L[ty:ty + 96, tx:tx + 96].std())
                    if best is None or s < best[0]:
                        best = (s, tx, ty)
        if best:
            s, tx, ty = best
            patch = L[ty:ty + 96, tx:tx + 96]
            print(f"  paper texture: quietest 96x96 patch at ({tx},{ty}) sigma_L = {s:.2f}  range {patch.min():.1f}-{patch.max():.1f}")


if __name__ == "__main__":
    main()
