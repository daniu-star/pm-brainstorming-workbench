"""第 57 批：写触发快照（提交后防抖上传，把最坏丢窗从 120s 压到个位数秒）。

为什么这批必须有测试：快照从「周期上传」变成「写后上传」后，两个新失效模式会
悄悄出现——① 纯读事务也触发上传（把远端打爆）；② 上传失败后仍然推进游标，
于是那次写入永远不会再被上传。这里用可数的假 urlopen + 真 SQLite 文件把两条都钉住。
"""

from __future__ import annotations

import io
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from core import db_snapshot
from repositories import database


def _fake_urlopen(payload: bytes = b'{"commitOid":"abc12345"}') -> object:
    calls: list[object] = []

    def _open(request, timeout=None):  # noqa: ANN001
        calls.append(request)
        return io.BytesIO(payload)

    _open.calls = calls  # type: ignore[attr-defined]
    return _open


class SnapshotWriteTriggerConfigTests(unittest.TestCase):
    def test_default_debounce_is_five_seconds(self) -> None:
        config = db_snapshot.snapshot_config(
            {"DB_SNAPSHOT_REPO": "owner/db", "DB_SNAPSHOT_TOKEN": "hf_x", "DB_SNAPSHOT_PATH": "/tmp/app.db"}
        )
        self.assertTrue(config["enabled"])
        self.assertEqual(config["write_debounce_seconds"], 5)

    def test_env_override_and_negative_disables(self) -> None:
        base = {"DB_SNAPSHOT_REPO": "owner/db", "DB_SNAPSHOT_TOKEN": "hf_x", "DB_SNAPSHOT_PATH": "/tmp/app.db"}
        fast = db_snapshot.snapshot_config(dict(base, DB_SNAPSHOT_WRITE_DEBOUNCE_SECONDS="0"))
        self.assertEqual(fast["write_debounce_seconds"], 0)
        off = db_snapshot.snapshot_config(dict(base, DB_SNAPSHOT_WRITE_DEBOUNCE_SECONDS="-1"))
        self.assertEqual(off["write_debounce_seconds"], -1)
        clamped = db_snapshot.snapshot_config(dict(base, DB_SNAPSHOT_WRITE_DEBOUNCE_SECONDS="9999"))
        self.assertEqual(clamped["write_debounce_seconds"], db_snapshot.MAX_WRITE_DEBOUNCE_SECONDS)

    def test_garbage_value_falls_back_to_default(self) -> None:
        config = db_snapshot.snapshot_config(
            {
                "DB_SNAPSHOT_REPO": "owner/db",
                "DB_SNAPSHOT_TOKEN": "hf_x",
                "DB_SNAPSHOT_PATH": "/tmp/app.db",
                "DB_SNAPSHOT_WRITE_DEBOUNCE_SECONDS": "abc",
            }
        )
        self.assertEqual(config["write_debounce_seconds"], db_snapshot.DEFAULT_WRITE_DEBOUNCE_SECONDS)


class DirtyMarkerTests(unittest.TestCase):
    def test_marker_lives_next_to_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = db_snapshot.snapshot_config(
                {"DB_SNAPSHOT_REPO": "owner/db", "DB_SNAPSHOT_TOKEN": "hf_x", "DB_SNAPSHOT_PATH": str(local)}
            )
            marker = db_snapshot.dirty_marker_path(config)
            self.assertEqual(marker.name, db_snapshot.DIRTY_MARKER_NAME)
            self.assertEqual(marker.parent, local.parent)

    def test_mark_and_read_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / db_snapshot.DIRTY_MARKER_NAME
            self.assertIsNone(db_snapshot.read_dirty_marker(path))
            db_snapshot.mark_dirty_marker(path, now=1234.5)
            self.assertEqual(db_snapshot.read_dirty_marker(path), 1234.5)
            path.write_text("not-a-number", encoding="utf-8")
            self.assertIsNone(db_snapshot.read_dirty_marker(path))


