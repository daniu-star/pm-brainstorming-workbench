"""数据快照持久化的单元测试（第 46 批）。

覆盖目标（都是线上会踩的路径）：

* 配置解析：缺任何一项必须退化成 no-op，绝不因为「线上没配」而阻塞本地开发；
* 编码/解码：HF 拒收二进制，所以走 gzip+base64 文本；下载到错误页时必须能被挡住；
* 一致性拷贝：必须走 sqlite3 backup，否则 WAL 未 checkpoint 会拷贝出残缺库；
* 恢复：本地库已存在不覆盖、远端 404 视为正常、任何失败都不上抛（不能拖垮启动）；
* 上传：内容未变化时跳过（否则 dataset 仓库会被无意义的提交灌满）。
"""

from __future__ import annotations

import gzip
import io
import json
import os
import sqlite3
import tempfile
import time
import urllib.error
import unittest
from pathlib import Path
from unittest import mock

from core import db_snapshot


def _fake_urlopen(payload: bytes, *, status: int = 200):
    """返回一个像 urlopen 的可调用对象，记录收到的 Request。"""

    calls: list[object] = []

    def _open(request, timeout=None):  # noqa: ANN001 - 与 urllib 签名一致即可
        calls.append(request)
        if status >= 400:
            raise urllib.error.HTTPError(
                request.full_url, status, "boom", hdrs=None, fp=io.BytesIO(b'{"error":"nope"}')
            )
        return io.BytesIO(payload)

    _open.calls = calls  # type: ignore[attr-defined]
    return _open


class SnapshotConfigTests(unittest.TestCase):
    def test_disabled_without_repo(self) -> None:
        config = db_snapshot.snapshot_config({"DATABASE_URL": "sqlite+pysqlite:///C:/tmp/app.db"})
        self.assertFalse(config["enabled"])
        self.assertEqual(config["repo"], "")

    def test_disabled_without_token(self) -> None:
        config = db_snapshot.snapshot_config(
            {"DB_SNAPSHOT_REPO": "owner/db", "DATABASE_URL": "sqlite+pysqlite:///C:/tmp/app.db"}
        )
        self.assertFalse(config["enabled"])

    def test_enabled_with_repo_token_and_sqlite_path(self) -> None:
        config = db_snapshot.snapshot_config(
            {
                "DB_SNAPSHOT_REPO": "owner/db",
                "DB_SNAPSHOT_TOKEN": "hf_x",
                "DATABASE_URL": "sqlite+pysqlite:///C:/tmp/app.db",
            }
        )
        self.assertTrue(config["enabled"])
        self.assertEqual(config["local_path"], "C:/tmp/app.db")
        self.assertEqual(config["interval_seconds"], db_snapshot.DEFAULT_INTERVAL_SECONDS)

    def test_token_falls_back_to_space_secret_name(self) -> None:
        # 第 46 批先用 DB_SYNC_TOKEN 写进 Space secret，不能因为改名就被晾着。
        config = db_snapshot.snapshot_config(
            {
                "DB_SNAPSHOT_REPO": "owner/db",
                "DB_SYNC_TOKEN": "hf_sync",
                "DATABASE_URL": "sqlite+pysqlite:///C:/tmp/app.db",
            }
        )
        self.assertEqual(config["token"], "hf_sync")
        self.assertTrue(config["enabled"])

    def test_interval_is_clamped(self) -> None:
        config = db_snapshot.snapshot_config(
            {
                "DB_SNAPSHOT_REPO": "owner/db",
                "DB_SNAPSHOT_TOKEN": "hf_x",
                "DB_SNAPSHOT_INTERVAL_SECONDS": "1",
                "DATABASE_URL": "sqlite+pysqlite:///C:/tmp/app.db",
            }
        )
        self.assertEqual(config["interval_seconds"], db_snapshot.MIN_INTERVAL_SECONDS)

    def test_non_sqlite_database_url_has_no_local_path(self) -> None:
        self.assertEqual(db_snapshot.sqlite_path_from_database_url("postgresql://x/y"), "")
        config = db_snapshot.snapshot_config(
            {"DB_SNAPSHOT_REPO": "owner/db", "DB_SNAPSHOT_TOKEN": "hf_x", "DATABASE_URL": "postgresql://x/y"}
        )
        self.assertFalse(config["enabled"])

    def test_empty_database_url_falls_back_to_default_path(self) -> None:
        # 容器里 DATABASE_URL 是空串，默认库在 <backend>/data/app.db；
        # 这里算成空串会让快照功能静默失效（线上首部署的坑）。
        config = db_snapshot.snapshot_config(
            {"DB_SNAPSHOT_REPO": "owner/db", "DB_SNAPSHOT_TOKEN": "hf_x", "DATABASE_URL": ""}
        )
        self.assertTrue(config["enabled"])
        self.assertTrue(str(config["local_path"]).endswith("data/app.db"))


