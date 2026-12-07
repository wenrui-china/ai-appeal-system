import unittest
from datetime import date

from appeal_engine.models import (
    AppealCaseContext,
    DisputeGranularity,
    EnterpriseReplyType,
    EvidenceArtifact,
    EvidenceStatus,
    ExternalVerifyResult,
    ExternalVerifyStatus,
    ReportBucket,
    SignatureState,
    TypographyConclusion,
    Verdict,
)
from appeal_engine.policy_guardrails import (
    check_exemptions,
    evaluate_billing_dispute_matrix,
    evaluate_clause_2_3_2,
    evaluate_clause_4_2_1,
    evaluate_policy_40_four_step,
    evaluate_signature_state,
)


class TestPolicyGuardrails(unittest.TestCase):
    """口径 13 / 29 / 31 / 33 / 34 / 37 / 39 / 40 / 41 专项防回归测试集。"""

    def test_policy_40_four_step_all_branches(self) -> None:
        # Step 1: 报告声明但归档 NOT_EXIST -> 举证不能 -> LIABLE
        case1 = AppealCaseContext(
            case_id="C1",
            artifacts=[
                EvidenceArtifact("a1", 1, "办理成功短信", EvidenceStatus.NOT_EXIST, ["ATT-SMS-OK"]),
            ],
        )
        out1 = evaluate_policy_40_four_step("2-3-1", {"ATT-SMS-OK"}, ["办理成功"], ["business_name"], case1)
        self.assertEqual(out1.verdict, Verdict.LIABLE)
        self.assertIn("POLICY-40-STEP1", out1.policies_applied)

        # Step 2: 命中类型但识别失败 -> 事实不清 -> RISK_PENDING
        case2 = AppealCaseContext(
            case_id="C2",
            artifacts=[
                EvidenceArtifact("a1", 1, "办理成功短信", EvidenceStatus.RECOG_FAILED, ["ATT-SMS-OK"]),
            ],
        )
        out2 = evaluate_policy_40_four_step("2-3-1", {"ATT-SMS-OK"}, ["办理成功"], ["business_name"], case2)
        self.assertEqual(out2.verdict, Verdict.RISK_PENDING)
        self.assertIn("POLICY-40-STEP2", out2.policies_applied)

        # Step 3: 类型标错为其他，但全文出现告知短信内容 -> 事实不清 -> RISK_PENDING + 标注附件号
        case3 = AppealCaseContext(
            case_id="C3",
            artifacts=[
                EvidenceArtifact(
                    "a4", 4, "其他补充截图", EvidenceStatus.RECOGNIZED, ["ATT-ALL"],
                    full_verbatim_text="【中国移动】您已办理成功5G畅享套餐，资费129元/月",
                ),
            ],
        )
        out3 = evaluate_policy_40_four_step("2-3-1", {"ATT-SMS-OK"}, ["办理成功", "退订"], ["business_name"], case3)
        self.assertEqual(out3.verdict, Verdict.RISK_PENDING)
        self.assertIn("附件4", out3.current_gap)
        self.assertIn("POLICY-40-STEP3", out3.policies_applied)

        # Step 4: 全案类型与内容均无 -> 举证不能 -> LIABLE
        case4 = AppealCaseContext(
            case_id="C4",
            artifacts=[
                EvidenceArtifact("a1", 1, "月度账单", EvidenceStatus.RECOGNIZED, ["ATT-BILL"], full_verbatim_text="2025年8月话费合计129元"),
            ],
        )
        out4 = evaluate_policy_40_four_step("2-3-1", {"ATT-SMS-OK"}, ["办理成功"], ["business_name"], case4)
        self.assertEqual(out4.verdict, Verdict.LIABLE)
        self.assertIn("POLICY-40-STEP4", out4.policies_applied)

    def test_policy_29_narrow_burden_reversal_4_4_9_vs_4_4_1(self) -> None:
        empty_case = AppealCaseContext(case_id="C-FIN", artifacts=[])
        # 4-4-9 属倒置4条 -> 未提供直接 LIABLE
        out_449 = evaluate_policy_40_four_step(
            "4-4-9", {"ATT-FIN-SCENE"}, ["金融业务专席"], ["finance_desk_sign"], empty_case, is_burden_reversed=True
        )
        self.assertEqual(out_449.verdict, Verdict.LIABLE)

        # 4-4-1 属一般对照条款 -> 材料未见只能 RISK_PENDING
        out_441 = evaluate_policy_40_four_step(
            "4-4-1", {"ATT-FIN-SCENE"}, ["集团审批"], ["approval_record"], empty_case, is_burden_reversed=False
        )
        self.assertEqual(out_441.verdict, Verdict.RISK_PENDING)
        self.assertIn("POLICY-29-GENERAL", out_441.policies_applied)

    def test_policy_31_33_clause_2_3_2_three_branches(self) -> None:
        # 分支1A: 未查 -> RISK_PENDING + 外部查询路径
        c_none = AppealCaseContext(case_id="C232-1")
        out1 = evaluate_clause_2_3_2(c_none)
        self.assertEqual(out1.verdict, Verdict.RISK_PENDING)
        self.assertIn("综合管理平台", out1.external_query_path)

        # 分支1B: 提交快速投诉管理平台 ≠ 综合管理平台 -> RISK_PENDING (口径31)
        c_wrong_plat = AppealCaseContext(
            case_id="C232-2",
            external_verifications={
                "SMS_COMPREHENSIVE_PLATFORM": ExternalVerifyResult(
                    "SMS_COMPREHENSIVE_PLATFORM", ExternalVerifyStatus.HIT_MATCH, platform_name="快速投诉管理平台"
                )
            },
        )
        out2 = evaluate_clause_2_3_2(c_wrong_plat)
        self.assertEqual(out2.verdict, Verdict.RISK_PENDING)

        # 分支2: 综合管理平台已查无记录 -> LIABLE
        c_not_found = AppealCaseContext(
            case_id="C232-3",
            external_verifications={
                "SMS_COMPREHENSIVE_PLATFORM": ExternalVerifyResult(
                    "SMS_COMPREHENSIVE_PLATFORM", ExternalVerifyStatus.NOT_FOUND, platform_name="综合管理平台"
                )
            },
        )
        self.assertEqual(evaluate_clause_2_3_2(c_not_found).verdict, Verdict.LIABLE)

        # 分支3: 综合管理平台查得一致 -> NOT_LIABLE
        c_match = AppealCaseContext(
            case_id="C232-4",
            external_verifications={
                "SMS_COMPREHENSIVE_PLATFORM": ExternalVerifyResult(
                    "SMS_COMPREHENSIVE_PLATFORM", ExternalVerifyStatus.HIT_MATCH, platform_name="综合管理平台"
                )
            },
        )
        self.assertEqual(evaluate_clause_2_3_2(c_match).verdict, Verdict.NOT_LIABLE)

    def test_policy_39_41_clause_4_2_1_three_tiers_and_downgrade(self) -> None:
        # 缺失排版强调节 -> 严禁推定未突出明示 -> RISK_PENDING
        no_sec = EvidenceArtifact("a1", 1, "协议", EvidenceStatus.RECOGNIZED, ["ATT-AGR"], has_typography_section=False)
        self.assertEqual(evaluate_clause_4_2_1([no_sec], has_substantive_liable=False).verdict, Verdict.RISK_PENDING)

        # 第①档: 已突出明示 -> NOT_LIABLE
        prom = EvidenceArtifact(
            "a1", 1, "协议", EvidenceStatus.RECOGNIZED, ["ATT-AGR"],
            typography=TypographyConclusion.PROMINENT, has_typography_section=True,
        )
        self.assertEqual(evaluate_clause_4_2_1([prom], has_substantive_liable=False).verdict, Verdict.NOT_LIABLE)

        # 第②档: 未突出明示 + 同案有实质有责条款 -> 口径39降级为 NOT_LIABLE
        not_prom = EvidenceArtifact(
            "a1", 1, "协议", EvidenceStatus.RECOGNIZED, ["ATT-AGR"],
            typography=TypographyConclusion.NOT_PROMINENT, has_typography_section=True,
        )
        out_down = evaluate_clause_4_2_1([not_prom], has_substantive_liable=True)
        self.assertEqual(out_down.verdict, Verdict.NOT_LIABLE)
        self.assertEqual(out_down.bucket, ReportBucket.PROCESS_LOG)
        self.assertIn("POLICY-39-DOWNGRADE", out_down.policies_applied)

        # 第②档: 未突出明示 + 同案无实质有责条款 -> LIABLE
        out_liable = evaluate_clause_4_2_1([not_prom], has_substantive_liable=False)
        self.assertEqual(out_liable.verdict, Verdict.LIABLE)

        # 第③档: 无法判断 -> RISK_PENDING
        indet = EvidenceArtifact(
            "a1", 1, "协议", EvidenceStatus.RECOGNIZED, ["ATT-AGR"],
            typography=TypographyConclusion.INDETERMINABLE, has_typography_section=True,
        )
        self.assertEqual(evaluate_clause_4_2_1([indet], has_substantive_liable=False).verdict, Verdict.RISK_PENDING)

    def test_policy_34_signature_six_states(self) -> None:
        art = EvidenceArtifact(
            "a2", 2, "告知书", EvidenceStatus.RECOGNIZED, ["ATT-AGR"],
            signature_state=SignatureState.MASKED,
        )
        out = evaluate_signature_state("4-4-6", art)
        self.assertIsNotNone(out)
        self.assertEqual(out.verdict, Verdict.RISK_PENDING)
        self.assertIn("签名身份不可核验", out.current_gap)

    def test_policy_37_billing_dispute_matrix(self) -> None:
        c1 = AppealCaseContext(
            case_id="B1",
            dispute_granularity=DisputeGranularity.SPECIFIC_MONTH,
            enterprise_reply_type=EnterpriseReplyType.FULL_DENIAL,
        )
        self.assertTrue(evaluate_billing_dispute_matrix(c1)[0])

        c2 = AppealCaseContext(
            case_id="B2",
            dispute_granularity=DisputeGranularity.SPECIFIC_MONTH,
            enterprise_reply_type=EnterpriseReplyType.EVIDENCE_PROVIDED,
        )
        self.assertFalse(evaluate_billing_dispute_matrix(c2)[0])

    def test_policy_13_exemption_boundaries_and_self_defect_invalidation(self) -> None:
        # 超半年未提短信：豁免 2-3-1，但绝不豁免 4-1-1 与 3-5-1
        c_old = AppealCaseContext(
            case_id="EX1",
            business_handle_date=date(2024, 1, 1),
            appeal_submitted_date=date(2025, 8, 1),
            artifacts=[],
        )
        self.assertTrue(check_exemptions("2-3-1", c_old)[0])
        self.assertFalse(check_exemptions("4-1-1", c_old)[0])
        self.assertFalse(check_exemptions("3-5-1", c_old)[0])

        # 超半年但企业自提告知短信且有瑕疵 -> 豁免失效
        c_defect = AppealCaseContext(
            case_id="EX2",
            business_handle_date=date(2024, 1, 1),
            appeal_submitted_date=date(2025, 8, 1),
            artifacts=[
                EvidenceArtifact("a1", 1, "告知短信", EvidenceStatus.RECOGNIZED, ["ATT-SMS-OK"], has_defect=True),
            ],
        )
        self.assertFalse(check_exemptions("2-3-1", c_defect)[0])


if __name__ == "__main__":
    unittest.main()
