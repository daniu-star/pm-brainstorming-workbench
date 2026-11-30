"""第 62 批：外部 Postgres 切换的纯逻辑 + 数据迁移脚本。

守三件事：

1. 托管平台给的连接串（``postgresql://…`` / ``postgres://…``）会被纠正成
   ``postgresql+psycopg://``，用户不用记驱动名；
2. 非 SQLite 时用「小池 + 先探活 + 及时回收」的连接配置，并把快照机制自动关掉
   （外部库本身就是持久化，快照只会白占 HF 带宽）；
3. 迁移脚本按外键顺序整库复制、复制后核对行数，且默认只读源库、不误改线上数据。
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

BACKEND = pathlib.Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:  # pragma: no cover
    sys.path.insert(0, str(BACKEND))
ROOT = BACKEND.parent

from sqlalchemy import create_engine, func, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from core import db_snapshot  # noqa: E402
from repositories import database as db  # noqa: E402
from repositories import session_repo  # noqa: E402


def _load_migration_module():
    path = ROOT / "scripts" / "migrate_sqlite_to_postgres.py"
    spec = importlib.util.spec_from_file_location("migrate_sqlite_to_postgres", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NormalizeDatabaseUrlTests(unittest.TestCase):
    def test_platform_scheme_switches_to_psycopg3(self) -> None:
        for raw in (
            "postgresql://u:p@h:5432/db",
            "postgres://u:p@h:5432/db",
            "postgresql+psycopg2://u:p@h:5432/db",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(
                    db.normalize_database_url(raw),
                    "postgresql+psycopg://u:p@h:5432/db",
                )

    def test_query_params_are_preserved(self) -> None:
        self.assertEqual(
            db.normalize_database_url("postgresql://u:p@h/db?sslmode=require&channel_binding=require"),
            "postgresql+psycopg://u:p@h/db?sslmode=require&channel_binding=require",
        )

    def test_explicit_psycopg_url_untouched(self) -> None:
        url = "postgresql+psycopg://u:p@h/db"
        self.assertEqual(db.normalize_database_url(url), url)

    def test_sqlite_url_untouched(self) -> None:
        url = "sqlite+pysqlite:///C:/tmp/app.db"
        self.assertEqual(db.normalize_database_url(url), url)

    def test_blank_url_stays_blank(self) -> None:
        self.assertEqual(db.normalize_database_url("   "), "")


class PoolKwargsTests(unittest.TestCase):
    def test_sqlite_does_not_get_pool_settings(self) -> None:
        self.assertEqual(db._pool_kwargs("sqlite+pysqlite:///x.db"), {})

    def test_postgres_pool_is_small_by_default(self) -> None:
        kwargs = db._pool_kwargs("postgresql+psycopg://h/db")
        self.assertEqual(kwargs["pool_size"], 5)
        self.assertEqual(kwargs["max_overflow"], 5)
        self.assertEqual(kwargs["pool_recycle"], 1800)
        self.assertEqual(kwargs["pool_timeout"], 30)
        self.assertEqual(kwargs["connect_args"]["connect_timeout"], 10)

    def test_pool_size_is_env_tunable_and_guarded(self) -> None:
        with mock.patch.dict(db.os.environ, {"DATABASE_POOL_SIZE": "8", "DATABASE_MAX_OVERFLOW": "2"}):
            kwargs = db._pool_kwargs("postgresql+psycopg://h/db")
        self.assertEqual(kwargs["pool_size"], 8)
        self.assertEqual(kwargs["max_overflow"], 2)

        with mock.patch.dict(db.os.environ, {"DATABASE_POOL_SIZE": "0", "DATABASE_MAX_OVERFLOW": "-3"}):
            guarded = db._pool_kwargs("postgresql+psycopg://h/db")
        self.assertEqual(guarded["pool_size"], 1)  # 至少 1 个连接
        self.assertEqual(guarded["max_overflow"], 0)  # 不允许负数溢出

    def test_pool_size_garbage_falls_back_to_default(self) -> None:
        with mock.patch.dict(db.os.environ, {"DATABASE_POOL_SIZE": "not-a-number"}):
            self.assertEqual(db._pool_kwargs("postgresql+psycopg://h/db")["pool_size"], 5)


class SnapshotDisabledForExternalDatabaseTests(unittest.TestCase):
    def test_snapshot_config_is_disabled_when_database_is_postgres(self) -> None:
        config = db_snapshot.snapshot_config(
            {
                "DATABASE_URL": "postgresql://u:p@host/db",
                "DB_SNAPSHOT_REPO": "owner/repo",
                "DB_SNAPSHOT_TOKEN": "token",
            }
        )
        self.assertFalse(config["enabled"], "外部 Postgres 不需要 SQLite 快照")

    def test_snapshot_still_enabled_for_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = db_snapshot.snapshot_config(
                {
                    "DATABASE_URL": f"sqlite+pysqlite:///{pathlib.Path(tmp, 'app.db').as_posix()}",
                    "DB_SNAPSHOT_REPO": "owner/repo",
                    "DB_SNAPSHOT_TOKEN": "token",
                }
            )
        self.assertTrue(config["enabled"])


class MigrationCopyTests(unittest.TestCase):
    """用 SQLite→SQLite 验证复制逻辑（脚本本身不依赖源方言，PG 只是目标方言）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.module = _load_migration_module()

    def _prepare_source(self, tmp: pathlib.Path) -> str:
        url = "sqlite+pysqlite:///" + pathlib.Path(tmp, "source.db").as_posix()
        engine = create_engine(url, future=True)
        db.initialize_database(engine)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
        with factory() as session:
            session_repo.create_session(
                session,
                owner_email="migrate@example.com",
                problem_statement="迁移脚本测试：把这条会话带到新库",
            )
            session.commit()
        engine.dispose()
        return url

    def _target_url(self, tmp: pathlib.Path) -> str:
        return "sqlite+pysqlite:///" + pathlib.Path(tmp, "target.db").as_posix()

    def test_copy_all_moves_rows_and_verifies_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_text:
            tmp = pathlib.Path(tmp_text)
            source_url = self._prepare_source(tmp)
            target_url = self._target_url(tmp)
            counts = self.module.copy_all(source_url, target_url, log=lambda *_: None)
            self.assertEqual(counts["sessions"], 1)
            self.assertEqual(counts["messages"], 1)
            self.assertGreaterEqual(counts.get("product_states", 0), 1)

            target = create_engine(target_url, future=True)
            with target.connect() as conn:
                sessions = conn.execute(select(func.count()).select_from(db.SessionRow)).scalar_one()
                mail = conn.execute(select(db.SessionRow.owner_email)).scalar_one()
            target.dispose()
            self.assertEqual(sessions, 1)
            self.assertEqual(mail, "migrate@example.com")

    def test_rerun_with_truncate_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_text:
            tmp = pathlib.Path(tmp_text)
            source_url = self._prepare_source(tmp)
            target_url = self._target_url(tmp)
            self.module.copy_all(source_url, target_url, log=lambda *_: None)
            counts = self.module.copy_all(source_url, target_url, truncate=True, log=lambda *_: None)
            self.assertEqual(counts["sessions"], 1)

            target = create_engine(target_url, future=True)
            with target.connect() as conn:
                self.assertEqual(
                    conn.execute(select(func.count()).select_from(db.SessionRow)).scalar_one(), 1
                )
            target.dispose()

    def test_non_empty_target_requires_explicit_truncate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_text:
            tmp = pathlib.Path(tmp_text)
            source_url = self._prepare_source(tmp)
            target_url = self._target_url(tmp)
            self.module.copy_all(source_url, target_url, log=lambda *_: None)
            with self.assertRaises(RuntimeError) as ctx:
                self.module.copy_all(source_url, target_url, log=lambda *_: None)
            self.assertIn("--truncate", str(ctx.exception))

    def test_dry_run_does_not_write_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_text:
            tmp = pathlib.Path(tmp_text)
            source_url = self._prepare_source(tmp)
            target_url = self._target_url(tmp)
            counts = self.module.copy_all(source_url, target_url, dry_run=True, log=lambda *_: None)
            self.assertEqual(counts["sessions"], 1)

            target = create_engine(target_url, future=True)
            db.initialize_database(target)
            with target.connect() as conn:
                self.assertEqual(
                    conn.execute(select(func.count()).select_from(db.SessionRow)).scalar_one(), 0
                )
            target.dispose()

    def test_source_database_is_opened_read_only(self) -> None:
        url = self.module._readonly_sqlite_url("sqlite+pysqlite:///C:/tmp/app.db")
        self.assertIn("mode=ro", url)

    def test_coerce_value_handles_sqlite_looseness(self) -> None:
        from sqlalchemy import Boolean as SABoolean
        from sqlalchemy import Column, Integer, MetaData, Table, String

        metadata = MetaData()
        table = Table(
            "probe",
            metadata,
            Column("flag", SABoolean()),
            Column("count", Integer()),
            Column("name", String(16)),
        )
        flag_col, count_col, name_col = table.columns
        self.assertIs(self.module.coerce_value(1, flag_col), True)
        self.assertIs(self.module.coerce_value("0", flag_col), False)
        self.assertEqual(self.module.coerce_value("42", count_col), 42)
        self.assertEqual(self.module.coerce_value(7, count_col), 7)
        self.assertEqual(self.module.coerce_value(7, name_col), "7")
        self.assertIsNone(self.module.coerce_value(None, count_col))

