"""contracts 子模块：产品定义（简报/论断/选项/决策/实验/产品状态）+ 画布与审计模型（自原 contracts.py 按行切片，勿手改结构）。"""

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

# ---- 原 contracts.py 第 643-1128 行 ----
BRIEF_FIELDS: tuple[str, ...] = (
    "target_users",
    "usage_scenario",
    "core_problem",
    "current_alternatives",
    "product_form",
    "constraints",
    "success_criteria",
)

# 缺少这些字段时不可展示"确认定义"卡片（FR-01）
BRIEF_REQUIRED_FIELDS: tuple[str, ...] = (
    "target_users",
    "usage_scenario",
    "core_problem",
    "success_criteria",
)


class BriefField(StrictModel):
    value: str | None = Field(default=None, max_length=2000)
    status: BriefFieldStatus = BriefFieldStatus.unknown
    source_message_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)

    @model_validator(mode="after")
    def _unknown_has_no_value(self) -> "BriefField":
        if self.status == BriefFieldStatus.unknown and self.value:
            # 允许保留历史值，但 unknown 必须显式清空，避免"未确认却被当成已知"
            self.value = None
        return self


class ProductBrief(StrictModel):
    target_users: BriefField = Field(default_factory=BriefField)
    usage_scenario: BriefField = Field(default_factory=BriefField)
    core_problem: BriefField = Field(default_factory=BriefField)
    current_alternatives: BriefField = Field(default_factory=BriefField)
    product_form: BriefField = Field(default_factory=BriefField)
    constraints: BriefField = Field(default_factory=BriefField)
    success_criteria: BriefField = Field(default_factory=BriefField)
    status: BriefStatus = BriefStatus.draft
    skipped: bool = False

    def known(self, field: str) -> bool:
        item: BriefField = getattr(self, field)
        return bool(item.value) and item.status != BriefFieldStatus.unknown

    def confirmed(self, field: str) -> bool:
        item: BriefField = getattr(self, field)
        return item.status == BriefFieldStatus.confirmed and bool(item.value)

    def missing_fields(self) -> list[str]:
        return [f for f in BRIEF_FIELDS if not self.known(f)]

    def required_missing(self) -> list[str]:
        return [f for f in BRIEF_REQUIRED_FIELDS if not self.known(f)]

    def ready(self) -> bool:
        """可供用户确认（不代表事实已验证）。"""
        return not self.required_missing()

    def confirmed_fields(self) -> dict[str, str]:
        return {f: str(getattr(self, f).value) for f in BRIEF_FIELDS if self.confirmed(f)}


def empty_brief() -> ProductBrief:
    return ProductBrief()


# --------------------------------------------------------------------------- #
# ProductState 组成（§5.2）
# --------------------------------------------------------------------------- #


class Claim(StrictModel):
    id: str
    kind: ClaimKind
    text: str = Field(min_length=1, max_length=MAX_CLAIM_TEXT_CHARS)
    source_message_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    origin: OriginKind = OriginKind.model
    status: ClaimStatus = ClaimStatus.proposed
    supersedes_id: str | None = None
    created_product_version: int = 1
    confidence_level: Literal["low", "medium", "high"] | None = None
    role_code: RoleCode | None = None
    # AC-20：论断里在来源原文中找不到的数字（未验证数字），由 services/number_guard.py 标注。
    unverified_numbers: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)


class OptionItem(StrictModel):
    id: str
    title: str = Field(min_length=1, max_length=300)
    summary: str | None = Field(default=None, max_length=2000)
    claim_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    tradeoffs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    risk_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    assumption_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    experiment_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    origin: OriginKind = OriginKind.model
    status: ClaimStatus = ClaimStatus.proposed


