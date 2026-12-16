"""审计工作流的常量、模型输出协议与纯函数（从 workflows/audit.py 抽出，便于控制单文件行数）。"""

from __future__ import annotations

import json
import time
from typing import Any, Iterable, Sequence

from pydantic import Field, model_validator

from domain.contracts import (
    AUDIT_DIMENSIONS,
    AUDIT_DIMENSION_LABELS,
    AUDIT_MIN_ANSWERED_FOR_REPORT,
    AUDIT_QUESTION_HARD_LIMIT,
    AUDIT_QUESTION_TARGET,
    MAX_DISPLAY_TEXT_CHARS,
    MAX_OUTPUT_TOKENS,
    MAX_REFS_PER_ITEM,
    MAX_SYNTHESIS_OUTPUT_TOKENS,
    Assessment,
    AuditReport,
    DimensionState,
    EndReason,
    ReportMeta,
    StrictModel,
    canonical_json,
    utc_now_iso,
)


# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #

#: 单个问题生成的最大输出 token（开场与追问共用）。
QUESTION_MAX_OUTPUT_TOKENS = MAX_OUTPUT_TOKENS
#: 报告生成的最大输出 token（与主持人合成同档）。
REPORT_MAX_OUTPUT_TOKENS = MAX_SYNTHESIS_OUTPUT_TOKENS
#: 输出不合协议时最多回喂修复一次。
MAX_REPAIR_ROUNDS = 1

PURPOSE_OPEN = "audit.open"
PURPOSE_ANSWER = "audit.answer"
PURPOSE_REPORT = "audit.report"

#: 维度评估的"信息量"优先级：用于把同一维度的多次问答归并成一个结论。
_DIMENSION_PRIORITY: dict[Assessment, int] = {
    Assessment.supported: 40,
    Assessment.gap: 30,
    Assessment.needs_clarification: 20,
    Assessment.not_applicable: 10,
    Assessment.awaiting_answer: 5,
    Assessment.not_discussed: 0,
}

#: 允许由模型给出的评估结论（未讨论/等待回答对"已回答"的问题不成立）。
_MODEL_ASSESSMENTS = (
    Assessment.supported,
    Assessment.gap,
    Assessment.needs_clarification,
    Assessment.not_applicable,
)

REPAIR_INSTRUCTION = (
    "你上一次的输出没有被系统接受，原因是：{error}\n"
    "请只输出符合约定的严格 JSON 对象：不要 Markdown 围栏、不要解释文字、"
    "不要新增未定义的字段；无法确定的字段使用 null 或空数组。"
)


# --------------------------------------------------------------------------- #
# 模型输出协议（与 core.role_prompts.AUDIT_PROMPT 对齐，extra=forbid）
# --------------------------------------------------------------------------- #


class QuestionDraft(StrictModel):
    """一个审计问题（开场与追问共用同一协议）。"""

    dimension: str = Field(default="", max_length=48)
    question_text: str = Field(min_length=1, max_length=1000)
    issue_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    rationale: str = Field(default="", max_length=2000)


class AnswerDraft(StrictModel):
    """对用户回答的评估 + 可选的下一问。"""

    assessment: Assessment = Assessment.needs_clarification
    rationale: str = Field(default="", max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)
    next_question: QuestionDraft | None = None
    message: str = Field(default="", max_length=1000)


