import unittest
from pathlib import Path

from appeal_engine.eval.runner import run_golden_set_eval
from appeal_engine.rule_loader import load_rule_package

ROOT = Path(__file__).resolve().parent.parent


class TestGoldenSetEval(unittest.TestCase):
    def test_sd_golden_set_gate_passes(self) -> None:
        pkg = load_rule_package(ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json")
        summary = run_golden_set_eval(pkg, ROOT / "eval/golden_set_sd_v1.json")
        self.assertTrue(summary.gate_passed, f"Eval gate blocked: {summary.gate_failure_reasons}")
        self.assertEqual(summary.total_cases, 18)
        self.assertEqual(summary.sa_recall, 1.0)
        self.assertEqual(summary.liable_fpr, 0.0)
        self.assertEqual(summary.regression_pass_rate, 1.0)
        self.assertEqual(summary.contract_violations, 0)


if __name__ == "__main__":
    unittest.main()
