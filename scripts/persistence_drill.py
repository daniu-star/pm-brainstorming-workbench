#!/usr/bin/env python
"""持久化演练：证明「快照能恢复数据」这件事可以复跑（第 49 批，R5 P0-1）。

两个阶段，都可独立执行：

1. **本地阶段**（默认执行，不联网）：临时 SQLite → 写入标记行 → 生成快照文本 →
   删库 → 从快照恢复 → 断言标记行还在。证明 codec + restore 链路本身正确。
2. **线上阶段**（``--remote``，可选 ``--restart``）：读 ``/health/ready`` 断言
   ``persistence.kind == snapshot``、``durable == true``、快照上传新鲜；再查私有
   dataset 里 ``app.db.gz.b64`` 的 lastModified 是否在容忍窗口内。
   加 ``--restart`` 时先触发 Space 重启，等 ``RUNNING`` 后复查：重启后仍在上传
   （``uploads`` 从 0 重新计数且 ``last_ok_age_seconds`` 很小）= 容器重建后
   「恢复快照 → 启动 → 继续快照」闭环成立。

用法::

    python scripts/persistence_drill.py                       # 只跑本地阶段
    python scripts/persistence_drill.py --remote \
        --base https://www.brainstorming.top/backend           # 线上只读检查
    python scripts/persistence_drill.py --remote --restart     # 含重启（需要 HF token）

退出码 0 = 全部断言通过（打印 ``PERSISTENCE_DRILL_OK``）。
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

HF_API = "https://huggingface.co"


def _ok(label: str, detail: str = "") -> None:
    print(f"[OK] {label}" + (f" — {detail}" if detail else ""))


def _fail(label: str, detail: str = "") -> None:
    print(f"[X] {label}" + (f" — {detail}" if detail else ""))


def local_roundtrip() -> bool:
    """临时库 → 快照文本 → 删库 → 恢复 → 校验行数据。"""

    from core import db_snapshot

    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "app.db"
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE marker (id INTEGER PRIMARY KEY, note TEXT)")
            conn.execute("INSERT INTO marker (note) VALUES ('drill-49')")
            conn.commit()
        finally:
            conn.close()

        # 与上传链路一致：先做一致性拷贝（WAL 下直接读可能拿到半截库），再编码。
        copy = path.with_suffix(".snapshot")
        size = db_snapshot.copy_sqlite_consistent(path, copy)
        text = db_snapshot.encode_snapshot(copy.read_bytes())
        path.unlink()
        assert not path.exists(), "临时库应已被删除"
        path.write_bytes(db_snapshot.decode_snapshot(text))

        conn = sqlite3.connect(str(path))
        try:
            rows = [row[0] for row in conn.execute("SELECT note FROM marker")]
        finally:
            conn.close()
        if rows != ["drill-49"]:
            _fail("本地快照往返", f"恢复出来的行不一致：{rows}")
            return False
        _ok("本地快照往返", f"{size} 字节库，恢复后标记行完整")
        return True


def _git_credential_token(host: str = "huggingface.co") -> str | None:
    """从 git 凭据助手取 HF token（本机部署脚本就是用它 push 的）。

    这样演练脚本不需要额外配置：能 push 的机器就能跑完整演练。
    """

    try:
        result = subprocess.run(
            ["git", "credential", "fill"],
            input=f"protocol=https\nhost={host}\n\n",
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
            value = line[len("password=") :].strip()
            return value or None
    return None


def _get_json(url: str, token: str | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(url)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=45) as response:  # noqa: S310
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, {"raw": body[:200]}
    except Exception as exc:  # noqa: BLE001 - 演练脚本要打印原因而不是崩栈
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def _post(url: str, token: str, body: bytes = b"") -> tuple[int, dict]:
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=90) as response:  # noqa: S310
            text = response.read().decode("utf-8", "replace")
            return response.status, json.loads(text) if text.strip() else {}
    except urllib.error.HTTPError as exc:
        return exc.code, {"raw": exc.read().decode("utf-8", "replace")[:200]}
    except Exception as exc:  # noqa: BLE001
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def check_readiness(base: str, *, expect_durable: bool = True) -> dict | None:
    base = base.rstrip("/")
    status, body = _get_json(f"{base}/health/ready")
    if status != 200:
        _fail("读取 /health/ready", f"HTTP {status} {body}")
        return None
    persistence = body.get("persistence") or {}
    snapshot = persistence.get("snapshot") or {}
    problems = []
    if persistence.get("kind") != "snapshot":
        problems.append(f"persistence.kind={persistence.get('kind')!r}（应为 snapshot）")
    if expect_durable and not persistence.get("durable"):
        problems.append(f"durable={persistence.get('durable')!r}")
    if not snapshot.get("enabled"):
        problems.append("snapshot.enabled=false")
    interval = int(snapshot.get("interval_seconds") or 120)
    age = snapshot.get("last_ok_age_seconds")
    if snapshot.get("uploads", 0) < 1:
        problems.append("snapshot.uploads=0（还没有成功上传过）")
    if age is not None and age > interval * 3:
        problems.append(f"last_ok_age_seconds={age} 超过 3×interval={interval * 3}")
    if snapshot.get("stale"):
        problems.append(f"stale=true（last_error={snapshot.get('last_error')}）")
    if problems:
        _fail("/health/ready 持久化断言", "；".join(problems))
        return None
    _ok(
        "/health/ready 持久化断言",
        f"kind=snapshot durable=true uploads={snapshot.get('uploads')} "
        f"failures={snapshot.get('failures')} retries={snapshot.get('retries')} "
        f"last_ok_age={age}s",
    )
    _ok("顶层 status", f"{body.get('status')!r}（持久化退化时应为 degraded）")
    return body


def check_dataset(repo: str, token: str | None) -> bool:
    """用 dataset 最新 commit 的时间判断快照新鲜度（resolve/列表都不带时间）。"""

    if not token:
        print("[SKIP] 快照新鲜度 — 没有 HF token（可设 DB_SNAPSHOT_TOKEN 或登录 git 凭据）")
        return True
    status, body = _get_json(f"{HF_API}/api/datasets/{repo}/commits/main", token=token)
    if status != 200 or not isinstance(body, list) or not body:
        _fail("读取 dataset 提交历史", f"HTTP {status} {str(body)[:160]}")
        return False
    latest = body[0]
    raw = str(latest.get("date") or latest.get("createdAt") or "")
    title = str(latest.get("title") or "")
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        stamp = stamp.astimezone(timezone.utc)
    except ValueError:
        _fail("解析提交时间", raw)
        return False
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    if "db snapshot" not in title:
        _fail("最新提交不是快照", f"title={title!r} date={raw}")
        return False
    if age > 360:
        _fail("快照新鲜度", f"最新快照提交距今 {age:.0f}s（>360s）")
        return False
    _ok("快照新鲜度", f"最新提交 {raw} 距今 {age:.0f}s（{title[:40]}）")
    return True


def restart_space(repo: str, token: str, *, timeout_seconds: int = 600) -> bool:
    status, body = _post(f"{HF_API}/api/spaces/{repo}/restart", token)
    if status not in (200, 201):
        _fail("触发 Space 重启", f"HTTP {status} {body}")
        return False
    _ok("触发 Space 重启", f"HTTP {status}")
    deadline = time.time() + timeout_seconds
    last_stage = ""
    while time.time() < deadline:
        status, body = _get_json(f"{HF_API}/api/spaces/{repo}", token=token)
        stage = str(body.get("runtime", {}).get("stage") or body.get("stage") or "")
        if stage and stage != last_stage:
            print(f"    … Space stage={stage}")
            last_stage = stage
        if stage == "RUNNING":
            _ok("Space 回到 RUNNING", f"用时 {timeout_seconds - int(deadline - time.time())}s")
            return True
        if stage in {"RUNTIME_ERROR", "BUILD_ERROR", "CONFIG_ERROR"}:
            _fail("Space 启动失败", stage)
            return False
        time.sleep(10)
    _fail("等待 Space 重启", f"{timeout_seconds}s 内没有 RUNNING")
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="持久化演练（快照恢复是否真的成立）")
    parser.add_argument("--remote", action="store_true", help="额外跑线上只读检查")
    parser.add_argument(
        "--base",
        default=os.environ.get("DRILL_BASE_URL", "https://www.brainstorming.top/backend"),
        help="线上后端基址（默认走 Vercel 反代）",
    )
    parser.add_argument("--repo", default="123chenjunliang/pm-brainstorm-db", help="私有 dataset")
    parser.add_argument("--space", default="123chenjunliang/pm-brainstorm-workbench", help="Space id")
    parser.add_argument("--restart", action="store_true", help="真的重启 Space（需要 HF token）")
    parser.add_argument("--skip-local", action="store_true", help="跳过本地往返阶段")
    args = parser.parse_args(argv)

    failures = 0
    if not args.skip_local:
        failures += 0 if local_roundtrip() else 1

    if args.remote:
        token = (
            os.environ.get("DB_SNAPSHOT_TOKEN")
            or os.environ.get("DB_SYNC_TOKEN")
            or os.environ.get("HF_TOKEN")
            or os.environ.get("HF_API_TOKEN")
            or _git_credential_token()
        )
        before = check_readiness(args.base)
        if before is None:
            failures += 1
        elif not check_dataset(args.repo, token):
            failures += 1
        if args.restart:
            if not token:
                _fail("触发重启", "缺少 HF token（DB_SNAPSHOT_TOKEN/DB_SYNC_TOKEN/HF_TOKEN）")
                failures += 1
            elif restart_space(args.space, token):
                # 重启后容器会清空 SQLite、从 dataset 恢复，再重新上传：
                # 因此 uploads 归零后必须重新 >= 1，且 last_ok_age 很小。
                restarted = None
                deadline = time.time() + 300
                while time.time() < deadline:
                    restarted = check_readiness(args.base)
                    if restarted is not None:
                        break
                    time.sleep(15)
                if restarted is None:
                    failures += 1
                else:
                    snapshot = restarted["persistence"]["snapshot"]
                    _ok(
                        "重启后仍在快照",
                        f"uploads={snapshot.get('uploads')} last_ok_age={snapshot.get('last_ok_age_seconds')}s",
                    )
            else:
                failures += 1

    if failures:
        print(f"PERSISTENCE_DRILL_FAILED failures={failures}")
        return 1
    print("PERSISTENCE_DRILL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
