"""``workflows.loop`` 五阶段闭环的失败/预算/非法输出用例（从
``test_loop_workflow`` 拆出；共享基线在 ``tests/_loop_workflow_support.py``）。"""
from __future__ import annotations

import unittest

from tests._loop_workflow_support import (
    AppError,
    ErrorCode,
    FakeLLM,
    LoopRoundStatus,
    LoopStage,
    LoopStageStatus,
    LoopStatus,
    LoopWorkflowTestCase,
    PROMPT_TOKENS,
    PURPOSE_DEVELOP,
    PURPOSE_EVALUATE,
    PURPOSE_IDEATE,
    PURPOSE_TEST,
    PURPOSE_VALIDATE,
    RunStatus,
    StepStatus,
    _TightBudget,
    _prototype_payload,
    _report_payload,
    _scorecard_payload,
    _script,
    _validation_payload,
    loop_repo,
    loop_workflow,
    session_scope,
)


class LoopWorkflowFailureTests(LoopWorkflowTestCase):
    async def test_budget_shortfall_fails_without_product_state(self) -> None:
        self._prepare_round()
        llm = FakeLLM(_script())
        ctx = self.make_ctx(llm=llm, budget=_TightBudget())
        base_version = int(ctx.run.base_product_version)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.BUDGET_EXCEEDED)
        self.assertIsNone(outcome.product_state)
        self.assertEqual(outcome.events, [])
        self.assertEqual(llm.calls, [])
        self.assertIn("5 次上游调用", outcome.error_message)

        self.commit_outcome(outcome)
        run = self._run_row()
        self.assertEqual(run.status, RunStatus.failed.value)
        self.assertEqual(run.error_code, ErrorCode.BUDGET_EXCEEDED)
        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.failed.value)
        self.assertEqual(loop.loop_version, 3)
        self.assertEqual(self._round_row().status, LoopRoundStatus.failed.value)
        self.assertEqual(self._artifact_rows(), [])
        self.assertEqual(self._session_row().current_product_version, base_version)

    async def test_invalid_output_after_repair_fails_the_round(self) -> None:
        self._prepare_round()
        bad = {"title": "预算协同 MVP"}  # 缺 features → 结构校验失败
        llm = FakeLLM(
            {
                PURPOSE_IDEATE: [bad, bad],
                PURPOSE_VALIDATE: [_validation_payload()],
                PURPOSE_DEVELOP: [_prototype_payload()],
                PURPOSE_TEST: [_report_payload()],
                PURPOSE_EVALUATE: [_scorecard_payload()],
            }
        )
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.MODEL_OUTPUT_INVALID)
        self.assertIsNone(outcome.product_state)
        # 首轮 + 一次修复，且没有继续后面的阶段
        self.assertEqual(llm.purposes(), [PURPOSE_IDEATE, PURPOSE_IDEATE])
        self.assertEqual(outcome.usage.get("prompt_tokens"), 2 * PROMPT_TOKENS)

        self.commit_outcome(outcome)
        stage_rows = self._stage_rows()
        self.assertEqual(len(stage_rows), 1)
        self.assertEqual(stage_rows[0].stage, LoopStage.ideate.value)
        self.assertEqual(stage_rows[0].status, LoopStageStatus.failed.value)
        ideate_step = [
            step
            for step in self._step_rows()
            if step.logical_key == loop_workflow.STAGE_KEYS[LoopStage.ideate]
        ]
        self.assertEqual(ideate_step[0].status, StepStatus.failed.value)
        self.assertEqual(self._loop_row().status, LoopStatus.failed.value)
        self.assertEqual(self._round_row().status, LoopRoundStatus.failed.value)

    async def test_app_error_stage_failure_is_recorded(self) -> None:
        """PROD-02：阶段抛出 AppError（超时/预算/上下文）也要落失败阶段行。

        否则前端「阶段时间线」看不到任何失败阶段，用户无法定位失败原因。
        """

        self._prepare_round()
        failure = AppError(ErrorCode.RUN_DEADLINE_EXCEEDED, "模型调用超时，阶段未完成")
        llm = FakeLLM({PURPOSE_IDEATE: [failure]})
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.RUN_DEADLINE_EXCEEDED)
        self.assertIn("模型调用超时", outcome.error_message)
        self.assertIsNone(outcome.product_state)
        # 非修复性错误不重试，直接失败
        self.assertEqual(llm.purposes(), [PURPOSE_IDEATE])

        self.commit_outcome(outcome)
        stage_rows = self._stage_rows()
        self.assertEqual(len(stage_rows), 1)
        self.assertEqual(stage_rows[0].stage, LoopStage.ideate.value)
        self.assertEqual(stage_rows[0].status, LoopStageStatus.failed.value)
        self.assertEqual(stage_rows[0].error_code, ErrorCode.RUN_DEADLINE_EXCEEDED)
        self.assertIn("阶段执行失败", stage_rows[0].summary)
        ideate_step = [
            step
            for step in self._step_rows()
            if step.logical_key == loop_workflow.STAGE_KEYS[LoopStage.ideate]
        ]
        self.assertEqual(len(ideate_step), 1)
        self.assertEqual(ideate_step[0].status, StepStatus.failed.value)
        self.assertEqual(ideate_step[0].error_code, ErrorCode.RUN_DEADLINE_EXCEEDED)
        self.assertEqual(self._run_row().status, RunStatus.failed.value)
        self.assertEqual(self._run_row().error_code, ErrorCode.RUN_DEADLINE_EXCEEDED)
        self.assertEqual(self._loop_row().status, LoopStatus.failed.value)
        self.assertEqual(self._round_row().status, LoopRoundStatus.failed.value)
        self.assertEqual(self._artifact_rows(), [])

        # 前端拿到的快照里必须能看到失败阶段与错误码（PROD-02 的可定位性）
        with session_scope() as db:
            loop_row = loop_repo.get_loop(db, self.loop_id)
            snapshot = loop_repo.loop_to_snapshot(db, loop_row)
        self.assertEqual(snapshot.status, LoopStatus.failed)
        round_view = snapshot.rounds[0]
        self.assertEqual(round_view.status, LoopRoundStatus.failed)
        self.assertEqual(len(round_view.stages), 1)
        self.assertEqual(round_view.stages[0].stage, LoopStage.ideate)
        self.assertEqual(round_view.stages[0].status, LoopStageStatus.failed)
        self.assertEqual(round_view.stages[0].error_code, ErrorCode.RUN_DEADLINE_EXCEEDED)
        self.assertIn("阶段执行失败", round_view.stages[0].summary)

    async def test_missing_loop_parameters_is_invalid_request(self) -> None:
        self._create_plain_run()
        llm = FakeLLM({})
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.failed)
        self.assertEqual(outcome.error_code, ErrorCode.INVALID_REQUEST)
        self.assertIsNone(outcome.product_state)
        self.assertEqual(llm.calls, [])
        self.assertIn("loop", outcome.error_message)
        self.commit_outcome(outcome)
        self.assertEqual(self._run_row().status, RunStatus.failed.value)


if __name__ == "__main__":
    unittest.main()