class ReportDraft(StrictModel):
    """结项报告的模型部分；无法确定的维度不得凭空补齐。

    真实模型常在同一份报告里带出多余字段（如 ``type``），或把
    ``limitations`` 写成字符串数组、把数组字段写成单个字符串 —— 这些都属于
    「形状偏差」而不是语义错误，直接判失败会让每次真实审计都落到确定性兜底报告
    （第 17 批实测：end_audit 三次调用后 ``generated_by=fallback``）。因此这里在
    校验前做**有界**归一：只保留白名单字段、把数组/字符串互相纠偏，其余仍交给
    pydantic 严格校验（长度上限不变）。
    """

    supported_points: list[str] = Field(default_factory=list, max_length=16)
    unresolved_gaps: list[str] = Field(default_factory=list, max_length=16)
    recommended_experiments: list[str] = Field(default_factory=list, max_length=8)
    limitations: str = Field(default="", max_length=2000)
    summary: str = Field(default="", max_length=4000)

    @model_validator(mode="before")
    @classmethod
    def _tolerate_shape_drift(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        allowed = {name for name in cls.model_fields}
        cleaned = {key: value for key, value in data.items() if key in allowed}
        for key in ("supported_points", "unresolved_gaps", "recommended_experiments"):
            value = cleaned.get(key)
            if isinstance(value, str):
                cleaned[key] = [value.strip()] if value.strip() else []
            elif value is None:
                cleaned[key] = []
            elif isinstance(value, (list, tuple)):
                cleaned[key] = [
                    str(item).strip() for item in value if str(item).strip()
                ]
        for key in ("limitations", "summary"):
            value = cleaned.get(key)
            if isinstance(value, (list, tuple)):
                cleaned[key] = "；".join(
                    str(item).strip() for item in value if str(item).strip()
                )
            elif value is None:
                cleaned[key] = ""
            elif not isinstance(value, str):
                cleaned[key] = str(value)
        return cleaned


# --------------------------------------------------------------------------- #
# 纯函数：维度状态 / 计划 / 评估归一化 / 报告
# --------------------------------------------------------------------------- #


def _assessment_value(raw: Any) -> Assessment:
    """把 str / 枚举 / None 统一成 :class:`Assessment`（未知值视为未讨论）。"""

    if isinstance(raw, Assessment):
        return raw
    if raw is None:
        return Assessment.not_discussed
    try:
        return Assessment(str(raw))
    except ValueError:
        return Assessment.not_discussed


def _refs_of(row: Any) -> list[str]:
    """读取问题行上的 ``evidence_refs_json``（坏 JSON 退回空列表）。"""

    raw = getattr(row, "evidence_refs_json", None)
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return []
    else:
        data = raw
    if not isinstance(data, (list, tuple)):
        return []
    return [str(item) for item in data if str(item).strip()]


def build_dimension_states(rows: Iterable[Any]) -> list[DimensionState]:
    """把审计问题行归并成六个维度状态（顺序固定 = ``AUDIT_DIMENSIONS``）。

    同一维度有多个问题时，评估结论取"信息量最高"的那条（supported > gap >
    needs_clarification > not_applicable > awaiting_answer），同分取序号更大的
    （后问覆盖前问），保证纯函数、同输入必定同输出。
    """

    grouped: dict[str, list[Any]] = {key: [] for key in AUDIT_DIMENSIONS}
    for row in rows or []:
        key = str(getattr(row, "dimension", "") or "")
        if key in grouped:
            grouped[key].append(row)

    states: list[DimensionState] = []
    for key in AUDIT_DIMENSIONS:
        items = sorted(
            grouped[key],
            key=lambda row: (int(getattr(row, "ordinal", 0) or 0), str(getattr(row, "id", "") or "")),
        )
        asked = [
            str(getattr(row, "id"))
            for row in items
            if getattr(row, "id", None)
        ]
        # 只有「已评估」的回答才算已答：answer_message_id 在提交回答时即写入，
        # 若随后的评估 Run 被取消/失败，评估仍是 awaiting_answer，此时不能把
        # 该题算作已答，否则覆盖度与提前结束的 end_reason 都会被抬高。
        answered = [
            str(getattr(row, "id"))
            for row in items
            if getattr(row, "id", None)
            and getattr(row, "answer_message_id", None)
            and _assessment_value(getattr(row, "assessment", None)) is not Assessment.awaiting_answer
        ]

        chosen: Any = None
        best = -1
        for row in items:
            score = _DIMENSION_PRIORITY.get(_assessment_value(getattr(row, "assessment", None)), 0)
            if score >= best:  # 同分取后出现的（ordinal 更大）
                best, chosen = score, row

        if chosen is None:
            states.append(DimensionState(key=key))
            continue

        states.append(
            DimensionState(
                key=key,
                asked_question_ids=asked,
                answered_question_ids=answered,
                assessment=_assessment_value(getattr(chosen, "assessment", None)),
                rationale=str(getattr(chosen, "rationale", "") or "")[:2000],
                evidence_refs=_refs_of(chosen)[:MAX_REFS_PER_ITEM],
            )
        )
    return states


def plan_next_dimension(states: Sequence[DimensionState]) -> str | None:
    """确定性问题计划：先补"从未讨论"的维度，再对有缺口的维度各追问一次。

    维度顺序固定为 :data:`AUDIT_DIMENSIONS`，不依赖模型文本，也不依赖网络
    到达顺序；返回 ``None`` 表示六个维度都有结论、或缺口维度都已追问过。

    缺口追问上限为「每个维度最多 2 问」：进入第二轮时该维度已问过 1 题，
    若追问后仍是 gap/needs_clarification，不再继续追问，改由报告如实呈现缺口
    （否则会在同一维度上无限追问、永远走不到报告）。
    """

    by_key = {state.key: state for state in states or []}
    for key in AUDIT_DIMENSIONS:
        state = by_key.get(key)
        if state is None or state.assessment is Assessment.not_discussed:
            return key
    for key in AUDIT_DIMENSIONS:
        state = by_key[key]
        if state.assessment in (Assessment.gap, Assessment.needs_clarification):
            if len(state.asked_question_ids) <= 1:
                return key
    return None


def should_close(*, ordinal: int, question_count: int, states: Sequence[DimensionState]) -> bool:
    """是否在本轮结束审计（进入 closing 并产报告）。

    规则（确定性）：
    * 第 ``AUDIT_QUESTION_HARD_LIMIT``(12) 问的回答被接收后必须收尾，禁止第 13 问；
    * 六个维度都有结论、或缺口维度都已追问过一次时收尾。

    目标仍是「六维各至少一问」：六维都有结论时在 6 问内自然收尾；有缺口的
    维度允许各追问一次，最多追问到硬上限 12 问。不再按固定目标题数 6 强行截断——
    那样第 6 题即使判为 gap 也会直接进报告，追问永远不会发生。
    报告至少需要 ``AUDIT_MIN_ANSWERED_FOR_REPORT``(3) 个已答问题才有判定基础。
    """

    if int(ordinal) >= AUDIT_QUESTION_HARD_LIMIT:
        return True
    return plan_next_dimension(states) is None


def normalize_assessment(
    assessment: Assessment,
    *,
    rationale: str,
    evidence_refs: Sequence[str],
    allowed_evidence: Iterable[str],
    warnings: list[str],
) -> tuple[Assessment, str, list[str]]:
    """按 FR-07 收敛模型给出的评估结论。

    * 只保留上下文里真实存在的 evidence_id（越权引用被丢弃并记 warning）；
    * ``supported`` 必须同时具备具体理由与至少一个有效证据，否则降级为
      ``needs_clarification``（"仅讨论过或口头声称不能自动升 supported"）；
    * 对"已回答"的问题，``not_discussed`` / ``awaiting_answer`` 不成立。
    """

    allowed = {str(item) for item in allowed_evidence or ()}
    kept = [str(ref) for ref in evidence_refs or [] if str(ref) in allowed]
    dropped = [str(ref) for ref in evidence_refs or [] if str(ref) not in allowed]
    if dropped:
        warnings.append("评估引用了上下文中不存在的证据 " + "、".join(dropped[:3]) + "，已忽略")

    value = _assessment_value(assessment)
    if value not in _MODEL_ASSESSMENTS:
        warnings.append("评估结论不能是未讨论/等待回答（用户已提交回答），已改为 needs_clarification")
        value = Assessment.needs_clarification

    text = str(rationale or "").strip()[:2000]
    if value is Assessment.supported and (not text or not kept):
        warnings.append("评估为 supported 但缺少具体理由或有效证据，已降级为 needs_clarification")
        value = Assessment.needs_clarification

    return value, text, kept[:MAX_REFS_PER_ITEM]


def _dimension_label(key: str) -> str:
    return AUDIT_DIMENSION_LABELS.get(str(key), str(key))


def _end_reason_of(audit: Any) -> EndReason:
    """读取审计的结束原因；历史数据里的错误码字符串一律归一为 failed。

    错误码只说明「为什么失败」，不是结束方式；把它当 end_reason 会让报告出现
    ``end_reason="MODEL_OUTPUT_INVALID"`` 这种非法枚举值，且读侧要靠猜。
    """

    raw = getattr(audit, "end_reason", None)
    if raw is None or not str(raw).strip():
        return EndReason.completed
    try:
        return EndReason(str(raw))
    except ValueError:
        return EndReason.failed


def end_reason_for_states(states: Sequence[DimensionState]) -> EndReason:
    """按落库时的维度状态判定结束原因（报告收尾用）。

    结束原因 = 「已评估的已答题目数」是否达到成报告门槛（3 题）：
    不足 3 题是用户主动提前结束（``user_ended``），达到才是正常结束（``completed``）。
    以落库时的状态为准，避免「结束请求发出时还有 1 题在评估」导致计数少 1。
    """

    answered = sum(len(state.answered_question_ids) for state in states or [])
    return (
        EndReason.completed
        if answered >= AUDIT_MIN_ANSWERED_FOR_REPORT
        else EndReason.user_ended
    )


def _experiment_methods(product_state: Any) -> list[str]:
    methods: list[str] = []
    for item in getattr(product_state, "experiments", None) or []:
        method = str(getattr(item, "method", "") or "").strip()
        if method:
            methods.append(method)
        if len(methods) >= 8:
            break
    return methods


def absent_roles_note(product_state: Any) -> str:
    """本轮脑暴有专家缺席时给报告局限补一句如实说明；全员产出时返回空串。"""

    absent = [
        str(code).strip()
        for code in (getattr(product_state, "absent_roles", None) or [])
        if str(code).strip()
    ]
    if not absent:
        return ""
    return (
        f"本轮脑暴有 {len(absent)} 席未产出（{'、'.join(absent[:8])}），"
        "相关维度的结论可能缺少证据支撑。"
    )


def build_fallback_report(
    *,
    audit: Any,
    states: Sequence[DimensionState],
    product_state: Any = None,
    note: str = "",
) -> AuditReport:
    """只用结构化记录生成"有限总结"（模型报告不可用时的确定性兜底）。

    不推断、不补齐任何未记录的评估；``generated_by="fallback"``，并在
    ``limitations`` 里明确说明来源，满足 PRD「明确标记的有限总结」。
    """

    supported: list[str] = []
    gaps: list[str] = []
    for state in states or []:
        label = _dimension_label(state.key)
        if state.assessment is Assessment.supported:
            supported.append(f"{label}：{state.rationale.strip() or '（未记录具体理由）'}")
        elif state.assessment is Assessment.gap:
            gaps.append(f"{label}：{state.rationale.strip() or '尚未获得充分回答'}")
        elif state.assessment is Assessment.needs_clarification:
            gaps.append(f"{label}：{state.rationale.strip() or '回答仍需澄清'}")
        elif state.assessment is Assessment.awaiting_answer:
            gaps.append(f"{label}：回答已收到、评估尚未完成")
        elif state.assessment is Assessment.not_discussed:
            gaps.append(f"{label}：本次审计未覆盖")

    limitations = str(note or "").strip()
    if not limitations:
        limitations = (
            "模型报告不可用，本报告由结构化审计记录生成的有限总结："
            "只包含已被评估的维度，未讨论的维度不做推断。"
        )
    absent_note = absent_roles_note(product_state)
    if absent_note:
        limitations = (limitations + " " + absent_note).strip()

    question_count = int(getattr(audit, "question_count", 0) or 0)
    question_count = max(0, min(question_count, AUDIT_QUESTION_HARD_LIMIT))
    total_dims = len(list(states or []))
    supported_count = sum(1 for s in (states or []) if s.assessment is Assessment.supported)
    gap_count = sum(1 for s in (states or []) if s.assessment is Assessment.gap)
    clarify_count = sum(
        1 for s in (states or []) if s.assessment is Assessment.needs_clarification
    )
    awaiting_count = sum(
        1 for s in (states or []) if s.assessment is Assessment.awaiting_answer
    )
    undiscussed = sum(1 for s in (states or []) if s.assessment is Assessment.not_discussed)
    inapplicable = sum(
        1 for s in (states or []) if s.assessment is Assessment.not_applicable
    )
    extra = f"、{inapplicable} 个不适用" if inapplicable else ""
    # 六个桶必须恰好覆盖全部维度（合计 = 6）：旧版把 awaiting/not_applicable 漏掉，
    # 导致「覆盖 6 个维度：1+0+5」这类自相矛盾的计数。
    summary = (
        f"本轮审计共提出 {question_count} 个问题，覆盖 {total_dims} 个维度："
        f"{supported_count} 个已支撑、{gap_count} 个有缺口、{clarify_count} 个待澄清、"
        f"{awaiting_count} 个已答待评估、{undiscussed} 个未讨论{extra}。"
        "本摘要由结构化审计记录生成，未使用模型撰写。"
    )
    return AuditReport(
        audit_id=str(getattr(audit, "id", "") or ""),
        product_version=int(getattr(audit, "product_version", 1) or 1),
        audit_version=int(getattr(audit, "audit_version", 1) or 1),
        end_reason=_end_reason_of(audit),
        question_count=question_count,
        dimension_states=list(states or []),
        supported_points=supported[:16],
        unresolved_gaps=gaps[:16],
        recommended_experiments=_experiment_methods(product_state)[:8],
        limitations=limitations[:2000],
        summary=summary[:4000],
        generated_by="fallback",
        report_meta=ReportMeta(
            prompt_version="deterministic-fallback-v1",
            generated_at=utc_now_iso(),
        ),
    )


def render_report_message(report: AuditReport) -> str:
    """把报告渲染成一条给用户看的消息（确定性、不含原始 JSON）。"""

    lines = [f"审计已完成，共 {int(report.question_count)} 个问题。"]
    if report.supported_points:
        lines.append("")
        lines.append("已支撑的结论：")
        lines.extend(f"- {item}" for item in report.supported_points)
    if report.unresolved_gaps:
        lines.append("")
        lines.append("仍未解决的缺口：")
        lines.extend(f"- {item}" for item in report.unresolved_gaps)
    if report.recommended_experiments:
        lines.append("")
        lines.append("建议验证：")
        lines.extend(f"- {item}" for item in report.recommended_experiments)
    if report.limitations:
        lines.append("")
        lines.append(f"局限：{report.limitations}")
    return "\n".join(lines)[:MAX_DISPLAY_TEXT_CHARS]
