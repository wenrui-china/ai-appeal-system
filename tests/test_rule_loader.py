import json
import tempfile
import unittest
from pathlib import Path

from appeal_engine.rule_loader import RulePackageIntegrityError, load_rule_package

ROOT = Path(__file__).resolve().parent.parent
SD_PKG_PATH = ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json"


class TestRuleLoader(unittest.TestCase):
    def test_load_compiled_sd_package_and_dual_pk(self) -> None:
        pkg = load_rule_package(SD_PKG_PATH)
        self.assertEqual(pkg.province_code, "SD")
        self.assertEqual(len(pkg.clauses_by_code), 139)
        self.assertEqual(len(pkg.audit_rules_by_id), 200)
        self.assertEqual(len(pkg.policies_by_no), 41)

        # 验证编号29 双主键拆分 (4-4-6 vs 4-4-7)
        c_29a = pkg.get_clause_by_dual_pk(29, "A")
        c_29b = pkg.get_clause_by_dual_pk(29, "B")
        self.assertEqual(c_29a["clause_code"], "4-4-6")
        self.assertEqual(c_29b["clause_code"], "4-4-7")
        self.assertTrue(c_29a["is_burden_reversed"])
        self.assertFalse(pkg.get_clause("4-4-1")["is_burden_reversed"])

    def test_tampered_checksum_raises(self) -> None:
        raw = json.loads(SD_PKG_PATH.read_text(encoding="utf-8"))
        raw["version"] = "v9.9.9-tampered"
        with tempfile.TemporaryDirectory() as td:
            bad_path = Path(td) / "tampered.json"
            bad_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(RulePackageIntegrityError):
                load_rule_package(bad_path, verify_checksum=True)


if __name__ == "__main__":
    unittest.main()
