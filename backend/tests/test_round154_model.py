"""第 154 批「簇 C · 模型与预算」回归测试（C1–C7 + 02-model 可顺手 P1）。

对应审计：``design-audit/reviews-v11/02-model.md`` 与总表簇 C。
覆盖点：
* C1 兜底模型：默认可用、按错误码切换（MODEL_OUTPUT_INVALID / LLM_RATE_LIMITED）、
  BYOK 同供应商允许/异供应商拒绝、切换后还原；
* C2 调用上限 32 ≥ 八席最坏 8×2×2；
* C3 单步超时 240s（串行最坏 208s），且与快照/预算器口径一致；
* C4 预算闸门 / 缺 usage 估算 / 上下文预算 / 估算函数四处同一把尺子（CJK≈1）；
* C5 strict schema 归一化：每个 object 节点 required 覆盖全部 properties 且禁额外字段，
  幂等、不修改入参；schema 相关 400 才降级（非 schema 400 在 test_llm_client 覆盖）；
* C6 提示词「目标 + 硬上限」与 pydantic 常量一致、COACH_SCHEMA maxItems=2、
  三份提示词补齐注入围栏；
* C7 RoleResult 拒绝空/空白 display_text；
* P1：``llm_max_retries`` 驱动步骤尝试上限、``llm_timeout_seconds`` 截断单次请求超时、
  ``MAX_STEP_ATTEMPTS`` 单一定义、上下文预算丢弃「丢小保大」改为继续装小条目。
"""
from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import role_prompts as rp  # noqa: E402
from core.config import settings  # noqa: E402
from core.llm_client import (  # noqa: E402
    LLMClient,
    _effective_timeout,
    estimate_tokens,
    strictify_schema,
)
from domain.contracts import constants as C  # noqa: E402
from domain.contracts.enums import RoleCode  # noqa: E402
from domain.contracts.models_product import RoleResult  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from services import context_builder as cb  # noqa: E402
from services.budget_tracker import (  # noqa: E402
    BudgetTracker,
    _estimate_prompt_tokens,
)
from workflows import runner_drive as rd  # noqa: E402


def _restore_settings(**overrides) -> dict:
    saved = {key: getattr(settings, key) for key in overrides}
    for key, value in overrides.items():
        setattr(settings, key, value)
    return saved


class _Client:
    """最小可切换模型客户端（runner_drive 只读写 model / base_url）。"""

    def __init__(self, model: str = "deepseek-flash", base_url: str | None = None) -> None:
        self.model = model
        self.base_url = base_url if base_url is not None else settings.llm_base_url


class FallbackTests(unittest.TestCase):
    """C1：兜底模型默认可用 + 按错误码切换 + 单次借用后还原。"""

    def setUp(self) -> None:
        self.saved = _restore_settings(llm_fallback_model="deepseek-v4-pro")

    def tearDown(self) -> None:
        for key, value in self.saved.items():
            setattr(settings, key, value)

    def test_default_fallback_model_is_configured_and_differs_from_primary(self) -> None:
        self.assertTrue(settings.llm_fallback_model.strip(), "C1：默认必须配置兜底模型")
        self.assertNotEqual(settings.llm_fallback_model, settings.llm_model)

    def test_escalates_only_on_model_output_invalid_or_rate_limited(self) -> None:
        client = _Client()
        self.assertTrue(
            rd._escalate_model(client, allow=True, code="MODEL_OUTPUT_INVALID")
        )
        self.assertEqual(client.model, "deepseek-v4-pro")

        client = _Client()
        self.assertTrue(rd._escalate_model(client, allow=True, code="LLM_RATE_LIMITED"))

        for code in ("LLM_UNAVAILABLE", "LLM_AUTH_ERROR", "LLM_INSUFFICIENT_BALANCE"):
            client = _Client()
            self.assertFalse(
                rd._escalate_model(client, allow=True, code=code),
                f"{code} 不应切兜底（超时/鉴权/余额切了只会再烧一份预算）",
            )
            self.assertEqual(client.model, "deepseek-flash")

    def test_escalation_requires_allow_flag(self) -> None:
        client = _Client()
        self.assertFalse(
            rd._escalate_model(client, allow=False, code="MODEL_OUTPUT_INVALID")
        )
        self.assertEqual(client.model, "deepseek-flash")

    def test_byok_same_supplier_allowed_other_supplier_rejected(self) -> None:
        same = _Client(base_url=settings.llm_base_url)
        self.assertTrue(rd._fallback_allowed_for_client(same))

        other_base = (
            "https://api.openai.com/v1"
            if rd._normalize_base_url(settings.llm_base_url) != "https://api.openai.com/v1"
            else "https://api.deepseek.com/v1"
        )
        other = _Client(base_url=other_base)
        self.assertFalse(
            rd._fallback_allowed_for_client(other),
            "BYOK 自带其他供应商时不得把请求发到平台兜底地址",
        )

        # 已经是兜底模型 → 无需再切
        already = _Client(model="deepseek-v4-pro")
        self.assertFalse(rd._fallback_allowed_for_client(already))

    def test_unconfigured_fallback_disables_everything(self) -> None:
        settings.llm_fallback_model = "   "
        client = _Client()
        self.assertFalse(rd._fallback_allowed_for_client(client))
        self.assertFalse(rd._escalate_model(client, allow=True, code="MODEL_OUTPUT_INVALID"))

    def test_restore_model_returns_to_primary(self) -> None:
        client = _Client()
        self.assertTrue(rd._escalate_model(client, allow=True, code="MODEL_OUTPUT_INVALID"))
        rd._restore_model(client, "deepseek-flash")
        self.assertEqual(client.model, "deepseek-flash")
        # 还原后允许再次切换（只对同一次尝试借用）
        self.assertTrue(rd._escalate_model(client, allow=True, code="MODEL_OUTPUT_INVALID"))

    def test_llm_client_exposes_base_url_for_supplier_check(self) -> None:
        # 真实（非注入）客户端自带 base_url；注入式客户端不臆造 base_url，避免测试串味
        real = LLMClient(model="deepseek-flash", api_key="sk-test", base_url="https://example.test/v1")
        self.assertEqual(real.base_url, "https://example.test/v1")
        injected = LLMClient(sdk_client=SimpleNamespace(), model="deepseek-flash")
        self.assertIsNone(injected.base_url)


