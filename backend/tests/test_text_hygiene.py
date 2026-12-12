"""正文卫生：模型把内部 ID 抄进发言时，落库前要清掉。"""

import unittest

from services.text_hygiene import strip_internal_ids


class StripInternalIdsTests(unittest.TestCase):
    def test_full_width_parens(self) -> None:
        raw = "用现有 Excel 台账做静态看板原型（8453cd9620b6438c9ce21df14d497926）"
        self.assertEqual(strip_internal_ids(raw), "用现有 Excel 台账做静态看板原型")

    def test_half_width_parens(self) -> None:
        raw = "先做原型 (8453cd9620b6438c9ce21df14d497926) 再看数据"
        self.assertEqual(strip_internal_ids(raw), "先做原型再看数据")

    def test_bare_id(self) -> None:
        self.assertEqual(strip_internal_ids("参考 8453cd9620b6438c9ce21df14d497926 这条"), "参考 这条")

    def test_keeps_normal_text(self) -> None:
        raw = "2024 年第 3 季度，4 家门店，对账时长压到 2 小时以内。"
        self.assertEqual(strip_internal_ids(raw), raw)

    def test_keeps_url(self) -> None:
        raw = "见 https://example.com/a/8453cd9620b6438c9ce21df14d497926/b"
        self.assertEqual(strip_internal_ids(raw), raw)

    def test_empty(self) -> None:
        self.assertEqual(strip_internal_ids(""), "")
        self.assertEqual(strip_internal_ids(None), None)


if __name__ == "__main__":
    unittest.main()
