"""单 Run 预算账本与预算化 LLM 包装（自 workflows/runner.py 抽出，行为不变）。

* :class:`BudgetTracker` 负责限额、预留与结算，``from_budget_json`` 只收紧不放宽；
* :class:`BudgetedLLM` 在每次上游调用前预留、结束后按真实 usage 结算，
  ``on_reserve`` 让执行器先把预留额度落盘（AC-10）。

``workflows.runner`` 仍再导出这些名字，历史导入路径不变。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from core.llm_client import LLMClient, LLMError, LLMUsage
from domain import contracts as C
from domain.errors import AppError, ErrorCode

logger = logging.getLogger("workflows.runner")


# --------------------------------------------------------------------------- #
# 预算
# --------------------------------------------------------------------------- #


class BudgetExceededError(AppError):
    """预算/上下文超限；``code`` 直接作为 Run 的 ``error_code``。

    继承 :class:`domain.errors.AppError`，使工作流内部按 ``AppError`` 捕获时
    也能正确识别预算错误（AC-29：超限时拒绝发请求，而不是继续调用）。
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message)


@dataclass(slots=True)
class _Reservation:
    """一次上游调用的预算预留（输入按估算、输出按上限预留）。"""

    input_tokens: int = 0
    output_tokens: int = 0


def _count(value: Any) -> int:
    """把账本里的计数安全转成非负整数（损坏/缺失一律按 0）。"""

    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


