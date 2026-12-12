#!/usr/bin/env python
"""把历史消息正文里的内部 ID 清掉（默认只统计，不写库）。

用法：
    python scripts/assets/clean_message_ids.py --db backend/data/local_ui_review.db
    python scripts/assets/clean_message_ids.py --db path/to/app.db --apply

只改 messages 表里命中 32 位十六进制内部 ID 的行，其余行原样不动；退出码 0 表示
执行成功（是否命中不影响退出码）。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from services.text_hygiene import strip_internal_ids  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="清理历史消息里的内部 ID")
    parser.add_argument("--db", required=True, help="SQLite 数据库路径")
    parser.add_argument("--apply", action="store_true", help="真正写库（默认只统计）")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"数据库不存在：{db_path}")
        return 2

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("SELECT id, content FROM messages").fetchall()
        hits = [(row_id, content) for row_id, content in rows if content and strip_internal_ids(content) != content]
        print(f"总消息 {len(rows)} 条，命中 {len(hits)} 条")
        for row_id, content in hits[:5]:
            print(f"  - {row_id[:8]} … {strip_internal_ids(content)[:48]}")
        if not args.apply:
            print("（只统计。加 --apply 才会写回）")
            return 0
        for row_id, content in hits:
            conn.execute("UPDATE messages SET content = ? WHERE id = ?", (strip_internal_ids(content), row_id))
        conn.commit()
        print(f"已更新 {len(hits)} 条")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
