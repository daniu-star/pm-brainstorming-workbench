"""审计阶段用更强模型的路由规则（纯函数，不连库不调模型）。"""

import unittest

from core.config import settings
from domain.contracts import Action
from workflows.runner_drive import _model_override


class AuditModelRoutingTests(unittest.TestCase):
    def setUp(self):
        self._saved = settings.llm_audit_model
        settings.llm_audit_model = "deepseek-v4-pro"

    def tearDown(self):
        settings.llm_audit_model = self._saved

    def test_audit_actions_use_audit_model(self):
        for action in (Action.start_audit, Action.answer_audit, Action.end_audit):
            self.assertEqual(_model_override(action, {}), "deepseek-v4-pro", action)

    def test_discussion_actions_keep_default(self):
        for action in (Action.clarify, Action.brainstorm, Action.synthesis, Action.start_loop):
            self.assertIsNone(_model_override(action, {}), action)

    def test_byok_never_overrides_user_model(self):
        # 用户自带 Key 时，模型是他自己在设置里填的，平台不替他换。
        self.assertIsNone(_model_override(Action.answer_audit, {"model": "my-own-model"}))

    def test_empty_audit_model_falls_back_to_default(self):
        settings.llm_audit_model = ""
        self.assertIsNone(_model_override(Action.answer_audit, {}))

    def test_blank_audit_model_treated_as_unset(self):
        settings.llm_audit_model = "   "
        self.assertIsNone(_model_override(Action.answer_audit, {}))


if __name__ == "__main__":
    unittest.main()
