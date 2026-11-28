"""从 workflows/brainstorm.py 抽出的常量与消息装配（第 53 批拆分）。

角色提示词模板正文在 core/role_prompts.py；本模块保留常量与 build_context 上下文装配。
"""

from __future__ import annotations

from typing import Any
from domain.contracts import MAX_OUTPUT_TOKENS, ProductState, RoleCode, TaskKind
from services.context_builder import build_context

from workflows.brainstorm_support import (  # noqa: F401
    _current_message,
    _max_context_tokens,
    _session_id,
)


#: 每角色 step 的 kind（与 runner 的粗粒度 step 区分开）。
ROLE_STEP_KIND = "role_draft"


#: 每次角色调用允许的最大输出 token（RoleResult 有硬上限，留些余量）。
ROLE_MAX_OUTPUT_TOKENS = MAX_OUTPUT_TOKENS


#: 修复轮只允许一次（PRD FR-04C："最多修复一次"）。
MAX_REPAIR_ROUNDS = 1


#: 修复指令模板；``{error}`` 用 ``str.replace`` 填充（避免 format 与 JSON 大括号冲突）。
REPAIR_INSTRUCTION = (
    "上一次输出无法通过校验：{error}\n"
    "请**只**输出一个符合约定 JSON Schema 的 JSON 对象，不要写解释、不要加代码围栏；"
    "字段名必须与协议完全一致，不得出现协议外的字段；"
    "local_id 必须在本结果内唯一，方案/实验里引用的 local_id 必须指向本结果中存在的条目。"
)


#: 允许的 msg 安全输出（防止把整个 RoleResult 塞进消息）。
_PURPOSE_PREFIX = "brainstorm.role"


def _role_messages(ctx: Any, role_code: RoleCode, state: ProductState) -> list[dict[str, Any]]:
    """为角色组装 system+上下文消息（不含本轮其他角色产物 → 首轮互不可见）。"""

    from core.role_prompts import PROMPT_VERSION, build_role_messages

    message = _current_message(ctx)
    bundle = build_context(
        getattr(ctx, "db", None),
        session_id=_session_id(ctx, state),
        task_kind=TaskKind.brainstorm,
        role_code=role_code,
        product_version=state.version,
        current_message_id=getattr(message, "id", None) if message is not None else None,
        prompt_version=PROMPT_VERSION,
        max_input_tokens=_max_context_tokens(ctx),
    )
    return build_role_messages(role_code, bundle, PROMPT_VERSION)