class DecisionItem(StrictModel):
    id: str
    option_id: str | None = None
    rationale: str = Field(default="", max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    open_issue_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    status: DecisionStatus = DecisionStatus.proposed
    needs_review: bool = False
    confirmed_by: str | None = None
    confirmed_at: str | None = None
    origin: OriginKind = OriginKind.model
    #: 生成该决策建议的 Run（Loop 轮次）；交付时据此把本闭环的 proposed 决策收口。
    source_run_id: str | None = None


class ExperimentItem(StrictModel):
    id: str
    hypothesis_claim_id: str | None = None
    method: str = Field(default="", max_length=2000)
    success_criterion: str = Field(default="", max_length=1000)
    needed_data: str | None = Field(default=None, max_length=1000)
    status: ExperimentStatus = ExperimentStatus.proposed
    result_evidence_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    origin: OriginKind = OriginKind.model


class UnresolvedIssue(StrictModel):
    id: str
    kind: Literal["risk", "assumption", "question", "conflict", "gap"] = "question"
    text: str = Field(min_length=1, max_length=1000)
    related_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    status: IssueStatus = IssueStatus.open
    dimension: str | None = None


class ProductState(StrictModel):
    """产品内容快照；版本只增长，旧版本保留（§5.3 第 5 条）。"""

    session_id: str
    version: int = Field(default=1, ge=1)
    schema_version: int = SCHEMA_VERSION
    brief: ProductBrief = Field(default_factory=empty_brief)
    claims: list[Claim] = Field(default_factory=list)
    options: list[OptionItem] = Field(default_factory=list)
    decisions: list[DecisionItem] = Field(default_factory=list)
    experiments: list[ExperimentItem] = Field(default_factory=list)
    unresolved_issues: list[UnresolvedIssue] = Field(default_factory=list)
    source_run_id: str | None = None
    #: 本轮脑暴未产出内容的专家角色（如 ["cto", "designer"]）；空表示八席齐全。
    #: 供审计/报告如实标注「本版产物是在部分专家缺席下合并的」。
    absent_roles: list[str] = Field(default_factory=list, max_length=8)
    created_at: str = Field(default_factory=utc_now_iso)

    @field_validator("session_id")
    @classmethod
    def _check_session_id(cls, value: str) -> str:
        if not is_session_id(value):
            raise ValueError("session_id must be 32-char lowercase hex")
        return value

    # ---- 便捷访问 ---- #

    def claim(self, claim_id: str) -> Claim | None:
        return next((c for c in self.claims if c.id == claim_id), None)

    def open_issues(self) -> list[UnresolvedIssue]:
        return [i for i in self.unresolved_issues if i.status == IssueStatus.open]

    def claim_ids(self) -> set[str]:
        return {c.id for c in self.claims}

    def option_ids(self) -> set[str]:
        return {o.id for o in self.options}

    def experiment_ids(self) -> set[str]:
        return {e.id for e in self.experiments}

    def decision_ids(self) -> set[str]:
        return {d.id for d in self.decisions}


def initial_product_state(session_id: str, *, brief: ProductBrief | None = None, source_run_id: str | None = None) -> ProductState:
    return ProductState(
        session_id=session_id,
        version=1,
        brief=brief or empty_brief(),
        source_run_id=source_run_id,
    )


# --------------------------------------------------------------------------- #
# 证据（FR-04A）
# --------------------------------------------------------------------------- #


class Evidence(StrictModel):
    id: str
    session_id: str | None = None  # 为空表示公开知识域
    kind: EvidenceKind
    source_uri: str | None = Field(default=None, max_length=1000)
    title: str = Field(default="", max_length=300)
    excerpt: str = Field(default="", max_length=MAX_EVIDENCE_EXCERPT_CHARS)
    content_hash: str = ""
    source_date: str | None = None
    retrieved_at: str = Field(default_factory=utc_now_iso)
    verification_status: VerificationStatus = VerificationStatus.unverified
    limitations: str | None = Field(default=None, max_length=1000)
    created_by: str | None = None


class RetrievalHit(StrictModel):
    evidence_id: str
    source_uri: str | None = None
    title: str = ""
    heading: str | None = None
    excerpt: str = ""
    score: float = 0.0
    category: str | None = None
    source_date: str | None = None
    content_hash: str = ""
    retrieved_at: str = Field(default_factory=utc_now_iso)


# --------------------------------------------------------------------------- #
# 角色结构化产物（FR-04C）与主持人结果（FR-04D）
# --------------------------------------------------------------------------- #


class ConfidenceLevel(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"


class CandidateClaim(StrictModel):
    local_id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    kind: ClaimKind
    text: str = Field(min_length=1, max_length=MAX_CLAIM_TEXT_CHARS)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    source_message_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    confidence_level: ConfidenceLevel = ConfidenceLevel.medium
    confidence_reason: str = Field(default="", max_length=300)
    # AC-20：服务端在归并前标注的「来源原文里找不到的数字」（模型不填，由 number_guard 写）。
    unverified_numbers: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)


class CandidateOption(StrictModel):
    local_id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    title: str = Field(min_length=1, max_length=300)
    summary: str | None = Field(default=None, max_length=2000)
    claim_local_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    tradeoffs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    risk_local_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    assumption_local_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    experiment_local_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    existing_claim_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    existing_risk_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)


class CandidateExperiment(StrictModel):
    local_id: str = Field(min_length=1, max_length=MAX_LOCAL_ID_CHARS)
    hypothesis_local_id: str | None = Field(default=None, max_length=MAX_LOCAL_ID_CHARS)
    method: str = Field(default="", max_length=2000)
    success_criterion: str = Field(default="", max_length=1000)
    needed_data: str | None = Field(default=None, max_length=1000)


class CriticalIssue(StrictModel):
    text: str = Field(min_length=1, max_length=MAX_CLAIM_TEXT_CHARS)
    severity: Literal["low", "medium", "high"] = "medium"
    dimension: str | None = None