@dataclass(slots=True)
class BudgetTracker:
    """单 Run 预算账本（PRD FR-08）。

    * limits 来自 :mod:`domain.contracts` 常量，可被 ``runs.budget_json`` **收紧**
      （不允许放宽，``min(常量, 覆盖值)``）。
    * 每次上游调用前 ``begin_call`` 预留；调用结束 ``finish_call`` 用真实 usage
      结算。失败/崩溃的调用按预留上限记账（不释放后无限重试）。
    * 缺必需预算（至少一次上游调用）时显式失败，不静默减步骤。
    """

    max_run_input_tokens: int = C.MAX_RUN_INPUT_TOKENS
    max_run_output_tokens: int = C.MAX_RUN_OUTPUT_TOKENS
    max_upstream_calls: int = C.MAX_UPSTREAM_CALLS_PER_RUN
    max_context_input_tokens: int = C.MAX_CONTEXT_INPUT_TOKENS
    max_output_tokens: int = C.MAX_OUTPUT_TOKENS
    max_step_output_tokens: int = C.MAX_SYNTHESIS_OUTPUT_TOKENS
    step_timeout_seconds: int = C.STEP_TIMEOUT_SECONDS
    run_timeout_seconds: int = C.RUN_TIMEOUT_SECONDS
    input_tokens: int = 0
    output_tokens: int = 0
    upstream_calls: int = 0
    provider_calls: int = 0
    estimated_calls: int = 0
    reserved_input_tokens: int = 0
    reserved_output_tokens: int = 0
    exceeded: bool = False
    exceeded_code: str | None = None
    exceeded_reason: str | None = None
    warnings: list[str] = field(default_factory=list)

    # -- 构造 -------------------------------------------------------------- #

    @classmethod
    def from_budget_json(
        cls, budget_json: str | None, usage_json: str | None = None
    ) -> "BudgetTracker":
        tracker = cls()
        raw: dict[str, Any]
        try:
            parsed = json.loads(budget_json) if budget_json else {}
            raw = parsed if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            logger.warning("budget_json 无法解析，使用默认预算: %r", budget_json)
            raw = {}

        overrides: dict[str, Any] = {}
        for key, value in raw.items():
            if str(key).startswith("loop_"):
                # 闭环参数（loop_id / 轮次 / 阶段预算）由工作流自取，不是预算覆盖项。
                continue
            if str(key) in _BUDGET_DISPATCH_KEYS:
                # 调度提示（target / role 等）：命令层写进 budget_json 供 Workflow 读取，
                # 不是预算覆盖项，不应产生 UNKNOWN_BUDGET_KEY 噪声。
                continue
            normalized = _BUDGET_ALIASES.get(str(key))
            if normalized is None:
                tracker.warnings.append(f"UNKNOWN_BUDGET_KEY:{key}")
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                tracker.warnings.append(f"INVALID_BUDGET_VALUE:{key}")
                continue
            overrides[normalized] = int(value)

        for name in (
            "max_run_input_tokens",
            "max_run_output_tokens",
            "max_upstream_calls",
            "max_context_input_tokens",
            "max_output_tokens",
            "max_step_output_tokens",
            "step_timeout_seconds",
            "run_timeout_seconds",
        ):
            if name not in overrides:
                continue
            value = overrides[name]
            default = getattr(tracker, name)
            if value < 0:
                tracker.warnings.append(f"INVALID_BUDGET_VALUE:{name}")
                continue
            # 预算只能收紧不能放宽；0 表示该维度无预算（严格失败）。
            setattr(tracker, name, min(default, value))
        tracker._restore_usage(usage_json)
        return tracker

    def _restore_usage(self, usage_json: str | None) -> None:
        """恢复上一 epoch 已结算的账本（租约接管/重试后预算不清零）。

        只恢复计数，不恢复 ``exceeded``：上一 epoch 的超限由当时的
        ``RunOutcome`` 收口，新 epoch 应重新判断是否还能继续。
        """

        if not usage_json:
            return
        try:
            parsed = json.loads(usage_json)
        except (TypeError, ValueError):
            logger.warning("usage_json 无法解析，预算账本从零开始: %r", usage_json)
            return
        if not isinstance(parsed, dict):
            return
        # 上一 epoch 只写下了「预留」但没来得及结算（模型已响应、提交前崩溃，
        # AC-10）：接管者按预留上限记账，避免崩溃把这次调用成本抹掉。
        self.input_tokens = _count(parsed.get("prompt_tokens")) + _count(
            parsed.get("reserved_prompt_tokens")
        )
        self.output_tokens = _count(parsed.get("completion_tokens")) + _count(
            parsed.get("reserved_completion_tokens")
        )
        self.upstream_calls = _count(parsed.get("upstream_calls", parsed.get("calls")))
        self.provider_calls = _count(parsed.get("provider_calls"))
        self.estimated_calls = _count(parsed.get("estimated_calls"))

    # -- 查询 -------------------------------------------------------------- #

    @property
    def remaining_upstream_calls(self) -> int:
        return max(0, self.max_upstream_calls - self.upstream_calls)

    @property
    def remaining_input_tokens(self) -> int:
        return max(0, self.max_run_input_tokens - self.input_tokens - self.reserved_input_tokens)

    @property
    def remaining_output_tokens(self) -> int:
        return max(0, self.max_run_output_tokens - self.output_tokens - self.reserved_output_tokens)

    # -- 失败标记 ---------------------------------------------------------- #

    def _fail(self, code: str, reason: str) -> None:
        if not self.exceeded:
            self.exceeded = True
            self.exceeded_code = code
            self.exceeded_reason = reason
            logger.warning("预算超限 run_budget code=%s reason=%s", code, reason)

    def raise_if_exceeded(self) -> None:
        if self.exceeded:
            raise BudgetExceededError(
                self.exceeded_code or ErrorCode.BUDGET_EXCEEDED,
                self.exceeded_reason or "预算已用尽",
            )

    def ensure_required_calls(self, required: int, *, purpose: str) -> None:
        """开始一个必需步骤前的预检：调用次数/输入/输出预算都必须够。"""
        if self.exceeded:
            self.raise_if_exceeded()
        if self.upstream_calls + required > self.max_upstream_calls:
            reason = (
                f"上游调用次数预算不足（已用 {self.upstream_calls}/"
                f"{self.max_upstream_calls}，还需 {required}，purpose={purpose}）"
            )
            self._fail(ErrorCode.BUDGET_EXCEEDED, reason)
            raise BudgetExceededError(ErrorCode.BUDGET_EXCEEDED, reason)
        if self.remaining_input_tokens <= 0:
            reason = f"输入 token 预算不足（purpose={purpose}）"
            self._fail(ErrorCode.BUDGET_EXCEEDED, reason)
            raise BudgetExceededError(ErrorCode.BUDGET_EXCEEDED, reason)
        if self.remaining_output_tokens <= 0:
            reason = f"输出 token 预算不足（purpose={purpose}）"
            self._fail(ErrorCode.BUDGET_EXCEEDED, reason)
            raise BudgetExceededError(ErrorCode.BUDGET_EXCEEDED, reason)

    # -- 预留 / 结算 ------------------------------------------------------- #

    def begin_call(self, *, input_tokens: int, output_tokens: int) -> _Reservation:
        """预留一次上游调用；超限时抛 :class:`BudgetExceededError` 且不发请求。"""
        if self.exceeded:
            self.raise_if_exceeded()
        if input_tokens > self.max_context_input_tokens:
            reason = (
                f"单次上下文输入超过上限（{input_tokens} > {self.max_context_input_tokens}）"
            )
            self._fail(ErrorCode.CONTEXT_TOO_LARGE, reason)
            raise BudgetExceededError(ErrorCode.CONTEXT_TOO_LARGE, reason)
        if self.upstream_calls + 1 > self.max_upstream_calls:
            reason = (
                f"上游调用次数超限（{self.upstream_calls + 1} > {self.max_upstream_calls}）"
            )
            self._fail(ErrorCode.BUDGET_EXCEEDED, reason)
            raise BudgetExceededError(ErrorCode.BUDGET_EXCEEDED, reason)
        if input_tokens > self.remaining_input_tokens:
            reason = (
                f"输入 token 预算不足（需预留 {input_tokens}，剩余 {self.remaining_input_tokens}）"
            )
            self._fail(ErrorCode.BUDGET_EXCEEDED, reason)
            raise BudgetExceededError(ErrorCode.BUDGET_EXCEEDED, reason)
        if output_tokens > self.remaining_output_tokens:
            reason = (
                f"输出 token 预算不足（需预留 {output_tokens}，剩余 {self.remaining_output_tokens}）"
            )
            self._fail(ErrorCode.BUDGET_EXCEEDED, reason)
            raise BudgetExceededError(ErrorCode.BUDGET_EXCEEDED, reason)

        self.upstream_calls += 1
        self.reserved_input_tokens += input_tokens
        self.reserved_output_tokens += output_tokens
        return _Reservation(input_tokens=input_tokens, output_tokens=output_tokens)

    def finish_call(
        self,
        reservation: _Reservation,
        usage: LLMUsage | Any | None,
        *,
        extra_calls: int = 0,
        estimated_completion_tokens: int = 0,
    ) -> None:
        """结算一次调用：有原生 usage 用原生，否则按预留/估算保守记账。"""
        self.reserved_input_tokens = max(0, self.reserved_input_tokens - reservation.input_tokens)
        self.reserved_output_tokens = max(0, self.reserved_output_tokens - reservation.output_tokens)

        if usage is not None:
            prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion = int(getattr(usage, "completion_tokens", 0) or 0)
            source = str(getattr(usage, "usage_source", "provider") or "provider")
            if source == "estimated":
                self.estimated_calls += 1
            else:
                self.provider_calls += 1
        else:
            # 失败/流式无 usage：按预留上限记账，避免崩溃后无限重试。
            prompt = reservation.input_tokens
            completion = max(reservation.output_tokens, estimated_completion_tokens)
            self.estimated_calls += 1

        self.input_tokens += prompt
        self.output_tokens += completion

        if extra_calls > 0:
            self.upstream_calls += extra_calls

        if self.upstream_calls > self.max_upstream_calls:
            self._fail(
                ErrorCode.BUDGET_EXCEEDED,
                f"上游调用次数超限（{self.upstream_calls} > {self.max_upstream_calls}）",
            )
        if self.input_tokens > self.max_run_input_tokens:
            self._fail(
                ErrorCode.BUDGET_EXCEEDED,
                f"输入 token 超限（{self.input_tokens} > {self.max_run_input_tokens}）",
            )
        if self.output_tokens > self.max_run_output_tokens:
            self._fail(
                ErrorCode.BUDGET_EXCEEDED,
                f"输出 token 超限（{self.output_tokens} > {self.max_run_output_tokens}）",
            )

    # -- 序列化 ------------------------------------------------------------ #

    def as_dict(self) -> dict[str, Any]:
        if self.estimated_calls == 0 and self.provider_calls > 0:
            usage_source = "provider"
        elif self.provider_calls == 0 and self.estimated_calls > 0:
            usage_source = "estimated"
        elif self.provider_calls and self.estimated_calls:
            usage_source = "mixed"
        else:
            usage_source = "provider"
        return {
            "prompt_tokens": self.input_tokens,
            "completion_tokens": self.output_tokens,
            "total_tokens": self.input_tokens + self.output_tokens,
            "calls": self.upstream_calls,
            "upstream_calls": self.upstream_calls,
            "provider_calls": self.provider_calls,
            "estimated_calls": self.estimated_calls,
            # 仍在途的预留额度：崩溃恢复时按「已消耗」记账，保证预留成本不丢（AC-10）。
            "reserved_prompt_tokens": self.reserved_input_tokens,
            "reserved_completion_tokens": self.reserved_output_tokens,
            "usage_source": usage_source,
            "limits": {
                "max_run_input_tokens": self.max_run_input_tokens,
                "max_run_output_tokens": self.max_run_output_tokens,
                "max_upstream_calls": self.max_upstream_calls,
                "max_context_input_tokens": self.max_context_input_tokens,
                "max_output_tokens": self.max_output_tokens,
                "max_step_output_tokens": self.max_step_output_tokens,
                "step_timeout_seconds": self.step_timeout_seconds,
                "run_timeout_seconds": self.run_timeout_seconds,
            },
            "exceeded": self.exceeded,
            "warnings": list(self.warnings),
        }