class CallAndTimeoutBudgetTests(unittest.TestCase):
    """C2 调用上限 / C3 单步超时。"""

    def test_upstream_call_cap_covers_eight_roles_worst_case(self) -> None:
        self.assertEqual(C.MAX_BRAINSTORM_ROLES, 8)
        self.assertEqual(C.MAX_CALLS_PER_ROLE, 2)  # 首次 + 1 轮修复
        self.assertEqual(C.MAX_STEP_ATTEMPTS, 2)  # 每步最多 2 次尝试
        worst = C.MAX_BRAINSTORM_ROLES * C.MAX_CALLS_PER_ROLE * C.MAX_STEP_ATTEMPTS
        self.assertEqual(worst, 32)
        self.assertGreaterEqual(
            C.MAX_UPSTREAM_CALLS_PER_RUN,
            worst,
            "C2：上限不得低于八席最坏合法工作量（旧 14 < 16，末位角色陪葬）",
        )

    def test_standard_budget_uses_shared_upstream_cap(self) -> None:
        tracker = BudgetTracker()
        self.assertEqual(tracker.max_upstream_calls, C.MAX_UPSTREAM_CALLS_PER_RUN)

    def test_step_timeout_covers_serial_eight_roles_but_stays_below_run_timeout(self) -> None:
        # 实测成功 run 串行 81s；单席最慢 24–26s → 8×26=208s；旧 90s 在 90.0s 被杀
        self.assertEqual(C.STEP_TIMEOUT_SECONDS, 240)
        self.assertGreater(C.STEP_TIMEOUT_SECONDS, 81)
        self.assertGreaterEqual(C.STEP_TIMEOUT_SECONDS, 8 * 26)
        self.assertLess(
            C.STEP_TIMEOUT_SECONDS,
            C.RUN_TIMEOUT_SECONDS,
            "单步预算不应超过整轮预算，否则单步会先被整轮期限截断",
        )
        self.assertEqual(C.ROLE_PARALLELISM, 4, "并行度常量保留，待后续真正并行化")

    def test_budget_tracker_and_snapshot_tightening_agree(self) -> None:
        self.assertEqual(BudgetTracker().step_timeout_seconds, C.STEP_TIMEOUT_SECONDS)
        tightened = BudgetTracker.from_budget_json(json.dumps({"step_timeout_seconds": 90}))
        self.assertEqual(tightened.step_timeout_seconds, 90)
        # 预算只能收紧不能放宽
        widened = BudgetTracker.from_budget_json(json.dumps({"step_timeout_seconds": 999}))
        self.assertEqual(widened.step_timeout_seconds, C.STEP_TIMEOUT_SECONDS)


