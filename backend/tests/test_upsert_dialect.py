"""UPSERT 构造必须跟连接方言一致（第 67 批线上 500 的回归测试）。

线上事故：命令接口全部 500，堆栈是
``AttributeError: 'OnConflictDoUpdate' object has no attribute 'constraint_target'``
——因为代码用 ``sqlalchemy.dialects.sqlite.insert`` 构造语句，却交给了 Postgres 方言编译。
SQLite 上一切正常，所以只有真 Postgres 能暴露。
"""

from __future__ import annotations

import os
import time
import unittest

from sqlalchemy import text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session, sessionmaker

from repositories.database import _build_engine, initialize_database, normalize_database_url
from repositories.database_schema import RateLimitRow
from repositories.auth_repo import hit_rate_limit
from repositories.sql_dialect import upsert_insert


class _StubDialect:
    def __init__(self, name: str):
        self.name = name


class _StubBind:
    def __init__(self, name: str):
        self.dialect = _StubDialect(name)


class _StubSession:
    """只实现 get_bind()，用来验证选型逻辑。"""

    def __init__(self, dialect_name: str):
        self._bind = _StubBind(dialect_name)

    def get_bind(self):
        return self._bind


class UpsertDialectSelectionTests(unittest.TestCase):
    def test_sqlite_bind_selects_sqlite_insert(self) -> None:
        stmt = upsert_insert(_StubSession("sqlite"), RateLimitRow)
        self.assertIsInstance(stmt, sqlite.Insert)

    def test_postgres_bind_selects_postgres_insert(self) -> None:
        stmt = upsert_insert(_StubSession("postgresql"), RateLimitRow)
        self.assertIsInstance(stmt, postgresql.Insert)


class PostgresCompileTests(unittest.TestCase):
    """回归本体：同一份语句必须能被 PG 方言编译（旧写法会抛 AttributeError）。"""

    def _do_update(self):
        return (
            upsert_insert(_StubSession("postgresql"), RateLimitRow)
            .values(
                id="row-1",
                scope="auth",
                key="k",
                window_start=0,
                count=1,
                updated_at=0,
            )
            .on_conflict_do_update(
                index_elements=["scope", "key", "window_start"],
                set_={"count": RateLimitRow.count + 1, "updated_at": 1},
                where=(RateLimitRow.count < 5),
            )
            .returning(RateLimitRow.count)
        )

    def test_do_update_compiles_for_postgres(self) -> None:
        sql = str(self._do_update().compile(dialect=postgresql.dialect()))
        self.assertIn("ON CONFLICT", sql)
        self.assertIn("DO UPDATE", sql)

    def test_do_update_still_compiles_for_sqlite(self) -> None:
        stmt = (
            upsert_insert(_StubSession("sqlite"), RateLimitRow)
            .values(id="row-1", scope="auth", key="k", window_start=0, count=1, updated_at=0)
            .on_conflict_do_update(
                index_elements=["scope", "key", "window_start"],
                set_={"count": RateLimitRow.count + 1, "updated_at": 1},
            )
            .returning(RateLimitRow.count)
        )
        sql = str(stmt.compile(dialect=sqlite.dialect()))
        self.assertIn("ON CONFLICT", sql)


PG_URL = os.environ.get("PM_TEST_PG_URL", "")


@unittest.skipUnless(PG_URL, "需要 PM_TEST_PG_URL 指向真实 Postgres")
class PostgresRateLimitIntegrationTests(unittest.TestCase):
    """真库上验证「不存在则插入、存在则自增、到上限后拒绝」。"""

    def test_hit_rate_limit_upserts_on_postgres(self) -> None:
        url = normalize_database_url(PG_URL)
        engine = _build_engine(url)
        initialize_database(engine)
        try:
            session = sessionmaker(bind=engine)()
            try:
                scope = "test_upsert_pg"
                key = f"k-{os.getpid()}-{id(self)}"
                first = hit_rate_limit(
                    session, scope=scope, key=key, limit=2, window_seconds=60, now_epoch=int(time.time()) // 60 * 60
                )
                second = hit_rate_limit(
                    session, scope=scope, key=key, limit=2, window_seconds=60, now_epoch=int(time.time()) // 60 * 60
                )
                third = hit_rate_limit(
                    session, scope=scope, key=key, limit=2, window_seconds=60, now_epoch=int(time.time()) // 60 * 60
                )
                session.commit()
                count = session.execute(
                    text("SELECT count FROM rate_limits WHERE scope = :s AND key = :k"),
                    {"s": scope, "k": key},
                ).scalar_one()
            finally:
                session.close()
        finally:
            engine.dispose()

        self.assertTrue(first)
        self.assertTrue(second)
        self.assertFalse(third, "达到 limit 后不应再放行")
        self.assertEqual(count, 2)