class WriteTriggeredUploadTests(unittest.TestCase):
    def _make_db(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO t (name) VALUES ('row')")
            conn.commit()
        finally:
            conn.close()

    def _config(self, local: Path, *, debounce: int, interval: int = 3600) -> dict[str, object]:
        return {
            "enabled": True,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": interval,
            "write_debounce_seconds": debounce,
            "local_path": str(local),
            "_poll_seconds": 0.1,
        }

    def test_commit_hook_triggers_upload_within_debounce(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen()
            uploader = db_snapshot.SnapshotUploader(self._config(local, debounce=0), urlopen=fake)
            config = self._config(local, debounce=0)
            marker = db_snapshot.dirty_marker_path(config)
            uploader.start()
            try:
                # 模拟一次业务提交：标记文件出现新时间戳。
                db_snapshot.mark_dirty_marker(marker)
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and uploader.write_uploads == 0:
                    time.sleep(0.05)
                status = uploader.status()
            finally:
                uploader.stop(flush=False)
            self.assertGreaterEqual(uploader.write_uploads, 1, status)
            self.assertTrue(status["write_triggered"])
            self.assertEqual(status["write_debounce_seconds"], 0)
            self.assertIsNotNone(status["last_write_flush_age_seconds"])

    def test_debounce_waits_before_upload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen()
            config = self._config(local, debounce=1)
            uploader = db_snapshot.SnapshotUploader(config, urlopen=fake)
            marker = db_snapshot.dirty_marker_path(config)
            uploader.start()
            try:
                db_snapshot.mark_dirty_marker(marker)
                time.sleep(0.6)
                self.assertEqual(uploader.write_uploads, 0, "防抖窗口内不应上传")
                deadline = time.monotonic() + 6.0
                while time.monotonic() < deadline and uploader.write_uploads == 0:
                    time.sleep(0.05)
                self.assertGreaterEqual(uploader.write_uploads, 1)
            finally:
                uploader.stop(flush=False)

    def test_no_writes_means_no_write_uploads(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen()
            uploader = db_snapshot.SnapshotUploader(self._config(local, debounce=0), urlopen=fake)
            uploader.start()
            try:
                time.sleep(1.2)
                self.assertEqual(uploader.write_uploads, 0)
                self.assertEqual(uploader.uploads, 0)
            finally:
                uploader.stop(flush=False)

    def test_permanent_failure_does_not_advance_cursor(self) -> None:
        import urllib.error

        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            config = self._config(local, debounce=0)

            def _open(request, timeout=None):  # noqa: ANN001
                raise urllib.error.HTTPError("url", 403, "forbidden", {}, io.BytesIO(b"nope"))

            uploader = db_snapshot.SnapshotUploader(config, urlopen=_open)
            marker = db_snapshot.dirty_marker_path(config)
            uploader.start()
            try:
                db_snapshot.mark_dirty_marker(marker)
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and uploader.failures == 0:
                    time.sleep(0.05)
                self.assertGreaterEqual(uploader.failures, 1)
                self.assertIsNone(uploader.last_handled_mark, "失败时不能推进游标，否则这次写入永远不再上传")
            finally:
                uploader.stop(flush=False)


class CommitHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.local = Path(self._tmp.name) / "app.db"
        self.config = {
            "enabled": True,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "write_debounce_seconds": 5,
            "local_path": str(self.local),
        }
        self.marker = db_snapshot.dirty_marker_path(self.config)
        database.reset_for_tests("sqlite+pysqlite:///" + self.local.as_posix())
        self.assertTrue(db_snapshot.install_write_marker(self.config))

    def tearDown(self) -> None:
        database.dispose_engine()
        self._tmp.cleanup()

    def test_committed_write_marks_dirty(self) -> None:
        from repositories import database as db

        before = db_snapshot.read_dirty_marker(self.marker)
        with db.session_scope() as session:
            session.execute(db.text("CREATE TABLE IF NOT EXISTS probe (id INTEGER PRIMARY KEY)"))
            session.execute(db.text("INSERT INTO probe (id) VALUES (1)"))
        after = db_snapshot.read_dirty_marker(self.marker)
        self.assertIsNotNone(after)
        self.assertGreater(after, before or 0.0)

    def test_read_only_transaction_does_not_mark(self) -> None:
        from repositories import database as db

        with db.session_scope() as session:
            session.execute(db.text("CREATE TABLE IF NOT EXISTS probe (id INTEGER PRIMARY KEY)"))
        # 建表本身是写，先清掉标记，再做一次纯读。
        self.marker.unlink(missing_ok=True)
        with db.session_scope() as session:
            session.execute(db.text("SELECT 1")).scalar_one()
        self.assertIsNone(db_snapshot.read_dirty_marker(self.marker))

    def test_rolled_back_transaction_does_not_mark(self) -> None:
        from repositories import database as db

        self.marker.unlink(missing_ok=True)
        with self.assertRaises(RuntimeError):
            with db.session_scope() as session:
                session.execute(db.text("CREATE TABLE IF NOT EXISTS probe (id INTEGER PRIMARY KEY)"))
                session.execute(db.text("INSERT INTO probe (id) VALUES (2)"))
                raise RuntimeError("boom")
        self.assertIsNone(db_snapshot.read_dirty_marker(self.marker))


class InstallWriteMarkerTests(unittest.TestCase):
    def test_disabled_config_is_noop(self) -> None:
        self.assertFalse(db_snapshot.install_write_marker({"enabled": False}))

    def test_hook_is_idempotent_across_threads(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = {"enabled": True, "repo": "o/d", "token": "t", "local_path": str(local)}
            db_snapshot.install_write_marker(config)
            db_snapshot.install_write_marker(config)
            errors: list[BaseException] = []

            def _worker() -> None:
                try:
                    db_snapshot.install_write_marker(config)
                except BaseException as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=_worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
