"""``workflows.runner`` 执行 brainstorm 工作流的测试夹具与注册表用例
（FR-04B / FR-04C / FR-08）。

本模块保留假 LLM / 常量等夹具与 ``WorkflowRegistryTests``；端到端用例见
``test_brainstorm_runner_flow.py``。

覆盖：
* ``runner.WORKFLOWS`` 注册后，``TaskKind.brainstorm`` 真实走
  ``workflows.brainstorm.run_brainstorm``（不注入 dispatch）；
* 从 ``command_service.submit_command`` 提交 ``BrainstormPayload`` 开始，
  Worker 领取 → 执行 → 提交，四角色全流程（step / 消息 / 产品状态 / 事件 / usage）；
* ``target=all`` 与 ``target=cto`` 的角色分配差异，以及 ``runs.budget_json["target"]``
  与提交时一致（跨进程重放依据）；
* 单角色两次非法输出 → 角色 step failed、Run ``partial_succeeded``，其余角色照常合并；
* 预算中途耗尽 / 默认上限下第 11 次调用 → ``failed(BUDGET_EXCEEDED)`` 且不写产品状态；
* 成功路径 ``runs.usage_json`` 含 ``calls`` 与 ``usage_source``。

全部使用临时 sqlite 与假 LLM，不联网、不起真实 Worker 进程。
"""
from __future__ import annotations

import json
import re
import sys
import time
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from core.llm_client import (  # noqa: E402
    LLMInsufficientBalanceError,
    LLMRequestError,
    LLMResult,
    LLMUnavailableError,
    LLMUsage,
)
from domain import contracts as C  # noqa: E402
from domain.contracts import (  # noqa: E402
    Action,
    BrainstormPayload,
    CommandRequest,
    EventType,
    MessageStage,
    RoleCode,
    RunStatus,
    SenderKind,
    StepStatus,
    TaskKind,
    new_id,
    utc_now_iso,
)
from domain.errors import ErrorCode  # noqa: E402
from repositories import database, session_repo  # noqa: E402
from repositories.database import MessageRow, ProductStateRow, RunRow, StepRow  # noqa: E402
from services import command_service  # noqa: E402
from services.canvas_projector import project_canvas  # noqa: E402
from services.reducer import role_logical_key  # noqa: E402
from tests.test_runner import OWNER, RunnerTestCase  # noqa: E402
from workflows import runner  # noqa: E402

#: 脑暴名册顺序与 ``services.reducer.ROLE_ORDER`` 保持一致（8 角色）。
FOUR_ROLES = (
    RoleCode.ops,
    RoleCode.designer,
    RoleCode.art,
    RoleCode.cto,
    RoleCode.client_dev,
    RoleCode.algo,
    RoleCode.qa,
    RoleCode.target_user,
)
TERMINAL_EVENT_TYPES = {event.value for event in C.TERMINAL_EVENT_TYPES}
TOP_STEP_KEY = "brainstorm.generate"
#: brainstorm 每个角色的原生 usage（与 coach 的测试替身保持一致的量级）。
PROMPT_TOKENS = 120
COMPLETION_TOKENS = 60


def _role_payload(
    role: RoleCode,
    *,
    display: str | None = None,
    evidence_refs: list[str] | None = None,
    source_message_ids: list[str] | None = None,
) -> dict[str, Any]:
    """构造一份合法的 ``RoleResult`` JSON（默认含一条 claim，可注入引用）。"""

    return {
        "schema_version": 1,
        "role_code": role.value,
        "display_text": f"{role.value} 的评审意见" if display is None else display,
        "claims": [
            {
                "local_id": "c1",
                "kind": "fact",
                "text": f"{role.value} 的关键事实",
                "confidence_level": "medium",
                "evidence_refs": list(evidence_refs or []),
                "source_message_ids": list(source_message_ids or []),
            }
        ],
        "option_proposals": [],
        "critical_issues": [],
        "uncertainties": [],
        "suggested_experiments": [],
        "simulated_perspective": role is RoleCode.target_user,
    }


def _llm_result(
    *,
    prompt: int = PROMPT_TOKENS,
    completion: int = COMPLETION_TOKENS,
    usage_source: str = "provider",
) -> LLMResult:
    return LLMResult(
        text="ok",
        usage=LLMUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
            usage_source=usage_source,  # type: ignore[arg-type]
        ),
        model="fake-model",
        latency_ms=1,
        attempts=1,
        finish_reason="stop",
    )


