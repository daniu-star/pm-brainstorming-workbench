"""``core.llm_client`` 单元测试（真实运行，不依赖网络）。

覆盖：
* 原生 usage 优先 / 缺失时 ``usage_source="estimated"`` 的保守估算；
* SDK 内部重试必须为 0（PRD FR-08）；
* 错误映射：429 → 限流（可重试）、超时/5xx → 不可用（可重试）、
  400/404 → 请求错误（不可重试）、401/403 → 鉴权失败（不可重试但提示改配置）；
* ``json_schema`` 不被支持时降级为 ``json_object``，两次调用都计入 attempts；
* ``complete_json`` 返回 ``(parsed, LLMResult)``，非法 JSON 抛可重试的
  ``LLMOutputInvalidError``；
* 旧接口 ``llm_complete`` / ``llm_stream`` 保持可用。
"""
from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import llm_client as llm  # noqa: E402
from core.llm_client import (
    # noqa: E402
    LLMAuthError,
    LLMClient,
    LLMInsufficientBalanceError,
    LLMOutputInvalidError,
    LLMRateLimitedError,
    LLMRequestError,
    LLMUnavailableError,
)
from domain.contracts.constants import estimate_text_tokens  # noqa: E402


# --------------------------------------------------------------------------- #
# 假的 OpenAI SDK
# --------------------------------------------------------------------------- #


class FakeStatusError(Exception):
    """模拟 openai.APIStatusError（有 status_code 即可走映射逻辑）。"""

    def __init__(self, status_code: int, message: str | None = None) -> None:
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code


class _FakeCompletions:
    def __init__(self, results: list[object]) -> None:
        self.results = list(results)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.results:
            raise AssertionError("假的 SDK 没有更多预设响应")
        item = self.results.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class _FakeChat:
    def __init__(self, completions: _FakeCompletions) -> None:
        self.completions = completions


class FakeSDK:
    def __init__(self, *results: object) -> None:
        self.completions = _FakeCompletions(list(results))
        self.chat = _FakeChat(self.completions)

    @property
    def calls(self) -> list[dict]:
        return self.completions.calls


def make_response(
    content: str = "hello",
    *,
    model: str = "fake-model",
    with_usage: bool = True,
    finish_reason: str = "stop",
):
    usage = (
        SimpleNamespace(prompt_tokens=12, completion_tokens=6, total_tokens=18)
        if with_usage
        else None
    )
    return SimpleNamespace(
        model=model,
        usage=usage,
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason=finish_reason,
            )
        ],
    )


class _AsyncIter:
    def __init__(self, items: list[object]) -> None:
        self._items = items

    def __aiter__(self):
        async def _gen():
            for item in self._items:
                yield item

        return _gen()


def _run(coro):
    return asyncio.run(coro)


MESSAGES = [{"role": "user", "content": "请分析这个问题"}]


# --------------------------------------------------------------------------- #
# 测试
# --------------------------------------------------------------------------- #


