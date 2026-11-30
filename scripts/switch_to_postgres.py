"""把「线上 dataset 快照」或「本地 SQLite」整库搬到一个外部 Postgres（零丢失切换的数据步骤）。

为什么单独一个脚本：切库最容易出的错不是建库，而是「切过去以后历史会话没了」。
本脚本把四步收敛成一条命令：

1. 取源库：默认下载私有 dataset 里最新的一份 ``app.db.gz.b64``（也可以 ``--source local``
   用本机 ``backend/data/app.db``，或 ``--source-file <path>`` 指定任意 SQLite 文件）；
2. 校验源库：``PRAGMA integrity_check`` + 关键表行数，坏快照直接拒绝；
3. 迁移：复用 ``scripts/migrate_sqlite_to_postgres.py`` 的 ``copy_all``（按外键顺序逐表复制、
   每批一个事务、结束逐表核对行数）；
4. 复核：把源/目标的关键表行数并排打印，出现任何不一致就非零退出。

用法（拿到连接串后）：

    export DATABASE_URL='postgresql://user:pass@host/db?sslmode=require'
    ./.venv/Scripts/python.exe -X utf8 scripts/switch_to_postgres.py --dry-run   # 先干跑
    ./.venv/Scripts/python.exe -X utf8 scripts/switch_to_postgres.py             # 真迁

迁移完成后再把 ``DATABASE_URL`` 配成 Space secret 并重启 Space；``/health/ready`` 应显示
``persistence.kind=external``/``durable=true`` 且不再有 ``snapshot`` 子块。回滚 = 删掉这个
secret 再重启（容器内 SQLite 会从 dataset 快照恢复，数据回到切换前最后一次快照）。

退出码：0 成功；1 迁移/复核失败；2 参数或环境问题。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from core.db_snapshot import SNAPSHOT_FILENAME, decode_snapshot  # noqa: E402
import migrate_sqlite_to_postgres as mig  # noqa: E402

HF_API = "https://huggingface.co"
DEFAULT_DATASET = "123chenjunliang/pm-brainstorm-db"
LOCAL_DB = ROOT / "backend" / "data" / "app.db"
TMP_DIR = ROOT / ".tmp_pgswitch"
TOKEN_KEYS = ("DB_SNAPSHOT_TOKEN", "DB_SYNC_TOKEN", "HF_TOKEN", "HF_API_TOKEN")

# 复核用：这些表是「用户能直接感知的数据」，搬丢了就应该失败。
KEY_TABLES = ("sessions", "messages", "product_states", "runs", "steps", "events", "loops", "audits")


def _resolve_token() -> str | None:
    for key in TOKEN_KEYS:
        value = os.environ.get(key, "").strip()
        if value:
            return value
    try:
        result = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=huggingface.co\n\n",
            capture_output=True,
            text=True,
            timeout=20,
            cwd=ROOT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if line.startswith("password="):
            return line[len("password=") :].strip() or None
    return None


def _download_snapshot(dataset: str, token: str | None, log) -> bytes:
    url = f"{HF_API}/datasets/{dataset}/resolve/main/{SNAPSHOT_FILENAME}?download=true"
    request = urllib.request.Request(url)  # noqa: S310 - 固定 https 域名
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    log(f"[1/4] 下载快照 {dataset}/{SNAPSHOT_FILENAME}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            text = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"下载快照失败：HTTP {exc.code}（私有 dataset 需要 HF token）") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"下载快照失败：{type(exc).__name__}: {exc}") from exc
    return decode_snapshot(text)


def _write_source_db(raw: bytes, log) -> Path:
    """把快照字节落成临时 SQLite，并做完整性检查。"""

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    path = TMP_DIR / "source.db"
    path.write_bytes(raw)
    conn = sqlite3.connect(path)
    try:
        integrity = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity.lower() != "ok":
            raise RuntimeError(f"快照完整性检查失败：{integrity}")
        sessions = int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
    finally:
        conn.close()
    log(f"[2/4] 源库就绪 {len(raw) // 1024} KB，integrity=ok，sessions={sessions}")
    return path


def _local_source(path: Path, log) -> Path:
    if not path.exists():
        raise RuntimeError(f"源库不存在：{path}")
    conn = sqlite3.connect(path)
    try:
        integrity = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        sessions = int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
    finally:
        conn.close()
    if integrity.lower() != "ok":
        raise RuntimeError(f"本地库完整性检查失败：{integrity}")
    log(f"[2/4] 源库就绪（本地）{path.stat().st_size // 1024} KB，integrity=ok，sessions={sessions}")
    return path


def _table_counts(url: str, tables: tuple[str, ...]) -> dict[str, int]:
    from sqlalchemy import create_engine, text

    engine = create_engine(mig.normalize_database_url(url), future=True)
    counts: dict[str, int] = {}
    try:
        with engine.connect() as conn:
            for name in tables:
                try:
                    counts[name] = int(conn.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar() or 0)
                except Exception:  # noqa: BLE001 - 表可能尚未建（例如首次迁移前）
                    counts[name] = -1
    finally:
        engine.dispose()
    return counts


def run(args, *, log=print) -> dict:
    target = args.target or os.environ.get("DATABASE_URL", "")
    if not target:
        raise SystemExit("[FAIL] 缺少 --target（或环境变量 DATABASE_URL）")
    if target.startswith("sqlite"):
        raise SystemExit("[FAIL] --target 必须是 Postgres 连接串（sqlite 不需要本脚本）")

    token = _resolve_token() if args.source == "online" else None
    if args.source == "online":
        raw = _download_snapshot(args.dataset, token, log)
        source_path = _write_source_db(raw, log)
    else:
        source_path = _local_source(Path(args.source_file) if args.source_file else LOCAL_DB, log)

    log("[3/4] 开始迁移（按外键顺序逐表复制，每批一个事务）")
    source_url = mig._as_url(str(source_path))  # noqa: SLF001 - 同仓工具函数
    counts = mig.copy_all(
        source_url,
        target,
        truncate=args.truncate,
        batch=args.batch,
        dry_run=args.dry_run,
        log=lambda msg: log(f"      {msg}"),
    )
    if args.dry_run:
        return {"dry_run": True, "counts": counts, "tables": len(counts), "rows": sum(counts.values())}

    log("[4/4] 复核关键表行数（源 vs 目标）")
    src_counts = {name: int(counts.get(name, 0)) for name in KEY_TABLES}
    tgt_counts = _table_counts(target, KEY_TABLES)
    mismatches = [f"{name}: 源 {src_counts[name]} / 目标 {tgt_counts[name]}" for name in KEY_TABLES if src_counts[name] != tgt_counts[name]]
    for name in KEY_TABLES:
        log(f"      {name:<15} 源={src_counts[name]:<6} 目标={tgt_counts[name]}")
    if mismatches:
        raise RuntimeError("迁移后行数不一致：" + "；".join(mismatches))
    log("      VERIFY_OK 关键表行数一致")
    return {"dry_run": False, "counts": counts, "tables": len(counts), "rows": sum(counts.values()), "verified": KEY_TABLES}


def print_next_steps(space: str, log=print) -> None:
    log("")
    log("下一步（把线上切到这个库）：")
    log(f"  1) 打开 https://huggingface.co/spaces/{space}/settings → Variables and secrets")
    log("  2) 新增 Secret：名称 DATABASE_URL，值就是刚才 --target 用的连接串")
    log("  3) 在 Space 页面点 Restart（或 python scripts/persistence_drill.py --restart）")
    log("  4) 验证：curl <站点>/backend/health/ready 应看到 kind=external / durable=true，且没有 snapshot 子块")
    log("  5) 回滚：删掉 DATABASE_URL secret 再重启，会自动回到 dataset 快照（数据回到切换前最后一个快照）")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把线上快照/本地 SQLite 整库迁到外部 Postgres")
    parser.add_argument("--target", default="", help="目标 Postgres 连接串（默认读 DATABASE_URL）")
    parser.add_argument("--source", choices=("online", "local"), default="online", help="online=下载私有 dataset 最新快照（默认）；local=本机 backend/data/app.db")
    parser.add_argument("--source-file", default="", help="当 --source local 时指定 SQLite 路径")
    parser.add_argument("--dataset", default=os.environ.get("DB_SNAPSHOT_REPO", DEFAULT_DATASET), help="快照所在私有 dataset")
    parser.add_argument("--space", default=os.environ.get("SPACE_ID", "123chenjunliang/pm-brainstorm-workbench"), help="上线的 Space（用于打印下一步）")
    parser.add_argument("--truncate", action="store_true", help="目标库已有数据时先清空")
    parser.add_argument("--batch", type=int, default=500, help="每批写入行数（默认 500）")
    parser.add_argument("--dry-run", action="store_true", help="只统计源库行数，不写目标")
    parser.add_argument("--json", action="store_true", help="输出单行 JSON（供流水线解析）")
    args = parser.parse_args(argv)

    console = (lambda msg: None) if args.json else print

    def log(msg: str) -> None:  # noqa: ANN001 - 简单日志口径
        if not args.json:
            print(msg, flush=True)

    try:
        result = run(args, log=log)
    except SystemExit as exc:
        print(exc.code, file=sys.stderr) if isinstance(exc.code, str) else None
        return 2
    except RuntimeError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    if args.json:
        print(json.dumps({"ok": True, **result}, ensure_ascii=False, separators=(",", ":")))
        return 0
    if result["dry_run"]:
        print(f"SWITCH_DRY_RUN_OK tables={result['tables']} rows={result['rows']}（未写入目标库）")
    else:
        print(f"SWITCH_OK tables={result['tables']} rows={result['rows']} verified={'/'.join(result['verified'])}")
        print_next_steps(args.space)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
