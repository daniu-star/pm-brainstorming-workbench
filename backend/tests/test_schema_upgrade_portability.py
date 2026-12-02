"""跨方言「补新增列」的回归测试（第 64 批）。

背景：项目没有 Alembic 版本目录，``create_all`` 只会给「不存在的表」建表，不会给
「已存在的表」补列。SQLite 上缺列是运行期 ``no such column``，Postgres 上是
``column ... does not exist``，两者都会让接口 500。``add_missing_columns`` 把这件事
做成启动时的自愈：可空列直接加、NOT NULL 带默认值加、NOT NULL 无默认值则拒绝启动。

这里用「自造的极小元数据」覆盖三种分支（不依赖项目 27 张表的完整 schema），
再验证「当前完整 schema 上是一次空操作」，最后有一个可选的真实 Postgres 用例
（仅当设置 ``PM_TEST_PG_URL`` 时运行，CI 上跳过）。
"""

from __future__ import annotations

import os
import tempfile
import unittest

from pathlib import Path

from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, text

from repositories.database_schema import add_missing_columns

_TMP_ROOT = Path(__file__).resolve().parents[1] / ".tmp_tests"


def _sqlite_engine():
    directory = tempfile.mkdtemp(prefix="schema-upgrade-", dir=str(_TMP_ROOT))
    path = Path(directory) / "probe.db"
    return create_engine(f"sqlite+pysqlite:///{path}", future=True)


def _demo_metadata(*, with_nullable: bool, with_not_null_default: bool, with_required: bool):
    metadata = MetaData()
    columns = [Column("id", String(8), primary_key=True), Column("name", String(32), nullable=False)]
    if with_nullable:
        columns.append(Column("note", String(64), nullable=True))
    if with_not_null_default:
        columns.append(Column("flag", String(8), nullable=False, server_default=text("'legacy'")))
    if with_required:
        columns.append(Column("owner", String(32), nullable=False))
    Table("demo", metadata, *columns)
    return metadata


class MissingColumnTests(unittest.TestCase):
    def test_adds_nullable_column_to_existing_table(self):
        engine = _sqlite_engine()
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE demo (id VARCHAR(8) PRIMARY KEY, name VARCHAR(32) NOT NULL)")
            conn.exec_driver_sql("INSERT INTO demo (id, name) VALUES ('a1', 'old')")

        metadata = _demo_metadata(with_nullable=True, with_not_null_default=False, with_required=False)
        statements = add_missing_columns(engine, metadata)

        self.assertEqual(len(statements), 1)
        self.assertIn("ADD COLUMN note", statements[0])
        with engine.begin() as conn:
            row = conn.exec_driver_sql("SELECT note FROM demo WHERE id = 'a1'").fetchone()
        self.assertIsNone(row[0])
        self.assertEqual(add_missing_columns(engine, metadata), [], "第二次调用应幂等")

    def test_adds_not_null_column_with_server_default(self):
        engine = _sqlite_engine()
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE demo (id VARCHAR(8) PRIMARY KEY, name VARCHAR(32) NOT NULL)")
            conn.exec_driver_sql("INSERT INTO demo (id, name) VALUES ('b2', 'legacy-row')")

        metadata = _demo_metadata(with_nullable=False, with_not_null_default=True, with_required=False)
        statements = add_missing_columns(engine, metadata)

        self.assertEqual(len(statements), 1)
        self.assertIn("NOT NULL DEFAULT 'legacy'", statements[0])
        with engine.begin() as conn:
            row = conn.exec_driver_sql("SELECT flag FROM demo WHERE id = 'b2'").fetchone()
        self.assertEqual(row[0], "legacy")

    def test_refuses_not_null_column_without_default(self):
        engine = _sqlite_engine()
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE demo (id VARCHAR(8) PRIMARY KEY, name VARCHAR(32) NOT NULL)")
            conn.exec_driver_sql("INSERT INTO demo (id, name) VALUES ('c3', 'needs-backfill')")

        metadata = _demo_metadata(with_nullable=False, with_not_null_default=False, with_required=True)

        with self.assertRaises(RuntimeError) as raised:
            add_missing_columns(engine, metadata)
        message = str(raised.exception)
        self.assertIn("demo", message)
        self.assertIn("owner", message)
        self.assertIn("NOT NULL", message)
        with engine.begin() as conn:
            columns = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(demo)")}
        self.assertNotIn("owner", columns, "拒绝时不应写入任何列")

    def test_noop_on_current_full_schema(self):
        """真实 27 张表的新库上必须是空操作（防止误判导致重复 ALTER）。"""

        from repositories import database as db

        directory = tempfile.mkdtemp(prefix="schema-upgrade-full-", dir=str(_TMP_ROOT))
        engine = db.reset_for_tests(f"sqlite+pysqlite:///{Path(directory) / 'full.db'}")
        self.assertEqual(add_missing_columns(engine), [])
        db.dispose_engine()


class PostgresMissingColumnTests(unittest.TestCase):
    """可选：真 Postgres 上验证 ALTER 语法与类型渲染（默认跳过）。"""

    @unittest.skipUnless(os.environ.get("PM_TEST_PG_URL"), "未设置 PM_TEST_PG_URL，跳过真实 Postgres 用例")
    def test_adds_column_and_type_on_postgres(self):
        engine = create_engine(os.environ["PM_TEST_PG_URL"], future=True, pool_pre_ping=True)
        table_name = "schema_probe_demo"
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP TABLE IF EXISTS {table_name}")
            conn.exec_driver_sql(
                f"CREATE TABLE {table_name} (id VARCHAR(8) PRIMARY KEY, name VARCHAR(32) NOT NULL)"
            )
            conn.exec_driver_sql(
                f"INSERT INTO {table_name} (id, name) VALUES ('p1', 'pg-old')"
            )

        metadata = MetaData()
        table = Table(
            table_name,
            metadata,
            Column("id", String(8), primary_key=True),
            Column("name", String(32), nullable=False),
            Column("note", String(64), nullable=True),
            Column("hits", Integer, nullable=True),
        )
        statements = add_missing_columns(engine, metadata)
        self.assertEqual(len(statements), 2)
        self.assertEqual(add_missing_columns(engine, metadata), [])
        with engine.begin() as conn:
            row = conn.exec_driver_sql(
                f"SELECT note, hits FROM {table_name} WHERE id = 'p1'"
            ).fetchone()
            conn.exec_driver_sql(f"DROP TABLE {table_name}")
        self.assertEqual(row, (None, None))
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
