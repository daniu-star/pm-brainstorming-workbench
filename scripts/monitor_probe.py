#!/usr/bin/env python
"""匿名监控探针（第 58 批）：不用登录就能判断线上「能不能干活」。

背景：``/health`` 只回一行状态，Worker 卡死、快照连续失败这类「能跑但坏了」
的问题在外面完全看不见；``/health/detail`` 以前对匿名 401，第三方探活（Uptime
Kuma / 云监控 / cron）没法用。第 58 批起 ``/health/detail`` 对匿名开放脱敏子集，
这个脚本就是那个子集的消费者。若部署方把匿名视图关掉
（``HEALTH_DETAIL_ANONYMOUS=false``），detail 会返回 401，本脚本把它记为
``detail="protected"``，只按 ``/health/ready`` 判定健康——策略选择不是故障。

用法：

    python scripts/monitor_probe.py                      # 探线上
    python scripts/monitor_probe.py --base http://127.0.0.1:8001
    python scripts/monitor_probe.py --json               # 机器可读（喂监控系统）
    python scripts/monitor_probe.py --budget 5000        # 单次请求超时（毫秒）

退出码：0 = 健康；1 = 降级（有 worker 卡死 / 持久化退化 / ready 非 ok）；2 = 连不上。
输出刻意全 ASCII，避免 Windows GBK 控制台报 UnicodeEncodeError。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

DEFAULT_BASE = "https://www.brainstorming.top/backend"
USER_AGENT = "pm-monitor-probe/1"


def _get(url: str, timeout: float) -> tuple[int, dict]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", "replace") or "{}"
        try:
            return response.status, json.loads(raw)
        except json.JSONDecodeError:
            return response.status, {"raw": raw[:200]}


def collect(base: str, timeout: float) -> dict:
    base = base.rstrip("/")
    out: dict = {"base": base}
    try:
        status, ready = _get(f"{base}/health/ready", timeout)
    except urllib.error.HTTPError as exc:
        status, ready = exc.code, {}
        try:
            ready = json.loads(exc.read().decode("utf-8", "replace") or "{}")
        except json.JSONDecodeError:
            ready = {}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        out["unreachable"] = f"{type(exc).__name__}: {exc}"
        return out

    out["ready_status"] = status
    out["ready"] = ready.get("status")
    out["persistent"] = ready.get("persistent")
    persistence = ready.get("persistence") or {}
    out["persistence_kind"] = persistence.get("kind")
    out["worst_case_loss_seconds"] = persistence.get("worst_case_loss_seconds")

    try:
        detail_status, detail = _get(f"{base}/health/detail", timeout)
    except urllib.error.HTTPError as exc:
        out["detail_status"] = exc.code
        out["detail"] = None
        if exc.code == 401:
            # 第 61 批：部署方可以把匿名诊断视图关掉（HEALTH_DETAIL_ANONYMOUS=false）。
            # 这时 401 是「策略选择」而不是故障，探针只按 /health/ready 判定。
            out["detail"] = "protected"
            out["detail_protected"] = True
        return out
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        out["detail_status"] = 0
        out["detail_error"] = f"{type(exc).__name__}: {exc}"
        return out

    out["detail_status"] = detail_status
    out["view"] = detail.get("view")
    out["detail"] = detail.get("status")
    worker = detail.get("worker") or {}
    out["worker"] = {
        "db": worker.get("db"),
        "running_runs": worker.get("running_runs"),
        "queued_runs": worker.get("queued_runs"),
        "heartbeat_age_seconds": worker.get("heartbeat_age_seconds"),
        "stalled": worker.get("stalled"),
        "hint": worker.get("hint"),
    }
    queues = detail.get("queues") or {}
    out["queues"] = {
        "queued": queues.get("queued"),
        "running": queues.get("running"),
        "oldest_queued_age_seconds": queues.get("oldest_queued_age_seconds"),
    }
    out["sandbox_enabled"] = (detail.get("sandbox") or {}).get("enabled")
    return out


def problems(report: dict) -> list[str]:
    found: list[str] = []
    if report.get("unreachable"):
        found.append(f"unreachable: {report['unreachable']}")
        return found
    if report.get("ready_status") != 200 or report.get("ready") != "ok":
        found.append(f"ready={report.get('ready')} status={report.get('ready_status')}")
    if report.get("persistent") is False:
        found.append("persistent=false（重启会丢数据）")
    if report.get("detail") not in (None, "ok", "protected"):
        found.append(f"detail={report.get('detail')}")
    worker = report.get("worker") or {}
    if worker.get("stalled"):
        found.append(f"worker stalled: {worker.get('hint')}")
    if worker.get("db") is False:
        found.append("worker db probe failed")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="匿名监控探针（health/ready + health/detail）")
    parser.add_argument("--base", default=DEFAULT_BASE, help="后端基地址（默认线上 /backend）")
    parser.add_argument("--budget", type=int, default=8000, help="单次请求超时，毫秒")
    parser.add_argument("--json", action="store_true", help="输出单行 JSON（供监控系统解析）")
    args = parser.parse_args()

    report = collect(args.base, args.budget / 1000.0)
    found = problems(report)
    report["ok"] = not found
    report["problems"] = found

    if args.json:
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
        return 0 if not found else (2 if report.get("unreachable") else 1)

    if report.get("unreachable"):
        print(f"[FAIL] {args.base}: {report['unreachable']}")
        return 2
    worker = report.get("worker") or {}
    line = (
        f"[{'OK  ' if not found else 'WARN'}] {args.base} "
        f"ready={report.get('ready')} detail={report.get('detail')} "
        f"view={report.get('view')} persistence={report.get('persistence_kind')} "
        f"persistent={report.get('persistent')} worker_db={worker.get('db')} "
        f"queued={worker.get('queued_runs')} running={worker.get('running_runs')} "
        f"heartbeat_age={worker.get('heartbeat_age_seconds')} stalled={worker.get('stalled')} "
        f"sandbox={report.get('sandbox_enabled')}"
    )
    print(line)
    if report.get("detail_protected"):
        print("  - detail 受保护（部署把 HEALTH_DETAIL_ANONYMOUS 关了），只按 /health/ready 判定")
    for item in found:
        print(f"  - {item}")
    return 0 if not found else 1


if __name__ == "__main__":
    sys.exit(main())
