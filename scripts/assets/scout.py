# -*- coding: utf-8 -*-
"""素材收集师 —— 给「层次感 / 通透感 / 磨砂感 / 自然感」找真素材。

三条来源，各自独立、可重复执行：
  1) commons : Wikimedia Commons 真实摄影（玻璃建筑、湿面反光、林间光斑、夜景倒影、丝绸）
  2) gen     : seedream 5.5 生成的电影感海报（玻璃、液态、光束）
  3) proc    : 纯 PIL 程序化渐变网格 / 光斑 / 噪点（无网络也能跑）

用法：
  python scripts/assets/scout.py --all
  python scripts/assets/scout.py --src commons --limit 2
  python scripts/assets/scout.py --check
"""
import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "frontend", "public", "media", "v19")
MANIFEST = os.path.join(OUT, "MANIFEST.json")
CRED = "C:/Users/13067/.dsh/.credentials.yaml"
UA = "pmbrainstorm-asset-scout/1.0 (design research; contact: local)"

COMMONS = [
    ("glass-facade", 'filetype:bitmap intitle:glass "curtain wall" building', 1),
    ("wet-asphalt", 'filetype:bitmap "wet asphalt" night reflection', 1),
    ("forest-light", 'filetype:bitmap "sunlight through trees" forest', 1),
    ("water-surface", 'filetype:bitmap "water surface" ripple macro', 1),
    ("silk-flow", 'filetype:bitmap silk fabric flowing', 1),
    ("city-bokeh", 'filetype:bitmap bokeh city lights night', 1),
]

GEN = [
    ("poster-glass-tower", "Cinematic architectural photograph, a curved frosted glass tower at dusk, "
     "warm interior lights glowing through diffused glass, deep teal sky behind, thin film grain, "
     "shallow depth of field, 35mm, no text, no people, no logos"),
    ("poster-liquid", "Macro photograph of clear liquid ripples lit from one side, amber and cyan "
     "light refracting through water onto a dark surface, fine bubbles, 85mm macro, no text, no people"),
    ("poster-veil", "Abstract photograph of translucent silk curtains backlit by warm afternoon sun, "
     "soft light shafts, suspended dust particles, muted sand and slate palette, no text, no people"),
    ("poster-night-window", "Rain droplets on a dark window at night, city bokeh beyond the glass, "
     "warm amber reflections, deep focus falloff, 50mm, no text, no people"),
]

# 程序化渐变：每屏一层「光」，不用网络
PROC = [
    ("glow-teal", "#0A1A22", "#123A46", "#2E7E8C", (0.18, 0.10)),
    ("glow-amber", "#1A1208", "#4A2C12", "#C0762C", (0.86, 0.92)),
    ("glow-violet", "#12101E", "#241E42", "#5B4E9A", (0.72, 0.14)),
    ("glow-mint", "#08160F", "#123528", "#4E8F6B", (0.10, 0.88)),
]


