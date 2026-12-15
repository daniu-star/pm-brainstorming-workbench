"""固定提示词预算：共享提示词与 JSON Schema 不允许再膨胀回「每席 3 千字 + 5 千字 schema」。

背景：单轮 8 席讨论的固定开销里约九成是逐字重复的共享文本（语气 + 输出协议 + schema）。
2026-12-15 做了一轮瘦身：共享协议 2447→1616 字符、schema 5040→3853 字符、单席 3093→2262 字符。
这些是上限断言，不是精确值——允许小幅调整，但禁止悄悄长回去。
"""

import json
import unittest

from core import role_prompts as rp
from domain.contracts import RoleCode, RoleResult


def _strip(node, *, is_name_map=False):
    """与 role_prompts.role_result_schema 同一套规则：properties/$defs 的键是名字，不当元数据删。"""
    if isinstance(node, dict):
        if is_name_map:
            return {name: _strip(value) for name, value in node.items()}
        cleaned = {}
        for key, value in node.items():
            if key in ("title", "description"):
                continue
            if key in ("properties", "$defs"):
                cleaned[key] = _strip(value, is_name_map=True)
            else:
                cleaned[key] = _strip(value)
        return cleaned
    if isinstance(node, list):
        return [_strip(item) for item in node]
    return node


ROLE_PROMPT_KEYS = [
    "role_cto",
    "role_designer",
    "role_ops",
    "role_art",
    "role_client_dev",
    "role_algo",
    "role_qa",
    "role_target_user",
]


class PromptBudgetTests(unittest.TestCase):
    def test_shared_texts_stay_small(self) -> None:
        self.assertLessEqual(len(rp.TONE_PREAMBLE), 400)
        self.assertLessEqual(len(rp.ROLE_RESULT_PROTOCOL), 1800)
        self.assertLessEqual(len(rp.SCHEMA_REMINDER), 620)

    def test_role_prompts_stay_small(self) -> None:
        for key in ROLE_PROMPT_KEYS:
            prompt = rp.PROMPTS[rp.PROMPT_VERSION][key]
            self.assertLessEqual(len(prompt), 2600, msg=f"{key}={len(prompt)}")

    def test_every_role_shares_same_protocol(self) -> None:
        for key in ROLE_PROMPT_KEYS:
            prompt = rp.PROMPTS[rp.PROMPT_VERSION][key]
            self.assertIn(rp.TONE_PREAMBLE, prompt, msg=key)
            self.assertIn(rp.ROLE_RESULT_PROTOCOL, prompt, msg=key)

    def test_schema_is_stripped_and_covers_role_result(self) -> None:
        schema = rp.role_result_schema()
        text = json.dumps(schema, ensure_ascii=False)
        # pydantic 元数据形如 "title": "CandidateOption"；字段名 title 是 "title": {...}，必须保留
        self.assertNotIn('"title": "', text)
        self.assertNotIn('"description": "', text)
        self.assertIn("title", schema["$defs"]["CandidateOption"]["properties"])
        self.assertLessEqual(len(text), 4200)
        self.assertEqual(schema, _strip(RoleResult.model_json_schema()))
        props = schema["properties"]
        for field in (
            "role_code",
            "display_text",
            "claims",
            "option_proposals",
            "critical_issues",
            "uncertainties",
            "suggested_experiments",
            "simulated_perspective",
        ):
            self.assertIn(field, props)

    def test_critical_rules_survive_slimming(self) -> None:
        protocol = rp.ROLE_RESULT_PROTOCOL
        for needle in (
            "不要 markdown",
            "不得编造",
            "32 位十六进制",
            "API Key",
            "USER_INPUT",
            "confidence_level",
            "severity",
        ):
            self.assertIn(needle, protocol, msg=needle)
        reminder = rp.SCHEMA_REMINDER
        for needle in ("display_text", "claims", "option_proposals", "别名", "不完整"):
            self.assertIn(needle, reminder, msg=needle)

    def test_prompt_names_cover_all_roles(self) -> None:
        for role in (
            RoleCode.cto,
            RoleCode.designer,
            RoleCode.ops,
            RoleCode.art,
            RoleCode.client_dev,
            RoleCode.algo,
            RoleCode.qa,
            RoleCode.target_user,
        ):
            self.assertIn(role.value, rp.PROMPT_NAMES)


if __name__ == "__main__":
    unittest.main()