#: 命令层写进 ``run.budget_json`` 的调度提示键（由 Workflow 自取，不参与预算覆盖）。
_BUDGET_DISPATCH_KEYS = frozenset({"target", "target_role", "clarify_target", "mode", "roles"})

_BUDGET_ALIASES: dict[str, str] = {
    "max_run_input_tokens": "max_run_input_tokens",
    "max_input_tokens": "max_run_input_tokens",
    "maxRunInputTokens": "max_run_input_tokens",
    "max_run_output_tokens": "max_run_output_tokens",
    "max_output_tokens_run": "max_run_output_tokens",
    "maxRunOutputTokens": "max_run_output_tokens",
    "max_upstream_calls": "max_upstream_calls",
    "maxUpstreamCalls": "max_upstream_calls",
    "max_context_input_tokens": "max_context_input_tokens",
    "maxContextInputTokens": "max_context_input_tokens",
    "max_output_tokens": "max_output_tokens",
    "maxOutputTokens": "max_output_tokens",
    "max_step_output_tokens": "max_step_output_tokens",
    "maxStepOutputTokens": "max_step_output_tokens",
    "step_timeout_seconds": "step_timeout_seconds",
    "stepTimeoutSeconds": "step_timeout_seconds",
    "run_timeout_seconds": "run_timeout_seconds",
    "runTimeoutSeconds": "run_timeout_seconds",
}


