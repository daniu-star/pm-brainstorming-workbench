"""contracts 子模块：Canonical 枚举（PRD §5.4）+ Loop Studio 枚举 + 动作/事件/任务/上下文枚举（自原 contracts.py 按行切片，勿手改结构）。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ---- 原 contracts.py 第 234-636 行 ----
class SessionPhase(StrEnum):
    clarifying = "clarifying"
    brainstorming = "brainstorming"
    auditing = "auditing"
    audit_completed = "audit_completed"


class RunStatus(StrEnum):
    queued = "queued"
    running = "running"
    interrupted = "interrupted"
    cancel_requested = "cancel_requested"
    succeeded = "succeeded"
    partial_succeeded = "partial_succeeded"
    failed = "failed"
    cancelled = "cancelled"


TERMINAL_RUN_STATUSES = frozenset(
    {RunStatus.succeeded, RunStatus.partial_succeeded, RunStatus.failed, RunStatus.cancelled}
)
ACTIVE_RUN_STATUSES = frozenset({RunStatus.queued, RunStatus.running, RunStatus.interrupted, RunStatus.cancel_requested})


class StepStatus(StrEnum):
    pending = "pending"
    running = "running"
    interrupted = "interrupted"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    skipped = "skipped"


class MessageStatus(StrEnum):
    draft = "draft"
    completed = "completed"
    interrupted = "interrupted"
    cancelled = "cancelled"


class SenderKind(StrEnum):
    human = "human"
    agent = "agent"
    system = "system"


class RoleCode(StrEnum):
    coach = "coach"
    cto = "cto"
    designer = "designer"
    ops = "ops"
    target_user = "target_user"
    art = "art"
    client_dev = "client_dev"
    algo = "algo"
    qa = "qa"
    moderator = "moderator"
    interviewer = "interviewer"


class MessageStage(StrEnum):
    clarify = "clarify"
    brainstorm = "brainstorm"
    audit = "audit"
    system = "system"


class ClaimKind(StrEnum):
    fact = "fact"
    hypothesis = "hypothesis"
    feature = "feature"
    risk = "risk"
    question = "question"
    insight = "insight"


class ClaimStatus(StrEnum):
    proposed = "proposed"
    accepted = "accepted"
    rejected = "rejected"
    superseded = "superseded"


class EvidenceKind(StrEnum):
    methodology = "methodology"
    benchmark = "benchmark"
    user_statement = "user_statement"
    user_research = "user_research"
    market_source = "market_source"
    experiment_result = "experiment_result"


class VerificationStatus(StrEnum):
    unverified = "unverified"
    source_checked = "source_checked"
    user_confirmed = "user_confirmed"


class DecisionStatus(StrEnum):
    proposed = "proposed"
    confirmed = "confirmed"
    rejected = "rejected"
    superseded = "superseded"


class ExperimentStatus(StrEnum):
    proposed = "proposed"
    planned = "planned"
    completed = "completed"


class IssueStatus(StrEnum):
    open = "open"
    resolved = "resolved"


class BriefFieldStatus(StrEnum):
    unknown = "unknown"
    proposed = "proposed"
    confirmed = "confirmed"


class BriefStatus(StrEnum):
    draft = "draft"
    ready = "ready"
    confirmed = "confirmed"
    skipped = "skipped"


class AuditStatus(StrEnum):
    created = "created"
    opening = "opening"
    active = "active"
    closing = "closing"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class Assessment(StrEnum):
    not_discussed = "not_discussed"
    awaiting_answer = "awaiting_answer"
    needs_clarification = "needs_clarification"
    supported = "supported"
    gap = "gap"
    not_applicable = "not_applicable"


class EndReason(StrEnum):
    completed = "completed"
    user_ended = "user_ended"
    cancelled = "cancelled"
    failed = "failed"
    legacy_unstructured = "legacy_unstructured"


class TargetRole(StrEnum):
    auto = "auto"
    all = "all"
    cto = "cto"
    designer = "designer"
    ops = "ops"
    target_user = "target_user"
    art = "art"
    client_dev = "client_dev"
    algo = "algo"
    qa = "qa"


# --------------------------------------------------------------------------- #
# Loop Studio（产品内闭环：设想 → 检验 → 开发 → 测试 → 评测）
# --------------------------------------------------------------------------- #


class LoopStatus(StrEnum):
    running = "running"
    awaiting_decision = "awaiting_decision"
    shipped = "shipped"
    stopped = "stopped"
    failed = "failed"


class LoopScope(StrEnum):
    mvp = "mvp"
    optimize = "optimize"


class LoopStage(StrEnum):
    ideate = "ideate"
    validate = "validate"
    develop = "develop"
    test = "test"
    evaluate = "evaluate"


LOOP_STAGES: tuple[LoopStage, ...] = (
    LoopStage.ideate,
    LoopStage.validate,
    LoopStage.develop,
    LoopStage.test,
    LoopStage.evaluate,
)


class LoopStageStatus(StrEnum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"
    skipped = "skipped"


class LoopRoundStatus(StrEnum):
    running = "running"
    done = "done"
    failed = "failed"


class LoopVerdict(StrEnum):
    pending = "pending"
    pass_ = "pass"
    iterate = "iterate"
    blocked = "blocked"


class LoopDecisionKind(StrEnum):
    iterate = "iterate"
    ship = "ship"
    stop = "stop"


class LoopArtifactKind(StrEnum):
    mvp_spec = "mvp_spec"
    validation = "validation"
    prototype = "prototype"
    test_report = "test_report"
    scorecard = "scorecard"
    #: 真实执行沙箱的一次运行记录（见 ``services/loop_sandbox.py``）——
    #: 它把「开发/测试」阶段从文本产出推进到真实进程执行，结果作为证据留档。
    sandbox_run = "sandbox_run"


class CheckResult(StrEnum):
    unknown = "unknown"
    pass_ = "pass"
    fail = "fail"


class TestCaseStatus(StrEnum):
    untested = "untested"
    passed = "passed"
    failed = "failed"
    skipped = "skipped"


class FeaturePriority(StrEnum):
    must = "must"
    should = "should"
    could = "could"


class EffortSize(StrEnum):
    s = "S"
    m = "M"
    l = "L"


class LoopScoreKey(StrEnum):
    functionality = "functionality"
    feasibility = "feasibility"
    user_value = "user_value"
    risk = "risk"
    delivery = "delivery"
    testability = "testability"
    docs = "docs"


LOOP_SCORE_LABELS: dict[LoopScoreKey, str] = {
    LoopScoreKey.functionality: "功能可用性",
    LoopScoreKey.feasibility: "技术可行性",
    LoopScoreKey.user_value: "用户价值",
    LoopScoreKey.risk: "风险与验证",
    LoopScoreKey.delivery: "交付完整度",
    LoopScoreKey.testability: "可测试性",
    LoopScoreKey.docs: "文档与交接",
}

LOOP_SCORE_MAX: dict[LoopScoreKey, int] = {
    LoopScoreKey.functionality: 25,
    LoopScoreKey.feasibility: 15,
    LoopScoreKey.user_value: 20,
    LoopScoreKey.risk: 15,
    LoopScoreKey.delivery: 10,
    LoopScoreKey.testability: 10,
    LoopScoreKey.docs: 5,
}

MAX_LOOP_ROUNDS = 5
MIN_LOOP_ROUNDS = 1
LOOP_ROUNDS_DEFAULT = 3
LOOP_TARGET_SCORE_DEFAULT = 85
LOOP_TARGET_SCORE_MIN = 60
LOOP_TARGET_SCORE_MAX = 100
MAX_LOOP_FEATURES = 12
MAX_LOOP_ASSUMPTIONS = 8
MAX_LOOP_FILES = 12
MAX_LOOP_FILE_CHARS = 6000
MAX_LOOP_CHECKS = 12
MAX_LOOP_CASES = 20
MAX_LOOP_DIMENSIONS = 7
MAX_LOOP_BLOCKERS = 8
LOOP_STAGE_OUTPUT_TOKENS = 1500
LOOP_FINAL_OUTPUT_TOKENS = 2200


class Action(StrEnum):
    clarify = "clarify"
    confirm_brief = "confirm_brief"
    skip_clarification = "skip_clarification"
    revise_brief = "revise_brief"
    add_evidence = "add_evidence"
    brainstorm = "brainstorm"
    #: 内部动作：由 brainstorm 成功后自动排入（主持人归并），不接受用户提交。
    synthesis = "synthesis"
    confirm_decision = "confirm_decision"
    start_audit = "start_audit"
    answer_audit = "answer_audit"
    correct_audit_assessment = "correct_audit_assessment"
    rebuild_legacy = "rebuild_legacy"
    end_audit = "end_audit"
    cancel_audit = "cancel_audit"
    start_loop = "start_loop"
    loop_decision = "loop_decision"
    #: 内部动作：一轮闭环执行（start_loop / loop_decision(iterate) 自动排入）。
    loop_round = "loop_round"


NORMAL_ACTIONS: frozenset[Action] = frozenset(
    {
        Action.clarify,
        Action.confirm_brief,
        Action.skip_clarification,
        Action.revise_brief,
        Action.add_evidence,
        Action.brainstorm,
        Action.confirm_decision,
        Action.start_audit,
        Action.answer_audit,
        Action.correct_audit_assessment,
        Action.rebuild_legacy,
        Action.start_loop,
        Action.loop_decision,
    }
)
CONTROL_ACTIONS: frozenset[Action] = frozenset({Action.end_audit, Action.cancel_audit})


class ControlStatus(StrEnum):
    accepted = "accepted"
    scheduled = "scheduled"
    applied = "applied"
    failed = "failed"


class EventType(StrEnum):
    run_queued = "run.queued"
    run_started = "run.started"
    step_started = "step.started"
    role_output_updated = "role.output.updated"
    role_completed = "role.completed"
    product_state_updated = "product_state.updated"
    audit_updated = "audit.updated"
    loop_updated = "loop.updated"
    run_recovered = "run.recovered"
    run_completed = "run.completed"
    run_failed = "run.failed"
    run_cancelled = "run.cancelled"


TERMINAL_EVENT_TYPES = frozenset({EventType.run_completed, EventType.run_failed, EventType.run_cancelled})


class TaskKind(StrEnum):
    clarify = "clarify"
    brainstorm = "brainstorm"
    synthesis = "synthesis"
    peer_review = "peer_review"
    audit_open = "audit_open"
    audit_answer = "audit_answer"
    audit_report = "audit_report"
    rebuild_legacy = "rebuild_legacy"
    loop_round = "loop_round"


class ContextSection(StrEnum):
    role_protocol = "role_protocol"
    product_definition = "product_definition"
    product_state = "product_state"
    evidence = "evidence"
    audit_question = "audit_question"
    conversation = "conversation"
    current_input = "current_input"


class OriginKind(StrEnum):
    model = "model"
    human = "human"
    system = "system"
    legacy = "legacy"