class LLMClientCompleteTests(unittest.TestCase):
    def test_provider_usage_priority_and_request_options(self) -> None:
        sdk = FakeSDK(make_response("文本结果"))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        result = _run(
            client.complete(
                messages=MESSAGES,
                max_output_tokens=321,
                timeout_seconds=7.5,
                purpose="test.provider",
                temperature=0.1,
            )
        )

        self.assertEqual(result.text, "文本结果")
        self.assertEqual(result.usage.usage_source, "provider")
        self.assertEqual(result.usage.prompt_tokens, 12)
        self.assertEqual(result.usage.completion_tokens, 6)
        self.assertEqual(result.usage.total_tokens, 18)
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.model, "fake-model")
        self.assertFalse(result.estimated_usage)

        call = sdk.calls[0]
        self.assertEqual(call["max_tokens"], 321)
        self.assertEqual(call["timeout"], 7.5)
        self.assertEqual(call["temperature"], 0.1)
        self.assertNotIn("response_format", call)

    def test_request_timeout_is_capped_by_llm_timeout_seconds(self) -> None:
        """P1：``LLM_TIMEOUT_SECONDS`` 不再是死配置——单次请求超时取 min(剩余时间, 配置)。"""

        from core.config import settings

        sdk = FakeSDK(make_response("ok"))
        client = LLMClient(sdk_client=sdk, model="fake-model")
        _run(
            client.complete(
                messages=MESSAGES,
                max_output_tokens=100,
                timeout_seconds=240,  # 步骤剩余预算 240s
                purpose="test.timeout",
            )
        )
        expected = min(240.0, float(settings.llm_timeout_seconds))
        self.assertEqual(sdk.calls[0]["timeout"], expected)

    def test_missing_usage_falls_back_to_estimated(self) -> None:
        sdk = FakeSDK(make_response("abcdef", with_usage=False))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        result = _run(
            client.complete(
                messages=MESSAGES,
                max_output_tokens=100,
                timeout_seconds=3,
                purpose="test.estimated",
            )
        )

        self.assertEqual(result.usage.usage_source, "estimated")
        self.assertTrue(result.estimated_usage)
        # 统一估算口径（C4）：CJK≈1 token/字、其余≈4 字符/token，与预算闸门/上下文预算一致
        self.assertEqual(result.usage.completion_tokens, estimate_text_tokens("abcdef"))
        self.assertEqual(result.usage.prompt_tokens, estimate_text_tokens("请分析这个问题"))
        self.assertGreater(result.usage.prompt_tokens, len("请分析这个问题") // 3)
        self.assertEqual(
            result.usage.total_tokens,
            result.usage.prompt_tokens + result.usage.completion_tokens,
        )

    def test_rate_limit_is_retryable(self) -> None:
        sdk = FakeSDK(FakeStatusError(429))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        with self.assertRaises(LLMRateLimitedError) as ctx:
            _run(
                client.complete(
                    messages=MESSAGES,
                    max_output_tokens=10,
                    timeout_seconds=3,
                    purpose="test.429",
                )
            )
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.code, "LLM_RATE_LIMITED")
        self.assertEqual(len(sdk.calls), 1, "SDK 内部不得自动重试")

    def test_server_error_and_timeout_are_retryable_unavailable(self) -> None:
        for error in (FakeStatusError(503), TimeoutError("request timed out")):
            with self.subTest(error=type(error).__name__):
                client = LLMClient(sdk_client=FakeSDK(error), model="fake-model")
                with self.assertRaises(LLMUnavailableError) as ctx:
                    _run(
                        client.complete(
                            messages=MESSAGES,
                            max_output_tokens=10,
                            timeout_seconds=3,
                            purpose="test.unavailable",
                        )
                    )
                self.assertTrue(ctx.exception.retryable)
                self.assertEqual(ctx.exception.code, "LLM_UNAVAILABLE")

    def test_client_errors_are_not_retryable(self) -> None:
        for status in (400, 404):
            with self.subTest(status=status):
                client = LLMClient(sdk_client=FakeSDK(FakeStatusError(status)), model="fake-model")
                with self.assertRaises(LLMRequestError) as ctx:
                    _run(
                        client.complete(
                            messages=MESSAGES,
                            max_output_tokens=10,
                            timeout_seconds=3,
                            purpose="test.4xx",
                        )
                    )
                self.assertFalse(ctx.exception.retryable)
                self.assertEqual(ctx.exception.code, "LLM_REQUEST_ERROR")

    def test_auth_errors_are_distinguished_and_actionable(self) -> None:
        """401/403 是「改配置才能恢复」的错误，必须给出可执行的修复提示（LLM_AUTH_ERROR）。"""

        for status in (401, 403):
            with self.subTest(status=status):
                client = LLMClient(sdk_client=FakeSDK(FakeStatusError(status)), model="fake-model")
                with self.assertRaises(LLMAuthError) as ctx:
                    _run(
                        client.complete(
                            messages=MESSAGES,
                            max_output_tokens=10,
                            timeout_seconds=3,
                            purpose="test.auth",
                        )
                    )
                self.assertFalse(ctx.exception.retryable)
                self.assertEqual(ctx.exception.code, "LLM_AUTH_ERROR")
                self.assertIn("LLM_API_KEY", str(ctx.exception))
                # 同时仍是 LLMRequestError 的子类，旧调用方按父类捕获不会漏
                self.assertIsInstance(ctx.exception, LLMRequestError)


class LLMInsufficientBalanceTests(unittest.TestCase):
    """402（余额不足）必须与普通 4xx 区分：给出「充值 / 换 Key」的可执行提示。"""

    def test_insufficient_balance_is_distinguishable_and_actionable(self) -> None:
        client = LLMClient(sdk_client=FakeSDK(FakeStatusError(402)), model="fake-model")
        with self.assertRaises(LLMInsufficientBalanceError) as ctx:
            _run(
                client.complete(
                    messages=MESSAGES,
                    max_output_tokens=10,
                    timeout_seconds=3,
                    purpose="test.balance",
                )
            )
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(ctx.exception.code, "LLM_INSUFFICIENT_BALANCE")
        self.assertEqual(ctx.exception.status_code, 402)
        self.assertIn("余额不足", str(ctx.exception))
        self.assertIn("充值", str(ctx.exception))
        self.assertIsInstance(ctx.exception, LLMRequestError)

    def test_403_with_insufficient_balance_text_is_balance_not_auth(self) -> None:
        """部分中转站用 403 + insufficient_balance 汇报余额问题，不能误导成 Key 失效。"""

        class _Msg403(Exception):
            status_code = 403

            def __str__(self) -> str:
                return "403 insufficient_balance: account balance is empty"

        client = LLMClient(sdk_client=FakeSDK(_Msg403()), model="fake-model")
        with self.assertRaises(LLMInsufficientBalanceError) as ctx:
            _run(
                client.complete(
                    messages=MESSAGES,
                    max_output_tokens=10,
                    timeout_seconds=3,
                    purpose="test.balance403",
                )
            )
        self.assertEqual(ctx.exception.code, "LLM_INSUFFICIENT_BALANCE")