class SnapshotCodecTests(unittest.TestCase):
    def test_encode_decode_roundtrip(self) -> None:
        raw = b"SQLite format 3\x00" + os.urandom(2048)
        text = db_snapshot.encode_snapshot(raw)
        self.assertTrue(text.isascii())
        self.assertEqual(db_snapshot.decode_snapshot(text), raw)

    def test_decode_rejects_non_sqlite_payload(self) -> None:
        # 下载到 HTML 错误页/JSON 报错时，绝不能把垃圾当成库写进磁盘。
        bogus = db_snapshot.encode_snapshot(b"<html>502 Bad Gateway</html>")
        with self.assertRaises(ValueError):
            db_snapshot.decode_snapshot(bogus)

    def test_commit_body_is_two_ndjson_lines(self) -> None:
        body = db_snapshot.build_commit_body("abc", summary="snap")
        lines = body.decode("utf-8").strip().split("\n")
        self.assertEqual(len(lines), 2)
        header = json.loads(lines[0])
        self.assertEqual(header["key"], "header")
        self.assertEqual(header["value"]["summary"], "snap")
        entry = json.loads(lines[1])
        self.assertEqual(entry["value"]["path"], db_snapshot.SNAPSHOT_FILENAME)
        self.assertEqual(entry["value"]["encoding"], "base64")

    def test_commit_url_has_api_prefix_but_download_does_not(self) -> None:
        # 这条规则是踩过的坑：提交少 /api 会 404，下载多 /api 也会 404。
        self.assertIn("/api/datasets/owner/db/commit/main", db_snapshot.snapshot_commit_url("owner/db"))
        self.assertIn("/datasets/owner/db/resolve/main/", db_snapshot.snapshot_download_url("owner/db"))


class SnapshotCopyTests(unittest.TestCase):
    def test_consistent_copy_keeps_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "app.db"
            target = Path(tmpdir) / "copy.db"
            conn = sqlite3.connect(str(source))
            try:
                conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
                conn.execute("INSERT INTO t (name) VALUES ('a'), ('b')")
                conn.commit()
            finally:
                conn.close()
            size = db_snapshot.copy_sqlite_consistent(source, target)
            self.assertGreater(size, 0)
            copy = sqlite3.connect(str(target))
            try:
                rows = copy.execute("SELECT COUNT(*) FROM t").fetchone()[0]
            finally:
                copy.close()
            self.assertEqual(rows, 2)


