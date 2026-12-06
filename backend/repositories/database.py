"""数据库与 ORM schema（PRD ADR-03 / WP-02）。

约定：
- 默认 SQLite（WAL、foreign_keys=ON、busy_timeout=5000ms），可被 DATABASE_URL 覆盖；
- 每线程/任务独立 Session，事务中禁止等待模型或网络；
- 时间戳统一存 UTC ISO-8601 文本；租约/截止时间另存 epoch 秒整数；
- 消息、任务、事件、审计问题、幂等键与权限字段均可独立查询，并带约束。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

import os
import threading

from contextlib import contextmanager

from pathlib import Path

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    text,
)

from sqlalchemy.engine import Engine

from sqlalchemy.orm import (
    DeclarativeBase,
    Session,
    sessionmaker,
)

from typing import Callable, Iterator


from repositories.database_schema import (  # noqa: F401
    ALL_TABLES,
    AUDIT_STATUSES,
    AuditAssessmentRevisionRow,
    AuditQuestionRow,
    AuditReportRevisionRow,
    AuditRow,
    AuthChannelStateRow,
    AuthCodeRow,
    Base,
    CONTROL_ACTIONS,
    CONTROL_STATUSES,
    ControlIntentRow,
    EventRow,
    EvidenceRow,
    IdempotencyRow,
    LegacyArtifactRow,
    LlmConfigRow,
    LoginAccountRow,
    LoopArtifactRow,
    LoopRoundRow,
    LoopRow,
    LoopStageResultRow,
    MESSAGE_STAGES,
    MESSAGE_STATUSES,
    MemberGroupMemberRow,
    MemberGroupRow,
    MessageRow,
    MigrationRecordRow,
    ProductStateRow,
    RUN_STATUSES,
    RateLimitRow,
    RunRow,
    SENDER_KINDS,
    SESSION_PHASES,
    STEP_STATUSES,
    SessionIdAliasRow,
    SessionRow,
    SessionShareRow,
    StepCandidateRow,
    StepRow,
    _additive_schema_upgrade,
    add_missing_columns,
    _in,
    _upgrade_loop_artifact_kind_check,
)


BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = BACKEND_DIR / "data"
DEFAULT_DB_FILE = DEFAULT_DATA_DIR / "app.db"


def default_database_url() -> str:
    """默认使用 backend/data/app.db；测试可用 DATABASE_URL 或 configure() 覆盖。"""
    configured = os.environ.get("DATABASE_URL")
    if configured:
        return normalize_database_url(configured)
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite+pysqlite:///{DEFAULT_DB_FILE.as_posix()}"


def normalize_database_url(url: str) -> str:
    """把托管平台给的 Postgres 串统一成 psycopg3 驱动（第 62 批）。

    Neon / Supabase / Railway 控制台复制的连接串是 ``postgresql://…`` 或
    ``postgres://…``，SQLAlchemy 默认据此去找 psycopg2；本项目只装 psycopg3，
    所以这里改写成 ``postgresql+psycopg://``——用户把平台给的串直接粘进
    ``DATABASE_URL`` 就能用，不用记驱动名。

    其余 URL（``sqlite+pysqlite://``、``postgresql+psycopg://`` 本身）原样返回。
    """

    raw = (url or "").strip()
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw[len(prefix) :]
    return raw


def _pool_kwargs(url: str) -> dict:
    """外部数据库的连接池参数。

    默认池子刻意开得很小：HF Space 免费实例只有 2 vCPU / 512MB，每个 uvicorn
    worker 都持有一个连接池，池子大了只会把数据库的 ``max_connections`` 吃满
    （Neon/Supabase 免费档通常 20~60 个连接）。真的需要更大并发时用
    ``DATABASE_POOL_SIZE`` / ``DATABASE_MAX_OVERFLOW`` 调。
    """

    def _int(name: str, default: int, minimum: int) -> int:
        raw = (os.environ.get(name) or "").strip()
        try:
            return max(minimum, int(raw)) if raw else default
        except ValueError:
            return default

    if url.startswith("sqlite"):
        return {}
    return {
        "pool_size": _int("DATABASE_POOL_SIZE", 5, 1),
        "max_overflow": _int("DATABASE_MAX_OVERFLOW", 5, 0),
        "pool_timeout": 30,
        # 托管库通常几分钟就掐掉空闲连接；先于服务端回收，避免拿到死连接。
        "pool_recycle": 1800,
        "connect_args": {"connect_timeout": 10},
    }


def _apply_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # noqa: ANN001
    """每个新连接都设置 WAL / 外键 / 忙等，保证多进程下行为一致。"""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()



_lock = threading.Lock()
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_engine_url: str | None = None


def _build_engine(url: str) -> Engine:
    url = normalize_database_url(url)
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    else:
        kwargs.update(_pool_kwargs(url))
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _apply_sqlite_pragmas)
    # 第 57 批：把「这次事务写过东西」变成提交回调（供写触发快照使用）。
    event.listen(engine, "before_cursor_execute", _track_write_statement)
    event.listen(engine, "commit", _on_engine_commit)
    event.listen(engine, "rollback", _on_engine_rollback)
    return engine


def configure(database_url: str | None = None, *, force: bool = False) -> Engine:
    """配置全局 engine。测试可用 ``configure("sqlite+pysqlite:///:memory:", force=True)``。"""
    global _engine, _session_factory, _engine_url

    url = database_url or default_database_url()
    with _lock:
        if _engine is not None and not force:
            if _engine_url == url:
                return _engine
            raise RuntimeError(
                f"database already configured as {_engine_url}; call configure(force=True) to switch"
            )
        if _engine is not None and force:
            _engine.dispose()
        _engine = _build_engine(url)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False, future=True)
        _engine_url = url
        return _engine


def get_engine() -> Engine:
    if _engine is None:
        return configure()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        configure()
    assert _session_factory is not None
    return _session_factory


# --------------------------------------------------------------------------- #
# 提交回调（第 57 批）：把「真的写入了什么」变成可观察事件
# --------------------------------------------------------------------------- #
#
# 周期快照的代价是最坏丢一个周期的写入。第 57 批把「有提交」这件事暴露出来，
# 让快照模块可以做到「写后几秒内就落盘」，把最坏丢窗从 120s 压到个位数秒。
#
# 为什么用 Session 事件而不是在 session_scope 里 if 判断：
# - 业务代码也有自己 new_session() + commit() 的地方（Worker 每个任务一个），
#   只改 session_scope 会漏掉这些写；
# - before_flush 能看到「真的有改动」（new/dirty/deleted 非空），
#   纯读事务不会误触发上传。
#
# 回调本身必须是「极快的纯本地动作」（把标记文件写个时间戳），
# 绝不能在这里做网络上传或数据库操作：它在 flush 之后、commit 之前执行。


#: 认作「写」的 SQL 首关键字（覆盖 ORM flush 与 Core execute 两类写入路径）。
_WRITE_VERBS = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "REPLACE",
    "CREATE",
    "DROP",
    "ALTER",
    "TRUNCATE",
)
_commit_hooks: list[Callable[[], None]] = []
_hooks_lock = threading.Lock()


def register_commit_hook(hook: Callable[[], None]) -> None:
    """注册「提交成功后的回调」；重复注册同一函数是幂等的（便于热重载/测试）。"""

    with _hooks_lock:
        if hook not in _commit_hooks:
            _commit_hooks.append(hook)


def unregister_commit_hook(hook: Callable[[], None]) -> None:
    with _hooks_lock:
        if hook in _commit_hooks:
            _commit_hooks.remove(hook)


def _track_write_statement(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
    """在连接上记一句「这次事务出现过写」；只按 SQL 首个关键字判断，不解析语义。"""

    head = (statement or "").lstrip()[:16].upper()
    for verb in _WRITE_VERBS:
        if head.startswith(verb):
            conn.info["_had_writes"] = True
            return


def _notify_commit_hooks() -> None:
    with _hooks_lock:
        hooks = tuple(_commit_hooks)
    for hook in hooks:
        try:
            hook()
        except Exception:  # noqa: BLE001 - 标记失败不能拖垮业务事务
            logger.warning("event=db.commit_hook_failed hook=%r", hook, exc_info=True)


def _on_engine_commit(conn) -> None:  # noqa: ANN001
    """只有「写过东西且提交成功」才通知；纯读事务不会触发快照。"""

    if conn.info.pop("_had_writes", False):
        _notify_commit_hooks()


def _on_engine_rollback(conn) -> None:  # noqa: ANN001
    # 回滚说明这次改动没落盘，别让快照误以为有写入。
    conn.info.pop("_had_writes", None)


@contextmanager
def session_scope() -> Iterator[Session]:
    """一个短事务：正常退出提交，异常回滚。禁止在此块内等待模型/网络。"""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def new_session() -> Session:
    """给调用方自行管理生命周期的 Session（Worker 每个任务一个）。"""
    return get_session_factory()()


def initialize_database(engine: Engine | None = None, *, drop_first: bool = False) -> Engine:
    """建表 + 基础索引。生产迁移由 Alembic 负责，这里是本地/测试的快速路径。"""
    target = engine or get_engine()
    if drop_first:
        Base.metadata.drop_all(target)
    Base.metadata.create_all(target)
    _additive_schema_upgrade(target)
    # 跨方言补列：外部 Postgres 与 SQLite 都走一遍，缺列时自动加（NOT NULL 无默认值则启动失败）。
    added = add_missing_columns(target)
    if added:
        logger.warning("event=db.schema_upgrade.added_columns count=%s ddls=%s", len(added), added)
    return target



def dispose_engine() -> None:
    """释放当前引擎的所有连接（Windows 上不释放会锁住 sqlite 文件，导致临时目录删不掉）。"""
    global _engine, _session_factory, _engine_url
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _session_factory = None
        _engine_url = None


def reset_for_tests(database_url: str) -> Engine:
    """测试专用：切换到一个全新数据库并建表。"""
    dispose_engine()
    engine = configure(database_url, force=True)
    initialize_database(engine, drop_first=True)
    return engine


def healthcheck() -> bool:
    try:
        with session_scope() as db:
            db.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - 健康检查只返回布尔，不让探测异常冒泡
        # 保留布尔返回（调用方只关心可用性），但落一条日志：否则「数据库挂了」
        # 在 /health 里只表现为 ready=false，日志里什么都看不到。
        logger.warning("event=db.healthcheck_failed", exc_info=True)
        return False


__all__ = [
    "ALL_TABLES",
    "AuditAssessmentRevisionRow",
    "AuditQuestionRow",
    "AuditReportRevisionRow",
    "AuditRow",
    "AuthChannelStateRow",
    "AuthCodeRow",
    "Base",
    "ControlIntentRow",
    "EventRow",
    "EvidenceRow",
    "IdempotencyRow",
    "LegacyArtifactRow",
    "LlmConfigRow",
    "LoginAccountRow",
    "LoopArtifactRow",
    "LoopRow",
    "LoopRoundRow",
    "LoopStageResultRow",
    "MemberGroupMemberRow",
    "MemberGroupRow",
    "MessageRow",
    "MigrationRecordRow",
    "ProductStateRow",
    "RateLimitRow",
    "RunRow",
    "SessionIdAliasRow",
    "SessionRow",
    "SessionShareRow",
    "StepCandidateRow",
    "StepRow",
    "configure",
    "default_database_url",
    "get_engine",
    "get_session_factory",
    "dispose_engine",
    "healthcheck",
    "initialize_database",
    "new_session",
    "normalize_database_url",
    "register_commit_hook",
    "reset_for_tests",
    "session_scope",
    "unregister_commit_hook",
]