class LLMClientJsonTests(unittest.TestCase):
    #: 只有明确指向 schema / response_format 能力的 400 才允许降级（C5）。
    SCHEMA_UNSUPPORTED_400 = "response_format type json_schema is not supported"

    def test_json_schema_downgrades_to_json_object(self) -> None:
        sdk = FakeSDK(
            FakeStatusError(400, self.SCHEMA_UNSUPPORTED_400),
            make_response('{"answer": 42}'),
        )
        client = LLMClient(sdk_client=sdk, model="fake-model")

        parsed, result = _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.json",
                json_schema={"name": "answer", "schema": {"type": "object"}},
            )
        )

        self.assertEqual(parsed, {"answer": 42})
        self.assertEqual(result.attempts, 2)
        self.assertEqual(len(sdk.calls), 2)
        self.assertEqual(sdk.calls[0]["response_format"]["type"], "json_schema")
        self.assertEqual(sdk.calls[1]["response_format"], {"type": "json_object"})

    def test_unrelated_400_is_not_misread_as_schema_unsupported(self) -> None:
        """非 schema 相关 400（上下文过长/参数错误）必须原样抛出、不降级、不缓存（C5）。"""

        sdk = FakeSDK(
            FakeStatusError(400, "context length exceeded: maximum context is 8192"),
            make_response('{"answer": 7}'),
        )
        client = LLMClient(sdk_client=sdk, model="fake-model")
        schema = {"name": "answer", "schema": {"type": "object"}}

        with self.assertRaises(LLMRequestError) as ctx:
            _run(
                client.complete_json(
                    messages=MESSAGES,
                    max_output_tokens=200,
                    timeout_seconds=5,
                    purpose="test.json.bad400",
                    json_schema=schema,
                )
            )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(len(sdk.calls), 1, "请求错误不得触发降级重试")
        self.assertIsNone(client._json_schema_supported, "请求错误不得被缓存成能力不支持")

        # 后续调用仍应尝试原生 json_schema（而 json_object），并只计 1 次 attempt。
        parsed, result = _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.json.after400",
                json_schema=schema,
            )
        )
        self.assertEqual(parsed, {"answer": 7})
        self.assertEqual(result.attempts, 1)
        self.assertEqual(sdk.calls[1]["response_format"]["type"], "json_schema")

    def test_bare_schema_is_strictified_before_sending(self) -> None:
        """strict 归一化：object 节点 required 覆盖全部 properties、additionalProperties=false（C5）。"""

        bare = {
            "type": "object",
            "properties": {
                "display_text": {"type": "string"},
                "claims": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "local_id": {"type": "string"},
                            "text": {"type": "string"},
                        },
                        "required": ["local_id"],
                    },
                },
            },
            "required": ["display_text"],
        }
        sdk = FakeSDK(make_response('{"display_text": "ok", "claims": []}'))
        client = LLMClient(sdk_client=sdk, model="fake-model")
        _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.strict",
                json_schema=bare,
            )
        )

        sent = sdk.calls[0]["response_format"]["json_schema"]
        self.assertTrue(sent["strict"])
        self.assertEqual(sent["schema"]["required"], ["display_text", "claims"])
        self.assertIs(sent["schema"]["additionalProperties"], False)
        item = sent["schema"]["properties"]["claims"]["items"]
        self.assertEqual(item["required"], ["local_id", "text"])
        self.assertIs(item["additionalProperties"], False)
        # 不修改调用方传入的原始 schema
        self.assertEqual(bare["required"], ["display_text"])
        self.assertNotIn("additionalProperties", bare)

    def test_json_schema_downgrade_is_cached_per_client(self) -> None:
        """同一 client 已知供应商拒绝 json_schema 后，第二次直接 json_object。

        真模型联调（AC-20）发现：每次角色调用都先吃一个 400，四角色就白花 4 次上游调用，
        直接把 ``max_upstream_calls`` 预算打爆。
        """

        sdk = FakeSDK(
            FakeStatusError(400, self.SCHEMA_UNSUPPORTED_400),
            make_response('{"answer": 1}'),
            make_response('{"answer": 2}'),
        )
        client = LLMClient(sdk_client=sdk, model="fake-model")
        schema = {"name": "answer", "schema": {"type": "object"}}

        first, _ = _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.json.first",
                json_schema=schema,
            )
        )
        second, _ = _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.json.second",
                json_schema=schema,
            )
        )

        self.assertEqual((first, second), ({"answer": 1}, {"answer": 2}))
        self.assertEqual(len(sdk.calls), 3, "第二次只应有 1 次上游调用")
        self.assertEqual(sdk.calls[0]["response_format"]["type"], "json_schema")
        self.assertEqual(sdk.calls[1]["response_format"], {"type": "json_object"})
        self.assertEqual(sdk.calls[2]["response_format"], {"type": "json_object"})

    def test_bare_json_schema_is_wrapped_without_downgrade(self) -> None:
        """裸 schema 必须包成 {name, schema, strict}，第一次就成功、不浪费降级调用。"""
        bare_schema = {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
            "additionalProperties": False,
        }
        sdk = FakeSDK(make_response(json.dumps({"question": "你最近在忙什么？"})))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        parsed, result = _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.json.wrap",
                json_schema=bare_schema,
            )
        )

        self.assertEqual(parsed, {"question": "你最近在忙什么？"})
        self.assertEqual(result.attempts, 1, "合法包装不得触发 json_object 降级")
        self.assertEqual(len(sdk.calls), 1)
        self.assertEqual(
            sdk.calls[0]["response_format"],
            {
                "type": "json_schema",
                "json_schema": {
                    "name": "structured_output",
                    "schema": bare_schema,
                    "strict": True,
                },
            },
        )

    def test_prewrapped_json_schema_used_as_is(self) -> None:
        wrapped = {"name": "answer", "schema": {"type": "object"}, "strict": True}
        sdk = FakeSDK(make_response('{"answer": 1}'))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=200,
                timeout_seconds=5,
                purpose="test.json.prewrapped",
                json_schema=wrapped,
            )
        )
        self.assertEqual(sdk.calls[0]["response_format"]["json_schema"], wrapped)

    def test_invalid_json_raises_retryable_output_error(self) -> None:
        sdk = FakeSDK(make_response("这不是 JSON"))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        with self.assertRaises(LLMOutputInvalidError) as ctx:
            _run(
                client.complete_json(
                    messages=MESSAGES,
                    max_output_tokens=50,
                    timeout_seconds=3,
                    purpose="test.json.bad",
                )
            )
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.code, "MODEL_OUTPUT_INVALID")

    def test_valid_json_without_schema(self) -> None:
        sdk = FakeSDK(make_response(json.dumps({"k": [1, 2, 3]})))
        client = LLMClient(sdk_client=sdk, model="fake-model")

        parsed, result = _run(
            client.complete_json(
                messages=MESSAGES,
                max_output_tokens=50,
                timeout_seconds=3,
                purpose="test.json.ok",
            )
        )
        self.assertEqual(parsed, {"k": [1, 2, 3]})
        self.assertEqual(result.attempts, 1)