class TokenEstimatorTests(unittest.TestCase):
    """C4：预算闸门 / 结算估算 / 上下文预算 / llm_client 四处同一把尺子。"""

    def test_all_estimators_agree_on_cjk_and_ascii(self) -> None:
        samples = [
            "请分析这个问题",
            "中文提示词 estimate 测试 abc 123",
            "{" + '"display_text": "' + "长" * 500 + '"}',
            "plain english text only",
            "",
        ]
        for text in samples:
            expected = C.estimate_text_tokens(text)
            self.assertEqual(context_builder_estimate(text), expected)
            self.assertEqual(estimate_tokens(text), expected)
            self.assertEqual(
                _estimate_prompt_tokens([{"role": "system", "content": text}]),
                expected,
            )

    def test_cjk_tokens_are_not_underestimated(self) -> None:
        cjk = "中文" * 500  # 1000 字
        self.assertEqual(C.estimate_text_tokens(cjk), 1000)
        self.assertGreater(C.estimate_text_tokens(cjk), len(cjk) // 3)

    def test_budget_gate_uses_unified_estimate_not_len_over_three(self) -> None:
        """旧闸门用 len//3 只按真值 0.53× 放行；现在预留必须按统一估算（CJK≈1）。"""

        messages = [{"role": "system", "content": "中文" * 300}]
        estimate = _estimate_prompt_tokens(messages)
        self.assertEqual(estimate, 600)
        tracker = BudgetTracker()
        reservation = tracker.begin_call(input_tokens=estimate, output_tokens=0)
        self.assertEqual(tracker.reserved_input_tokens, 600)
        self.assertGreater(tracker.reserved_input_tokens, len("中文" * 300) // 3)
        tracker.finish_call(reservation, None, estimated_completion_tokens=0)
        self.assertEqual(tracker.input_tokens, 600)

    def test_budgeted_llm_charges_provider_usage_and_attempts(self) -> None:
        from core.llm_client import LLMResult, LLMUsage
        from services.budget_tracker import BudgetedLLM

        class _FakeClient:
            async def complete(self, **kwargs):
                return LLMResult(
                    text="ok",
                    usage=LLMUsage(
                        prompt_tokens=100, completion_tokens=20, total_tokens=120
                    ),
                    model="fake",
                    latency_ms=1,
                    attempts=2,
                )

        async def _go() -> BudgetTracker:
            tracker = BudgetTracker()
            llm = BudgetedLLM(_FakeClient(), tracker)
            await llm.complete(
                messages=[{"role": "user", "content": "中文" * 50}],
                max_output_tokens=50,
                timeout_seconds=5,
                purpose="test",
            )
            return tracker

        import asyncio

        tracker = asyncio.run(_go())
        # 结算按 provider 真值；两次上游调用都计入
        self.assertEqual(tracker.input_tokens, 100)
        self.assertEqual(tracker.upstream_calls, 2)


class StrictSchemaTests(unittest.TestCase):
    """C5：strict 归一化。"""

    def _walk(self, node, path="root"):
        if isinstance(node, dict):
            props = node.get("properties")
            if isinstance(props, dict) and props:
                self.assertEqual(
                    node.get("required"),
                    list(props.keys()),
                    f"{path} 的 required 必须覆盖全部 properties",
                )
                self.assertIs(
                    node.get("additionalProperties"), False, f"{path} 必须禁额外字段"
                )
            for key, value in node.items():
                self._walk(value, f"{path}/{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                self._walk(value, f"{path}[{index}]")

    def test_role_result_schema_has_strict_compliant_objects(self) -> None:
        raw = rp.role_result_schema()
        # 旧问题：顶层 required 只有 role_code、6 个 object 节点全违规
        self.assertEqual(raw.get("required"), ["role_code"])
        strict = strictify_schema(raw)
        self._walk(strict)
        # 顶层全部字段（含 schema_version，共 9 个）都 required
        self.assertEqual(
            strict["required"],
            list(strict["properties"].keys()),
        )
        self.assertEqual(len(strict["required"]), 9)
        self.assertIn("display_text", strict["required"])
        self.assertIn("claims", strict["required"])
        self.assertIn("schema_version", strict["required"])
        # 嵌套 $defs 也全部合规
        for name, definition in strict["$defs"].items():
            self._walk(definition, f"$defs/{name}")

    def test_strictify_is_idempotent_and_does_not_mutate_input(self) -> None:
        raw = rp.role_result_schema()
        snapshot = json.dumps(raw, sort_keys=True, ensure_ascii=False)
        once = strictify_schema(raw)
        twice = strictify_schema(once)
        self.assertEqual(once, twice)
        self.assertEqual(json.dumps(raw, sort_keys=True, ensure_ascii=False), snapshot)

    def test_already_compliant_schema_is_unchanged_content(self) -> None:
        bare = {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
            "additionalProperties": False,
        }
        self.assertEqual(strictify_schema(bare), bare)


class PromptConstraintTests(unittest.TestCase):
    """C6：提示词与 pydantic 约束对齐 + P1 围栏 / COACH_SCHEMA。"""

    def test_prompt_states_targets_and_hard_limits_from_constants(self) -> None:
        protocol = rp.ROLE_RESULT_PROTOCOL
        reminder = rp.SCHEMA_REMINDER
        for text in (protocol, reminder):
            self.assertIn(str(C.MAX_DISPLAY_TEXT_CHARS), text, "硬上限 6000 必须写出")
            self.assertIn(str(C.MAX_CLAIMS_PER_ROLE_RESULT), text, "claims 硬上限 12 必须写出")
            self.assertIn(str(C.DISPLAY_TEXT_TARGET_CHARS), text, "目标 320 必须写出")
            self.assertIn("3–5", text, "目标 3–5 条必须写出")
        self.assertIn(str(C.MAX_CLAIM_TEXT_CHARS), protocol)
        self.assertIn(str(C.CLAIM_TEXT_TARGET_CHARS), protocol)
        self.assertIn("硬上限", protocol)
        self.assertIn("硬上限", reminder)
        # strict 归一化后 schema_version 也变成 required，提示词必须一并声明
        self.assertIn("schema_version", protocol)

    def test_targets_never_exceed_hard_limits(self) -> None:
        self.assertLessEqual(C.DISPLAY_TEXT_TARGET_CHARS, C.MAX_DISPLAY_TEXT_CHARS)
        self.assertLessEqual(C.CLAIMS_TARGET_MAX, C.MAX_CLAIMS_PER_ROLE_RESULT)
        self.assertGreaterEqual(C.CLAIMS_TARGET_MIN, 1)
        self.assertLessEqual(C.CLAIM_TEXT_TARGET_CHARS, C.MAX_CLAIM_TEXT_CHARS)

    def test_schema_reminder_names_previously_missing_fields(self) -> None:
        reminder = rp.SCHEMA_REMINDER
        for needle in (
            "unverified_numbers",
            "severity",
            "dimension",
            "kind",
            "text",
            "hypothesis_local_id",
            "fact",
        ):
            self.assertIn(needle, reminder, f"SCHEMA_REMINDER 缺少字段名 {needle}")

    def test_coach_schema_follow_ups_matches_cap(self) -> None:
        follow_ups = rp.COACH_SCHEMA["properties"]["follow_ups"]
        self.assertEqual(follow_ups["maxItems"], rp.MAX_COACH_FOLLOW_UPS)
        self.assertEqual(rp.MAX_COACH_FOLLOW_UPS, 2)

    def test_injection_fence_explained_in_all_prompts(self) -> None:
        for name, text in (
            ("COACH_CLARIFY_PROMPT", rp.COACH_CLARIFY_PROMPT),
            ("SYNTHESIS_PROMPT", rp.SYNTHESIS_PROMPT),
            ("AUDIT_PROMPT", rp.AUDIT_PROMPT),
            ("ROLE_RESULT_PROTOCOL", rp.ROLE_RESULT_PROTOCOL),
        ):
            self.assertIn("<<<USER_INPUT", text, f"{name} 缺少注入围栏说明")
            self.assertIn("USER_INPUT", text)
            self.assertIn("只当素材", text, f"{name} 必须说明围栏内只当素材")


class EmptyOutputTests(unittest.TestCase):
    """C7：空输出不再算成功。"""

    def test_role_result_rejects_empty_or_whitespace_display_text(self) -> None:
        for bad in ("", "   ", "\n\t "):
            with self.assertRaises(ValidationError) as ctx:
                RoleResult(role_code=RoleCode.cto, display_text=bad)
            self.assertIn("display_text", str(ctx.exception))

    def test_role_result_accepts_non_empty_display_text(self) -> None:
        result = RoleResult(role_code=RoleCode.cto, display_text="评审意见")
        self.assertEqual(result.display_text, "评审意见")


class RetryAndDeadConfigTests(unittest.TestCase):
    """P1：llm_max_retries / llm_timeout_seconds 死配置接入。"""

    def test_step_attempt_limit_honors_llm_max_retries(self) -> None:
        saved = _restore_settings(llm_max_retries=1)
        try:
            self.assertEqual(rd._step_attempt_limit(), 2)
            settings.llm_max_retries = 0
            self.assertEqual(rd._step_attempt_limit(), 1, "0 表示不重试，只尝试一次")
            settings.llm_max_retries = 3
            self.assertEqual(rd._step_attempt_limit(), 4)
        finally:
            for key, value in saved.items():
                setattr(settings, key, value)

    def test_single_max_step_attempts_definition(self) -> None:
        from workflows import runner

        self.assertEqual(rd.MAX_STEP_ATTEMPTS, C.MAX_STEP_ATTEMPTS)
        self.assertIs(runner.MAX_STEP_ATTEMPTS, C.MAX_STEP_ATTEMPTS)

    def test_effective_timeout_caps_request_by_llm_timeout_seconds(self) -> None:
        saved = _restore_settings(llm_timeout_seconds=60.0)
        try:
            self.assertEqual(_effective_timeout(240.0), 60.0)
            self.assertEqual(_effective_timeout(7.5), 7.5)
            self.assertEqual(_effective_timeout(0), 60.0)
            settings.llm_timeout_seconds = 5.0
            self.assertEqual(_effective_timeout(240.0), 5.0)
            # 配置为 0 视为不额外设上限
            settings.llm_timeout_seconds = 0.0
            self.assertEqual(_effective_timeout(240.0), 240.0)
        finally:
            for key, value in saved.items():
                setattr(settings, key, value)


class ContextDropPolicyTests(unittest.TestCase):
    """P1 ⑤：预算不足时不再 break 丢小保大，而是继续尝试能装下的小条目。"""

    def test_oversized_unit_is_skipped_but_smaller_unit_still_fits(self) -> None:
        big = "大" * 100  # ≈100 token
        small = "小" * 10  # ≈10 token
        section = cb._Section(
            section=cb.ContextSection.evidence,
            units=[cb._Unit(text=big), cb._Unit(text=small)],
            droppable=True,
            fill_order="score_desc",
        )
        notes: list[str] = []
        kept, omitted = cb._apply_budget([section], max_input_tokens=20, notes=notes)

        texts = [unit.text for unit in kept[cb.ContextSection.evidence]]
        self.assertEqual(texts, [small], "超长条目应跳过，而不是连累后面的小条目一起丢")
        self.assertNotIn(cb.ContextSection.evidence, omitted)
        self.assertIn("预算不足", notes[0])
        self.assertIn("1 条", notes[0])

    def test_all_units_too_large_marks_section_omitted(self) -> None:
        section = cb._Section(
            section=cb.ContextSection.evidence,
            units=[cb._Unit(text="大" * 100)],
            droppable=True,
            fill_order="score_desc",
        )
        notes: list[str] = []
        kept, omitted = cb._apply_budget([section], max_input_tokens=20, notes=notes)
        self.assertNotIn(cb.ContextSection.evidence, kept)
        self.assertIn(cb.ContextSection.evidence, omitted)
        self.assertTrue(any("预算不足" in note for note in notes))


class RemainingTimeoutConsistencyTests(unittest.TestCase):
    """C3 关联：工作流内单次调用预算与模块常量一致（240s），不再出现快照 240 / 硬上限 90。"""

    def test_workflow_remaining_timeout_uses_current_step_budget(self) -> None:
        from workflows.brainstorm_support import _remaining_timeout

        ctx = SimpleNamespace(deadline_epoch=time.time() + 10_000)
        self.assertEqual(_remaining_timeout(ctx), float(C.STEP_TIMEOUT_SECONDS))
        self.assertEqual(_remaining_timeout(SimpleNamespace(deadline_epoch=None)), float(C.STEP_TIMEOUT_SECONDS))
        # 剩余时间不足时按实际剩余（至少 5s）
        tight = SimpleNamespace(deadline_epoch=time.time() + 8)
        self.assertLessEqual(_remaining_timeout(tight), 8.0)
        self.assertGreaterEqual(_remaining_timeout(tight), 5.0)


def context_builder_estimate(text: str) -> int:
    """上下文预算使用的估算入口（与 llm_client / 预算闸门同一实现）。"""

    return cb.estimate_tokens(text)


if __name__ == "__main__":
    unittest.main()
