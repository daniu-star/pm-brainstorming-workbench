"""v2 审计端点：GET /audits/{aid}（审计快照 + 问题列表）。"""
from __future__ import annotations

from fastapi import APIRouter, Request

from api.v2 import common
from domain.contracts import AuditQuestion
from domain.errors import AppError, ErrorCode

router = APIRouter(tags=["v2-audits"])


def _question_model(row) -> AuditQuestion:
    fields = set(AuditQuestion.model_fields)
    data = {name: getattr(row, name) for name in fields if hasattr(row, name)}
    return AuditQuestion.model_validate(data)


@router.get("/audits/{audit_id}")
def get_audit(audit_id: str, request: Request):
    user_email = common.require_user(request)
    audit_repo = common.repo("audit_repo")
    with common.open_db() as db:
        # Round155（09-server P1）：先按审计取行（不校验 owner），再按「会话读权限」
        # 校验。原来的 require_audit(owner_email=...) 只认会话所有者，共享会话里的
        # editor/viewer 读审计/报告会 403。权限口径与其它会话读端点保持一致。
        audit = audit_repo.get_audit(db, audit_id)
        if audit is None:
            raise AppError(ErrorCode.NOT_FOUND, "审计不存在", details={"audit_id": audit_id})
        common.require_session_read(db, audit.session_id, user_email)
        questions = audit_repo.questions_for_audit(db, audit.id)
        snapshot = audit_repo.audit_to_snapshot(db, audit).model_copy(
            update={"questions": [_question_model(row) for row in questions]}
        )
        payload = snapshot.model_dump(mode="json")
    return payload


__all__ = ["router"]