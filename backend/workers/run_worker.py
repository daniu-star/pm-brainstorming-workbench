"""后台 Run Worker（PRD FR-03）。

独立进程运行，**不**由 FastAPI 启动（``backend/main.py`` 不会自动起 worker）。
用法（cwd = backend）::

    python -m workers.run_worker                # 常驻
    python -m workers.run_worker --once         # 跑一轮（无任务正常退出）
    python -m workers.run_worker --interval 1 --max-runs 5
    python -m workers.run_worker --worker-id w-1

每轮顺序：``recover_expired_leases`` → ``requeue_interrupted`` →
``expire_queued_runs`` → ``reconcile_control_intents``（审计结束/取消的回执）→
``compact_events``（每小时一次，清理 7 天前已终结 Run 的历史事件）→
``prune_idempotency`` / ``prune_expired_codes``（每 6 小时一次，清掉过窗的幂等记录与过期验证码）→
检查运行中数量 → ``claim_next_run`` → ``execute_run``。
收到 SIGINT 后停止领取新任务，等待当前 Run 执行完再退出。
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import sys
import threading
import time
from typing import Any, Sequence

from domain import contracts as C
from domain.contracts import utc_now_iso
from services.activity_gate import ActivityGate, DEFAULT_IDLE_AFTER_SECONDS

logger = logging.getLogger("workers.run_worker")


def _iso_days_ago(days: int) -> str:
    """当前时间往前 N 天的 UTC ISO 文本（字典序可比较）。"""

    from datetime import datetime, timedelta, timezone

    moment = datetime.now(timezone.utc) - timedelta(days=max(0, int(days)))
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _repositories():
    from repositories import run_repo

    return run_repo


def _database():
    from repositories import database

    return database


def _command_service():
    from services import command_service

    return command_service


def _run_claim():
    from repositories import run_claim

    return run_claim


def default_worker_id() -> str:
    """默认 worker id：``hostname-pid``（同一主机多进程可区分）。"""
    return f"{socket.gethostname()}-{os.getpid()}"


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )


class RunWorker:
    """串行执行器：一次领取并执行一个 Run，直到收到停止信号/达到 max_runs。

    M1 采用串行执行（同一 Worker 同时最多 1 个 Run）；``count_running_runs``
    仍是全局运行上限 ``MAX_RUNNING_RUNS`` 的必须检查，避免多 Worker 超载。
    """

    def __init__(
        self,
        *,
        worker_id: str | None = None,
        interval: float = 2.0,
        max_runs: int = 0,
        idle_after_seconds: float | None = None,
    ) -> None:
        self.worker_id = worker_id or default_worker_id()
        self.interval = max(0.1, float(interval))
        self.max_runs = max(0, int(max_runs))
        if idle_after_seconds is None:
            raw_idle = os.environ.get("WORKER_IDLE_AFTER_SECONDS", "")
            idle_after_seconds = (
                float(raw_idle) if raw_idle.strip() else DEFAULT_IDLE_AFTER_SECONDS
            )
        self.idle_after_seconds = float(idle_after_seconds)
        self._gate = ActivityGate(idle_after_seconds=self.idle_after_seconds)
        # 启动后的第一轮无条件执行：把上个容器留下的 running/queued Run 收口，
        # 不能因为「重启瞬间没有活动」把恢复逻辑也一起睡掉。
        self._boot_ticks = 1
        self._idle_logged = False
        self._idle_skips = 0
        self._stop = threading.Event()
        self.processed = 0
        self._last_compaction = 0.0
        self._last_maintenance = 0.0

    # -- 空闲闸门 ---------------------------------------------------------- #

    def should_poll(self) -> bool:
        """本轮是否应该去数据库找活干（启动首轮除外）。"""
        if self._boot_ticks > 0:
            return True
        return not self._gate.idle()

    def _note_idle(self) -> None:
        self._idle_skips += 1
        if not self._idle_logged:
            self._idle_logged = True
            logger.info(
                "event=worker.idle_pause worker=%s idle_after_seconds=%s age_seconds=%s",
                self.worker_id,
                self.idle_after_seconds,
                "unknown",
            )

    def _note_active(self) -> None:
        if self._idle_logged:
            self._idle_logged = False
            logger.info(
                "event=worker.idle_resume worker=%s idle_skips=%s",
                self.worker_id,
                self._idle_skips,
            )

    # -- 生命周期 ---------------------------------------------------------- #

    def request_stop(self) -> None:
        logger.info("event=worker.stop_requested worker=%s", self.worker_id)
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def run(self, *, once: bool = False) -> int:
        logger.info("event=worker.start worker=%s interval=%s max_runs=%s",
                    self.worker_id, self.interval, self.max_runs or "∞")
        while not self._stop.is_set():
            if self.should_poll():
                if self._boot_ticks > 0:
                    self._boot_ticks -= 1
                self._note_active()
                try:
                    claimed = self.tick()
                except Exception:  # noqa: BLE001 - 单轮失败不应杀死 Worker
                    logger.exception("event=worker.tick_failed worker=%s", self.worker_id)
                    claimed = False
            else:
                # 空闲：完全不碰数据库，让托管库 scale to zero（第 66 批）。
                self._note_idle()
                claimed = False

            if claimed:
                self.processed += 1
            if once:
                break
            if self.max_runs and self.processed >= self.max_runs:
                logger.info(
                    "event=worker.max_runs_reached worker=%s processed=%s",
                    self.worker_id,
                    self.processed,
                )
                break
            if self._stop.is_set():
                break
            # 刚执行过任务则立即尝试下一个；空转才等待 interval（可被 SIGINT 唤醒）。
            if not claimed:
                self._stop.wait(self.interval)

        logger.info(
            "event=worker.exit worker=%s processed=%s", self.worker_id, self.processed
        )
        return 0

    # -- 单轮 -------------------------------------------------------------- #

    def tick(self) -> bool:
        """执行一轮维护 + 至多领取/执行一个 Run；返回是否执行了 Run。"""
        run_repo = _repositories()
        command_service = _command_service()
        claimed: tuple[str, int] | None = None
        recovered: list[str] = []
        interrupted: list[str] = []
        expired: list[str] = []
        controls: list[str] = []
        running = 0

        # 第 1 段：恢复 / 重排 / 过期 / 清理 / 控制意图回执 + 队列计数。
        # E3：这些维护动作必须先独立提交；领取若和它们同事务，claim 的
        # SQLITE_BUSY ``db.rollback()`` 会把整轮 reconcile 一起回滚。
        with _database().session_scope() as db:
            now_epoch = int(time.time())
            now_iso = utc_now_iso()

            recovered = list(run_repo.recover_expired_leases(db, now_epoch=now_epoch, now_iso=now_iso))
            interrupted = list(run_repo.requeue_interrupted(db))
            expired = list(run_repo.expire_queued_runs(db, now_epoch=now_epoch, now_iso=now_iso))
            if now_epoch - self._last_compaction >= C.EVENT_COMPACT_INTERVAL_SECONDS:
                cutoff_iso = _iso_days_ago(C.EVENT_RETENTION_DAYS)
                try:
                    compacted = int(run_repo.compact_events(db, before_iso=cutoff_iso))
                except Exception:  # noqa: BLE001 - 压缩清理失败不应阻塞任务
                    logger.exception("event=worker.compact_failed worker=%s", self.worker_id)
                    compacted = 0
                self._last_compaction = now_epoch
                if compacted:
                    logger.info(
                        "event=worker.compacted worker=%s events=%d cutoff=%s",
                        self.worker_id, compacted, cutoff_iso,
                    )
            # 维护性清理：幂等记录与过期验证码只增不减，长期运行会把库撑大（没有读者）。
            # 与事件压缩同一模式：按间隔触发、失败只记日志，绝不阻塞任务执行。
            if now_epoch - self._last_maintenance >= C.MAINTENANCE_INTERVAL_SECONDS:
                from repositories import auth_repo

                try:
                    pruned_idempotency = int(
                        run_repo.prune_idempotency(
                            db, before_iso=_iso_days_ago(C.IDEMPOTENCY_RETENTION_DAYS)
                        )
                    )
                    pruned_codes = int(
                        auth_repo.prune_expired_codes(db, now_epoch=now_epoch)
                    )
                    pruned_payloads = 0
                    if int(C.LLM_PAYLOAD_RETENTION_DAYS) > 0:
                        payload_stats = run_repo.prune_intermediate_payloads(
                            db,
                            before_iso=_iso_days_ago(C.LLM_PAYLOAD_RETENTION_DAYS),
                        )
                        pruned_payloads = int(payload_stats.get("steps", 0))
                except Exception:  # noqa: BLE001 - 周期清理失败不应阻塞任务
                    logger.exception(
                        "event=worker.maintenance_failed worker=%s", self.worker_id
                    )
                    pruned_idempotency = 0
                    pruned_codes = 0
                    pruned_payloads = 0
                self._last_maintenance = now_epoch
                if pruned_idempotency or pruned_codes or pruned_payloads:
                    logger.info(
                        "event=worker.maintenance worker=%s idempotency=%d auth_codes=%d payloads=%d",
                        self.worker_id, pruned_idempotency, pruned_codes, pruned_payloads,
                    )
            # 控制意图只登记、不回执（PRD FR-07）：在活跃 Run 上提交 end_audit / cancel_audit 时
            # 命令层只写 control 行，保留旧 Run 正常收尾；必须由 Worker 每轮扫描、在旧 Run 终结后
            # 建唯一 closing Run（结束）或复位会话阶段（取消）。缺少这一步时结束审计会永久停在
            # closing，取消审计会让会话卡在 auditing 且 start/end/cancel 三动作全被拒。
            controls = list(
                command_service.reconcile_control_intents(db, now_iso=now_iso, now_epoch=now_epoch)
            )
            running = int(run_repo.count_running_runs(db))

        # 第 2 段：领取单独事务。claim 失败（含仓储层对 locked/busy 的 rollback 重试）
        # 只影响这一段，已提交的维护/回执不会被拖累（E3）。
        with _database().session_scope() as db:
            claim_epoch = int(time.time())
            running = int(run_repo.count_running_runs(db))
            if running < C.MAX_RUNNING_RUNS:
                try:
                    run = run_repo.claim_next_run(
                        db,
                        worker_id=self.worker_id,
                        now_epoch=claim_epoch,
                        lease_seconds=C.LEASE_SECONDS,
                    )
                except Exception:  # noqa: BLE001 - 单个 claim 失败不能拖累整轮维护
                    # Round155 / 09-server P1：claim 失败原先只写日志，/health 不可见；
                    # 这里回滚也会丢弃当前领取事务，一并计入 discarded_tx。
                    try:
                        _claim = _run_claim()
                        _claim.record_observability("claim_failed")
                        _claim.record_observability("discarded_tx")
                    except Exception:  # noqa: BLE001 - 计数失败不得影响主流程
                        logger.debug("event=worker.claim_counter_failed worker=%s", self.worker_id, exc_info=True)
                    logger.exception("event=worker.claim_failed worker=%s", self.worker_id)
                    db.rollback()
                else:
                    if run is not None:
                        claimed = (run.id, int(run.lease_epoch or 0))

        logger.info(
            "event=worker.tick worker=%s recovered=%d interrupted=%d expired=%d "
            "controls=%d running=%d claimed=%s",
            self.worker_id,
            len(recovered),
            len(interrupted),
            len(expired),
            len(controls),
            running,
            claimed[0] if claimed else "-",
        )
        if recovered:
            logger.info("event=worker.recovered ids=%s", ",".join(recovered))
        if interrupted:
            logger.info("event=worker.requeued ids=%s", ",".join(interrupted))
        if expired:
            logger.info("event=worker.expired ids=%s", ",".join(expired))
        if controls:
            logger.info("event=worker.controls ids=%s", ",".join(controls))

        if claimed is None:
            return False

        run_id, lease_epoch = claimed
        self._execute(run_id, lease_epoch=lease_epoch)
        return True

    def _execute(self, run_id: str, *, lease_epoch: int) -> None:
        from workflows.runner import execute_run, handle_run_exception

        started = time.monotonic()
        try:
            execute_run(run_id, worker_id=self.worker_id)
            elapsed_ms = int((time.monotonic() - started) * 1000)
            logger.info(
                "event=run.executed worker=%s run=%s elapsed_ms=%d",
                self.worker_id,
                run_id,
                elapsed_ms,
            )
        except Exception as exc:  # noqa: BLE001 - execute_run 理论上自兜底
            # Round155 / 09-server P1：租约丢失原先只写日志，/health 不可见。
            try:
                from domain.errors import AppError, ErrorCode

                if isinstance(exc, AppError) and exc.code == ErrorCode.LEASE_LOST:
                    _run_claim().record_observability("lease_lost")
            except Exception:  # noqa: BLE001 - 计数失败不得影响主流程
                logger.debug("event=worker.lease_counter_failed worker=%s", self.worker_id, exc_info=True)
            logger.exception("event=run.execute_failed worker=%s run=%s", self.worker_id, run_id)
            try:
                handle_run_exception(
                    run_id,
                    worker_id=self.worker_id,
                    lease_epoch=lease_epoch,
                    exc=exc,
                )
            except Exception:  # noqa: BLE001 - 兜底失败只能记录
                logger.exception("event=run.finalize_failed worker=%s run=%s", self.worker_id, run_id)


# --------------------------------------------------------------------------- #
# 可选自启动钩子（main.py 由 api 队友维护，本文件只提供函数，不主动调用）
# --------------------------------------------------------------------------- #


def autostart_from_env() -> threading.Thread | None:
    """若 ``WORKER_AUTOSTART`` 为真则后台启动一个 Worker 并返回线程。

    供 API 进程按需调用（``api`` 队友在 lifespan 中可选接入）；默认不启动，
    保持 Worker 与 API 进程解耦。
    """
    flag = os.environ.get("WORKER_AUTOSTART", "").strip().lower()
    if flag not in {"1", "true", "yes", "on"}:
        return None
    interval = float(os.environ.get("WORKER_INTERVAL", "2") or 2)
    worker = RunWorker(interval=interval)
    thread = threading.Thread(target=worker.run, name="run-worker", daemon=True)
    thread.start()
    logger.info("event=worker.autostarted worker=%s", worker.worker_id)
    return thread


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PM Brainstorming Run Worker")
    parser.add_argument("--once", action="store_true", help="只运行一轮，无任务时正常退出")
    parser.add_argument("--interval", type=float, default=2.0, help="空转轮询间隔（秒）")
    parser.add_argument(
        "--idle-after",
        type=float,
        default=None,
        help="无活动多少秒后停止轮询（默认读 WORKER_IDLE_AFTER_SECONDS，600；0=关闭）",
    )
    parser.add_argument("--worker-id", default=None, help="Worker ID（默认 hostname-pid）")
    parser.add_argument("--max-runs", type=int, default=0, help="最多执行多少个 Run（0=不限）")
    parser.add_argument(
        "--log-level", default="INFO", help="日志级别（DEBUG/INFO/WARNING/ERROR）"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(getattr(logging, str(args.log_level).upper(), logging.INFO))
    # 第 57 批：Worker 与 Web 是两个进程，Worker 写完也要在库旁边留标记，
    # Web 的快照线程才会在几秒内把这次写入落盘（而不是等下一个周期）。
    try:
        from core.db_snapshot import install_write_marker, snapshot_config

        if install_write_marker(snapshot_config()):
            logger.info("event=worker.snapshot_write_marker_installed")
    except Exception:  # noqa: BLE001 - 标记装不上不能拖垮 Worker 启动
        logger.exception("event=worker.snapshot_write_marker_failed")
    worker = RunWorker(
        worker_id=args.worker_id,
        interval=args.interval,
        max_runs=args.max_runs,
        idle_after_seconds=args.idle_after,
    )

    previous_handler: Any = None

    def _on_sigint(signum, frame):  # noqa: ANN001 - signal handler 签名固定
        worker.request_stop()

    try:
        previous_handler = signal.signal(signal.SIGINT, _on_sigint)
    except ValueError:  # pragma: no cover - 非主线程无法注册信号
        logger.warning("event=worker.signal_unavailable")

    try:
        return worker.run(once=bool(args.once))
    finally:
        if previous_handler is not None:
            try:
                signal.signal(signal.SIGINT, previous_handler)
            except ValueError:  # pragma: no cover
                pass


if __name__ == "__main__":
    raise SystemExit(main())