class SchemaPortabilityTests(unittest.TestCase):
    def test_heartbeat_column_is_textual(self) -> None:
        """``run_claim`` 往 ``heartbeat_at`` 写 ISO 时间串；声明成 Integer 时 SQLite 能容忍、
        Postgres 会直接报 "invalid input syntax for type integer"（第 62 批真机迁移发现）。"""

        from sqlalchemy import String

        from repositories.database_schema import RunRow

        column = RunRow.__table__.c.heartbeat_at
        self.assertIsInstance(column.type, String)

    def test_iso_heartbeat_round_trips_through_orm(self) -> None:
        from sqlalchemy import Boolean, DateTime, Integer, String

        from repositories.database_schema import RunRow

        marker = "2026-11-30T15:00:00Z"
        table = RunRow.__table__
        # 只填「必填且无默认」的列：这些列在真实写入时由仓储层提供，这里给占位值，
        # 断言点只有 heartbeat_at 能否以文本形式存回。
        values: dict[str, object] = {"id": "run-heartbeat", "heartbeat_at": marker}
        for column in table.columns:
            if column.name in values or column.nullable:
                continue
            if column.default is not None or column.server_default is not None:
                continue
            if isinstance(column.type, Integer):
                values[column.name] = 0
            elif isinstance(column.type, Boolean):
                values[column.name] = False
            elif isinstance(column.type, DateTime):
                values[column.name] = None
            elif isinstance(column.type, String):
                values[column.name] = "x"
            else:
                values[column.name] = "{}"
        with tempfile.TemporaryDirectory() as tmp:
            engine = create_engine(f"sqlite+pysqlite:///{pathlib.Path(tmp, 'h.db').as_posix()}", future=True)
            try:
                db.initialize_database(engine)
                with engine.begin() as conn:
                    conn.execute(table.insert(), values)
                with engine.connect() as conn:
                    stored = conn.execute(select(table.c.heartbeat_at).where(table.c.id == "run-heartbeat")).scalar()
                self.assertEqual(stored, marker)
            finally:
                engine.dispose()


