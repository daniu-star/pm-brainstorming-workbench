#!/usr/bin/env python
"""把 SQLite 库整库搬到外部 Postgres（第 62 批）。

为什么需要这个脚本：把 ``DATABASE_URL`` 指向 Postgres 只能让**新**写入进 Postgres，
线上已有的会话/消息/审计/共享还留在 SQLite 快照里。这个脚本按外键依赖顺序把
所有表复制过去，复制完再核对行数，避免「切了库但用户的历史不见了」。

典型用法（本机先跑，再切 Space 的 ``DATABASE_URL``）::

    # 1) 从线上快照下载最新 app.db（或直接用本地 backend/data/app.db）
    python scripts/persistence_drill.py --download-only --out backup/app.db

    # 2) 迁到托管 Postgres（连接串直接贴平台给的，脚本会纠正驱动名）
    python scripts/migrate_sqlite_to_postgres.py \
        --source backup/app.db \
        --target "postgresql://user:pass@host/db?sslmode=require"

    # 3) 想先看会搬多少行、不写目标库
    python scripts/migrate_sqlite_to_postgres.py --source backup/app.db --target "$DATABASE_URL" --dry-run

    # 4) 目标库已有数据、确认要覆盖（按外键逆序清空后重灌）
    python scripts/migrate_sqlite_to_postgres.py ... --truncate

退出码：0 = 迁移并核对通过（打印 ``MIGRATE_OK``）；1 = 迁移失败/行数不一致；
2 = 参数或连接问题。全程 ASCII 输出，避免 Windows GBK 控制台报 UnicodeEncodeError。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:  # pragma: no cover - 脚本直接执行时走这里
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import (  # noqa: E402
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    Numeric,
    String,
    Time,
    create_engine,
    func,
    select,
)
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from repositories.database import (  # noqa: E402
    Base,
    initialize_database,
    normalize_database_url,
)

DEFAULT_SOURCE_DB = BACKEND / "data" / "app.db"


def _as_url(value: str) -> str:
    """``--source`` 既接受连接串也接受文件路径。"""

    raw = (value or "").strip()
    if "://" in raw:
        return normalize_database_url(raw)
    path = Path(raw).expanduser()
    return "sqlite+pysqlite:///" + path.as_posix()


def _readonly_sqlite_url(url: str) -> str:
    """以只读方式打开源 SQLite，避免迁移脚本反过来改坏线上库。

    SQLAlchemy 的 SQLite URI 形式是 ``sqlite+pysqlite:///file:<path>?mode=ro&uri=true``
    （``uri=true`` 缺了的话，``file:`` 会被当成文件名的一部分，报
    ``unable to open database file``）。
    """

    if not url.startswith("sqlite+pysqlite:///"):
        return url
    raw = url[len("sqlite+pysqlite:///") :]
    if raw.startswith("file:") or raw == ":memory:":
        return url
    path = urllib.parse.unquote(raw)
    return "sqlite+pysqlite:///file:" + path + "?mode=ro&uri=true"


def _parse_datetime(value: str) -> datetime | None:
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return parsed


def coerce_value(value, column):  # noqa: ANN001 - SQLAlchemy Column 类型在运行期才知道
    """按目标列类型纠正 SQLite 里的宽松值（0/1 布尔、文本数字、ISO 时间）。"""

    if value is None:
        return None
    column_type = column.type
    if isinstance(column_type, Boolean):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "t", "yes", "y", "on")
        return bool(value)
    if isinstance(column_type, Integer):
        if isinstance(value, str):
            text = value.strip()
            return int(text) if text else None
        return int(value)
    if isinstance(column_type, Float):
        if isinstance(value, str):
            text = value.strip()
            return float(text) if text else None
        return float(value)
    if isinstance(column_type, Numeric):
        if isinstance(value, str):
            text = value.strip()
            return Decimal(text) if text else None
        return Decimal(str(value))
    if isinstance(column_type, DateTime):
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            return _parse_datetime(value)
        return value
    if isinstance(column_type, Date):
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, str):
            parsed = _parse_datetime(value)
            return parsed.date() if parsed else None
        return value
    if isinstance(column_type, Time):
        if isinstance(value, time):
            return value
        if isinstance(value, str):
            return time.fromisoformat(value.strip())
        return value
    if isinstance(column_type, String):
        return value if isinstance(value, str) else str(value)
    return value  # JSON / Text / 其他：交给驱动


def _row_to_dict(row, table):  # noqa: ANN001
    return {column.name: coerce_value(row._mapping[column.name], column) for column in table.columns}


def _count(engine, table) -> int:  # noqa: ANN001
    with engine.connect() as conn:
        return int(conn.execute(select(func.count()).select_from(table)).scalar_one())


def copy_all(
    source_url: str,
    target_url: str,
    *,
    truncate: bool = False,
    batch: int = 500,
    dry_run: bool = False,
    log=print,
) -> dict[str, int]:
    """复制全部表并核对行数；返回 ``{表名: 行数}``。"""

    source_url = normalize_database_url(source_url)
    target_url = normalize_database_url(target_url)
    if source_url == target_url:
        raise RuntimeError("源库与目标库是同一个 URL，拒绝自我迁移")

    source = create_engine(_readonly_sqlite_url(source_url), future=True)
    target = create_engine(target_url, future=True, pool_pre_ping=True)
    tables = list(Base.metadata.sorted_tables)
    try:
        return _copy_tables(source, target, tables, truncate=truncate, batch=batch, dry_run=dry_run, log=log)
    finally:
        # Windows 上不释放连接会锁住 sqlite 文件（测试临时目录删不掉），也避免脚本
        # 退出后 PG 连接悬挂到托管库的连接上限。
        source.dispose()
        target.dispose()


def _copy_tables(source, target, tables, *, truncate: bool, batch: int, dry_run: bool, log) -> dict[str, int]:  # noqa: ANN001
    if dry_run:
        counts = {table.name: _count(source, table) for table in tables}
        log("[dry-run] source rows: " + ", ".join(f"{name}={n}" for name, n in counts.items() if n))
        log(f"[dry-run] total={sum(counts.values())} tables={len(tables)} (未写入目标库)")
        return counts

    initialize_database(target)

    existing = sum(_count(target, table) for table in tables)
    if existing and not truncate:
        raise RuntimeError(
            f"目标库已有 {existing} 行数据；确认要覆盖请加 --truncate，"
            "或换一个空库（例如 Neon 新建 branch）"
        )
    if truncate:
        log(f"[truncate] 目标库现有 {existing} 行，按外键逆序清空")
        with target.begin() as conn:
            for table in reversed(tables):
                conn.execute(table.delete())

    counts: dict[str, int] = {}
    for table in tables:
        total = 0
        with source.connect() as read_conn:
            result = read_conn.execution_options(stream_results=True).execute(select(table))
            while True:
                chunk = result.fetchmany(max(1, batch))
                if not chunk:
                    break
                payload = [_row_to_dict(row, table) for row in chunk]
                with target.begin() as write_conn:
                    write_conn.execute(table.insert(), payload)
                total += len(payload)
        counts[table.name] = total
        if total:
            log(f"  {table.name}: {total}")

    problems: list[str] = []
    for table in tables:
        expected = _count(source, table)
        actual = _count(target, table)
        if expected != actual:
            problems.append(f"{table.name}: source={expected} target={actual}")
    if problems:
        raise RuntimeError("行数核对失败: " + "; ".join(problems))

    log(f"MIGRATE_OK tables={len(tables)} rows={sum(counts.values())}")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把 SQLite 库整库迁移到外部 Postgres")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE_DB), help="源 SQLite 路径或连接串")
    parser.add_argument("--target", default=os.environ.get("DATABASE_URL", ""), help="目标 Postgres 连接串（默认读 DATABASE_URL）")
    parser.add_argument("--truncate", action="store_true", help="目标库已有数据时先按外键逆序清空")
    parser.add_argument("--batch", type=int, default=500, help="每批写入行数（默认 500）")
    parser.add_argument("--dry-run", action="store_true", help="只统计源库行数，不写目标")
    parser.add_argument("--json", action="store_true", help="输出单行 JSON（供流水线解析）")
    args = parser.parse_args(argv)

    if not args.target:
        print("[FAIL] 缺少 --target（或环境变量 DATABASE_URL）", file=sys.stderr)
        return 2
    if not args.source:
        print("[FAIL] 缺少 --source", file=sys.stderr)
        return 2

    source_url = _as_url(args.source)
    if source_url.startswith("sqlite") and ":///" in source_url:
        raw_path = source_url.split(":///", 1)[1]
        path = Path(urllib.parse.unquote(raw_path))
        if not path.exists():
            print(f"[FAIL] 源库不存在: {path}", file=sys.stderr)
            return 2

    try:
        counts = copy_all(
            source_url,
            args.target,
            truncate=args.truncate,
            batch=max(1, args.batch),
            dry_run=args.dry_run,
        )
    except (RuntimeError, SQLAlchemyError) as exc:
        print("[FAIL] " + str(exc), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"ok": True, "tables": counts, "rows": sum(counts.values())}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
