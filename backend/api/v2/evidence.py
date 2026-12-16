"""v2 证据端点：按证据 ID 查询（归属检查沿用会话归属）。"""
from __future__ import annotations

from fastapi import APIRouter, Request

from api.v2 import common
from domain.contracts import Evidence, EvidenceKind
from domain.errors import AppError, ErrorCode

router = APIRouter(tags=["v2-evidence"])

#: 公开知识域（``session_id IS NULL``）允许匿名读取的证据类型白名单。
#: 只放「公开资料」类型；``user_statement`` / ``user_research`` /
#: ``experiment_result`` 是用户私有内容，即使 session_id 意外为 NULL 也不能公开。
PUBLIC_EVIDENCE_KINDS = frozenset(
    {
        EvidenceKind.methodology.value,
        EvidenceKind.benchmark.value,
        EvidenceKind.market_source.value,
    }
)


def _is_public_knowledge(row) -> bool:
    """公开知识判据：无会话归属 + 非用户上传 + 类型在白名单内。

    E4：此前只判断 ``if row.session_id:``，NULL 会绕过归属校验；现在 NULL 不再
    等于「公开」，必须同时满足三个条件，否则一律按不存在处理（不泄露存在性）。
    """

    return (
        row.session_id is None
        and row.created_by is None
        and str(row.kind) in PUBLIC_EVIDENCE_KINDS
    )


def _evidence_payload(row) -> dict:
    converter = getattr(common.repo("session_repo"), "evidence_to_model", None)
    if callable(converter):
        return converter(row).model_dump(mode="json")
    fields = set(Evidence.model_fields)
    data = {name: getattr(row, name) for name in fields if hasattr(row, name)}
    return Evidence.model_validate(data).model_dump(mode="json")


def _get_evidence(evidence_id: str, request: Request):
    owner_email = common.require_user(request)
    with common.open_db() as db:
        row = common.repo("session_repo").get_evidence(db, evidence_id)
        if row is None:
            raise AppError(ErrorCode.NOT_FOUND, "证据不存在")
        if row.session_id is not None:
            common.require_session_read(db, row.session_id, owner_email)
        elif not _is_public_knowledge(row):
            raise AppError(ErrorCode.NOT_FOUND, "证据不存在")
        payload = _evidence_payload(row)
    return payload


@router.get("/evidence/{evidence_id}")
def get_evidence(evidence_id: str, request: Request):
    return _get_evidence(evidence_id, request)


@router.get("/sessions/{session_id}/evidence/{evidence_id}")
def get_session_evidence(session_id: str, evidence_id: str, request: Request):
    owner_email = common.require_user(request)
    with common.open_db() as db:
        session = common.require_session_read(db, session_id, owner_email)
        row = common.repo("session_repo").get_evidence(db, evidence_id)
        if row is None:
            raise AppError(ErrorCode.NOT_FOUND, "证据不存在")
        if row.session_id is not None:
            if row.session_id != session.id:
                raise AppError(ErrorCode.NOT_FOUND, "证据不存在")
        elif not _is_public_knowledge(row):
            raise AppError(ErrorCode.NOT_FOUND, "证据不存在")
        payload = _evidence_payload(row)
    return payload


__all__ = ["router"]