class ExternalEngineTests(unittest.TestCase):
    def test_postgres_url_builds_psycopg_engine_without_connecting(self) -> None:
        engine = db._build_engine(db.normalize_database_url("postgresql://u:p@127.0.0.1:5432/app"))
        try:
            self.assertEqual(engine.dialect.name, "postgresql")
            self.assertEqual(engine.dialect.driver, "psycopg")
            self.assertEqual(engine.pool.size(), 5)
        finally:
            engine.dispose()

    def test_sqlite_engine_keeps_single_file_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine = db._build_engine(f"sqlite+pysqlite:///{pathlib.Path(tmp, 'a.db').as_posix()}")
            try:
                self.assertEqual(engine.dialect.name, "sqlite")
                with engine.connect() as conn:
                    journal = conn.exec_driver_sql("PRAGMA journal_mode").scalar()
                self.assertEqual(str(journal).lower(), "wal")
            finally:
                engine.dispose()


class MigrationFailureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = _load_migration_module()

    def test_unreachable_target_fails_cleanly(self) -> None:
        """连不上目标库时给一行 [FAIL]，不要抛 traceback（真网络失败由 SQLAlchemyError 兜）。"""

        from sqlalchemy.exc import OperationalError

        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp, "source.db")
            source.write_bytes(b"")
            boom = OperationalError("connect failed", {}, Exception("connect failed"))
            with mock.patch.object(self.module, "create_engine", side_effect=boom):
                code = self.module.main(
                    ["--source", str(source), "--target", "postgresql://u:p@127.0.0.1:1/app"]
                )
        self.assertEqual(code, 1)

    def test_missing_target_argument_is_usage_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp, "source.db")
            source.write_bytes(b"")
            with mock.patch.dict(self.module.os.environ, {"DATABASE_URL": ""}):
                self.assertEqual(self.module.main(["--source", str(source)]), 2)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()