class BudgetedLLM:
    """``StepContext.llm`` 的预算包装：每次 ``complete*`` 都预留并结算 usage。

    ``on_reserve`` 在预留成功后、真正发起上游请求前调用：执行器用它把已预留的
    额度先落盘（AC-10）。若进程在模型响应后、结果提交前崩溃，接管者按预留上限
    记账，这次调用的成本不会因为崩溃而丢失。
    """

    def __init__(
        self,
        client: Any,
        budget: BudgetTracker,
        *,
        on_reserve: Callable[[], None] | None = None,
    ) -> None:
        self._client = client
        self._budget = budget
        self._on_reserve = on_reserve

    def _pre_charge(self) -> None:
        """把预留额度落盘；失败只记日志，不阻断这次调用。"""

        if self._on_reserve is None:
            return
        try:
            self._on_reserve()
        except Exception:  # noqa: BLE001 - 账本落盘失败不应影响业务调用
            logger.exception("预留预算落盘失败")

    # 透传属性（model 等），便于工作流按需读取。
    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    async def complete(
        self,
        *,
        messages: list[dict],
        max_output_tokens: int | None = None,
        timeout_seconds: float = C.STEP_TIMEOUT_SECONDS,
        purpose: str = "",
        json_schema: dict | None = None,
        temperature: float = 0.3,
    ) -> Any:
        reserved_output = int(max_output_tokens or self._budget.max_output_tokens)
        reserved_output = min(reserved_output, self._budget.max_step_output_tokens)
        reservation = self._budget.begin_call(
            input_tokens=_estimate_prompt_tokens(messages),
            output_tokens=max(0, reserved_output),
        )
        self._pre_charge()
        try:
            result = await self._client.complete(
                messages=messages,
                max_output_tokens=max_output_tokens,
                timeout_seconds=timeout_seconds,
                purpose=purpose,
                json_schema=json_schema,
                temperature=temperature,
            )
        except BaseException:
            self._budget.finish_call(reservation, None)
            raise
        self._budget.finish_call(
            reservation,
            getattr(result, "usage", None),
            extra_calls=max(0, int(getattr(result, "attempts", 1) or 1) - 1),
        )
        self._budget.raise_if_exceeded()
        return result

    async def complete_text(self, **kwargs: Any) -> Any:
        return await self.complete(**kwargs)

    async def complete_json(
        self,
        *,
        messages: list[dict],
        max_output_tokens: int | None = None,
        timeout_seconds: float = C.STEP_TIMEOUT_SECONDS,
        purpose: str = "",
        json_schema: dict | None = None,
        temperature: float = 0.2,
    ) -> Any:
        reserved_output = int(max_output_tokens or self._budget.max_output_tokens)
        reserved_output = min(reserved_output, self._budget.max_step_output_tokens)
        reservation = self._budget.begin_call(
            input_tokens=_estimate_prompt_tokens(messages),
            output_tokens=max(0, reserved_output),
        )
        self._pre_charge()
        try:
            result = await self._client.complete_json(
                messages=messages,
                max_output_tokens=max_output_tokens,
                timeout_seconds=timeout_seconds,
                purpose=purpose,
                json_schema=json_schema,
                temperature=temperature,
            )
        except BaseException:
            self._budget.finish_call(reservation, None)
            raise
        parsed, llm_result = result
        self._budget.finish_call(
            reservation,
            getattr(llm_result, "usage", None),
            extra_calls=max(0, int(getattr(llm_result, "attempts", 1) or 1) - 1),
        )
        self._budget.raise_if_exceeded()
        return parsed, llm_result

    async def stream(self, messages: list[dict], *, temperature: float = 0.7, **kwargs: Any):
        reservation = self._budget.begin_call(
            input_tokens=_estimate_prompt_tokens(messages),
            output_tokens=self._budget.max_output_tokens,
        )
        self._pre_charge()
        produced = 0
        try:
            async for token in self._client.stream(messages, temperature=temperature, **kwargs):
                produced += len(token)
                yield token
        finally:
            # 流式无 usage：按实际字符数估算 completion。
            self._budget.finish_call(
                reservation, None, estimated_completion_tokens=produced // 3
            )


def _estimate_prompt_tokens(messages: list[dict]) -> int:
    """调用前的输入 token 估算（预算闸门用）。

    C4：与 ``provider`` 真实 usage、``LLMClient`` 的缺 usage 兜底、``ContextBuilder`` 的
    上下文裁剪、以及 ``usage_service`` 的用量估算统一到同一口径
    （``estimate_text_tokens``：CJK 约 1 token/字、其余约 4 字符/token）。旧实现
    ``len(text)//3`` 只记真实值的约 0.53 倍（实测 cto system 提示词估算 754 vs 真值
    1428），12_000 的上下文闸门实际放到约 22_600，账本按真值扣款必爆。
    """
    parts: list[str] = []
    for message in messages or []:
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
    return C.estimate_text_tokens("\n".join(parts))