class Uncertainty(StrictModel):
    text: str = Field(min_length=1, max_length=MAX_CLAIM_TEXT_CHARS)
    kind: Literal["assumption", "question", "data_gap"] = "assumption"


class RoleResult(StrictModel):
    """单个专家的一次结构化输出。"""

    schema_version: int = SCHEMA_VERSION
    role_code: RoleCode
    display_text: str = Field(default="", max_length=MAX_DISPLAY_TEXT_CHARS)
    claims: list[CandidateClaim] = Field(default_factory=list, max_length=MAX_CLAIMS_PER_ROLE_RESULT)
    option_proposals: list[CandidateOption] = Field(default_factory=list, max_length=MAX_OPTIONS_PER_ROLE_RESULT)
    critical_issues: list[CriticalIssue] = Field(default_factory=list, max_length=MAX_CRITICAL_ISSUES)
    uncertainties: list[Uncertainty] = Field(default_factory=list, max_length=MAX_CRITICAL_ISSUES)
    suggested_experiments: list[CandidateExperiment] = Field(
        default_factory=list, max_length=MAX_EXPERIMENTS_PER_ROLE_RESULT
    )
    # 模拟观点标识：target_user 必须为 True（FR-04C）
    simulated_perspective: bool = False

    @model_validator(mode="after")
    def _unique_local_ids(self) -> "RoleResult":
        seen: set[str] = set()
        for group in (self.claims, self.option_proposals, self.suggested_experiments):
            for item in group:
                if item.local_id in seen:
                    raise ValueError(f"duplicate local_id: {item.local_id}")
                seen.add(item.local_id)
        return self

    @model_validator(mode="after")
    def _check_local_refs(self) -> "RoleResult":
        local = {c.local_id for c in self.claims} | {e.local_id for e in self.suggested_experiments}
        for opt in self.option_proposals:
            for ref in opt.claim_local_ids + opt.risk_local_ids + opt.assumption_local_ids + opt.experiment_local_ids:
                if ref not in local:
                    raise ValueError(f"unknown local ref: {ref}")
        for exp in self.suggested_experiments:
            if exp.hypothesis_local_id and exp.hypothesis_local_id not in {c.local_id for c in self.claims}:
                raise ValueError(f"unknown hypothesis ref: {exp.hypothesis_local_id}")
        return self

    @model_validator(mode="after")
    def _require_display_text(self) -> "RoleResult":
        """C7：display_text 不能为空或纯空白。

        旧行为把空 display_text 视为成功（只在 brainstorm 里记 warning、跳过对外消息），
        一次 8 席 Run 可能付费调用 8 次却产不出任何正文。现在模型层直接拒绝：修复轮会带着
        错误回喂重试一次；仍为空则整席按 MODEL_OUTPUT_INVALID 失败，走 runner 的步骤级
        重试 / 兜底模型，而不是静默 succeeded。
        """
        if not self.display_text.strip():
            raise ValueError("display_text 不能为空（必须给用户一段完整的中文陈述）")
        return self


class SynthesisConflict(StrictModel):
    topic: str = Field(min_length=1, max_length=300)
    claim_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    impact: str = Field(default="", max_length=1000)
    needed_evidence: str = Field(default="", max_length=1000)
    role_codes: list[RoleCode] = Field(default_factory=list, max_length=4)


class DecisionProposal(StrictModel):
    option_id: str | None = None
    rationale: str = Field(default="", max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)


class SynthesisResult(StrictModel):
    schema_version: int = SCHEMA_VERSION
    consensus_claim_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM * 2)
    conflicts: list[SynthesisConflict] = Field(default_factory=list, max_length=2)
    recommended_option_id: str | None = None
    alternative_option_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    decision_proposals: list[DecisionProposal] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    unresolved_issue_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM * 2)
    next_experiment_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    limitations: str = Field(default="", max_length=2000)
    degraded: bool = False  # 主持人失败时的确定性整理结果


# --------------------------------------------------------------------------- #
# 上下文（FR-02）
# --------------------------------------------------------------------------- #


class LLMMessage(StrictModel):
    role: Literal["system", "user", "assistant"]
    content: str
    source_label: str | None = None


class ContextBundle(StrictModel):
    messages: list[LLMMessage] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    source_message_ids: list[str] = Field(default_factory=list)
    estimated_input_tokens: int = 0
    included_sections: list[ContextSection] = Field(default_factory=list)
    omitted_sections: list[ContextSection] = Field(default_factory=list)
    prompt_version: str = "v1"
    role_code: RoleCode | None = None
    product_version: int = 1
    history_cutoff_seq: int = 0
    notes: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 画布（FR-05）
# --------------------------------------------------------------------------- #


