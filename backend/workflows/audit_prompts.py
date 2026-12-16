"""审计工作流的指令文本构造（从 workflows/audit.py 抽出，依赖 audit_pure 的标签与结束原因）。"""

from __future__ import annotations

import json
import time
from typing import Any, Iterable, Sequence

from pydantic import Field, model_validator

from domain.contracts import (
    AUDIT_DIMENSIONS,
    AUDIT_DIMENSION_LABELS,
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
    StrictModel,
    canonical_json,
)


from workflows.audit_pure import _dimension_label, _end_reason_of  # noqa: F401


#: 审计提示词版本：随报告 ``report_meta`` 落库，用于追溯「这版报告出自哪版指令」。
AUDIT_PROMPT_VERSION = "audit-report-v1"


# --------------------------------------------------------------------------- #
# 指令文本
# --------------------------------------------------------------------------- #


def _open_instruction(audit: Any, *, dimension: str, issue_ids: Sequence[str]) -> str:
    known = "、".join(sorted(set(issue_ids))[:12]) or "无"
    return (
        "现在是审计开场。\n"
        f"产品版本：v{int(getattr(audit, 'product_version', 1) or 1)}\n"
        f"计划首先覆盖的维度：{_dimension_label(dimension)}（{dimension}）\n"
        "请提出第 1 个问题：指出该维度下最需要被审视的一个具体主张、证据缺口或未决假设。\n"
        f"可用的问题关联 id（issue_id / claim_id）：{known}。\n"
        "严格输出 JSON：dimension / question_text / issue_refs / evidence_refs / rationale，"
        "不要输出任何其他字段。"
    )


def _answer_instruction(
    audit: Any,
    *,
    question: Any,
    ordinal: int,
    closing: bool,
    next_dimension: str | None,
    issue_ids: Sequence[str],
) -> str:
    known = "、".join(sorted(set(issue_ids))[:12]) or "无"
    if closing:
        step2 = "这是本次审计的最后一个问题（已达目标或硬上限），不要再给出新问题，next_question 必须为 null。"
    else:
        step2 = (
            f"给出下一个问题：目标维度固定为「{_dimension_label(str(next_dimension))}」"
            f"（{next_dimension}），不要改用其他维度。"
        )
    return (
        f"用户在审计中回答了第 {ordinal} 个问题（维度：{_dimension_label(str(getattr(question, 'dimension', '')))}）。\n\n"
        "请按顺序完成两件事：\n"
        "1. 评估这个回答：assessment 取 supported / gap / needs_clarification / not_applicable；"
        "只有回答给出了具体理由且引用了上下文里真实存在的证据时才可判 supported。\n"
        f"2. {step2}\n\n"
        f"可用的问题关联 id（issue_id / claim_id）：{known}。\n"
        "严格输出 JSON：assessment / rationale / evidence_refs / next_question"
        "（含 dimension、question_text、issue_refs、evidence_refs、rationale，可为 null）/ message"
        "（可选的一两句确认语），不要输出任何其他字段。"
    )


def _report_instruction(
    audit: Any,
    *,
    states: Sequence[DimensionState],
    question_count: int,
) -> str:
    lines = [
        "请根据本次审计的结构化记录撰写结项报告。",
        f"产品版本：v{int(getattr(audit, 'product_version', 1) or 1)}；问题数：{int(question_count)}；"
        f"结束原因：{_end_reason_of(audit).value}",
        "各维度评估：",
    ]
    for state in states:
        label = _dimension_label(state.key)
        if state.assessment is Assessment.not_discussed:
            lines.append(f"- {label}：未讨论")
        else:
            detail = state.rationale.strip() or "（无理由记录）"
            lines.append(f"- {label}：{state.assessment.value} — {detail}")
    lines.extend(
        [
            "",
            "只输出一个 JSON 对象，不要 markdown 代码块，也不要额外字段。字段必须是："
            "supported_points（字符串数组，只保留有证据支撑的结论，最多 16 条）/ "
            "unresolved_gaps（字符串数组，最多 16 条）/ recommended_experiments（字符串数组，最多 8 条）/ "
            "limitations（**单个字符串**，本次审计的局限，<=2000 字）/ "
            "summary（**单个字符串**，给用户的中文总结，<=4000 字）。",
            "不得凭空补齐未讨论维度的评价；若没有任何 supported 结论，supported_points 必须为空数组。",
        ]
    )
    return "\n".join(lines)