class _BrainstormLLM:
    """按 ``purpose`` 末段的角色名返回 ``RoleResult``；可令某些角色始终非法。"""

    def __init__(
        self,
        *,
        invalid_roles: tuple[RoleCode, ...] = (),
        ghost_ref_roles: tuple[RoleCode, ...] = (),
        ref_ids: dict[str, list[str]] | None = None,
    ) -> None:
        self.invalid_roles = set(invalid_roles)
        #: 这些角色输出「臆造的引用」，用来验证 FR-04C 的归属校验与一次修复。
        self.ghost_ref_roles = set(ghost_ref_roles)
        #: 合法引用（本会话证据/消息），供正向用例注入。
        self.ref_ids = ref_ids or {}
        self.calls: list[dict[str, Any]] = []

    async def complete_json(
        self,
        *,
        messages: list[dict[str, Any]],
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        purpose: str = "",
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> tuple[Any, LLMResult]:
        role = purpose.rsplit(".", 1)[-1]
        self.calls.append(
            {
                "role": role,
                "purpose": purpose,
                "messages": list(messages),
                "max_output_tokens": max_output_tokens,
                "json_schema": json_schema,
            }
        )
        if role in self.invalid_roles:
            # 角色码非法 → pydantic 校验失败 → 触发一次修复；第二次仍失败则角色 step failed。
            return {"role_code": "not-a-role"}, _llm_result()
        if role in self.ghost_ref_roles:
            # 臆造引用：每次（含修复后）都返回同一个越权证据/消息 ID → 一次修复后仍失败。
            return (
                _role_payload(
                    RoleCode(role),
                    evidence_refs=["ghost-evidence-does-not-exist"],
                    source_message_ids=["ghost-message-does-not-exist"],
                ),
                _llm_result(),
            )
        return (
            _role_payload(
                RoleCode(role),
                evidence_refs=self.ref_ids.get("evidence"),
                source_message_ids=self.ref_ids.get("messages"),
            ),
            _llm_result(),
        )


class _FailRoleLLM(_BrainstormLLM):
    """让指定角色抛不可重试的上游错误，用于构造“部分角色已成功”的失败 Run。"""

    def __init__(self, role: RoleCode, error: Exception) -> None:
        super().__init__()
        self.fail_role = role
        self.error = error
        self.attempted: list[str] = []

    async def complete_json(
        self,
        *,
        messages: list[dict[str, Any]],
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        purpose: str = "",
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> tuple[Any, LLMResult]:
        role = purpose.rsplit(".", 1)[-1]
        if role == self.fail_role.value:
            self.attempted.append(role)
            raise self.error
        return await super().complete_json(
            messages=messages,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            purpose=purpose,
            json_schema=json_schema,
            temperature=temperature,
        )


class _NumberClaimLLM(_BrainstormLLM):
    """返回固定论断文本的角色替身，用来验证 AC-20 的数字标注。"""

    def __init__(self, *, claim_text: str, ref_ids: dict[str, list[str]] | None = None) -> None:
        super().__init__(ref_ids=ref_ids)
        self.claim_text = claim_text

    async def complete_json(
        self,
        *,
        messages: list[dict[str, Any]],
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        purpose: str = "",
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> tuple[Any, LLMResult]:
        payload, result = await super().complete_json(
            messages=messages,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            purpose=purpose,
            json_schema=json_schema,
            temperature=temperature,
        )
        payload["claims"][0]["text"] = self.claim_text
        return payload, result


class _ElevenCallLLM:
    """记录调用；供“第 11 次被拒”的端到端用例。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> LLMResult:
        self.calls.append(kwargs)
        return _llm_result()


_ID_PATTERN = r"\[([0-9a-f]{32})\]"


class _SynthesisLLM:
    """主持人/复核替身：从提示词里读真实 claim/option id，保证引用不越界。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def complete_json(
        self,
        *,
        messages: list[dict[str, Any]],
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
        purpose: str = "",
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> tuple[Any, LLMResult]:
        self.calls.append(purpose)
        if purpose != "synthesis.moderator":
            return {"agree": True, "concerns": []}, _llm_result()

        digest = messages[-1].get("content", "") if messages else ""
        claims_block, _, options_block = digest.partition("### 方案与主张的引用关系")
        claim_ids = re.findall(_ID_PATTERN, claims_block)
        option_ids = re.findall(_ID_PATTERN, options_block)
        conflicts = []
        if claim_ids:
            conflicts.append(
                {
                    "topic": "首版是否先做采集",
                    "claim_ids": claim_ids[:2],
                    "impact": "决定首版信息架构",
                    "needed_evidence": "一次 5 人可用性测试",
                    "role_codes": ["cto", "designer"],
                }
            )
        return (
            {
                "schema_version": 1,
                "consensus_claim_ids": claim_ids[:1],
                "conflicts": conflicts,
                "recommended_option_id": option_ids[0] if option_ids else None,
                "alternative_option_ids": option_ids[1:2],
                "decision_proposals": [
                    {
                        "option_id": option_ids[0] if option_ids else None,
                        "rationale": "引用主张最多的方案，建议作为首版方向",
                        "evidence_refs": claim_ids[:1],
                    }
                ],
                "unresolved_issue_ids": [],
                "next_experiment_ids": [],
                "limitations": "样本量小，需一次可用性测试验证",
                "degraded": False,
            },
            _llm_result(),
        )

class WorkflowRegistryTests(unittest.TestCase):
    """``runner.WORKFLOWS`` 是惰性描述：导入期不触发，解析时按需 import。"""

    def test_brainstorm_is_registered(self) -> None:
        from workflows.runner import WORKFLOWS

        self.assertEqual(WORKFLOWS[TaskKind.brainstorm], ("workflows.brainstorm", "run_brainstorm"))

    def test_audit_workflows_registered_lazily(self) -> None:
        from workflows.runner import WORKFLOWS

        self.assertEqual(WORKFLOWS[TaskKind.audit_open], ("workflows.audit", "run_audit_open"))
        self.assertEqual(WORKFLOWS[TaskKind.audit_answer], ("workflows.audit", "run_audit_answer"))
        self.assertEqual(WORKFLOWS[TaskKind.audit_report], ("workflows.audit", "run_audit_report"))

if __name__ == "__main__":
    unittest.main()
