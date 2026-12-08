"""把自托管中文字体裁成「本项目真正用到的字」，从 1.23 MB 降到 ~330 KB。

来源：`frontend/app/**/*.tsx`、`frontend/components/**/*.tsx` 的静态文案
      + `backend/data/*.db` 里真实会话的模型输出（messages/audits/briefs）。
产物：`frontend/public/fonts/Noto*SC-*.subset.woff2`

注意：这是**有损**裁剪。语料外的新字会回落到系统字体（PingFang SC / 微软雅黑），
表现为个别生僻字字形略不同，不影响可读性。想彻底避免就该回到全量字体或改 unicode-range 分片。
重新生成只需在本文件所在目录执行 `python scripts/assets/subset_fonts.py`。
"""
from __future__ import annotations

import pathlib
import sqlite3
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
FONT_DIR = FRONTEND / "public" / "fonts"
SRC_DIR = pathlib.Path(__file__).resolve().parent / "fonts"  # 全量源字体缓存（0.5/0.7 MB 各一个）
TEXT_COLUMNS = {
    "content", "report_json", "questions_json", "dimension_states_json",
    "payload_json", "value", "text", "answer", "summary",
}
PUNCT = "　、。，．·；：？！…—–（）【】《》「」『』〔〕%‰°×÷±≤≥→←↑↓✓✕•①②③④⑤⑥⑦⑧⑨⑩"


def static_chars() -> set[str]:
    chars: set[str] = set()
    for pattern in ("app/**/*.tsx", "components/**/*.tsx"):
        for path in FRONTEND.glob(pattern):
            chars |= set(path.read_text(encoding="utf-8", errors="ignore"))
    return chars


def corpus_chars() -> set[str]:
    chars: set[str] = set()
    for db_path in (ROOT / "backend" / "data").glob("*.db"):
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        except sqlite3.Error:
            continue
        try:
            tables = [r[0] for r in conn.execute("select name from sqlite_master where type='table'")]
            for table in tables:
                columns = [r[1] for r in conn.execute(f"pragma table_info({table})")]
                for column in columns:
                    if column not in TEXT_COLUMNS:
                        continue
                    try:
                        for (value,) in conn.execute(f"select {column} from {table} limit 500"):
                            if isinstance(value, str):
                                chars |= set(value)
                    except sqlite3.Error:
                        continue
        finally:
            conn.close()
    return chars


def keepable(chars: set[str]) -> set[str]:
    return {
        c for c in chars
        if 0x20 <= ord(c) <= 0x7E or 0x4E00 <= ord(c) <= 0x9FFF or c in PUNCT
    }


def main() -> int:
    chars = keepable(static_chars() | corpus_chars())
    text_file = ROOT / ".ardot" / "tmp" / "subset_chars.txt"
    text_file.parent.mkdir(parents=True, exist_ok=True)
    text_file.write_text("".join(sorted(chars)), encoding="utf-8")
    cjk = sum(1 for c in chars if "\u4e00" <= c <= "\u9fff")
    print(f"chars={len(chars)} cjk={cjk}")

    targets = [
        ("NotoSansSC-400.woff2", "NotoSansSC-400.subset.woff2"),
        ("NotoSerifSC-600.woff2", "NotoSerifSC-600.subset.woff2"),
    ]
    for src_name, out_name in targets:
        src = SRC_DIR / src_name
        if not src.exists():
            src = FONT_DIR / src_name
        if not src.exists():
            print(f"skip {src_name}: 源字体不存在；把全量 woff2 放到 {SRC_DIR} 后重跑")
            continue
        out = FONT_DIR / out_name
        cmd = [
            sys.executable, "-m", "fontTools.subset", str(src),
            f"--text-file={text_file}", "--flavor=woff2",
            f"--output-file={out}", "--layout-features=*", "--no-hinting",
        ]
        subprocess.run(cmd, check=True)
        print(f"{out_name}: {out.stat().st_size / 1024:.0f} KB（源 {src.stat().st_size / 1024:.0f} KB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
