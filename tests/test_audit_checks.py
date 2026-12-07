import unittest
from datetime import date

from appeal_engine.audit_checks import (
    check_installment_amount_consistency,
    check_rpt_03_attachment_manifest,
    check_rpt_09_date_format_uniform,
    check_rpt_10_phone_masking,
    check_tariff_online_window,
)


class TestDeterministicAuditChecks(unittest.TestCase):
    def test_rpt_10_phone_masking(self) -> None:
        self.assertEqual(check_rpt_10_phone_masking("用户号码138****5678办理了5G套餐").result, "PASS")
        self.assertEqual(check_rpt_10_phone_masking("用户号码13812345678办理了5G套餐").result, "FAIL")

    def test_rpt_09_date_format_uniform(self) -> None:
        self.assertEqual(check_rpt_09_date_format_uniform("办理于2025-08-15，回访于2025-08-20").result, "PASS")
        self.assertEqual(check_rpt_09_date_format_uniform("办理于2025-08-15，回访于2025年8月20日").result, "FAIL")

    def test_rpt_03_attachment_manifest(self) -> None:
        self.assertEqual(check_rpt_03_attachment_manifest([1, 2, 3], [1, 2, 3]).result, "PASS")
        self.assertEqual(check_rpt_03_attachment_manifest([1, 2, 3], [1, 2]).result, "FAIL")
        self.assertEqual(check_rpt_03_attachment_manifest([1, 1, 2], [1, 2]).result, "FAIL")

    def test_tariff_online_window(self) -> None:
        self.assertEqual(
            check_tariff_online_window("LOGIC-02", date(2025, 5, 1), date(2025, 5, 1), date(2025, 12, 31)).result,
            "PASS",
        )
        self.assertEqual(
            check_tariff_online_window("LOGIC-02", date(2025, 4, 30), date(2025, 5, 1), date(2025, 12, 31)).result,
            "FAIL",
        )
        self.assertEqual(
            check_tariff_online_window("LOGIC-02", date(2025, 5, 1), None, None).result,
            "NOT_CHECKED",
        )

    def test_installment_amount_consistency(self) -> None:
        self.assertEqual(check_installment_amount_consistency(1032.0, 43.0, 24).result, "PASS")
        self.assertEqual(check_installment_amount_consistency(1032.0, 42.07, 24).result, "FAIL")


if __name__ == "__main__":
    unittest.main()