class RestoreSnapshotTests(unittest.TestCase):
    def _config(self, *, local_path: Path, enabled: bool = True) -> dict[str, object]:
        return {
            "enabled": enabled,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "local_path": str(local_path),
        }

    def test_disabled_is_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config = self._config(local_path=Path(tmpdir) / "app.db", enabled=False)
            result = db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(b"{}"))
        self.assertIn("skipped", result)

    def test_existing_database_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            local.write_bytes(b"SQLite format 3\x00existing")
            result = db_snapshot.restore_snapshot(self._config(local_path=local), urlopen=_fake_urlopen(b"{}"))
            self.assertIn("本地库已存在", result)
            self.assertIn("existing", local.read_bytes().decode("utf-8", "replace"))

    def test_404_means_first_deploy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            result = db_snapshot.restore_snapshot(
                self._config(local_path=local), urlopen=_fake_urlopen(b"", status=404)
            )
            self.assertIn("首次部署", result)
            self.assertFalse(local.exists())

    def test_http_error_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            result = db_snapshot.restore_snapshot(
                self._config(local_path=local), urlopen=_fake_urlopen(b"", status=500)
            )
            self.assertIn("failed", result)
            self.assertFalse(local.exists())

    def test_network_failure_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"

            def _boom(request, timeout=None):  # noqa: ANN001
                raise OSError("network down")

            result = db_snapshot.restore_snapshot(self._config(local_path=local), urlopen=_boom)
        self.assertIn("failed", result)

    def test_restore_writes_database(self) -> None:
        raw = b"SQLite format 3\x00" + os.urandom(512)
        payload = db_snapshot.encode_snapshot(raw).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            result = db_snapshot.restore_snapshot(self._config(local_path=local), urlopen=_fake_urlopen(payload))
            self.assertIn("restored", result)
            self.assertEqual(local.read_bytes(), raw)
            self.assertFalse(Path(str(local) + ".download").exists())

    def test_restore_rejects_non_sqlite_payload(self) -> None:
        payload = db_snapshot.encode_snapshot(b"<html>error</html>").encode("utf-8")
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            result = db_snapshot.restore_snapshot(self._config(local_path=local), urlopen=_fake_urlopen(payload))
            self.assertIn("failed", result)
            self.assertFalse(local.exists())


