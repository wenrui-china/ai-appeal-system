import unittest
from datetime import date

from appeal_engine.time_thresholds import (
    check_monthly_coverage,
    evaluate_clause_time_threshold,
    is_over_six_months_since_handle,
    is_over_two_years_since_deactivation,
    is_within_agreement_retention,
    recent_natural_months,
)


class TestTimeThresholds(unittest.TestCase):
    def test_effective_from_threshold(self) -> None:
        th = {"has_threshold": True, "mode": "EFFECTIVE_FROM", "effective_from": "2025-07-01"}
        ok_before, _ = evaluate_clause_time_threshold(th, date(2025, 6, 30))
        ok_on, _ = evaluate_clause_time_threshold(th, date(2025, 7, 1))
        ok_missing, _ = evaluate_clause_time_threshold(th, None)
        self.assertFalse(ok_before)
        self.assertTrue(ok_on)
        self.assertTrue(ok_missing)  # 缺少锚点禁止静默跳过

    def test_effective_before_threshold(self) -> None:
        th = {"has_threshold": True, "mode": "EFFECTIVE_BEFORE", "cutoff_date": "2025-03-01"}
        self.assertTrue(evaluate_clause_time_threshold(th, date(2025, 2, 28))[0])
        self.assertFalse(evaluate_clause_time_threshold(th, date(2025, 3, 1))[0])

    def test_recent_natural_months_and_policy_7_coverage(self) -> None:
        # 2026-02 申诉，近 6 个月提醒短信含当月 = 2025-09 ~ 2026-02
        sms_months = recent_natural_months(date(2026, 2, 15), 6, include_anchor_month=True)
        self.assertEqual(sms_months, ["2025-09", "2025-10", "2025-11", "2025-12", "2026-01", "2026-02"])
        missing = check_monthly_coverage(sms_months, {"2026-01", "2026-02"})
        self.assertEqual(missing, ["2025-09", "2025-10", "2025-11", "2025-12"])

        # 近 5 个月账单（不含当月未出账）
        bill_months = recent_natural_months(date(2026, 2, 15), 5, include_anchor_month=False)
        self.assertEqual(bill_months, ["2025-09", "2025-10", "2025-11", "2025-12", "2026-01"])

    def test_retention_and_exemption_windows(self) -> None:
        self.assertTrue(is_within_agreement_retention(date(2025, 6, 30), date(2025, 11, 30)))
        self.assertFalse(is_within_agreement_retention(date(2025, 6, 30), date(2025, 12, 1)))
        self.assertFalse(is_over_six_months_since_handle(date(2025, 1, 15), date(2025, 7, 15)))
        self.assertTrue(is_over_six_months_since_handle(date(2025, 1, 15), date(2025, 7, 16)))
        self.assertTrue(is_over_two_years_since_deactivation(date(2023, 1, 1), date(2025, 1, 2)))


if __name__ == "__main__":
    unittest.main()
