"""v2 路由聚合：全部挂在 ``/api/v2`` 前缀下（docs/v4-m1-interfaces.md §5.2）。"""
from __future__ import annotations

from fastapi import APIRouter

from api.v2 import (
    access,
    accounts,
    audits,
    canvas,
    commands,
    controls,
    evidence,
    groups,
    llm_config,
    loops,
    messages,
    public_reports,
    quota,
    runs,
    sessions,
    shares,
)

router = APIRouter(prefix="/api/v2")
router.include_router(sessions.router)
router.include_router(shares.router)
router.include_router(groups.router)
# 权限总览放在 groups 之后：它的 ``/sessions/{id}/share`` 与 shares 的
# ``/sessions/{id}/shares...`` 前缀不同，不会互相遮蔽。
router.include_router(access.router)
router.include_router(messages.router)
router.include_router(evidence.router)
router.include_router(commands.router)
router.include_router(runs.router)
router.include_router(canvas.router)
router.include_router(audits.router)
router.include_router(controls.router)
router.include_router(loops.router)
router.include_router(public_reports.router)
router.include_router(quota.router)
router.include_router(llm_config.router)
router.include_router(accounts.router)

__all__ = ["router"]
