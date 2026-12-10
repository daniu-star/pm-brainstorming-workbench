# -*- coding: utf-8 -*-
"""v19 素材准备：把 v19 素材库压成 1440×900 的底图与纹理，输出 base64 片段。

方向「光穿过材料」：每屏一张真实摄影做底，明度跨度必须 ≥180。
"""
import base64
import io
import json
import os

from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "frontend", "public", "media", "v19")
OUT = os.path.join(ROOT, ".ardot", "assets", "v19")
W, H = 1440, 900

# 每屏的底图：(源 id, 裁剪焦点 x/y 0–1, 目标亮度偏移)
PLATES = {
    "landing": ("poster-veil", 0.62, 0.42, +6),
    "workbench": ("poster-glass-tower", 0.50, 0.42, +2),
    "audit": ("forest-light", 0.44, 0.38, -10),
    "report": ("silk-flow", 0.56, 0.48, +4),
    "login": ("city-bokeh", 0.50, 0.44, -6),
}

# 纹理：在整个画面上叠加的一层，用于磨砂
TEX = {"paper": "tex-paper-fiber", "glow": "glow-amber"}


def encode(im, quality=74):
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return base64.b64encode(buf.getvalue()).decode(), len(buf.getvalue())


def crop_cover(im, w, h, fx, fy):
    s = max(w / im.width, h / im.height)
    nw, nh = max(w, round(im.width * s)), max(h, round(im.height * s))
    im = im.resize((nw, nh), Image.LANCZOS)
    cx = min(max(int(nw * fx - w / 2), 0), nw - w)
    cy = min(max(int(nh * fy - h / 2), 0), nh - h)
    return im.crop((cx, cy, cx + w, cy + h))


def shift(im, delta):
    if not delta:
        return im
    from PIL import ImageEnhance
    f = 1.0 + delta / 100.0
    return ImageEnhance.Brightness(im).enhance(f)


def main():
    os.makedirs(OUT, exist_ok=True)
    manifest = {}
    for name, (src, fx, fy, d) in PLATES.items():
        p = os.path.join(SRC, src + ".jpg")
        im = crop_cover(Image.open(p).convert("RGB"), W, H, fx, fy)
        im = shift(im, d)
        b64, n = encode(im)
        manifest[name] = {"w": W, "h": H, "b64": b64}
        print("%-10s %-16s %4dKB b64=%5dKB" % (name, src, n // 1024, len(b64) // 1024), flush=True)
    # 纹理：缩到 512 做平铺
    tp = os.path.join(ROOT, "frontend", "public", "media", TEX["paper"] + ".webp")
    if not os.path.exists(tp):
        tp = os.path.join(ROOT, "frontend", "public", "media", "tex-paper-fiber.webp")
    tex = Image.open(tp).convert("L").resize((512, 512), Image.LANCZOS)
    buf = io.BytesIO()
    tex.save(buf, "PNG", optimize=True)
    manifest["_tex"] = base64.b64encode(buf.getvalue()).decode()
    print("texture png b64=%dKB" % (len(manifest["_tex"]) // 1024))
    # 磨砂颗粒：128×128 单通道噪声
    import random
    random.seed(19)
    noise = Image.new("L", (128, 128))
    noise.putdata([random.randint(0, 255) for _ in range(128 * 128)])
    buf = io.BytesIO()
    noise.save(buf, "PNG", optimize=True)
    manifest["_noise"] = base64.b64encode(buf.getvalue()).decode()
    print("noise png b64=%dKB" % (len(manifest["_noise"]) // 1024))
    io.open(os.path.join(OUT, "plates.json"), "w", encoding="utf-8").write(
        json.dumps(manifest, ensure_ascii=False))
    total = sum(len(v) for k, v in manifest.items())
    print("plates.json %d KB" % (total // 1024))


if __name__ == "__main__":
    main()
