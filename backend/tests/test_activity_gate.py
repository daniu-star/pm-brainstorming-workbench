"""第 66 批：Worker 空闲闸门（避免空转把托管 Postgres 免费额度烧光）。

这些用例只碰文件系统和 Worker 的状态机，不需要数据库：
标记文件在临时目录里生成，Worker 的 gate 路径被逐个用例覆盖。
"""

from __future__ import annotations

import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

from services import activity_gate
from services.activity_gate import (
    ActivityGate,
    activity_age,
    default_marker_path,
    touch_activity,
)
from tests.test_api_v2 import V2ApiTestBase
from workers.run_worker import RunWorker


def _stale(path: pathlib.Path, *, age_seconds: float) -> None:
    stamp = time.time() - max(0.0, float(age_seconds))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    os.utime(path, (stamp, stamp))


class ActivityMarkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.marker = pathlib.Path(self._tmp.name) / "activity.marker"
        activity_gate._last_touch_at = 0.0

    def test_touch_creates_marker_and_reports_age(self) -> None:
        self.assertTrue(touch_activity(self.marker, now=1000.0, debounce=False))
        self.assertTrue(self.marker.exists())
        self.assertEqual(activity_age(self.marker, now=1000.0), 0.0)
        self.assertEqual(activity_age(self.marker, now=1002.5), 2.5)

    def test_missing_marker_reports_none(self) -> None:
        self.assertIsNone(activity_age(self.marker, now=1000.0))

    def test_touch_debounces_repeated_writes(self) -> None:
        self.assertTrue(touch_activity(self.marker, now=1000.0))
        self.assertFalse(touch_activity(self.marker, now=1001.0))
        self.assertTrue(touch_activity(self.marker, now=1010.0))

    def test_default_path_honours_env_override(self) -> None:
        with mock.patch.dict(os.environ, {"ACTIVITY_MARKER_PATH": str(self.marker)}):
            self.assertEqual(default_marker_path(), self.marker)
        with mock.patch.dict(os.environ, {"DATA_DIR": self._tmp.name}, clear=False):
            os.environ.pop("ACTIVITY_MARKER_PATH", None)
            self.assertEqual(
                default_marker_path(),
                pathlib.Path(self._tmp.name) / activity_gate.DEFAULT_MARKER_NAME,
            )


class ActivityGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.marker = pathlib.Path(self._tmp.name) / "activity.marker"
        activity_gate._last_touch_at = 0.0

    def test_missing_marker_is_idle(self) -> None:
        gate = ActivityGate(idle_after_seconds=600, path=self.marker)
        self.assertTrue(gate.idle(now=1000.0))

    def test_recent_activity_is_not_idle(self) -> None:
        touch_activity(self.marker, now=1000.0, debounce=False)
        gate = ActivityGate(idle_after_seconds=600, path=self.marker)
        self.assertFalse(gate.idle(now=1005.0))
        self.assertFalse(gate.idle(now=1599.0))
        self.assertTrue(gate.idle(now=1601.0))

    def test_disabled_gate_is_never_idle(self) -> None:
        gate = ActivityGate(idle_after_seconds=0, path=self.marker)
        self.assertFalse(gate.enabled)
        self.assertFalse(gate.idle(now=999999.0))
        self.assertEqual(gate.seconds_until_idle(now=999999.0), 0.0)

    def test_seconds_until_idle(self) -> None:
        touch_activity(self.marker, now=1000.0, debounce=False)
        gate = ActivityGate(idle_after_seconds=600, path=self.marker)
        self.assertEqual(gate.seconds_until_idle(now=1100.0), 500.0)
        self.assertEqual(gate.seconds_until_idle(now=1000.0), 600.0)


class WorkerIdlePolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.marker = pathlib.Path(self._tmp.name) / "activity.marker"

    def _worker(self, **kwargs) -> RunWorker:
        worker = RunWorker(interval=0.1, **kwargs)
        worker._gate = ActivityGate(
            idle_after_seconds=worker.idle_after_seconds, path=self.marker
        )
        return worker

    def test_idle_worker_stops_polling_after_boot_tick(self) -> None:
        _stale(self.marker, age_seconds=3600)
        worker = self._worker(idle_after_seconds=600)
        self.assertTrue(worker.should_poll())  # 启动首轮：先做恢复
        worker._boot_ticks = 0
        self.assertFalse(worker.should_poll())

    def test_worker_resumes_when_activity_appears(self) -> None:
        _stale(self.marker, age_seconds=3600)
        worker = self._worker(idle_after_seconds=600)
        worker._boot_ticks = 0
        self.assertFalse(worker.should_poll())
        touch_activity(self.marker, now=time.time(), debounce=False)
        self.assertTrue(worker.should_poll())

    def test_worker_can_disable_gate(self) -> None:
        _stale(self.marker, age_seconds=3600)
        worker = self._worker(idle_after_seconds=0)
        worker._boot_ticks = 0
        self.assertTrue(worker.should_poll())

    def test_idle_after_reads_environment_default(self) -> None:
        with mock.patch.dict(os.environ, {"WORKER_IDLE_AFTER_SECONDS": "30"}):
            worker = self._worker()
        self.assertEqual(worker.idle_after_seconds, 30.0)

    def test_idle_after_defaults_when_env_missing(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WORKER_IDLE_AFTER_SECONDS", None)
            worker = self._worker()
        self.assertEqual(worker.idle_after_seconds, activity_gate.DEFAULT_IDLE_AFTER_SECONDS)

    def test_idle_logs_once_and_resumes(self) -> None:
        _stale(self.marker, age_seconds=3600)
        worker = self._worker(idle_after_seconds=600)
        worker._boot_ticks = 0
        with self.assertLogs("workers.run_worker", level="INFO") as logs:
            worker._note_idle()
            worker._note_idle()
            worker._note_active()
            worker._note_active()
        joined = "\n".join(logs.output)
        self.assertEqual(joined.count("event=worker.idle_pause"), 1)
        self.assertEqual(joined.count("event=worker.idle_resume"), 1)


class MiddlewareActivityTests(V2ApiTestBase):
    """只有 /api/ 业务请求算活动：健康探针与根路径探测都不该把库唤醒（第 66 批）。"""

    def test_api_request_touches_activity(self) -> None:
        import main as main_module

        with mock.patch.object(main_module, "touch_activity") as touch:
            self.client.get("/api/v2/quota")
        self.assertTrue(touch.called)

    def test_health_and_root_do_not_touch_activity(self) -> None:
        import main as main_module

        with mock.patch.object(main_module, "touch_activity") as touch:
            self.client.get("/health")
            self.client.get("/health/ready")
            self.client.get("/")
        touch.assert_not_called()


class HealthIdleTests(unittest.TestCase):
    """健康检查在空闲期不该唤醒托管库（第 66 批）。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.marker = pathlib.Path(self._tmp.name) / "activity.marker"
        patcher = mock.patch.dict(
            os.environ,
            {
                "ACTIVITY_MARKER_PATH": str(self.marker),
                "WORKER_IDLE_AFTER_SECONDS": "600",
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        import main as main_module

        self.main = main_module
        self.main._WORKER_STATUS_CACHE["at"] = 0.0
        self.main._WORKER_STATUS_CACHE["value"] = None
        self.main._BOOT_PROBE["done"] = False

        def _reset_cache() -> None:
            self.main._WORKER_STATUS_CACHE["at"] = 0.0
            self.main._WORKER_STATUS_CACHE["value"] = None
            self.main._BOOT_PROBE["done"] = False

        self.addCleanup(_reset_cache)

    def test_readiness_skips_probe_when_idle(self) -> None:
        _stale(self.marker, age_seconds=3600)
        self.main._BOOT_PROBE["done"] = True
        with mock.patch.object(
            self.main, "_database_probe", side_effect=AssertionError("db was probed")
        ):
            result = self.main._readiness()
        self.assertEqual(result["probe_skipped"], "idle")
        self.assertIn(result["status"], {"ok", "degraded"})

    def test_boot_probe_always_hits_database(self) -> None:
        _stale(self.marker, age_seconds=3600)  # 空闲，但进程刚启动 → 必须真探一次
        with mock.patch.object(
            self.main, "_database_probe", return_value=(True, "")
        ) as probe:
            self.main._readiness()
        probe.assert_called_once()
        self.assertTrue(self.main._BOOT_PROBE["done"])

    def test_readiness_probes_when_active(self) -> None:
        self.main._BOOT_PROBE["done"] = True
        touch_activity(self.marker, now=time.time(), debounce=False)
        with mock.patch.object(
            self.main, "_database_probe", return_value=(True, "")
        ) as probe:
            result = self.main._readiness()
        probe.assert_called_once()
        self.assertIsNone(result["probe_skipped"])

    def test_worker_status_returns_paused_snapshot_when_idle(self) -> None:
        _stale(self.marker, age_seconds=3600)
        self.main._BOOT_PROBE["done"] = True
        with mock.patch(
            "repositories.database.new_session", side_effect=AssertionError("db was hit")
        ):
            worker = self.main._worker_status()
        self.assertIsNone(worker["db"])
        self.assertTrue(worker["idle"])
        self.assertFalse(worker["stalled"])

    def test_worker_status_uses_cache_without_touching_db(self) -> None:
        touch_activity(self.marker, now=time.time(), debounce=False)
        self.main._WORKER_STATUS_CACHE["at"] = time.monotonic()
        self.main._WORKER_STATUS_CACHE["value"] = {
            "db": True,
            "running_runs": 0,
            "queued_runs": 0,
            "last_heartbeat_at": None,
            "heartbeat_age_seconds": None,
            "stalled": False,
            "hint": None,
        }
        with mock.patch(
            "repositories.database.new_session", side_effect=AssertionError("db was hit")
        ):
            worker = self.main._worker_status()
        self.assertTrue(worker["db"])
        self.assertEqual(worker["queued_runs"], 0)

    def test_detail_status_tolerates_unknown_db(self) -> None:
        services = {"auth": True, "smtp": True}
        persistence = {"durable": True}
        self.assertEqual(
            self.main._detail_status(services, {"db": None, "stalled": False}, persistence),
            "ok",
        )
        self.assertEqual(
            self.main._detail_status(services, {"db": False, "stalled": False}, persistence),
            "degraded",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()