"""命令服务测试的共享基类与常量（从 tests/test_command_service.py 抽出，便于控制单文件行数）。

``CommandTestCase`` 提供建会话/提交命令/填简报等公共步骤；各用例文件继承它，
并共用 ``OWNER`` / ``NOW_ISO`` / ``NOW_EPOCH``（固定 epoch 让同一用例的命令
落在同一限流窗口，避免测试抖动）。
"""

from __future__ import annotations

import unittest

from domain.contracts import (
    Action,
    CommandRequest,
    RunStatus,
    new_request_id,
)
from repositories import session_repo
from repositories.database import dispose_engine, reset_for_tests, session_scope
from services import command_service

OWNER = "owner@example.com"
NOW_ISO = "2026-11-19T00:00:00Z"
# 固定 epoch：同一个用例内所有命令落在同一限流窗口，避免测试抖动。
NOW_EPOCH = 1_763_510_400


class CommandTestCase(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name, "test.db").as_posix()
        reset_for_tests(f"sqlite+pysqlite:///{db_path}")

    def tearDown(self):
        dispose_engine()
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------- #
    def make_session(self, owner: str = OWNER) -> str:
        with session_scope() as db:
            session = session_repo.create_session(
                db, owner_email=owner, problem_statement="做一个自动写周报的工具"
            )
            return session.id

    def submit(
        self,
        session_id: str,
        action: Action,
        payload: dict | None = None,
        *,
        request_id: str | None = None,
        expected_version: int | None = None,
        owner: str = OWNER,
        now_epoch: int = NOW_EPOCH,
    ):
        command = CommandRequest(
            request_id=request_id or new_request_id(),
            action=action,
            expected_session_version=expected_version,
            payload=payload or {},
        )
        with session_scope() as db:
            return command_service.submit_command(
                db,
                owner_email=owner,
                session_id=session_id,
                command=command,
                now_iso=NOW_ISO,
                now_epoch=now_epoch,
            )

    def read_session(self, session_id: str):
        with session_scope() as db:
            return session_repo.require_session(db, session_id, owner_email=OWNER)

    def fill_required_brief(self, session_id: str) -> str:
        """用 revise_brief 填满四个必需字段，返回产品状态版本。"""
        with session_scope() as db:
            state = session_repo.get_product_state(db, session_id)
        fields = {
            "target_users": {"value": "需要每周汇报的项目经理", "status": "proposed"},
            "usage_scenario": {"value": "每周五下午自动汇总本周进展", "status": "proposed"},
            "core_problem": {"value": "手工写周报耗时且遗漏重点", "status": "proposed"},
            "success_criteria": {"value": "写周报时间从 40 分钟降到 5 分钟", "status": "proposed"},
        }
        receipt = self.submit(
            session_id,
            Action.revise_brief,
            {"expected_product_version": state.version, "fields": fields},
        )
        self.assertEqual(receipt.status, RunStatus.succeeded)
        with session_scope() as db:
            return session_repo.get_product_state(db, session_id).version

    def confirmed_session(self) -> tuple[str, int]:
        """澄清完成、已进入 brainstorming 的会话。"""
        session_id = self.make_session()
        version = self.fill_required_brief(session_id)
        self.submit(
            session_id,
            Action.confirm_brief,
            {"expected_product_version": version, "fields": {}},
            expected_version=self.read_session(session_id).session_version,
        )
        with session_scope() as db:
            state = session_repo.get_product_state(db, session_id)
            return session_id, state.version
