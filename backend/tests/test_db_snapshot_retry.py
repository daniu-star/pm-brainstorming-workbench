"""第 49 批：快照上传瞬时错误重试 + 失败性质可见（R5 P0-1）。"""

from __future__ import annotations

import io
import pathlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import db_snapshot


def _flaky_urlopen(payload: bytes = b'{"commitOid":"abc12345"}', *, errors=None):
    """前若干个调用抛指定异常，之后正常返回（模拟 HF 抖动）。"""

    remaining = list(errors or [])
    calls: list[object] = []

    def _open(request, timeout=None):  # noqa: ANN001
        calls.append(request)
        if remaining:
            raise remaining.pop(0)
        return io.BytesIO(payload)

    _open.calls = calls  # type: ignore[attr-defined]
    return _open


class SnapshotRetryTests(unittest.TestCase):
    def _config(self, local: Path) -> dict[str, object]:
        return {
            "enabled": True,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "local_path": str(local),
        }

    def _make_db(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO t (name) VALUES ('row')")
            conn.commit()
        finally:
            conn.close()

    def test_transient_timeout_is_retried_then_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _flaky_urlopen(errors=[TimeoutError("read timed out"), TimeoutError("read timed out")])
            uploader = db_snapshot.SnapshotUploader(self._config(local), urlopen=fake)
            with mock.patch.object(db_snapshot, "UPLOAD_RETRY_BACKOFF_SECONDS", 0):
                result = uploader.flush()
            self.assertIn("uploaded", result)
            self.assertEqual(uploader.uploads, 1)
            self.assertEqual(uploader.failures, 0)
            self.assertEqual(uploader.retries, 2)
            self.assertEqual(uploader.attempts, 3)
            self.assertIsNone(uploader.last_error_kind)
            self.assertEqual(len(fake.calls), 3)

    def test_all_attempts_fail_marks_transient_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _flaky_urlopen(
                errors=[TimeoutError("t1"), TimeoutError("t2"), TimeoutError("t3")]
            )
            uploader = db_snapshot.SnapshotUploader(self._config(local), urlopen=fake)
            with mock.patch.object(db_snapshot, "UPLOAD_RETRY_BACKOFF_SECONDS", 0):
                result = uploader.flush()
            self.assertIn("failed", result)
            self.assertIn("TimeoutError", uploader.last_error or "")
            self.assertEqual(uploader.failures, 1)
            self.assertEqual(uploader.consecutive_failures, 1)
            self.assertEqual(uploader.attempts, db_snapshot.UPLOAD_ATTEMPTS)
            self.assertEqual(uploader.retries, db_snapshot.UPLOAD_ATTEMPTS - 1)
            self.assertEqual(uploader.last_error_kind, "transient")

    def test_http_403_is_not_retried(self) -> None:
        import urllib.error

        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)

            def _forbidden(request, timeout=None):  # noqa: ANN001
                raise urllib.error.HTTPError(
                    request.full_url, 403, "forbidden", hdrs=None, fp=io.BytesIO(b"{}")
                )

            uploader = db_snapshot.SnapshotUploader(self._config(local), urlopen=_forbidden)
            result = uploader.flush()
            self.assertIn("HTTP 403", result)
            self.assertEqual(uploader.attempts, 1)
            self.assertEqual(uploader.retries, 0)
            self.assertEqual(uploader.last_error_kind, "permanent")

    def test_status_exposes_retry_counters(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _flaky_urlopen(errors=[TimeoutError("x")])
            uploader = db_snapshot.SnapshotUploader(self._config(local), urlopen=fake)
            with mock.patch.object(db_snapshot, "UPLOAD_RETRY_BACKOFF_SECONDS", 0):
                uploader.flush()
            status = uploader.status()
            self.assertEqual(status["attempts"], 2)
            self.assertEqual(status["retries"], 1)
            self.assertIn("last_error_kind", status)
            self.assertFalse(status["stale"])


if __name__ == "__main__":
    unittest.main()
