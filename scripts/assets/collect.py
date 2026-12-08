#!/usr/bin/env python
"""素材收集师 —— 可重复执行的素材管线。

把「好看的海报 / 底板 / 纹理 / 环境视频」收进 `frontend/public/media/`，
并为每一条素材写入许可记录（`MANIFEST.json`），保证可追溯、可替换、可复核。

三条来源：
  1. seedream 5.5（360 网关）—— 定制的编辑台底板与纹理，提示词在 SLOTS 里；
  2. Wikimedia Commons —— 真实纪实照片（CC 授权，记录 author/license/page）；
  3. ffmpeg —— 把静态底板合成为 8 秒 Ken Burns 环境循环（网关视频端点不可轮询）。

用法：
    python scripts/assets/collect.py --plates          # 生成 4 张底板
    python scripts/assets/collect.py --textures        # 生成 3 张纹理
    python scripts/assets/collect.py --commons         # 下载 2 张纪实照片
    python scripts/assets/collect.py --video           # 由底板合成环境循环
    python scripts/assets/collect.py --all             # 全部

    python scripts/assets/collect.py --check           # 只校验清单完整性

输出目录：frontend/public/media/（webp 资产 + MANIFEST.json + PLACEHOLDER.md）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "media"
TMP = ROOT / ".ardot" / "tmp" / "assets"
MANIFEST = OUT / "MANIFEST.json"

CRED = pathlib.Path(r"C:/Users/13067/.dsh/.credentials.yaml")
ENDPOINT = "https://api.360.cn/v1/images/generations"
MODEL = "bytedance/doubao-seedream-5.5"
FFMPEG = "ffmpeg"

# ---------------------------------------------------------------- 提示词槽位
# 统一摄影语言：单盏暖灯、深色木板、胶片颗粒、浅景深、无文字、无人物、
# 无水印、不是 3D 渲染。这是「夜间编辑部」母题的材质来源。
STYLE = (
    "editorial photography, single warm tungsten desk lamp as the only light source, "
    "deep charcoal and warm wood tones, soft falloff into darkness, subtle 35mm film grain, "
    "shallow depth of field, quiet and precise mood, no text, no letters, no watermark, "
    "no people, no neon, not a 3d render, not an illustration"
)

SLOTS = [
    {
        "id": "plate-proof-desk",
        "kind": "plate",
        "size": "2400x1600",
        "prompt": "a late-night proofreading desk seen from a low angle: scattered printed pages, "
        "a red pencil, a folded newspaper, a single warm lamp pooling light on the paper, "
        "the rest of the room falling into shadow, " + STYLE,
        "note": "落地页与产品页底板：校样台",
    },
    {
        "id": "plate-night-window",
        "kind": "plate",
        "size": "2400x1600",
        "prompt": "rain running down a dark window at night, cold city bokeh outside, "
        "the edge of a desk and a lamp glow reflected in the glass, "
        "warm interior light against cold blue outside, " + STYLE,
        "note": "工作台与审计页底板：夜窗",
    },
    {
        "id": "plate-paper-stack",
        "kind": "plate",
        "size": "2400x1600",
        "prompt": "macro of a stack of slightly curled printed sheets on a dark wooden desk, "
        "raking warm light across the paper fibers and one sharp shadow edge, " + STYLE,
        "note": "报告与档案页底板：纸堆",
    },
    {
        "id": "plate-typewriter",
        "kind": "plate",
        "size": "2400x1600",
        "prompt": "an old mechanical typewriter half in shadow on a wooden desk, "
        "one key catching the lamp, dust visible in the light beam, " + STYLE,
        "note": "闭环与设置页底板：打字机",
    },
    {
        "id": "tex-paper-fiber",
        "kind": "texture",
        "size": "1200x1200",
        "prompt": "extreme macro of uncoated paper fiber, warm off-white, raking light, "
        "no text, no objects, flat texture only, photographic",
        "note": "纸纤维纹理，用于报告底纹（multiply 叠加）",
    },
    {
        "id": "tex-ink-wash",
        "kind": "texture",
        "size": "1200x1200",
        "prompt": "a faint ink wash smudge on paper, uneven edges, charcoal black on warm paper, "
        "no text, flat texture only, photographic",
        "note": "墨迹纹理，用于分区之间（低透明度）",
    },
    {
        "id": "tex-lamp-flare",
        "kind": "texture",
        "size": "1200x1200",
        "prompt": "a soft warm lens flare from a single lamp seen through a dirty lens, "
        "orange falloff to black, no objects, flat texture only, photographic",
        "note": "暖光斑纹理，用于光标聚光灯与 hero 叠光",
    },
]

COMMONS = [
    {
        "id": "doc-paper-scan",
        "query": "paper texture scan",
        "note": "纪实：纸张扫描（Wikimedia Commons，CC）——报告与档案页的真实纸纹",
        "prefer": 2400,
    },
    {
        "id": "doc-letterpress",
        "query": "letterpress type case",
        "note": "纪实：活字字盘（Wikimedia Commons，CC）——编辑部母题的第二块真实材质",
        "prefer": 2200,
    },
    {
        "id": "doc-reading-room",
        "query": "reading room library interior",
        "note": "纪实：阅览室（Wikimedia Commons，CC）——落地页档案区的背景",
        "prefer": 2200,
    },
]


def api_key() -> str:
    import yaml

    return yaml.safe_load(CRED.read_text(encoding="utf-8"))["refs"]["ZHINAO_API_KEY"]


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------- 生成（seedream）
def seedream(prompt: str, size: str, key: str, tries: int = 4) -> bytes:
    body = {"model": MODEL, "prompt": prompt, "size": size, "response_format": "url"}
    last = ""
    for i in range(tries):
        req = urllib.request.Request(
            ENDPOINT,
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                payload = json.loads(r.read().decode("utf-8"))
            url = (payload.get("data") or [{}])[0].get("url")
            if not url:
                raise RuntimeError(f"no url: {str(payload)[:160]}")
            with urllib.request.urlopen(url, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:160]}"
        except Exception as e:  # noqa: BLE001 - 网关抖动是常态
            last = f"{type(e).__name__}: {e}"
        wait = 6 * (2**i)
        log(f"    retry {i + 1}/{tries} in {wait}s — {last}")
        time.sleep(wait)
    raise RuntimeError(f"seedream failed for {prompt[:40]}…: {last}")


# ---------------------------------------------------------------- 下载（Commons）
def curl_json(url: str, timeout: int = 60) -> dict:
    """本机 python 的 SSL 根证书过期，Commons 走 curl（schannel 自带根证书）。"""
    out = subprocess.run(
        ["curl", "-sS", "-m", str(timeout), "-A", "pm-brainstorm-asset-scout/1.0", url],
        capture_output=True,
        check=True,
    ).stdout
    return json.loads(out.decode("utf-8", "replace"))


def curl_bytes(url: str, timeout: int = 120) -> bytes:
    return subprocess.run(
        ["curl", "-sS", "-L", "-m", str(timeout), "-A", "pm-brainstorm-asset-scout/1.0", url],
        capture_output=True,
        check=True,
    ).stdout


def commons_search(query: str, prefer: int) -> dict | None:
    """返回最合适的一张：宽 ≥ prefer 一半、且是 jpg/png。"""
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"filetype:bitmap {query}",
        "gsrnamespace": "6",
        "gsrlimit": "12",
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata",
        "iiurlwidth": str(prefer),
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    data = curl_json(url)
    pages = ((data.get("query") or {}).get("pages") or {}).values()
    best = None
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        title = (p.get("title") or "").lower()
        # generator=search 返回的 imageinfo 常常不带 mime，按扩展名判断
        if not title.endswith((".jpg", ".jpeg", ".png")):
            continue
        w = info.get("width") or 0
        if w < prefer * 0.5:
            continue
        score = min(w, prefer)
        if best is None or score > best[0]:
            meta = (info.get("extmetadata") or {})
            best = (
                score,
                {
                    "url": info.get("thumburl") or info.get("url"),
                    "page": info.get("descriptionurl"),
                    "width": info.get("width"),
                    "height": info.get("height"),
                    "author": _meta(meta, "Artist") or "Unknown",
                    "license": _meta(meta, "LicenseShortName") or "See page",
                },
            )
    return best[1] if best else None


def _meta(ext: dict, key: str) -> str:
    raw = ((ext.get(key) or {}).get("value") or "").strip()
    # 去掉简单的 HTML 标签与外链
    out, depth = [], 0
    for ch in raw:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return "".join(out).strip()[:120]


# ---------------------------------------------------------------- 编码（ffmpeg）
def to_webp(src: pathlib.Path, dst: pathlib.Path, quality: int = 74, max_w: int = 0) -> None:
    """转 webp。优先 Pillow（本机 ffmpeg 无 libwebp 编码器），失败再退回 ffmpeg。"""
    try:
        from PIL import Image

        with Image.open(src) as im:
            im = im.convert("RGB")
            if max_w and im.width > max_w:
                im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
            im.save(dst, "WEBP", quality=quality, method=6)
        return
    except ImportError:
        pass
    vf = f"scale={max_w}:-2" if max_w else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-i", str(src), "-vf", vf,
         "-c:v", "libwebp", "-quality", str(quality), "-compression_level", "6", str(dst)],
        check=True,
    )


def make_video(src: pathlib.Path, dst: pathlib.Path, seconds: int = 8) -> None:
    """Ken Burns：慢推 + 轻微横移，24fps，无音轨。"""
    frames = seconds * 24
    vf = (
        f"scale=2400:-2,"
        f"zoompan=z='min(zoom+0.00045,1.16)':"
        f"x='iw/2-(iw/zoom/2)+sin(on/110)*10':"
        f"y='ih/2-(ih/zoom/2)+cos(on/130)*7':"
        f"d={frames}:s=1280x720:fps=24,format=yuv420p"
    )
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-loop", "1", "-i", str(src),
         "-vf", vf, "-t", str(seconds), "-c:v", "libx264", "-preset", "slow",
         "-crf", "30", "-movflags", "+faststart", "-an", str(dst)],
        check=True,
    )


# ---------------------------------------------------------------- 清单
def load_manifest() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {"version": 1, "generated": {}, "items": []}


def save_manifest(m: dict) -> None:
    MANIFEST.write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def record(m: dict, item: dict) -> None:
    m["items"] = [i for i in m["items"] if i["id"] != item["id"]]
    m["items"].append(item)
    m["items"].sort(key=lambda i: i["id"])
    save_manifest(m)


def file_facts(p: pathlib.Path) -> dict:
    return {
        "file": p.name,
        "bytes": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest()[:16],
    }


# ---------------------------------------------------------------- 子命令
def cmd_plates() -> int:
    key = api_key()
    for slot in [s for s in SLOTS if s["kind"] == "plate"]:
        raw = TMP / f"{slot['id']}.jpg"
        webp = OUT / f"{slot['id']}.webp"
        if webp.exists() and webp.stat().st_size > 20_000:
            log(f"  skip {slot['id']} (exists)")
            continue
        log(f"  gen  {slot['id']} …")
        t0 = time.time()
        raw.write_bytes(seedream(slot["prompt"], slot["size"], key))
        to_webp(raw, webp, quality=72, max_w=2400)
        log(f"  done {slot['id']} {webp.stat().st_size // 1024}KB in {time.time() - t0:.1f}s")
        record(load_manifest(), {
            "id": slot["id"], "kind": "plate", "origin": "seedream-5.5",
            "model": MODEL, "prompt": slot["prompt"], "note": slot["note"],
            "license": "AI generated (self-owned, no third-party rights)",
            **file_facts(webp),
        })
    return 0


def cmd_textures() -> int:
    key = api_key()
    for slot in [s for s in SLOTS if s["kind"] == "texture"]:
        raw = TMP / f"{slot['id']}.jpg"
        webp = OUT / f"{slot['id']}.webp"
        if webp.exists() and webp.stat().st_size > 8_000:
            log(f"  skip {slot['id']} (exists)")
            continue
        log(f"  gen  {slot['id']} …")
        raw.write_bytes(seedream(slot["prompt"], slot["size"], key))
        to_webp(raw, webp, quality=68, max_w=1200)
        log(f"  done {slot['id']} {webp.stat().st_size // 1024}KB")
        record(load_manifest(), {
            "id": slot["id"], "kind": "texture", "origin": "seedream-5.5",
            "model": MODEL, "prompt": slot["prompt"], "note": slot["note"],
            "license": "AI generated (self-owned, no third-party rights)",
            **file_facts(webp),
        })
    return 0


def cmd_commons() -> int:
    for spec in COMMONS:
        webp = OUT / f"{spec['id']}.webp"
        if webp.exists() and webp.stat().st_size > 20_000:
            log(f"  skip {spec['id']} (exists)")
            continue
        log(f"  find {spec['id']} — {spec['query']}")
        hit = commons_search(spec["query"], spec["prefer"])
        if not hit:
            log(f"  miss {spec['id']} (no candidate ≥ {spec['prefer'] // 2}px)")
            continue
        raw = TMP / f"{spec['id']}.jpg"
        raw.write_bytes(curl_bytes(hit["url"]))
        to_webp(raw, webp, quality=74, max_w=2400)
        log(f"  done {spec['id']} {webp.stat().st_size // 1024}KB — {hit['license']}")
        record(load_manifest(), {
            "id": spec["id"], "kind": "documentary", "origin": "wikimedia-commons",
            "note": spec["note"], "source": hit["page"], "author": hit["author"],
            "license": hit["license"], "upstream_size": f"{hit['width']}x{hit['height']}",
            **file_facts(webp),
        })
    return 0


def cmd_video() -> int:
    # 用生成时的原始 jpg 做片源（本机 ffmpeg 无 webp 解码器兜底）
    src = TMP / "plate-night-window.jpg"
    if not src.exists():
        log("  skip video: .ardot/tmp/assets/plate-night-window.jpg missing (run --plates first)")
        return 1
    dst = OUT / "loop-night-desk.mp4"
    if dst.exists() and dst.stat().st_size > 50_000:
        log(f"  skip {dst.name} (exists)")
        return 0
    log("  encode loop-night-desk.mp4 …")
    make_video(src, dst, seconds=8)
    log(f"  done {dst.name} {dst.stat().st_size // 1024}KB")
    record(load_manifest(), {
        "id": "loop-night-desk", "kind": "ambient-loop", "origin": "ffmpeg-ken-burns",
        "from": "plate-night-window", "seconds": 8, "resolution": "1280x720",
        "note": "落地页 hero 环境层；reduced-motion / save-data 时只保留 poster",
        "license": "derived from self-owned plate",
        **file_facts(dst),
    })
    return 0


def cmd_rehash() -> int:
    """资产被重新压缩后，按磁盘真实字节回写清单（保留 license/source/prompt）。"""
    m = load_manifest()
    for item in m["items"]:
        p = OUT / item["file"]
        if not p.exists():
            continue
        item["bytes"] = p.stat().st_size
        item["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        try:
            from PIL import Image

            with Image.open(p) as im:
                item["size"] = f"{im.width}x{im.height}"
        except Exception:  # noqa: BLE001
            pass
    save_manifest(m)
    log(f"  rehash {len(m['items'])} item(s)")
    return 0


def cmd_check() -> int:
    m = load_manifest()
    if not m["items"]:
        log("MANIFEST empty")
        return 1
    missing = [i["file"] for i in m["items"] if not (OUT / i["file"]).exists()]
    no_license = [i["id"] for i in m["items"] if not i.get("license")]
    total = sum(i.get("bytes", 0) for i in m["items"])
    log(f"items={len(m['items'])} total={total // 1024}KB")
    if missing:
        log(f"MISSING FILES: {missing}")
    if no_license:
        log(f"NO LICENSE: {no_license}")
    log("OK" if not missing and not no_license else "FAILED")
    return 0 if not missing and not no_license else 1


def write_placeholder() -> None:
    m = load_manifest()
    lines = [
        "# 素材占位色（防布局抖动）",
        "",
        "首帧加载前用这些颜色撑住版面，避免 CLS。取值为每张图的主色。",
        "",
        "| 文件 | 占位色 | 用途 |",
        "|---|---|---|",
    ]
    from PIL import Image

    for item in m["items"]:
        p = OUT / item["file"]
        if not p.exists() or p.suffix == ".mp4":
            continue
        im = Image.open(p).convert("RGB").resize((1, 1), Image.BOX)
        hexv = "#{:02x}{:02x}{:02x}".format(*im.getpixel((0, 0)))
        lines.append(f"| {item['file']} | `{hexv}` | {item.get('note', '')} |")
    (OUT / "PLACEHOLDER.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="素材收集师")
    parser.add_argument("--plates", action="store_true")
    parser.add_argument("--textures", action="store_true")
    parser.add_argument("--commons", action="store_true")
    parser.add_argument("--video", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--rehash", action="store_true")
    args = parser.parse_args()
    if not any(vars(args).values()):
        parser.print_help()
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    m = load_manifest()
    m["generated"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ffmpeg": _ffmpeg_version()}
    save_manifest(m)

    if args.rehash:
        cmd_rehash()
    if args.check:
        return cmd_check()
    if args.all or args.plates:
        cmd_plates()
    if args.all or args.textures:
        cmd_textures()
    if args.all or args.commons:
        cmd_commons()
    if args.all or args.video:
        cmd_video()
    write_placeholder()
    return cmd_check()


def _ffmpeg_version() -> str:
    try:
        out = subprocess.run([FFMPEG, "-version"], capture_output=True, text=True, timeout=20)
        return (out.stdout or "").splitlines()[0].strip()
    except Exception:  # noqa: BLE001
        return "unavailable"


if __name__ == "__main__":
    sys.exit(main())
