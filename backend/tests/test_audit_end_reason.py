"""结束原因必须反映真实进度：不足 3 题不能记成「正常结束」。"""

import unittest

from domain.contracts import AUDIT_MIN_ANSWERED_FOR_REPORT, EndReason
from services.control_intents import end_reason_for_question_count


class AuditEndReasonTests(unittest.TestCase):
    def test_below_threshold_is_user_ended(self) -> None:
        for count in (0, 1, 2):
            self.assertEqual(
                end_reason_for_question_count(count), EndReason.user_ended, msg=f"count={count}"
            )

    def test_at_threshold_is_completed(self) -> None:
        self.assertEqual(
            end_reason_for_question_count(AUDIT_MIN_ANSWERED_FOR_REPORT), EndReason.completed
        )
        self.assertEqual(end_reason_for_question_count(6), EndReason.completed)

    def test_none_is_user_ended(self) -> None:
        self.assertEqual(end_reason_for_question_count(None), EndReason.user_ended)


if __name__ == "__main__":
    unittest.main()
