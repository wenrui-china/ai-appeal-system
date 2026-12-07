import unittest
from datetime import date
from pathlib import Path

from appeal_engine.api.schemas import SSEEvent, format_sse_event, serialize_liability_report
from appeal_engine.evaluator import DeterministicLiabilityEvaluator
from appeal_engine.models import (
    AppealCaseContext,
    AuditMode,
    EvidenceArtifact,
    EvidenceStatus,
    LiabilityAssessment,
    LiabilityReport,
    ObserveItem,
    ReportBucket,
    TypographyConclusion,
    Verdict,
)
from appeal_engine.report_validator import validate_liability_report
from appeal_engine.rule_loader import load_rule_package

ROOT = Path(__file__).resolve().parent.parent
SD_PKG = load_rule_package(ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json")


class TestEvaluatorAndReportValidator(unittest.TestCase):
    def test_end_to_end_pipeline_downgrade_and_reinspection(self) -> None:
        evaluator = DeterministicLiabilityEvaluator(SD_PKG)
        # 构造真实典型场景：2025-08-15 办理业务，缺少告知短信(2-3-1有责)，协议已提交但未突出明示(4-2-1应受口径39降级)，
        # 金融专席照片初识缺一项要素(触发定向复核)，同时附带一个观察池非召回弱线索
        case = AppealCaseContext(
            case_id="CASE_SD_TEST_001",
            business_handle_date=date(2025, 8, 15),
            appeal_submitted_date=date(2025, 9, 10),
            artifacts=[
                EvidenceArtifact(
                    "art_agr", 1, "电子服务协议", EvidenceStatus.RECOGNIZED, ["ATT-AGR"],
                    typography=TypographyConclusion.NOT_PROMINENT,
                    has_typography_section=True,
                    extracted_elements={"agreement_name": "5G合约", "signed_time": "2025-08-15", "validity_period": "24个月"},
                ),
                EvidenceArtifact(
                    "art_fin", 2, "金融业务专席照片", EvidenceStatus.RECOGNIZED, ["ATT-FIN-SCENE"],
                    extracted_elements={"notice_display": "可见告知书"},  # 缺 finance_desk_sign 与 channel_commitment
                ),
            ],
        )
        observe_in = [
            ObserveItem("首次回访未接通即结案", "联系记录仅外呼1次", "未进入召回集，按口径10暂非抓手"),
            ObserveItem("被误放入观察池的2-3-1", "弱线索", "应被自动过滤", linked_clause_code="2-3-1"),
        ]

        report = evaluator.evaluate(case, extra_recalled={"4-4-9": ["CHA:A-11"]}, observe_items=observe_in)
        liable_codes = {a.clause_code for a in report.liable_list}
        risk_codes = {a.clause_code for a in report.risk_list}

        # 2-3-1 无告知短信 -> 成立；2-3-2 无平台截图 -> 风险待核
        self.assertIn("2-3-1", liable_codes)
        self.assertIn("2-3-2", risk_codes)
        # 4-2-1 因同案已有 2-3-1 实质有责，受口径39降级，绝不出现在有责列表
        self.assertNotIn("4-2-1", liable_codes)
        # 4-4-9 初识缺子要素 -> 触发定向复核指令 (loop 1)
        self.assertTrue(any(d.clause_code == "4-4-9" and d.loop_index == 1 for d in report.reinspection_directives))
        # 观察池应自动剔除已召回的 2-3-1，保留 1 条合法观察项
        self.assertEqual(len(report.observe_pool), 1)
        # 序列化与 SSE 契约工作正常
        serialized = serialize_liability_report(report)
        self.assertEqual(serialized["counts"]["liable"], len(report.liable_list))
        sse = format_sse_event(SSEEvent("completed", {"case_id": case.case_id}))
        self.assertTrue(sse.startswith("event: completed\ndata: "))

    def test_validator_rejects_contract_violations(self) -> None:
        bad_report = LiabilityReport(
            case_id="BAD_1",
            rev_no=1,
            rule_package_version=SD_PKG.version,
            audit_mode=AuditMode.MIIT_EXTERNAL,
            liable_list=[
                LiabilityAssessment("规则12", "非法把规则N当条款", ["CH0"], Verdict.LIABLE, ReportBucket.LIABLE_LIST, "t"),
                LiabilityAssessment("2-3-1", "未发告知短信", ["CH0"], Verdict.LIABLE, ReportBucket.LIABLE_LIST, "t"),
                LiabilityAssessment("4-2-1", "未突出明示", ["CHB"], Verdict.LIABLE, ReportBucket.LIABLE_LIST, "t"),
            ],
            observe_pool=[
                ObserveItem("违规进观察池", "线索", "原因", linked_clause_code="2-3-1"),
            ],
            overall_summary_line="**整体责任倾向：高风险｜正式有责 99 条｜风险待核 0 条｜观察 0 条**",
        )
        res = validate_liability_report(bad_report, SD_PKG, recalled_clause_codes={"2-3-1", "4-2-1"})
        self.assertFalse(res.valid)
        joined = "\n".join(res.violations)
        self.assertIn("汇总行计数", joined)
        self.assertIn("口径18违规", joined)
        self.assertIn("口径33违规", joined)
        self.assertIn("口径39违规", joined)


if __name__ == "__main__":
    unittest.main()