def curl_json(url):
    r = subprocess.run(["curl", "-sS", "--max-time", "40", "-A", UA, url],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not r.stdout:
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def curl_bytes(url):
    r = subprocess.run(["curl", "-sS", "-L", "--max-time", "60", "-A", UA, url],
                       capture_output=True)
    if r.returncode != 0 or len(r.stdout) < 8000:
        return None
    return r.stdout


def save(key, data, extra):
    from PIL import Image
    import io as _io
    try:
        im = Image.open(_io.BytesIO(data)).convert("RGB")
    except Exception:
        return None
    path = os.path.join(OUT, key + ".jpg")
    w = 1600
    if im.width > w:
        im = im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)
    im.save(path, "JPEG", quality=82, optimize=True, progressive=True)
    meta = {"id": key, "bytes": os.path.getsize(path), "size": list(im.size),
            "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]}
    meta.update(extra)
    return meta


def do_commons(limit):
    out = []
    for key, term, n in COMMONS[:max(0, limit)]:
        url = ("https://commons.wikimedia.org/w/api.php?action=query&format=json"
               "&generator=search&gsrsearch=" + term.replace(" ", "%20")
               + "&gsrlimit=" + str(n) + "&gsrnamespace=6"
               "&prop=imageinfo&iiprop=url|extmetadata&iiurlwidth=1800")
        d = curl_json(url)
        pages = ((d or {}).get("query") or {}).get("pages") or {}
        got = False
        for _, p in pages.items():
            info = (p.get("imageinfo") or [{}])[0]
            src = info.get("thumburl") or info.get("url") or ""
            if not src.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png")):
                continue
            data = curl_bytes(src)
            if not data:
                continue
            md = (info.get("extmetadata") or {})
            artist = (md.get("Artist") or {}).get("value", "")
            lic = (md.get("LicenseShortName") or {}).get("value", "")
            meta = save(key, data, {"kind": "photo", "origin": "wikimedia",
                                    "title": p.get("title", ""), "author": artist[:120],
                                    "license": lic, "source": src})
            if meta:
                out.append(meta)
                got = True
                break
        print("commons", key, "ok" if got else "miss", flush=True)
        time.sleep(1.5)
    return out


def _key():
    for line in open(CRED, encoding="utf-8"):
        if line.strip().startswith("ZHINAO_API_KEY"):
            return line.split(":", 1)[1].strip().strip("\"'")
    return ""


def do_gen(limit):
    import base64
    out = []
    key = _key()
    for name, prompt in GEN[:max(0, limit)]:
        body = json.dumps({"model": "bytedance/doubao-seedream-5.5", "prompt": prompt,
                           "size": "2K", "response_format": "url", "watermark": False})
        p = subprocess.run(["curl", "-sS", "--max-time", "180", "-X", "POST",
                            "https://api.360.cn/v1/images/generations",
                            "-H", "Content-Type: application/json",
                            "-H", "Authorization: Bearer " + key, "-d", body],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        try:
            d = json.loads(p.stdout)
            item = (d.get("data") or [{}])[0]
            url = item.get("url") or ""
            if url.startswith("data:") and ";base64," in url:
                data = base64.b64decode(url.split(";base64,", 1)[1])
            else:
                data = curl_bytes(url) if url else None
            meta = save(name, data, {"kind": "poster", "origin": "seedream-5.5",
                                     "model": item.get("model", ""), "prompt": prompt}) if data else None
        except Exception as exc:
            print("gen", name, "err", exc, flush=True)
            meta = None
        print("gen", name, "ok" if meta else "miss", flush=True)
        if meta:
            out.append(meta)
    return out


def do_proc():
    """程序化渐变 + 光斑 + 噪点：层次感的底，不依赖网络。"""
    from PIL import Image, ImageFilter
    import numpy as np
    out = []
    random.seed(7)
    for name, c0, c1, c2, (gx, gy) in PROC:
        w, h = 1600, 1000
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        x /= w
        y /= h
        d = np.sqrt(((x - gx) * 1.6) ** 2 + ((y - gy) * 1.1) ** 2)
        t = np.clip(d / 0.95, 0, 1) ** 1.35
        c0a = np.array([int(c0[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
        c1a = np.array([int(c1[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
        c2a = np.array([int(c2[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
        mid = 0.5
        col = np.where((t < mid)[..., None], c1a + (c0a - c1a) * (1 - t / mid)[..., None],
                       c1a + (c2a - c1a) * ((t - mid) / (1 - mid))[..., None])
        # 第二层：斜向光带
        band = np.exp(-((x * 0.8 + y * 0.55 - 0.42) ** 2) / 0.006) * 0.16
        col = col + (np.array([1.0, 1.0, 1.0], dtype=np.float32) * band[..., None] * 255 * 0.5)
        img = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8))
        img = img.filter(ImageFilter.GaussianBlur(0.8))
        # 颗粒
        noise = (np.random.default_rng(11).normal(0, 3.2, (h, w, 1))).repeat(3, axis=2)
        arr = np.clip(np.asarray(img, dtype=np.float32) + noise, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr)
        path = os.path.join(OUT, name + ".jpg")
        img.save(path, "JPEG", quality=86, optimize=True)
        out.append({"id": name, "kind": "glow", "origin": "procedural-pil",
                    "bytes": os.path.getsize(path), "size": [w, h],
                    "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]})
        print("proc", name, "ok", flush=True)
    return out


def load():
    if not os.path.exists(MANIFEST):
        return {}
    return {i["id"]: i for i in json.load(open(MANIFEST, encoding="utf-8"))["assets"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="all", choices=["all", "commons", "gen", "proc"])
    ap.add_argument("--limit", type=int, default=99)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        m = load()
        for k, v in sorted(m.items()):
            p = os.path.join(OUT, k + ".jpg")
            print("%-22s %-8s %6d KB  %s" % (k, v["origin"], v["bytes"] // 1024,
                                             "OK" if os.path.exists(p) else "MISSING"))
        print("total", len(m), "assets")
        return 0
    if not os.path.isdir(OUT):
        os.makedirs(OUT, exist_ok=True)
    rows = []
    if a.src in ("all", "commons"):
        rows += do_commons(a.limit)
    if a.src in ("all", "gen"):
        rows += do_gen(a.limit)
    if a.src in ("all", "proc"):
        rows += do_proc()
    m = load()
    for r in rows:
        m[r["id"]] = r
    json.dump({"assets": [m[k] for k in sorted(m)]}, open(MANIFEST, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    total = sum(v["bytes"] for v in m.values())
    print("saved", len(rows), "new /", len(m), "total,", total // 1024, "KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
