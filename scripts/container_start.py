"""容器内的进程编排：同一个镜像里同时拉起 API 与 Run Worker（第 40 批部署）。

为什么需要它：V4 的运行模型是「API 只落库、Worker 领取执行」（ADR-04），
本机靠 ``start.bat`` 起三个进程。Hugging Face Space 这类单容器平台只能跑一个
前台进程，因此用一个轻量启动器把两个 Python 进程托管起来：
Worker 先起（避免命令排队无消费者），API 继承前台。

设计约束：
* 只用标准库，避免给镜像增加依赖；
* 先建表再起 Worker：Worker 的 ``tick()`` 直接查 ``runs`` 表，不会自己 create_all，
  本机是靠 ``scripts/launch.ps1`` 单独跑一次 ``initialize_database()``——容器里没有
  这一步，所以启动器自己补上（否则日志里会一直刷 ``no such table: runs``）；
* 任一子进程退出就整体退出，交给平台的重启策略处理（不要留半死状态）；
* 收到 SIGTERM/SIGINT 时先让子进程优雅收尾，超时才强杀；
* 本地可跑（Windows 也可），便于在没有 Docker 的环境里验证容器行为。

用法::

    python scripts/container_start.py --port 7860
    python scripts/container_start.py --port 8099 --no-worker   # 只验 API
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time

#: 收到终止信号后等待子进程退出的秒数；超时直接 kill -9。
#: 第 155 批把 15s 调到 30s：Worker 收尾时可能正处在一次模型调用 / 写库 / 快照上传
#: 的中途，15s 常在落盘前被硬杀（下次启动要重跑或留下 interrupted）；平台通常给
#: 30s 左右宽限，这里对齐平台，仍给 `_terminate` 的 finally 兜底强杀留出余量。
SHUTDOWN_GRACE_SECONDS = 30.0

#: 默认信任的代理来源（第 155 批 / 09-server P1）：原默认 ``*`` 会信任任意
#: ``X-Forwarded-For``，端口可直连时伪造 XFF 即可绕过登录/验证码限流并污染审计
#: 日志；改为只信任回环 + 私网网段（容器平台前置代理都落在这些网段），需要时用
#: 环境变量 ``FORWARDED_ALLOW_IPS`` 或 ``--forwarded-allow-ips`` 显式覆盖。
DEFAULT_FORWARDED_ALLOW_IPS = "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"


def _default_forwarded_allow_ips() -> str:
    """``--forwarded-allow-ips`` 的默认值：环境变量可覆盖，空值回落安全默认。"""

    return (os.environ.get("FORWARDED_ALLOW_IPS") or "").strip() or DEFAULT_FORWARDED_ALLOW_IPS


def _prepare_database(*, app_dir: str) -> int:
    """恢复远端快照 + 幂等建表，Worker 起来前必须完成。

    顺序很关键：**先恢复、后建表**。``initialize_database()`` 会在空目录上直接
    ``CREATE TABLE``，一旦先跑它，本地库就「非空」了，快照恢复会被跳过（第 46 批
    踩过的坑）。未配置 ``DB_SNAPSHOT_REPO`` 时 ``restore_snapshot`` 是 no-op。

    返回子进程退出码；非 0 表示建表失败（缺依赖/目录不可写），调用方应整体失败。
    """
    code = (
        "from core.db_snapshot import restore_snapshot, snapshot_config;"
        " print('[container] snapshot restore:', restore_snapshot(snapshot_config()), flush=True);"
        "from repositories.database import initialize_database;"
        " initialize_database(); print('[container] db-ready', flush=True)"
    )
    print("[container] prepare database", flush=True)
    proc = subprocess.run([sys.executable, "-c", code], cwd=app_dir)
    return proc.returncode


def _spawn(module_args: list[str], *, cwd: str) -> subprocess.Popen:
    """以当前解释器拉起一个模块进程，stdout/stderr 直接继承（平台会收集日志）。"""
    cmd = [sys.executable, *module_args]
    print(f"[container] start {' '.join(module_args)}", flush=True)
    return subprocess.Popen(cmd, cwd=cwd)


def _terminate(procs: list[subprocess.Popen]) -> None:
    for proc in procs:
        if proc.poll() is None:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001 - 已退出/句柄失效都不该影响收尾
                pass
    deadline = time.time() + SHUTDOWN_GRACE_SECONDS
    for proc in procs:
        remaining = max(0.1, deadline - time.time())
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动 API + Run Worker")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT") or os.environ.get("BACKEND_PORT") or "7860"),
        help="API 监听端口（默认取 PORT / BACKEND_PORT，再回落 7860）",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("BACKEND_HOST", "0.0.0.0"),
        help="API 监听地址",
    )
    parser.add_argument("--no-worker", action="store_true", help="只起 API（调试用）")
    parser.add_argument(
        "--forwarded-allow-ips",
        default=_default_forwarded_allow_ips(),
        help=(
            "信任哪些代理的 X-Forwarded-For（默认只信任回环 + 私网网段；"
            "容器平台前置代理不在私网时用 FORWARDED_ALLOW_IPS 或本参数覆盖）"
        ),
    )
    parser.add_argument(
        "--app-dir",
        default=os.getcwd(),
        help="Python 包根目录（镜像里就是 /app）",
    )
    args = parser.parse_args(argv)

    procs: list[subprocess.Popen] = []
    exit_code = 0

    def _handle_signal(signum, _frame):  # noqa: ANN001 - 信号处理签名固定
        print(f"[container] received signal {signum}, shutting down", flush=True)
        _terminate(procs)
        raise SystemExit(0)

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_signal)
            except (ValueError, OSError):  # 非主线程/平台不支持时忽略
                pass

    try:
        rc = _prepare_database(app_dir=args.app_dir)
        if rc != 0:
            print(f"[container] database init failed code={rc}", flush=True)
            return rc or 1
        if not args.no_worker:
            procs.append(_spawn(["-m", "workers.run_worker"], cwd=args.app_dir))
            # 让 Worker 先完成恢复，再开 API 端口，避免首请求踩空库。
            time.sleep(1.5)
        # --proxy-headers / --forwarded-allow-ips：容器平台（HF Space 等）在应用前面还有
        # 一层代理，不开这两项时 request.client.host 永远是代理地址，登录限流会退化为
        # 全站共享一个额度（任何人打满 10 次/小时，所有人都无法登录）。
        api = _spawn(
            [
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                args.host,
                "--port",
                str(args.port),
                "--proxy-headers",
                "--forwarded-allow-ips",
                args.forwarded_allow_ips,
            ],
            cwd=args.app_dir,
        )
        procs.append(api)

        while True:
            for proc in procs:
                code = proc.poll()
                if code is not None:
                    print(f"[container] child exit pid={proc.pid} code={code}", flush=True)
                    exit_code = code or 1
                    return exit_code
            time.sleep(1.0)
    finally:
        _terminate(procs)


if __name__ == "__main__":
    sys.exit(main())
