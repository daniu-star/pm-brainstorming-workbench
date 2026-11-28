"""数据库与 ORM schema（PRD ADR-03 / WP-02）。

约定：
- 默认 SQLite（WAL、foreign_keys=ON、busy_timeout=5000ms），可被 DATABASE_URL 覆盖；
- 每线程/任务独立 Session，事务中禁止等待模型或网络；
- 时间戳统一存 UTC ISO-8601 文本；租约/截止时间另存 epoch 秒整数；
- 消息、任务、事件、审计问题、幂等键与权限字段均可独立查询，并带约束。
"""

from __future__ import annotations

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

from typing import Iterator


from repositories.database_schema import (  # noqa: F401
    ALL_TABLES,
    AUDIT_STATUSES,
    AuditAssessmentRevisionRow,
    AuditQuestionRow,
    AuditReportRevisionRow,
    AuditRow,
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
        return configured
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite+pysqlite:///{DEFAULT_DB_FILE.as_posix()}"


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
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _apply_sqlite_pragmas)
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
    except Exception:  # pragma: no cover - 健康检查只返回布尔
        return False


__all__ = [
    "ALL_TABLES",
    "AuditAssessmentRevisionRow",
    "AuditQuestionRow",
    "AuditReportRevisionRow",
    "AuditRow",
    "AuthCodeRow",
    "Base",
    "ControlIntentRow",
    "EventRow",
    "EvidenceRow",
    "IdempotencyRow",
    "LegacyArtifactRow",
    "LlmConfigRow",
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
    "reset_for_tests",
    "session_scope",
]
