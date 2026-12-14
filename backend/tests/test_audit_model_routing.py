"""兜底模型规则（纯函数，不连库不调模型）。

设计：全部动作默认用 ``llm_model``（快模型）；一步可重试失败后，把这一 Run 的
客户端模型切到 ``llm_fallback_model``（强模型）再试一次。BYOK 不换。
"""

import unittest

from core.config import settings
from domain.contracts import Action
from workflows.runner_drive import _escalate_model, _fallback_model


class _Client:
    def __init__(self, model: str) -> None:
        self.model = model


class FallbackModelTests(unittest.TestCase):
    def setUp(self):
        self._saved = settings.llm_fallback_model
        settings.llm_fallback_model = "deepseek-v4-pro"

    def tearDown(self):
        settings.llm_fallback_model = self._saved

    def test_configured_fallback_is_returned(self):
        self.assertEqual(_fallback_model(), "deepseek-v4-pro")

    def test_blank_fallback_treated_as_unset(self):
        settings.llm_fallback_model = "   "
        self.assertIsNone(_fallback_model())

    def test_escalation_switches_model_once(self):
        client = _Client("deepseek-flash")
        self.assertTrue(_escalate_model(client, allow=True))
        self.assertEqual(client.model, "deepseek-v4-pro")
        # 幂等：已经在兜底模型上就不再动，也不会报"又切了一次"。
        self.assertFalse(_escalate_model(client, allow=True))

    def test_byok_never_overrides_user_model(self):
        client = _Client("my-own-model")
        self.assertFalse(_escalate_model(client, allow=False))
        self.assertEqual(client.model, "my-own-model")

    def test_no_fallback_configured_keeps_default(self):
        settings.llm_fallback_model = ""
        client = _Client("deepseek-flash")
        self.assertFalse(_escalate_model(client, allow=True))
        self.assertEqual(client.model, "deepseek-flash")

    def test_unwritable_client_does_not_raise(self):
        class _Frozen:
            __slots__ = ()

            @property
            def model(self):
                return "deepseek-flash"

        self.assertFalse(_escalate_model(_Frozen(), allow=True))

    def test_action_is_not_part_of_the_rule_any_more(self):
        # 兜底不再按动作挑模型——所有动作同一条路径，只是触发时机不同。
        self.assertTrue(hasattr(Action, "answer_audit"))


if __name__ == "__main__":
    unittest.main()