class CanvasNode(StrictModel):
    id: str
    kind: Literal["problem", "user", "option", "risk", "assumption", "question", "experiment", "decision", "claim"]
    title: str = Field(default="", max_length=300)
    detail: str = Field(default="", max_length=2000)
    status: str = "proposed"
    claim_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    option_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    decision_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    experiment_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    source_message_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    model_speculation: bool = False
    # AC-20：来源原文里找不到的数字 + 给用户的验证建议（补来源与统计日期）。
    unverified_numbers: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    verification_suggestion: str | None = Field(default=None, max_length=600)


class CanvasBranch(StrictModel):
    key: str
    title: str
    nodes: list[CanvasNode] = Field(default_factory=list)


class CanvasProjection(StrictModel):
    session_id: str
    product_version: int
    schema_version: int = SCHEMA_VERSION
    root: CanvasNode | None = None
    branches: list[CanvasBranch] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 审计（FR-07）
# --------------------------------------------------------------------------- #


class DimensionState(StrictModel):
    key: str
    asked_question_ids: list[str] = Field(default_factory=list)
    answered_question_ids: list[str] = Field(default_factory=list)
    assessment: Assessment = Assessment.not_discussed
    rationale: str = Field(default="", max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    open_issue_ids: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)

    @field_validator("key")
    @classmethod
    def _check_dimension(cls, value: str) -> str:
        if value not in AUDIT_DIMENSIONS:
            raise ValueError(f"unknown dimension: {value}")
        return value


class AuditQuestion(StrictModel):
    id: str
    audit_id: str
    ordinal: int = Field(ge=1, le=AUDIT_QUESTION_HARD_LIMIT)
    dimension: str
    issue_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    question_text: str = Field(default="", max_length=1000)
    question_message_id: str | None = None
    answer_message_id: str | None = None
    assessment: Assessment = Assessment.awaiting_answer
    rationale: str = Field(default="", max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)


class ReportMeta(StrictModel):
    """报告生成元数据：让「这份报告当时是怎么来的」可追溯、可复现。

    落库时随报告 JSON 一起保存；读取时若参考文本（消息 + 证据）未变化则原样返回，
    变化后才重算未验证数字，并把 ``annotation_source`` 标为 ``recomputed``。
    """

    model: str | None = None
    prompt_version: str | None = None
    temperature: float | None = None
    #: 生成时参考文本（消息 + 证据）的 sha256 摘要，用于判断读取时是否需要重算。
    input_digest: str = ""
    generated_at: str = ""
    annotation_source: Literal["generation", "recomputed"] = "generation"
    #: 读取时按最新来源重算所用的摘要（未重算为空串），用来区分「落库标注」与「实时重算」。
    recomputed_against_digest: str = ""


class AuditReport(StrictModel):
    audit_id: str
    product_version: int
    audit_version: int = 1
    end_reason: EndReason = EndReason.completed
    question_count: int = Field(default=0, ge=0, le=AUDIT_QUESTION_HARD_LIMIT)
    dimension_states: list[DimensionState] = Field(default_factory=list)
    supported_points: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM * 2)
    unresolved_gaps: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM * 2)
    recommended_experiments: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    limitations: str = Field(default="", max_length=2000)
    #: 一段话总结（AC-36/AC-40）。模型路径用模型给的摘要，兜底路径由结构化记录拼出，
    #: 前端在「报告摘要」区展示；缺失时为空串，页面显示「未生成」而不是编内容。
    summary: str = Field(default="", max_length=4000)
    #: AC-20/AC-33 延伸：报告正文里在来源（消息/证据）找不到的数字，由服务端标注，
    #: 前端在报告顶部给出「数字未验证」徽标与补充建议；为空表示报告里的数字都可追溯。
    unverified_numbers: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    verification_suggestion: str | None = Field(default=None, max_length=600)
    human_revised: bool = False
    generated_by: Literal["model", "fallback"] = "model"
    #: 生成元数据（模型 / 提示词版本 / 输入摘要 / 标注来源）；旧报告为空。
    report_meta: ReportMeta | None = None


class AuditSnapshot(StrictModel):
    id: str
    session_id: str
    product_version: int
    audit_version: int = 1
    status: AuditStatus = AuditStatus.created
    question_count: int = 0
    end_reason: EndReason | None = None
    active_question_id: str | None = None
    pending_continuation: bool = False
    close_requested: bool = False
    closing_control_id: str | None = None
    dimension_states: list[DimensionState] = Field(default_factory=list)
    # 审计问题列表随快照一并返回，前端无需为「第 N 问/历史问答」再发一次请求（FR-07）。
    questions: list[AuditQuestion] = Field(default_factory=list)
    report: AuditReport | None = None
    #: 最近一次失败 Run 的错误码/文案：审计失败时必须让用户看见原因（PRD-03）。
    last_error_code: str | None = None
    last_error_message: str | None = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
