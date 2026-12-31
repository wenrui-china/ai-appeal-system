"""按「省份 + 办理日期 + 方案编码」回溯的历史资费公示库适配器与通道 0 精准边界测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from appeal_engine.adapters.tariff_catalog import (  # noqa: E402
    HistoricalTariffCatalog,
    TariffCatalogRecord,
    extract_business_tariff_items,
)
from appeal_engine.evaluator import DeterministicLiabilityEvaluator  # noqa: E402
from appeal_engine.intake.attachment_auditor import audit_uploaded_case  # noqa: E402
from appeal_engine.intake.document_parser import ParsedReportDocument  # noqa: E402
from appeal_engine.models import (  # noqa: E402
    AppealCaseContext,
    EvidenceArtifact,
    EvidenceStatus,
    ExternalVerifyStatus,
)
from appeal_engine.rule_loader import load_rule_package  # noqa: E402


class TestHistoricalTariffCatalogAndChannel0Precision(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = HistoricalTariffCatalog(
            [
                # 同一方案编码的两个历史版本：旧版 2024 年 59 元，新版 2026 年涨价为 79 元
                TariffCatalogRecord(
                    province_code="SD",
                    scheme_code="SD2024001",
                    tariff_name="5G畅享套餐59元档",
                    online_date=date(2024, 1, 1),
                    offline_date=date(2025, 12, 31),
                    monthly_fee=59.0,
                    contract_months=24,
                    version_tag="2024-v1",
                    source_ref="山东网厅资费公示2024Q1",
                ),
                TariffCatalogRecord(
                    province_code="SD",
                    scheme_code="SD2024001",
                    tariff_name="5G畅享套餐59元档",
                    online_date=date(2026, 1, 1),
                    offline_date=None,
                    monthly_fee=79.0,
                    contract_months=24,
                    version_tag="2026-v2",
                    source_ref="山东网厅资费公示2026Q1",
                ),
                # 江西案例：用于验证编号错写、早于上线日、跨省隔离
                TariffCatalogRecord(
                    province_code="JX",
                    scheme_code="25JX203351",
                    tariff_name="【省】承诺消费75元享10GB流量和100分钟回馈-36个月",
                    online_date=date(2025, 11, 25),
                    offline_date=None,
                    monthly_fee=75.0,
                    contract_months=36,
                    version_tag="2025-11",
                    source_ref="江西资费公示库",
                ),
                TariffCatalogRecord(
                    province_code="SD",
                    scheme_code="SD20250901",
                    tariff_name="全家享宽带智家包",
                    online_date=date(2025, 9, 1),
                    offline_date=None,
                    monthly_fee=20.0,
                    version_tag="2025-09",
                ),
            ]
        )

    def test_historical_version_matched_by_handle_date_not_current_version(self) -> None:
        # 2024-06-15 办理 59 元 -> 应命中 2024-v1（59 元）且通过，绝不能拿 2026-v2（79 元）误判！
        res_old = self.catalog.verify_single_item(
            province_code="SD",
            handle_date=date(2024, 6, 15),
            scheme_code="SD2024001",
            tariff_name="5G畅享套餐59元档",
            monthly_fee=59.0,
        )
        self.assertEqual(res_old.status, "MATCH")
        assert res_old.matched_record is not None
        self.assertEqual(res_old.matched_record.version_tag, "2024-v1")

        # 2026-02-01 办理却报 59 元 -> 命中 2026-v2（79 元），触发 FEE_MISMATCH
        res_new = self.catalog.verify_single_item(
            province_code="SD",
            handle_date=date(2026, 2, 1),
            scheme_code="SD2024001",
            tariff_name="5G畅享套餐59元档",
            monthly_fee=59.0,
        )
        self.assertEqual(res_new.status, "FEE_MISMATCH")
        self.assertEqual(res_new.external_verify_status, ExternalVerifyStatus.HIT_MISMATCH)

    def test_code_name_bidirectional_mismatch_and_early_handle_window(self) -> None:
        # 方案编号错写 25JX2003351 vs 名称查得 25JX203351
        res_mismatch = self.catalog.verify_single_item(
            province_code="JX",
            handle_date=date(2025, 12, 1),
            scheme_code="25JX2003351",
            tariff_name="【省】承诺消费75元享10GB流量和100分钟回馈-36个月",
        )
        self.assertEqual(res_mismatch.status, "CODE_NAME_MISMATCH")
        self.assertIn("25JX203351", res_mismatch.detail)

        # 办理日期 2025-08-26 早于上线日 2025-11-25
        res_early = self.catalog.verify_single_item(
            province_code="JX",
            handle_date=date(2025, 8, 26),
            scheme_code="25JX203351",
            tariff_name="【省】承诺消费75元享10GB流量和100分钟回馈-36个月",
        )
        self.assertEqual(res_early.status, "TIME_WINDOW_VIOLATION")
        self.assertIn("早于", res_early.detail)

    def test_province_isolation_and_unavailable_vs_not_found(self) -> None:
        # GZ 省未接入数据 -> 必须返回 CATALOG_UNAVAILABLE（ADAPTER_UNAVAILABLE），严禁误判 NOT_FOUND
        res_gz = self.catalog.verify_single_item(
            province_code="GZ",
            handle_date=date(2025, 12, 1),
            scheme_code="SD2024001",
        )
        self.assertEqual(res_gz.status, "CATALOG_UNAVAILABLE")
        self.assertEqual(res_gz.external_verify_status, ExternalVerifyStatus.ADAPTER_UNAVAILABLE)

        # SD 省已接入但查江西编码 25JX203351 -> 跨省隔离，在 SD 省为 NOT_FOUND
        res_cross = self.catalog.verify_single_item(
            province_code="SD",
            handle_date=date(2025, 12, 1),
            scheme_code="25JX203351",
        )
        self.assertEqual(res_cross.status, "NOT_FOUND")
        self.assertEqual(res_cross.external_verify_status, ExternalVerifyStatus.NOT_FOUND)

    def test_multi_business_items_and_json_snapshot_and_auditor_integration(self) -> None:
        # 单单多业务逐项核对：第 1 项通过，第 2 项未找到公示
        items = [
            {"scheme_code": "SD2024001", "tariff_name": "5G畅享套餐59元档", "monthly_fee": 59.0},
            {"scheme_code": "SD_UNKNOWN_999", "tariff_name": "第二条宽带组网包"},
        ]
        ext, item_results = self.catalog.build_external_verify_result("SD", date(2025, 10, 10), items)
        self.assertEqual(len(item_results), 2)
        self.assertEqual(item_results[0].status, "MATCH")
        self.assertEqual(item_results[1].status, "NOT_FOUND")
        self.assertEqual(ext.status, ExternalVerifyStatus.NOT_FOUND)

        # 验证从文本抽取多业务 + JSON 快照加载 + 接入 audit_uploaded_case 自动触发 D 区异常与 2-3-3 判责
        extracted = extract_business_tariff_items(
            "用户于2025年8月1日办理“全家享宽带智家包”（方案编号：SD20250901）。"
        )
        self.assertEqual(extracted[0]["scheme_code"], "SD20250901")

        with tempfile.TemporaryDirectory() as td:
            snap = Path(td) / "tariff.json"
            snap.write_text(
                json.dumps({"records": [r.to_dict() for r in self.catalog._records]}, ensure_ascii=False),
                encoding="utf-8",
            )
            reloaded = HistoricalTariffCatalog.from_json_file(snap)
            pkg = load_rule_package(ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json")
            report = ParsedReportDocument(
                filename="test_tariff.docx",
                title="资费测试报告",
                full_text="一、用户申诉原文\n用户于2025年8月1日办理“全家享宽带智家包”（方案编号：SD20250901）。",
                paragraphs=["一、用户申诉原文", "用户于2025年8月1日办理“全家享宽带智家包”（方案编号：SD20250901）。"],
                appeal_body="用户于2025年8月1日办理“全家享宽带智家包”（方案编号：SD20250901）。",
                parse_engine="test",
                declared_indices=[],
                declared_names={},
                inferred_handle_date="2025-08-01",
                inferred_appeal_date="2025-10-01",
            )
            audit_res = audit_uploaded_case(
                pkg=pkg,
                case_id="TAR-CASE-01",
                report=report,
                processed_attachments=[],
                business_handle_date="2025-08-01",
                appeal_submitted_date="2025-10-01",
                tariff_catalog=reloaded,
            )
            self.assertEqual(len(audit_res["tariff_verifications"]), 1)
            self.assertEqual(audit_res["tariff_verifications"][0]["status"], "TIME_WINDOW_VIOLATION")
            d_rules = {d["rule_id"]: d["status"] for d in audit_res["cross_logic_audits"]}
            self.assertEqual(d_rules.get("TAR-TIME-WINDOW"), "FAIL")
            liable_codes = {x["clause_code"] for x in audit_res["liability_report"]["liable_list"]}
            self.assertIn("2-3-3", liable_codes)

    def test_channel_0_still_triggers_2_2_3_on_phone_deduction_and_4_1_2_on_non_written(self) -> None:
        pkg = load_rule_package(ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json")
        evaluator = DeterministicLiabilityEvaluator(pkg)
        case = AppealCaseContext(
            case_id="CH0-BOUNDARY-CHECK",
            business_handle_date=date(2025, 8, 1),
            appeal_submitted_date=date(2025, 9, 1),
            dispute_type_tags={"PHONE_DEDUCTION", "NON_WRITTEN_AGREEMENT"},
            artifacts=[
                EvidenceArtifact("a1", 1, "投诉工单记录", EvidenceStatus.RECOGNIZED, ["ATT-CON"], "用户反映莫名产生额外扣费且未提供任何办理凭证"),
            ],
        )
        rep = evaluator.evaluate(case)
        liable_codes = {a.clause_code for a in rep.liable_list}
        self.assertIn("2-2-3", liable_codes)
        self.assertIn("4-1-2", liable_codes)


if __name__ == "__main__":
    unittest.main()