class LLMClientLegacyTests(unittest.TestCase):
    def test_sdk_retries_disabled(self) -> None:
        self.assertEqual(llm.client.max_retries, 0)
        client = LLMClient(sdk_client=FakeSDK(make_response()), model="m")
        # 传入的 SDK 客户端被原样使用，且 client 不会开启内部重试。
        self.assertIsInstance(client.sdk_client, FakeSDK)

    def test_llm_complete_keeps_old_signature(self) -> None:
        sdk = FakeSDK(make_response("旧接口输出"))
        original = llm.default_client
        llm.default_client = LLMClient(sdk_client=sdk, model="fake-model")
        try:
            text = _run(llm.llm_complete(MESSAGES, temperature=0.3))
        finally:
            llm.default_client = original

        self.assertEqual(text, "旧接口输出")
        call = sdk.calls[0]
        self.assertNotIn("max_tokens", call, "旧接口不设置 max_tokens，保持旧行为")
        self.assertEqual(call["temperature"], 0.3)

    def test_llm_stream_keeps_old_signature(self) -> None:
        chunks = [
            SimpleNamespace(choices=[]),  # 心跳帧应被跳过
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="你"))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="好"))]),
        ]

        class _StreamCompletions(_FakeCompletions):
            async def create(self, **kwargs):
                self.calls.append(kwargs)
                return _AsyncIter(chunks)

        sdk = FakeSDK()
        sdk.chat.completions = _StreamCompletions([])
        sdk.completions = sdk.chat.completions

        original = llm.default_client
        llm.default_client = LLMClient(sdk_client=sdk, model="fake-model")
        try:

            async def collect() -> list[str]:
                return [token async for token in llm.llm_stream(MESSAGES, temperature=0.7)]

            tokens = _run(collect())
        finally:
            llm.default_client = original

        self.assertEqual(tokens, ["你", "好"])


if __name__ == "__main__":
    unittest.main()