def _load_switch_module():
    path = ROOT / "scripts" / "switch_to_postgres.py"
    spec = importlib.util.spec_from_file_location("switch_to_postgres", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SwitchScriptTests(unittest.TestCase):
    """一键切换脚本：参数校验、失败退出码、干跑只统计不写目标。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.module = _load_switch_module()

    @staticmethod
    def _source_db(tmp: pathlib.Path) -> str:
        url = "sqlite+pysqlite:///" + pathlib.Path(tmp, "source.db").as_posix()
        engine = create_engine(url, future=True)
        db.initialize_database(engine)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
        with factory() as session:
            session_repo.create_session(
                session,
                owner_email="switch@example.com",
                problem_statement="切换脚本干跑测试",
            )
            session.commit()
        engine.dispose()
        return str(pathlib.Path(tmp, "source.db"))

    def test_sqlite_target_is_rejected(self) -> None:
        # 切库脚本只服务「SQLite → Postgres」，目标给 sqlite 说明用户搞错了命令。
        code = self.module.main(
            ["--source", "local", "--target", "sqlite+pysqlite:///switch-target.db"]
        )
        self.assertEqual(code, 2)

    def test_missing_local_source_returns_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_text:
            missing = pathlib.Path(tmp_text, "missing.db")
            code = self.module.main(
                [
                    "--source",
                    "local",
                    "--source-file",
                    str(missing),
                    "--target",
                    "postgresql://u:p@127.0.0.1:1/db",
                ]
            )
        self.assertEqual(code, 1)

    def test_dry_run_counts_rows_and_writes_nothing(self) -> None:
        import contextlib
        import io
        import json as jsonlib

        with tempfile.TemporaryDirectory() as tmp_text:
            source = self._source_db(pathlib.Path(tmp_text))
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = self.module.main(
                    [
                        "--source",
                        "local",
                        "--source-file",
                        source,
                        # 端口 1 一定连不上：能跑完说明干跑确实没碰目标库。
                        "--target",
                        "postgresql://u:p@127.0.0.1:1/db",
                        "--dry-run",
                        "--json",
                    ]
                )
        self.assertEqual(code, 0)
        payload = jsonlib.loads(stdout.getvalue().strip().splitlines()[-1])
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["counts"]["sessions"], 1)
        self.assertGreater(payload["rows"], 0)
