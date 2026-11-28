"""contracts 子模块：Loop Studio 阶段产物、评分卡、闭环视图与 PAYLOAD_MODELS 映射（自原 contracts.py 按行切片，勿手改结构）。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# 依赖的前序子模块（按依赖顺序再导出）
from .constants import *  # noqa: F401,F403
from .enums import *  # noqa: F401,F403
from .commands import *  # noqa: F401,F403

# ---- 原 contracts.py 第 1352-1615 行 ----
class LoopAssumption(StrictModel):
    id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    statement: str = Field(min_length=1, max_length=600)
    risk: str = Field(default="", max_length=600)
    verification: str = Field(min_length=1, max_length=600)


class MvpFeature(StrictModel):
    id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1200)
    acceptance: str = Field(min_length=1, max_length=600)
    priority: FeaturePriority = FeaturePriority.should
    effort: EffortSize = EffortSize.m


class LoopMvpSpec(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1200)
    features: list[MvpFeature] = Field(default_factory=list, max_length=MAX_LOOP_FEATURES)
    assumptions: list[LoopAssumption] = Field(default_factory=list, max_length=MAX_LOOP_ASSUMPTIONS)
    not_in_scope: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _features_present(self) -> "LoopMvpSpec":
        if not self.features:
            raise ValueError("至少需要一个 MVP 功能")
        ids = [f.id for f in self.features]
        if len(set(ids)) != len(ids):
            raise ValueError("feature id 必须唯一")
        return self


class ValidationCheck(StrictModel):
    id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    feature_id: str | None = Field(default=None, max_length=MAX_LOCAL_ID_CHARS)
    question: str = Field(min_length=1, max_length=600)
    result: CheckResult = CheckResult.unknown
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    notes: str = Field(default="", max_length=600)


class LoopValidation(StrictModel):
    checks: list[ValidationCheck] = Field(default_factory=list, max_length=MAX_LOOP_CHECKS)
    summary: str = Field(default="", max_length=1200)
    unknowns: list[str] = Field(default_factory=list, max_length=8)


class PrototypeFile(StrictModel):
    path: str = Field(min_length=1, max_length=200)
    language: str = Field(default="text", max_length=32)
    content: str = Field(min_length=1, max_length=MAX_LOOP_FILE_CHARS)
    purpose: str = Field(default="", max_length=300)


class PrototypeSpec(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1200)
    entry_file: str = Field(min_length=1, max_length=200)
    run_command: str = Field(default="", max_length=300)
    files: list[PrototypeFile] = Field(default_factory=list, max_length=MAX_LOOP_FILES)
    limitations: str = Field(default="", max_length=600)
    requires_human_build: bool = True


class LoopTestCase(StrictModel):
    id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    feature_id: str | None = Field(default=None, max_length=MAX_LOCAL_ID_CHARS)
    title: str = Field(min_length=1, max_length=200)
    steps: list[str] = Field(default_factory=list, max_length=6)
    expected: str = Field(min_length=1, max_length=600)
    status: TestCaseStatus = TestCaseStatus.untested
    evidence: str = Field(default="", max_length=600)


class LoopTestReport(StrictModel):
    total: int = Field(default=0, ge=0, le=MAX_LOOP_CASES)
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    simulated: bool = True
    cases: list[LoopTestCase] = Field(default_factory=list, max_length=MAX_LOOP_CASES)
    notes: str = Field(default="", max_length=1200)

    @model_validator(mode="after")
    def _counts_match(self) -> "LoopTestReport":
        counted = len(self.cases)
        if counted and self.total != counted:
            self.total = counted
        return self


class LoopScoreDimension(StrictModel):
    key: LoopScoreKey
    score: int = Field(ge=0, le=100)
    max: int = Field(ge=1, le=100)
    reason: str = Field(default="", max_length=600)


class LoopScoreCard(StrictModel):
    total: int = Field(ge=0, le=100)
    dimensions: list[LoopScoreDimension] = Field(default_factory=list, max_length=MAX_LOOP_DIMENSIONS)
    verdict: LoopVerdict = LoopVerdict.pending
    blockers: list[str] = Field(default_factory=list, max_length=MAX_LOOP_BLOCKERS)
    highlights: list[str] = Field(default_factory=list, max_length=8)
    next_actions: list[str] = Field(default_factory=list, max_length=6)
    generated_by: str = Field(default="model", pattern="^(model|harness)$")
    hard_capped: bool = False


class LoopStageView(StrictModel):
    stage: LoopStage
    status: LoopStageStatus = LoopStageStatus.pending
    summary: str = ""
    error_code: str | None = None
    updated_at: str = ""


class LoopArtifactView(StrictModel):
    id: str
    kind: LoopArtifactKind
    title: str
    size_bytes: int = 0
    created_at: str = ""


#: 沙箱运行结果的稳定枚举：前端按 status 分支，不解析文案。
class SandboxStatus(StrEnum):
    passed = "passed"
    failed = "failed"
    timeout = "timeout"


class SandboxRunPayload(StrictModel):
    """一次沙箱执行的请求：``command`` 是 argv 数组（不经 shell，避免注入）。"""

    command: list[str] = Field(min_length=1, max_length=12)
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)


class SandboxRunReceipt(StrictModel):
    """沙箱执行结果（同时作为 ``sandbox_run`` 产物负载的公共字段集合）。"""

    id: str
    loop_id: str
    status: SandboxStatus
    command_display: str
    exit_code: int | None = None
    duration_ms: int = 0
    timeout_seconds: int = 0
    stdout_tail: str = ""
    stderr_tail: str = ""
    truncated: bool = False
    created_at: str = ""


class SandboxRunListPage(StrictModel):
    items: list[SandboxRunReceipt] = Field(default_factory=list)
    next_cursor: str | None = None


class SandboxStatusView(StrictModel):
    """沙箱能力开关视图：前端据此决定按钮可用性与提示文案。"""

    enabled: bool = False
    allowed_commands: list[str] = Field(default_factory=list)
    timeout_seconds: int = 0
    max_output_bytes: int = 0
    note: str = ""


class LoopRoundView(StrictModel):
    id: str
    ordinal: int = Field(ge=1)
    status: LoopRoundStatus = LoopRoundStatus.running
    score: int | None = None
    verdict: LoopVerdict = LoopVerdict.pending
    stages: list[LoopStageView] = Field(default_factory=list)
    artifacts: list[LoopArtifactView] = Field(default_factory=list)
    started_at: str = ""
    finished_at: str | None = None


class LoopSnapshot(StrictModel):
    loop_id: str
    session_id: str
    owner_email: str = ""
    status: LoopStatus = LoopStatus.running
    scope: LoopScope = LoopScope.mvp
    current_round: int = 1
    max_rounds: int = LOOP_ROUNDS_DEFAULT
    target_score: int = LOOP_TARGET_SCORE_DEFAULT
    loop_version: int = 1
    focus: str = ""
    rounds: list[LoopRoundView] = Field(default_factory=list)
    mvp_spec: LoopMvpSpec | None = None
    validation: LoopValidation | None = None
    prototype: PrototypeSpec | None = None
    test_report: LoopTestReport | None = None
    scorecard: LoopScoreCard | None = None
    latest_run_id: str | None = None
    decision: LoopDecisionKind | None = None
    decision_note: str = ""
    closed_at: str | None = None
    created_at: str = ""
    updated_at: str = ""


class LoopUpdatedPayload(StrictModel):
    """``loop.updated`` 事件负载：足够前端就地刷新，不替代 GET /loops/{id}。"""

    loop_id: str
    status: LoopStatus = LoopStatus.running
    current_round: int = 1
    loop_version: int = 1
    stage: LoopStage | None = None
    stage_status: LoopStageStatus | None = None
    round_status: LoopRoundStatus | None = None
    score: int | None = None
    verdict: LoopVerdict | None = None
    artifact_ids: list[str] = Field(default_factory=list, max_length=8)


class LoopAck(StrictModel):
    loop_id: str
    status: LoopStatus
    loop_version: int
    current_round: int
    run_id: str | None = None
    reused: bool = False


class StartLoopPayload(StrictModel):
    scope: LoopScope = LoopScope.mvp
    max_rounds: int = Field(default=LOOP_ROUNDS_DEFAULT, ge=MIN_LOOP_ROUNDS, le=MAX_LOOP_ROUNDS)
    target_score: int = Field(default=LOOP_TARGET_SCORE_DEFAULT, ge=LOOP_TARGET_SCORE_MIN, le=LOOP_TARGET_SCORE_MAX)
    focus: str = Field(default="", max_length=2000)
    expected_product_version: int | None = Field(default=None, ge=1)


class LoopDecisionPayload(StrictModel):
    loop_id: str = Field(min_length=1, max_length=64)
    expected_loop_version: int = Field(ge=1)
    decision: LoopDecisionKind
    note: str = Field(default="", max_length=2000)


PAYLOAD_MODELS: dict[Action, type[StrictModel]] = {
    Action.clarify: ClarifyPayload,
    Action.confirm_brief: ConfirmBriefPayload,
    Action.skip_clarification: SkipClarificationPayload,
    Action.revise_brief: ReviseBriefPayload,
    Action.add_evidence: AddEvidencePayload,
    Action.brainstorm: BrainstormPayload,
    Action.confirm_decision: ConfirmDecisionPayload,
    Action.start_audit: StartAuditPayload,
    Action.answer_audit: AnswerAuditPayload,
    Action.correct_audit_assessment: CorrectAssessmentPayload,
    Action.rebuild_legacy: RebuildLegacyPayload,
    Action.end_audit: EndAuditPayload,
    Action.cancel_audit: CancelAuditPayload,
    Action.start_loop: StartLoopPayload,
    Action.loop_decision: LoopDecisionPayload,
}
