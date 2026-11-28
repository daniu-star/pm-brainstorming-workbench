"""``workflows.loop`` 五阶段闭环的成功路径用例（从 ``test_loop_workflow`` 拆出）。

共享常量、假 LLM、payload 工厂与 ``LoopWorkflowTestCase`` 位于
``tests/_loop_workflow_support.py``；本模块同时再导出 ``test_loop_runner``
依赖的 ``NOW_ISO/OWNER/WORKER/FakeLLM/_script``。"""
from __future__ import annotations

import unittest

from tests._loop_workflow_support import (
    Action,
    C,
    COMPLETION_TOKENS,
    FakeLLM,
    LoopArtifactKind,
    LoopRoundStatus,
    LoopStage,
    LoopStageStatus,
    LoopStatus,
    LoopVerdict,
    LoopWorkflowTestCase,
    NOW_ISO,
    OWNER,
    PROMPT_TOKENS,
    PURPOSE_IDEATE,
    RunStatus,
    STAGE_PURPOSES,
    StepStatus,
    WORKER,
    _LOW_SCORES,
    _scorecard_payload,
    _script,
    _spec_payload,
    _validation_payload,
    json,
    loop_repo,
    loop_workflow,
    run_repo,
    session_repo,
    session_scope,
    time,
)


class LoopWorkflowSuccessTests(LoopWorkflowTestCase):
    async def test_full_round_succeeds_and_awaits_decision(self) -> None:
        self._prepare_round()
        llm = FakeLLM(_script())
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertIsNotNone(outcome.product_state)
        base_version = int(ctx.run.base_product_version)
        expected_version = base_version + 1
        self.assertEqual(outcome.product_state.version, expected_version)
        self.assertEqual(len(outcome.events), 6)
        self.assert_stage_events(outcome, expected_loop_status=LoopStatus.awaiting_decision)
        self.assertEqual(outcome.events[-2]["payload"]["score"], 96)
        self.assertEqual(outcome.events[-2]["payload"]["verdict"], LoopVerdict.pass_.value)
        self.assertEqual(
            outcome.events[-1]["payload"]["product_version"], expected_version
        )
        self.assertEqual(
            outcome.events[-1]["payload"]["session_version"],
            int(ctx.session.session_version) + 1,
        )
        self.assertEqual(len(outcome.messages), 1)
        self.assertIn("第 1 轮闭环已完成：评分 96/100（待决策）", outcome.messages[0].content)
        self.assertEqual(outcome.usage.get("prompt_tokens"), 5 * PROMPT_TOKENS)
        self.assertEqual(outcome.usage.get("completion_tokens"), 5 * COMPLETION_TOKENS)

        # 产品状态：must 功能 → claims/options，一条 proposed 决策，无阻塞项
        state = outcome.product_state
        self.assertEqual(len(state.claims), 2)
        for claim in state.claims:
            self.assertEqual(claim.kind, C.ClaimKind.feature)
            self.assertEqual(claim.created_product_version, expected_version)
            self.assertEqual(claim.status, C.ClaimStatus.proposed)
            self.assertEqual(claim.role_code, None)
        self.assertEqual(len(state.options), 2)
        self.assertEqual(len(state.decisions), 1)
        self.assertEqual(state.decisions[0].status, C.DecisionStatus.proposed)
        self.assertEqual(state.unresolved_issues, [])
        self.assertEqual(state.source_run_id, self.run_id)

        # 提交后：版本、阶段 step、产物、Loop/Round 状态
        self.commit_outcome(outcome)
        self.assertEqual(
            self._session_row().current_product_version, expected_version
        )
        self.assertEqual(outcome.result_product_version, expected_version)

        steps = self._step_rows()
        self.assertEqual(len(steps), 5)
        keys = {step.logical_key for step in steps}
        self.assertEqual(
            keys,
            {loop_workflow.STAGE_KEYS[stage] for stage in LoopStage},
        )
        for step in steps:
            self.assertEqual(step.status, StepStatus.succeeded.value)
            self.assertEqual(step.kind, loop_workflow.LOOP_STEP_KIND)

        artifacts = self._artifact_rows()
        self.assertEqual(len(artifacts), 5)
        self.assertNotIn(
            LoopArtifactKind.sandbox_run.value,
            {str(artifact.kind) for artifact in artifacts},
            "沙箱产物只由 /sandbox-runs 追加，回合内不应出现",
        )
        self.assertEqual(
            {artifact.kind for artifact in artifacts},
            {
                LoopArtifactKind.mvp_spec.value,
                LoopArtifactKind.validation.value,
                LoopArtifactKind.prototype.value,
                LoopArtifactKind.test_report.value,
                LoopArtifactKind.scorecard.value,
            },
        )

        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)
        self.assertEqual(loop.current_round, 1)
        # 建 Loop 时 version=1，排期 +1，apply +1
        self.assertEqual(loop.loop_version, 3)
        self.assertEqual(self._round_row().status, LoopRoundStatus.done.value)
        self.assertEqual(int(self._round_row().score), 96)

        run = self._run_row()
        self.assertEqual(run.status, RunStatus.succeeded.value)

        persisted_loop = self._event_payloads(C.EventType.loop_updated.value)
        self.assertEqual(len(persisted_loop), 5)
        persisted_state = self._event_payloads(C.EventType.product_state_updated.value)
        self.assertEqual(len(persisted_state), 1)
        self.assertEqual(persisted_state[0]["product_version"], expected_version)
        self.assertEqual(llm.purposes(), STAGE_PURPOSES)

    async def test_validate_blocker_makes_run_partial_but_continues(self) -> None:
        self._prepare_round()
        llm = FakeLLM(_script(validation=_validation_payload(fail_first=True)))
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.partial_succeeded)
        self.assertIsNotNone(outcome.product_state)
        # 五个阶段都执行了，validate 之后仍继续
        self.assertEqual(llm.purposes(), STAGE_PURPOSES)
        self.assertEqual(len(outcome.events), 6)
        # 未达标（iterate）也必须进入决策态，否则闭环会永久停留在 running。
        self.assert_stage_events(
            outcome, expected_loop_status=LoopStatus.awaiting_decision
        )

        # validate 阶段事件标记 failed，其余为 done
        events = [
            event
            for event in outcome.events
            if event["type"] == C.EventType.loop_updated.value
        ]
        self.assertEqual(events[1]["payload"]["stage_status"], LoopStageStatus.failed.value)
        for index in (0, 2, 3, 4):
            self.assertEqual(events[index]["payload"]["stage_status"], LoopStageStatus.done.value)
        # 硬规则：1 项 p0 阻塞 → 96 被压到 70
        self.assertEqual(events[4]["payload"]["score"], 70)
        self.assertEqual(events[4]["payload"]["verdict"], LoopVerdict.iterate.value)
        self.assertIn("部分完成", outcome.messages[0].content)
        self.assertEqual(len(outcome.product_state.unresolved_issues), 1)

        self.commit_outcome(outcome)
        stage_rows = self._stage_rows()
        self.assertEqual(len(stage_rows), 5)
        statuses = {row.stage: row.status for row in stage_rows}
        self.assertEqual(statuses[LoopStage.validate.value], LoopStageStatus.failed.value)
        for stage in (LoopStage.ideate, LoopStage.develop, LoopStage.test, LoopStage.evaluate):
            self.assertEqual(statuses[stage.value], LoopStageStatus.done.value)

        steps = self._step_rows()
        validate_step = [
            step
            for step in steps
            if step.logical_key == loop_workflow.STAGE_KEYS[LoopStage.validate]
        ]
        self.assertEqual(len(validate_step), 1)
        self.assertEqual(validate_step[0].status, StepStatus.failed.value)

        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)
        self.assertEqual(loop.loop_version, 3)
        round_row = self._round_row()
        self.assertEqual(round_row.status, LoopRoundStatus.done.value)
        self.assertEqual(int(round_row.score), 70)
        self.assertEqual(round_row.verdict, LoopVerdict.iterate.value)

        scorecards = [
            artifact
            for artifact in self._artifact_rows()
            if artifact.kind == LoopArtifactKind.scorecard.value
        ]
        self.assertEqual(len(scorecards), 1)
        payload = json.loads(scorecards[0].payload_json)
        self.assertEqual(payload["total"], 70)

    async def test_evaluate_blockers_hard_cap_model_score(self) -> None:
        self._prepare_round()
        scorecard = _scorecard_payload(
            blockers=["关键假设未验证", "缺少真实用户反馈"]
        )
        llm = FakeLLM(_script(scorecard=scorecard))
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assertEqual(len(outcome.product_state.unresolved_issues), 2)
        self.assert_stage_events(
            outcome, expected_loop_status=LoopStatus.awaiting_decision
        )
        evaluate_event = outcome.events[-2]["payload"]
        self.assertEqual(evaluate_event["score"], 70)
        self.assertEqual(evaluate_event["verdict"], LoopVerdict.iterate.value)

        self.commit_outcome(outcome)
        scorecards = [
            artifact
            for artifact in self._artifact_rows()
            if artifact.kind == LoopArtifactKind.scorecard.value
        ]
        self.assertEqual(len(scorecards), 1)
        payload = json.loads(scorecards[0].payload_json)
        self.assertEqual(payload["total"], 70)
        self.assertTrue(payload["hard_capped"])
        self.assertEqual(payload["generated_by"], "harness")
        self.assertEqual(len(payload["blockers"]), 2)
        # 维度仍被补全为 7 个；硬上限只压 total，不重写各维度得分
        self.assertEqual(len(payload["dimensions"]), len(C.LOOP_SCORE_MAX))
        self.assertGreaterEqual(
            sum(int(d["score"]) for d in payload["dimensions"]), payload["total"]
        )
        self.assertEqual(int(self._round_row().score), 70)

    async def test_exhausted_round_awaits_decision(self) -> None:
        self._prepare_round(max_rounds=1)
        scorecard = _scorecard_payload(scores=_LOW_SCORES)
        llm = FakeLLM(_script(scorecard=scorecard))
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assert_stage_events(outcome, expected_loop_status=LoopStatus.awaiting_decision)
        self.assertEqual(outcome.events[-2]["payload"]["score"], 40)
        self.assertEqual(outcome.events[-2]["payload"]["verdict"], LoopVerdict.iterate.value)
        self.assertIn("待决策", outcome.messages[0].content)

        self.commit_outcome(outcome)
        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)
        self.assertEqual(int(loop.max_rounds), 1)
        scorecards = [
            artifact
            for artifact in self._artifact_rows()
            if artifact.kind == LoopArtifactKind.scorecard.value
        ]
        payload = json.loads(scorecards[0].payload_json)
        self.assertIn("轮次已用尽，请决定交付或停止", payload["next_actions"])

    async def test_nonpass_round_awaits_decision_and_iterate_queues_round_two(
        self,
    ) -> None:
        """回归 AUD-01：评分未达标但轮次未耗尽时闭环必须可决策、可续轮。

        修复前该轮结束后 ``loop.status=running``，``loop_decision`` 返回
        ``LOOP_NOT_AWAITING_DECISION``、``start_loop`` 又返回 ``LOOP_ACTIVE``，
        用户没有任何出口（闭环永久死锁）。
        """

        self._prepare_round(max_rounds=3)
        llm = FakeLLM(_script(scorecard=_scorecard_payload(scores=_LOW_SCORES)))
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.assert_stage_events(
            outcome, expected_loop_status=LoopStatus.awaiting_decision
        )
        self.assertEqual(outcome.events[-2]["payload"]["score"], 40)
        self.assertEqual(
            outcome.events[-2]["payload"]["verdict"], LoopVerdict.iterate.value
        )

        self.commit_outcome(outcome)
        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)
        self.assertEqual(int(loop.current_round), 1)
        self.assertEqual(loop.loop_version, 3)

        # 决策必须被接受，并真排出第 2 轮（不含模型调用，只建 Run/round）。
        receipt = self._submit(
            Action.loop_decision,
            {
                "loop_id": self.loop_id,
                "expected_loop_version": int(loop.loop_version),
                "decision": "iterate",
                "note": "补齐阻塞项后再跑一轮",
            },
        )
        self.assertEqual(receipt.loop_id, self.loop_id)
        self.assertNotEqual(receipt.run_id, self.run_id)
        with session_scope() as db:
            row = loop_repo.get_loop(db, self.loop_id)
            self.assertEqual(row.status, LoopStatus.running.value)
            self.assertEqual(int(row.current_round), 2)
            self.assertEqual(str(row.latest_run_id), receipt.run_id)
            round2 = loop_repo.get_round(db, loop_id=self.loop_id, ordinal=2)
            self.assertIsNotNone(round2)
            self.assertEqual(str(round2.run_id), receipt.run_id)

    async def test_blocked_verdict_also_awaits_decision(self) -> None:
        """回归 AUD-01：3 条 blocker（verdict=blocked）同样不能停在 running。"""

        self._prepare_round(max_rounds=3)
        scorecard = _scorecard_payload(blockers=["假设未验证", "缺少原型", "无测试报告"])
        llm = FakeLLM(_script(scorecard=scorecard))
        ctx = self.make_ctx(llm=llm)
        outcome = await loop_workflow.run_loop_round(ctx)

        self.assertEqual(outcome.events[-2]["payload"]["verdict"], LoopVerdict.blocked.value)
        self.assert_stage_events(
            outcome, expected_loop_status=LoopStatus.awaiting_decision
        )

        self.commit_outcome(outcome)
        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)

        receipt = self._submit(
            Action.loop_decision,
            {
                "loop_id": self.loop_id,
                "expected_loop_version": int(loop.loop_version),
                "decision": "iterate",
            },
        )
        self.assertNotEqual(receipt.run_id, self.run_id)

    async def test_second_round_appends_prior_state_and_keeps_confirmed_decision(
        self,
    ) -> None:
        """回归 PRD-01（P0）：第二轮必须「追加」产品状态，不能整体覆盖上一轮产物。

        ``docs/loop-studio-interfaces.md:97`` 契约要求 claims/options/decisions/
        unresolved_issues 追加；若 ``_build_product_state`` 用本轮局部 list 整体
        覆盖，用户在第 1 轮确认的决策与上一轮 claims/options/experiments 会在
        交付前消失，并留下 experiment → claim 的悬空引用。
        """

        self._prepare_round(max_rounds=3)
        first = await loop_workflow.run_loop_round(
            self.make_ctx(llm=FakeLLM(_script(scorecard=_scorecard_payload(scores=_LOW_SCORES))))
        )
        self.assertEqual(first.status, RunStatus.succeeded)
        self.commit_outcome(first)

        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)
        self.assertEqual(int(loop.current_round), 1)

        # 预置：第 1 轮产物 + 用户已确认决策 + 引用既有 claim 的 experiment/issue。
        # 先复制出「本轮不可能重现」的遗留 claim/option，才能区分「追加保留」与
        # 「整体覆盖」；与本轮同文本的新条目应走去重（_append_new），不产生重复。
        with session_scope() as db:
            session = session_repo.get_session(db, self.session_id)
            state = session_repo.get_product_state(db, self.session_id)
            prior_claim = state.claims[0].model_copy(
                update={
                    "id": C.new_id(),
                    "text": "遗留假设：离线场景下也需要预算协同",
                }
            )
            prior_option = state.options[0].model_copy(
                update={
                    "id": C.new_id(),
                    "title": "遗留方案：离线优先",
                    "summary": "断网时先本地暂存，联网后同步",
                    "claim_ids": [prior_claim.id],
                }
            )
            prior_decision = state.decisions[0].model_copy(
                update={
                    "id": C.new_id(),
                    "option_id": prior_option.id,
                    "rationale": "第 0 轮：用户已确认离线优先方案",
                    "status": C.DecisionStatus.confirmed,
                    "confirmed_by": OWNER,
                    "confirmed_at": NOW_ISO,
                }
            )
            prior_issue = C.UnresolvedIssue(
                id=C.new_id(),
                kind="gap",
                text="缺少留存数据",
                status=C.IssueStatus.open,
                dimension="loop",
            )
            experiment = C.ExperimentItem(
                id=C.new_id(),
                hypothesis_claim_id=prior_claim.id,
                method="A/B 测试",
            )
            preset = state.model_copy(
                update={
                    "version": int(state.version) + 1,
                    "claims": [*state.claims, prior_claim],
                    "options": [*state.options, prior_option],
                    "decisions": [prior_decision],
                    "experiments": [experiment],
                    "unresolved_issues": [prior_issue],
                }
            )
            session_repo.save_product_state(db, session, preset, now_iso=NOW_ISO)

        # 用户选择「继续迭代」→ 第 2 轮 Run 入队，由测试 Worker 领取
        receipt = self._submit(
            Action.loop_decision,
            {
                "loop_id": self.loop_id,
                "expected_loop_version": int(loop.loop_version),
                "decision": "iterate",
                "note": "第二轮补齐阻塞项",
            },
        )
        self.assertNotEqual(receipt.run_id, self.run_id)
        self.run_id = str(receipt.run_id)
        claimed = run_repo.claim_next_run(
            self.db, worker_id=WORKER, now_epoch=int(time.time()), lease_seconds=60
        )
        self.assertIsNotNone(claimed)
        self.assertEqual(str(claimed.id), self.run_id)
        self.db.commit()

        # 第 2 轮给出与本轮不同的 must 功能，才能验证「追加」而非仅「去重」
        round2_spec = _spec_payload()
        for feature in round2_spec["features"]:
            feature["title"] = f"{feature['title']}（第 2 轮细化）"
            feature["description"] = f"{feature['description']}（第 2 轮细化）"
        round2_script = _script()
        round2_script[PURPOSE_IDEATE] = [round2_spec]
        ctx2 = self.make_ctx(llm=FakeLLM(round2_script))
        self.assertEqual(int(ctx2.run.base_product_version), int(preset.version))
        second = await loop_workflow.run_loop_round(ctx2)
        self.assertEqual(second.status, RunStatus.succeeded)
        merged = second.product_state
        self.assertIsNotNone(merged)
        base = int(preset.version)
        self.assertEqual(merged.version, base + 1)

        # 1) 旧条目一条都不能丢（P0 核心断言）
        claim_ids = set(merged.claim_ids())
        self.assertIn(prior_claim.id, claim_ids)
        self.assertIn(prior_option.id, merged.option_ids())
        self.assertIn(prior_decision.id, merged.decision_ids())
        self.assertIn(prior_issue.id, {issue.id for issue in merged.unresolved_issues})
        # 2) 本轮 must 功能按数量追加（2 个 feature → claims/options 各 +2），
        #    且与本轮文本相同的历史条目去重、不产生重复 id
        self.assertEqual(len(merged.claims), len(preset.claims) + 2)
        self.assertEqual(len(merged.options), len(preset.options) + 2)
        self.assertEqual(len(claim_ids), len(merged.claims))
        self.assertEqual(
            len({(str(claim.kind), claim.text) for claim in merged.claims}),
            len(merged.claims),
        )
        # 3) 已确认决策保持 confirmed；本轮只追加一条 proposed 建议
        kept = next(item for item in merged.decisions if item.id == prior_decision.id)
        self.assertEqual(kept.status, C.DecisionStatus.confirmed)
        self.assertEqual(kept.confirmed_by, OWNER)
        new_decisions = [
            item for item in merged.decisions if item.id != prior_decision.id
        ]
        self.assertEqual(len(new_decisions), 1)
        self.assertEqual(new_decisions[0].status, C.DecisionStatus.proposed)
        # 4) experiment 引用的 claim 仍在：整体覆盖会删旧 claim 留下悬空引用
        self.assertEqual(len(merged.experiments), 1)
        self.assertEqual(
            [
                item.id
                for item in merged.experiments
                if item.hypothesis_claim_id
                and item.hypothesis_claim_id not in claim_ids
            ],
            [],
        )

        # 提交后落库同样是「旧 + 新」，而不是只剩本轮
        self.commit_outcome(second)
        with session_scope() as db:
            persisted = session_repo.get_product_state(db, self.session_id)
        self.assertEqual(persisted.version, base + 1)
        self.assertEqual(len(persisted.claims), len(preset.claims) + 2)
        self.assertIn(prior_claim.id, persisted.claim_ids())
        self.assertIn(prior_decision.id, persisted.decision_ids())

    async def test_ship_confirms_loop_decision_and_bumps_version(self) -> None:
        """回归 PRD-04：交付即签字，闭环生成的 proposed 决策必须收口为 confirmed。

        修复前 ship 只关闭 loop、不动产品状态：画布在「已交付」后仍显示
        「确认决策」，用户还能改写决策，交付动作与产品状态自相矛盾。
        """

        self._prepare_round(max_rounds=3)
        outcome = await loop_workflow.run_loop_round(
            self.make_ctx(llm=FakeLLM(_script()))
        )
        self.assertEqual(outcome.status, RunStatus.succeeded)
        self.commit_outcome(outcome)

        with session_scope() as db:
            state = session_repo.get_product_state(db, self.session_id)
            decision = state.decisions[0]
            self.assertEqual(decision.status, C.DecisionStatus.proposed)
            self.assertEqual(decision.source_run_id, self.run_id)
            version = int(state.version)

        loop = self._loop_row()
        self.assertEqual(loop.status, LoopStatus.awaiting_decision.value)
        receipt = self._submit(
            Action.loop_decision,
            {
                "loop_id": self.loop_id,
                "expected_loop_version": int(loop.loop_version),
                "decision": "ship",
                "note": "交付主流程",
            },
        )
        self.assertEqual(receipt.status, RunStatus.succeeded.value)

        with session_scope() as db:
            shipped = session_repo.get_product_state(db, self.session_id)
            shipped_loop = loop_repo.get_loop(db, self.loop_id)
        self.assertEqual(shipped.version, version + 1)
        confirmed = next(item for item in shipped.decisions if item.id == decision.id)
        self.assertEqual(confirmed.status, C.DecisionStatus.confirmed)
        self.assertFalse(confirmed.needs_review)
        self.assertEqual(confirmed.confirmed_by, OWNER)
        self.assertEqual(shipped_loop.status, LoopStatus.shipped.value)
        self.assertIsNone(self._session_row().active_run_id)


if __name__ == "__main__":
    unittest.main()