class SnapshotUploaderTests(unittest.TestCase):
    def _make_db(self, path: Path, rows: int = 1) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            for index in range(rows):
                conn.execute("INSERT INTO t (name) VALUES (?)", (f"n{index}",))
            conn.commit()
        finally:
            conn.close()

    def _config(self, *, local_path: Path, enabled: bool = True) -> dict[str, object]:
        return {
            "enabled": enabled,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "local_path": str(local_path),
        }

    def test_disabled_flush_is_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            uploader = db_snapshot.SnapshotUploader(
                self._config(local_path=Path(tmpdir) / "app.db", enabled=False)
            )
            self.assertEqual(uploader.flush(), "skipped: 未配置")
            self.assertEqual(uploader.uploads, 0)

    def test_missing_database_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(
                self._config(local_path=Path(tmpdir) / "app.db"), urlopen=fake
            )
            self.assertIn("本地库不存在", uploader.flush())
            self.assertEqual(fake.calls, [])

    def test_unchanged_flush_refreshes_last_ok(self) -> None:
        """第 58 批：闲了 2.5 小时后健康检查把「内容未变化」当失败的经历。

        线上真实序列：两次成功上传后容器空闲约 8900 秒，周期快照每 120 秒都返回
        ``skipped: 内容未变化``；因为这条分支不动 ``last_ok_at``，
        ``stale`` 判定（``age > 3*interval``）一直成立 → ``durable=false`` →
        ``/health/ready`` 503。远端其实一直是最新的。
        """

        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(self._config(local_path=local), urlopen=fake)
            self.assertTrue(uploader.flush().startswith("uploaded"))
            # 模拟长时间空闲：把「最后确认」推到 3 倍周期之前
            uploader.last_ok_at = time.time() - 120 * 4
            self.assertTrue(uploader.status()["stale"], "前提：超过 3 倍周期时应判 stale")

            result = uploader.flush()
            self.assertEqual(result, "skipped: 内容未变化")
            status = uploader.status()
            self.assertFalse(status["stale"], "内容未变化也必须刷新「最后确认」时间")
            self.assertLessEqual(float(status["last_ok_age_seconds"] or 0), 5.0)
            # 跳过不增加真实上传次数，也不重置失败计数（没走网络）
            self.assertEqual(uploader.uploads, 1)
            self.assertEqual(uploader.skipped, 1)
            self.assertEqual(len(fake.calls), 1)

    def test_unchanged_flush_does_not_clear_consecutive_failures(self) -> None:
        """远端刚失败过时，「本地与上次成功内容相同」不能把失败清零。"""

        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')  # 本用例不会真的走网络
            uploader = db_snapshot.SnapshotUploader(self._config(local_path=local), urlopen=fake)
            # 先伪造「上次成功上传过同一份内容」
            payload = uploader._payload()
            assert payload is not None
            uploader._last_digest = payload[0]
            uploader.record_failure("failed: TimeoutError: boom", kind="transient")
            uploader.record_failure("failed: TimeoutError: boom", kind="transient")
            self.assertTrue(uploader.status()["stale"])

            self.assertEqual(uploader.flush(), "skipped: 内容未变化")
            status = uploader.status()
            self.assertTrue(status["stale"], "连续失败未清零时仍应 stale")
            self.assertEqual(status["consecutive_failures"], 2)

    def test_upload_then_unchanged_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen(b'{"commitOid":"deadbeefcafe"}')
            uploader = db_snapshot.SnapshotUploader(self._config(local_path=local), urlopen=fake)
            first = uploader.flush()
            self.assertIn("uploaded", first)
            self.assertIn("deadbeef", first)
            self.assertEqual(uploader.uploads, 1)
            self.assertEqual(len(fake.calls), 1)

            # 内容没变时不该再提交一次（否则仓库历史会被无意义提交灌满）。
            second = uploader.flush()
            self.assertIn("内容未变化", second)
            self.assertEqual(uploader.skipped, 1)
            self.assertEqual(len(fake.calls), 1)

            # 数据变化后才重新上传。
            conn = sqlite3.connect(str(local))
            try:
                conn.execute("INSERT INTO t (name) VALUES ('new')")
                conn.commit()
            finally:
                conn.close()
            third = uploader.flush()
            self.assertIn("uploaded", third)
            self.assertEqual(uploader.uploads, 2)

    def test_upload_failure_is_counted_not_raised(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            uploader = db_snapshot.SnapshotUploader(
                self._config(local_path=local), urlopen=_fake_urlopen(b"", status=400)
            )
            result = uploader.flush()
            self.assertIn("failed", result)
            self.assertEqual(uploader.failures, 1)

    def test_request_carries_bearer_token_and_ndjson(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            db_snapshot.upload_snapshot(self._config(local_path=local), urlopen=fake)
        request = fake.calls[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer hf_x")
        self.assertIn("/api/datasets/owner/db/commit/main", request.full_url)
        self.assertEqual(request.get_header("Content-type"), "application/x-ndjson")
        body = json.loads(request.data.decode("utf-8").strip().split("\n")[1])
        self.assertEqual(body["value"]["path"], db_snapshot.SNAPSHOT_FILENAME)

    def test_snapshot_is_readable_by_sqlite(self) -> None:
        """上传的文本必须能被还原成可打开的库（整体往返，防止编码层写坏）。"""

        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            self._make_db(local, rows=3)
            captured: dict[str, str] = {}

            def _capture(request, timeout=None):  # noqa: ANN001
                entry = json.loads(request.data.decode("utf-8").strip().split("\n")[1])
                captured["text"] = __import__("base64").b64decode(entry["value"]["content"]).decode("ascii")
                return io.BytesIO(b'{"commitOid":"abc"}')

            db_snapshot.upload_snapshot(self._config(local_path=local), urlopen=_capture)
            raw = db_snapshot.decode_snapshot(captured["text"])
            restored = Path(tmpdir) / "restored.db"
            restored.write_bytes(raw)
            conn = sqlite3.connect(str(restored))
            try:
                rows = conn.execute("SELECT COUNT(*) FROM t").fetchone()[0]
            finally:
                conn.close()
        self.assertEqual(rows, 3)


class SnapshotUploaderHelper:
    """测试辅助：造一个能被快照的 SQLite 库，以及会失败的 urlopen 桩。"""

    @staticmethod
    def make_db(path: Path, rows: int = 1) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            for index in range(rows):
                conn.execute("INSERT INTO t (name) VALUES (?)", (f"n{index}",))
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def failing_urlopen():
        def opener(request, timeout=None):  # noqa: ANN001, ARG001 - 桩只需要抛错
            raise OSError("network down")

        return opener


class SnapshotStatusTests(unittest.TestCase):
    """第 47 批（R4 P1）：上传失败必须能被健康检查看见。"""

    def _uploader(self, tmpdir: str, *, enabled: bool = True) -> db_snapshot.SnapshotUploader:
        config = {
            "enabled": enabled,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "local_path": str(Path(tmpdir) / "app.db"),
        }
        return db_snapshot.SnapshotUploader(config)

    def test_disabled_status_is_never_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            status = self._uploader(tmpdir, enabled=False).status()
        self.assertFalse(status["enabled"])
        self.assertFalse(status["stale"])
        self.assertEqual(status["repo"], "owner/db")
        self.assertEqual(status["interval_seconds"], 120)

    def test_fresh_enabled_status_is_not_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            status = self._uploader(tmpdir).status()
        self.assertTrue(status["enabled"])
        self.assertFalse(status["stale"])
        self.assertIsNone(status["last_ok_age_seconds"])

    def test_single_failure_is_tolerated_two_failures_are_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            uploader = self._uploader(tmpdir)
            uploader.record_failure("failed: HTTP 500")
            self.assertFalse(uploader.status()["stale"], "单次失败可能只是抖动")
            uploader.record_failure("failed: HTTP 500")
            status = uploader.status()
        self.assertTrue(status["stale"])
        self.assertEqual(status["consecutive_failures"], 2)
        self.assertEqual(status["failures"], 2)
        self.assertEqual(status["last_error"], "failed: HTTP 500")

    def test_record_success_clears_failures_and_marks_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            uploader = self._uploader(tmpdir)
            uploader.record_failure("failed: boom")
            uploader.record_failure("failed: boom")
            uploader.record_success()
            status = uploader.status()
        self.assertFalse(status["stale"])
        self.assertEqual(status["consecutive_failures"], 0)
        self.assertIsNone(status["last_error"])
        self.assertEqual(status["uploads"], 1)
        self.assertEqual(status["failures"], 2)
        self.assertIsNotNone(status["last_ok_age_seconds"])

    def test_age_beyond_three_intervals_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            uploader = self._uploader(tmpdir)
            uploader.record_success()
            # 模拟「上次成功是 10 分钟前」：阈值是 interval*3 = 360 秒。
            uploader.last_ok_at = time.time() - 600
            status = uploader.status()
        self.assertTrue(status["stale"])
        self.assertGreaterEqual(status["last_ok_age_seconds"], 599)

    def test_flush_failure_uses_record_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            uploader = self._uploader(tmpdir)
            SnapshotUploaderHelper.make_db(Path(tmpdir) / "app.db")
            uploader._urlopen = SnapshotUploaderHelper.failing_urlopen()
            result = uploader.flush()
            status = uploader.status()
        self.assertTrue(result.startswith("failed:"), result)
        self.assertEqual(status["failures"], 1)
        self.assertEqual(status["consecutive_failures"], 1)
        self.assertFalse(status["stale"])


class SnapshotSquashTests(unittest.TestCase):
    """第 47 批（R4 P2）：快照是整文件覆盖，历史要定期压平，但压平失败不能影响上传。"""

    def _config(self, local_path: Path, *, every: int = 2) -> dict[str, object]:
        return {
            "enabled": True,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "local_path": str(local_path),
            "squash_every": every,
        }

    def _write_extra_row(self, path: Path, index: int) -> None:
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("INSERT INTO t (name) VALUES (?)", (f"x{index}",))
            conn.commit()
        finally:
            conn.close()

    def test_squash_not_called_below_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "app.db"
            SnapshotUploaderHelper.make_db(db)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(self._config(db), urlopen=fake)
            uploader.flush()
            urls = [request.full_url for request in fake.calls]
        self.assertEqual(len(urls), 1, urls)
        self.assertTrue(urls[0].endswith("/commit/main"), urls)
        self.assertEqual(uploader.status()["squashes"], 0)

    def test_squash_called_after_threshold_uploads(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "app.db"
            SnapshotUploaderHelper.make_db(db)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(self._config(db, every=2), urlopen=fake)
            uploader.flush()
            self._write_extra_row(db, 1)
            uploader.flush()
            urls = [request.full_url for request in fake.calls]
            status = uploader.status()
        self.assertEqual(len(urls), 3, urls)  # 2 次上传 + 1 次压平
        self.assertTrue(any(url.endswith("/super-squash/main") for url in urls), urls)
        self.assertEqual(status["squashes"], 1)
        self.assertEqual(status["squash_every"], 2)
        self.assertIsNone(status["last_squash_error"])
        self.assertEqual(status["uploads"], 2)

    def test_squash_failure_does_not_mark_upload_failed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "app.db"
            SnapshotUploaderHelper.make_db(db)
            calls: list[str] = []

            def opener(request, timeout=None):  # noqa: ANN001
                calls.append(request.full_url)
                if request.full_url.endswith("/super-squash/main"):
                    raise urllib.error.HTTPError(
                        request.full_url, 500, "boom", hdrs=None, fp=io.BytesIO(b"nope")
                    )
                return io.BytesIO(b'{"commitOid":"abc"}')

            uploader = db_snapshot.SnapshotUploader(self._config(db, every=1), urlopen=opener)
            result = uploader.flush()
            status = uploader.status()
        self.assertTrue(result.startswith("uploaded:"), result)
        self.assertEqual(status["failures"], 0)
        self.assertEqual(status["consecutive_failures"], 0)
        self.assertFalse(status["stale"])
        self.assertEqual(status["squashes"], 0)
        self.assertIn("HTTP 500", status["last_squash_error"])

    def test_squash_url_carries_api_prefix(self) -> None:
        self.assertEqual(
            db_snapshot.snapshot_squash_url("owner/db"),
            "https://huggingface.co/api/datasets/owner/db/super-squash/main",
        )


class SnapshotFileFormatTests(unittest.TestCase):
    def test_encoding_is_time_independent(self) -> None:
        """第 57 批：编码必须与压缩时刻无关，否则「内容未变化就跳过」永远不生效。

        ``gzip.compress`` 默认把当前时间写进 GZIP 头，同一份库隔一秒压出来就不一样；
        全量套件里跨秒跑到「第二次 flush」时会真的发生，于是空转也要推一次。
        """

        raw = b"SQLite format 3\x00" + b"payload" * 100
        first = db_snapshot.encode_snapshot(raw)
        time.sleep(1.1)
        second = db_snapshot.encode_snapshot(raw)
        self.assertEqual(first, second)

    def test_gzip_wrapper_is_valid(self) -> None:
        # 明确钉住「gzip + base64」这个格式，避免有人顺手改成裸 base64 后线上体积暴涨。
        raw = b"SQLite format 3\x00" + b"x" * 1000
        text = db_snapshot.encode_snapshot(raw)
        self.assertEqual(gzip.decompress(__import__("base64").b64decode(text)), raw)


class RestoreFailureBlocksUploadTests(unittest.TestCase):
    """E1 故障注入：恢复失败后必须禁止上传，避免 schema-only 空壳覆盖远端历史。"""

    def _config(self, *, local_path: Path, enabled: bool = True) -> dict[str, object]:
        return {
            "enabled": enabled,
            "repo": "owner/db",
            "token": "hf_x",
            "interval_seconds": 120,
            "local_path": str(local_path),
        }

    def _make_schema_shell(self, path: Path, *, with_session: bool = False) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY)")
            if with_session:
                conn.execute("INSERT INTO sessions (id) VALUES ('s-1')")
            conn.commit()
        finally:
            conn.close()

    def _snapshot_payload(self) -> bytes:
        raw = b"SQLite format 3\x00" + os.urandom(512)
        return db_snapshot.encode_snapshot(raw).encode("utf-8")

    def test_restore_failure_blocks_empty_shell_upload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = self._config(local_path=local)
            result = db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(b"", status=503))
            self.assertIn("failed", result)
            self.assertIsNotNone(db_snapshot.read_restore_failure(config))
            self.assertIn("503", str(db_snapshot.read_restore_failure(config)["reason"]))

            # 模拟 container_start：恢复失败后 initialize_database 建出 schema-only 空壳。
            self._make_schema_shell(local)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(config, urlopen=fake)
            result = uploader.flush()
            self.assertIn("blocked", result)
            self.assertIn("恢复失败", result)
            self.assertEqual(fake.calls, [], "恢复失败时不允许发起任何上传请求")
            self.assertEqual(uploader.uploads, 0)
            self.assertEqual(uploader.uploads_blocked, 1)
            status = uploader.status()
            self.assertTrue(status["upload_blocked"])
            self.assertTrue(status["restore_failed"])
            self.assertIn("503", str(status["restore_error"]))
            self.assertTrue(status["stale"], "恢复失败必须让健康检查报不持久")

    def test_first_deploy_404_clears_marker_and_allows_upload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = self._config(local_path=local)
            result = db_snapshot.restore_snapshot(
                config, urlopen=_fake_urlopen(b"", status=404)
            )
            self.assertIn("首次部署", result)
            self.assertIsNone(db_snapshot.read_restore_failure(config))

            self._make_schema_shell(local)
            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(config, urlopen=fake)
            result = uploader.flush()
            self.assertIn("uploaded", result)
            self.assertEqual(uploader.uploads, 1)
            self.assertFalse(uploader.status()["upload_blocked"])

    def test_retry_after_failure_replaces_schema_shell_with_safety_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = self._config(local_path=local)
            db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(b"", status=500))
            self._make_schema_shell(local)
            shell_bytes = local.read_bytes()

            raw = b"SQLite format 3\x00" + os.urandom(512)
            payload = db_snapshot.encode_snapshot(raw).encode("utf-8")
            result = db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(payload))
            self.assertIn("restored", result)
            self.assertEqual(local.read_bytes(), raw)
            self.assertIsNone(db_snapshot.read_restore_failure(config))

            backup = db_snapshot.restore_safety_copy_path(config)
            self.assertTrue(backup.exists(), "覆盖本地库前必须保留安全副本")
            self.assertEqual(backup.read_bytes(), shell_bytes)

    def test_retry_failure_keeps_local_and_safety_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = self._config(local_path=local)
            db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(b"", status=500))
            self._make_schema_shell(local)
            before = local.read_bytes()

            def _boom(request, timeout=None):  # noqa: ANN001
                raise OSError("network down")

            result = db_snapshot.restore_snapshot(config, urlopen=_boom)
            self.assertIn("failed", result)
            self.assertEqual(local.read_bytes(), before, "恢复失败不能改动本地库")
            self.assertEqual(db_snapshot.restore_safety_copy_path(config).read_bytes(), before)
            self.assertIsNotNone(db_snapshot.read_restore_failure(config))

    def test_local_business_data_wins_over_retry_and_unblocks_upload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            local = Path(tmpdir) / "app.db"
            config = self._config(local_path=local)
            db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(b"", status=500))
            self._make_schema_shell(local, with_session=True)
            before = local.read_bytes()

            raw = b"SQLite format 3\x00" + os.urandom(512)
            payload = db_snapshot.encode_snapshot(raw).encode("utf-8")
            result = db_snapshot.restore_snapshot(config, urlopen=_fake_urlopen(payload))
            self.assertIn("已有业务数据", result)
            self.assertEqual(local.read_bytes(), before, "已有业务数据时不得被远端覆盖")
            self.assertIsNone(db_snapshot.read_restore_failure(config))

            fake = _fake_urlopen(b'{"commitOid":"abc"}')
            uploader = db_snapshot.SnapshotUploader(config, urlopen=fake)
            # 本地才是最新的：解除禁上传后应允许把它推回远端。
            self.assertIn("uploaded", uploader.flush())
            self.assertEqual(uploader.uploads, 1)


if __name__ == "__main__":
    unittest.main()
