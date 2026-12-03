"""方言无关的 UPSERT 构造（第 67 批补丁）。

背景：``ON CONFLICT`` 的构造器是**方言私有**的——``sqlalchemy.dialects.sqlite.insert``
生成的语句只能交给 SQLite 方言编译。项目早期只用 SQLite，于是四处 UPSERT 直接写了
``sqlite_insert(...)``；切到外部 Postgres 后，SQLAlchemy 的 PG 编译器遇到 SQLite 的
冲突子句对象会抛 ``AttributeError: 'OnConflictDoUpdate' object has no attribute
'constraint_target'``，表现为**所有命令接口 500**（读接口不受影响，所以很难第一眼发现）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def upsert_insert(db: Any, model: Any) -> Any:
    """返回与 ``db`` 所连方言匹配的 ``INSERT``，可直接接 ``.on_conflict_do_*()``。

    ``db`` 可以是 Session 或 Engine（内部统一走 ``get_bind()``）。
    """

    bind = db.get_bind() if hasattr(db, "get_bind") else db
    dialect = getattr(getattr(bind, "dialect", None), "name", "") or ""
    if dialect == "postgresql":
        return postgresql_insert(model)
    return sqlite_insert(model)


__all__ = ["upsert_insert"]
