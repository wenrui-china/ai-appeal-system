"""确定性模拟判责核心编排器（通道0必查 + 时间门 + 豁免 + 口径护栏 + 定向复核 + 五态收口校验）。"""

from __future__ import annotations

from dataclasses import dataclass

from .models import (
    AppealCaseContext,
    EvidenceStatus,
    LiabilityAssessment,
    LiabilityReport,
    ObserveItem,
    ReportBucket,
    TargetedReinspectionDirective,
    Verdict,
)
from .policy_guardrails import (
    BURDEN_REVERSED_CLAUSES,
    check_exemptions,
    evaluate_clause_2_3_2,
    evaluate_clause_4_2_1,
    evaluate_policy_40_four_step,
    evaluate_signature_state,
)
from .report_validator import format_overall_summary_line, validate_liability_report
from .rule_loader import CompiledRulePackage
from .time_thresholds import evaluate_clause_time_threshold


@dataclass(frozen=True)
class ClauseEvidenceSpec:
    target_content_types: frozenset[str]
    keywords: tuple[str, ...]
    required_elements: tuple[str, ...]


# 核心高频条款的默认凭证映射规范（可被省分规则包扩展）
DEFAULT_CLAUSE_SPECS: dict[str, ClauseEvidenceSpec] = {
    "2-3-1": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-SMS-OK"}),
        keywords=("办理成功", "退订", "资费", "生效"),
        required_elements=(
            "enterprise_name",
            "business_name",
            "tariff_standard",
            "handle_time",
            "channel",
            "effective_expire_time",
            "unsubscribe_method",
        ),
    ),
    "4-1-1": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-AGR"}),
        keywords=("服务协议", "合同", "甲方", "乙方", "合约期"),
        required_elements=("agreement_name", "signed_time", "validity_period"),
    ),
    "4-1-2": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-CRM", "ATT-VER", "ATT-SMS-CONFIRM", "ATT-REC"}),
        keywords=("验证码", "业务受理", "确认办理", "上行回复"),
        required_elements=("confirm_evidence_fulltext",),
    ),
    "2-2-2": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-CRM", "ATT-VER", "ATT-SMS-CONFIRM", "ATT-REC"}),
        keywords=("确认", "签字", "验证码", "同意办理"),
        required_elements=("user_confirm_voucher",),
    ),
    "2-2-3": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-CRM", "ATT-VER", "ATT-SMS-CONFIRM", "ATT-REC"}),
        keywords=("确认", "开通", "代扣费", "验证码"),
        required_elements=("user_confirm_voucher",),
    ),
    "4-4-9": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-FIN-SCENE"}),
        keywords=("金融业务专席", "信用购专席", "告知书"),
        required_elements=("finance_desk_sign", "notice_display", "channel_commitment"),
    ),
    "4-4-1": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-FIN-SCENE", "ATT-CRM", "ATT-AGR"}),
        keywords=("省公司审批", "集团审批", "金融合作审批"),
        required_elements=("approval_record",),
    ),
    "3-5-1": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-BILL"}),
        keywords=("月度账单", "消费合计", "月费", "话费账单"),
        required_elements=("bill_month", "phone_number", "total_amount"),
    ),
    "3-4-2": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-SMS-TR"}),
        keywords=("接近限量", "已使用流量", "套餐限量", "流量提醒"),
        required_elements=("used_traffic", "quota_limit"),
    ),
    "2-4-2": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-AGR", "ATT-VER", "ATT-SMS-CONFIRM", "ATT-REC"}),
        keywords=("变更套餐", "确认", "验证码", "签字"),
        required_elements=("user_confirm_voucher",),
    ),
    "4-3-3": ClauseEvidenceSpec(
        target_content_types=frozenset({"ATT-CON"}),
        keywords=("申诉原文", "核查情况", "联系记录", "已回应"),
        required_elements=("all_demands_addressed",),
    ),
}


class DeterministicLiabilityEvaluator:
    """
    确定性模拟判责引擎：
      Step 1: 通道0 每案必查强制注入 + 附加召回条款合并
      Step 2: 40号文时间门槛过滤
      Step 3: 21对豁免边界前置过滤
      Step 4: 核心执行口径裁决（口径29/31/33/34/38/40 + 定向复核触发）
      Step 5: 4-2-1 后置口径39/41三档分流与降级
      Step 6: 五态收口 + 强约束契约校验
    """

    def __init__(self, pkg: CompiledRulePackage) -> None:
        self.pkg = pkg

    def collect_channel_0_clauses(self) -> dict[str, list[str]]:
        recalled: dict[str, list[str]] = {}
        for row in self.pkg.recall_channels.get("channel_0", []):
            row_id = f"CH0:{row['row_id']}"
            for code in row.get("clause_codes", []):
                recalled.setdefault(code, []).append(row_id)
        return recalled

    @staticmethod
    def _is_2_2_3_applicable(case: AppealCaseContext, channels: list[str]) -> bool:
        """
        CH0:0-4 语义边界：2-2-3 仅针对「业务开通（含手机代扣费/第三方代扣）」专项场景另落；
        一般套餐/活动未经同意变更由 2-2-2 统一覆盖，严禁每案机械双倍叠加 2-2-2 + 2-2-3。
        """
        if any(not ch.startswith("CH0:") for ch in channels):
            return True
        if case.dispute_type_tags & {"PHONE_DEDUCTION", "VALUE_ADDED_OPENING", "UNAUTHORIZED_OPENING"}:
            return True
        for art in case.artifacts:
            txt = f"{art.declared_name} {art.full_verbatim_text}"
            if any(k in txt for k in ("代扣费", "手机代扣", "第三方代扣", "增值业务开通", "代收费")):
                return True
        return False

    @staticmethod
    def _has_valid_written_agreement(case: AppealCaseContext) -> bool:
        """判断工单是否已留存有效书面/电子服务协议（4-1-1 核心三要素齐全）。"""
        req = {"agreement_name", "signed_time", "validity_period"}
        for art in case.artifacts:
            if art.status == EvidenceStatus.RECOGNIZED and "ATT-AGR" in art.content_types:
                if all(art.extracted_elements.get(k) for k in req):
                    return True
        return False

    def evaluate(
        self,
        case: AppealCaseContext,
        extra_recalled: dict[str, list[str]] | None = None,
        observe_items: list[ObserveItem] | None = None,
        rev_no: int = 1,
    ) -> LiabilityReport:
        # Step 1: 通道 0 必查强制注入 + 上游通道 A/B/C 召回并集
        recalled = self.collect_channel_0_clauses()
        if extra_recalled:
            for code, chs in extra_recalled.items():
                recalled.setdefault(code, []).extend(chs)

        # 若工单提供了协议类附件，自动召回通道 B 的 4-2-1
        agr_arts = [a for a in case.artifacts if "ATT-AGR" in a.content_types]
        if agr_arts:
            recalled.setdefault("4-2-1", []).append("CHB:4-2-1")

        assessments: list[LiabilityAssessment] = []
        directives: list[TargetedReinspectionDirective] = []
        defer_4_2_1 = "4-2-1" in recalled
        has_valid_agr = self._has_valid_written_agreement(case)

        # 保证 4-1-1 / 2-2-2 先于 4-1-2 评估，以便判定非书面条款 4-1-2 是否已被书面/无确认覆盖
        ordered_items = [
            (code, chs) for code, chs in recalled.items() if code not in ("4-1-2", "4-2-1")
        ]
        if "4-1-2" in recalled:
            ordered_items.append(("4-1-2", recalled["4-1-2"]))

        # 先评估除 4-2-1 以外的全部召回条款，以便终裁阶段执行口径39 降级判断
        for clause_code, channels in ordered_items:
            clause_def = self.pkg.get_clause(clause_code)
            clause_text = clause_def["clause_text"]

            # Step 2: 时间门槛
            anchor_dt = case.suspend_date if clause_code.startswith("3-10-") else case.business_handle_date
            applicable, time_reason = evaluate_clause_time_threshold(clause_def.get("time_threshold", {}), anchor_dt)
            if not applicable:
                assessments.append(
                    LiabilityAssessment(
                        clause_code=clause_code,
                        clause_text=clause_text,
                        recall_channels=channels,
                        verdict=Verdict.NOT_APPLICABLE,
                        report_bucket=ReportBucket.PROCESS_LOG,
                        trigger_facts=time_reason,
                        policies_applied=["TIME_THRESHOLD"],
                    )
                )
                continue

            # Step 2B: 通道 0 边界精收（消除 2-2-3 与 4-1-2 对同一事实的机械重复叠加）
            if clause_code == "2-2-3" and not self._is_2_2_3_applicable(case, channels):
                assessments.append(
                    LiabilityAssessment(
                        clause_code=clause_code,
                        clause_text=clause_text,
                        recall_channels=channels,
                        verdict=Verdict.NOT_APPLICABLE,
                        report_bucket=ReportBucket.PROCESS_LOG,
                        trigger_facts="本案不涉及手机代扣费/专项业务开通独立场景，一般未经同意变更由 2-2-2 统一覆盖，不重复挂 2-2-3（CH0:0-4）",
                        policies_applied=["CH0-SCOPE-2-2-3"],
                    )
                )
                continue

            if clause_code == "4-1-2":
                explicit_412 = any(not ch.startswith("CH0:") for ch in channels) or (
                    "NON_WRITTEN_AGREEMENT" in case.dispute_type_tags
                )
                if has_valid_agr and not explicit_412:
                    assessments.append(
                        LiabilityAssessment(
                            clause_code=clause_code,
                            clause_text=clause_text,
                            recall_channels=channels,
                            verdict=Verdict.NOT_APPLICABLE,
                            report_bucket=ReportBucket.PROCESS_LOG,
                            trigger_facts="本案已留存有效书面/电子服务协议（4-1-1 已满足），不属非书面形式订立情形，4-1-2 不适用（CH0:0-3）",
                            policies_applied=["CH0-SCOPE-4-1-2"],
                        )
                    )
                    continue
                liable_so_far = {a.clause_code for a in assessments if a.verdict == Verdict.LIABLE}
                if not explicit_412 and {"4-1-1", "2-2-2"}.issubset(liable_so_far):
                    assessments.append(
                        LiabilityAssessment(
                            clause_code=clause_code,
                            clause_text=clause_text,
                            recall_channels=channels,
                            verdict=Verdict.NOT_APPLICABLE,
                            report_bucket=ReportBucket.PROCESS_LOG,
                            trigger_facts="本案书面协议与用户确认凭证均缺失，已由 4-1-1 与 2-2-2 充分覆盖，不重复叠加非书面订立条款 4-1-2",
                            policies_applied=["CH0-DEDUP-4-1-2"],
                        )
                    )
                    continue

            # Step 3: 21 对豁免边界前置过滤
            is_exempt, ex_rule, ex_reason = check_exemptions(clause_code, case)
            if is_exempt:
                assessments.append(
                    LiabilityAssessment(
                        clause_code=clause_code,
                        clause_text=clause_text,
                        recall_channels=channels,
                        verdict=Verdict.EXEMPTED,
                        report_bucket=ReportBucket.PROCESS_LOG,
                        trigger_facts=ex_reason,
                        exemption_applied=ex_rule,
                        policies_applied=["EXEMPTION_PREFILTER"],
                    )
                )
                continue

            # Step 4A: 特殊口径优先路由（2-3-2 三分支 口径31/33；2-3-3 外部资费公示库 口径14）
            if clause_code == "2-3-2":
                out = evaluate_clause_2_3_2(case)
            elif clause_code == "2-3-3":
                ext_tar = case.external_verifications.get("TARIFF_PUBLICITY")
                if ext_tar is None or ext_tar.status.value in ("ADAPTER_UNAVAILABLE", "TIMEOUT"):
                    from .policy_guardrails import GuardrailOutcome
                    out = GuardrailOutcome(
                        verdict=Verdict.RISK_PENDING,
                        bucket=ReportBucket.RISK_LIST,
                        trigger_facts="2025-07-01 后办理凭证触发 2-3-3 公示一致性核验，缺少外部资费报送库数据（口径14）",
                        current_gap="资费报送库/公示信息缺失，不得跳过或默认通过",
                        external_query_path="请登录省分资费报送库或网厅资费公示专区核对方案编号及资费要素并截图补传",
                        policies_applied=["POLICY-14"],
                    )
                elif ext_tar.status.value in ("HIT_MISMATCH", "NOT_FOUND"):
                    from .policy_guardrails import GuardrailOutcome
                    out = GuardrailOutcome(
                        verdict=Verdict.LIABLE,
                        bucket=ReportBucket.LIABLE_LIST,
                        trigger_facts=f"办理凭证资费要素与资费报送库/公示不一致（{ext_tar.detail or ext_tar.status.value}）",
                        policies_applied=["POLICY-14"],
                    )
                else:
                    from .policy_guardrails import GuardrailOutcome
                    out = GuardrailOutcome(
                        verdict=Verdict.NOT_LIABLE,
                        bucket=ReportBucket.PROCESS_LOG,
                        trigger_facts="办理凭证与资费报送库/公示信息核对一致",
                        policies_applied=["POLICY-14"],
                    )
            elif clause_code == "4-3-1" and "REPORT_CONTRADICTS_EVIDENCE_SYSTEM_ERROR" in case.dispute_type_tags:
                from .policy_guardrails import GuardrailOutcome
                out = GuardrailOutcome(
                    verdict=Verdict.LIABLE,
                    bucket=ReportBucket.LIABLE_LIST,
                    trigger_facts="企业自提凭证反证报告陈述或存在工作人员/系统差错，按口径17/26归口 4-3-1",
                    policies_applied=["POLICY-17", "POLICY-26"],
                )
            elif clause_code == "4-3-3" and "REPORT_OMITTED_APPEAL_DEMAND" in case.dispute_type_tags:
                from .policy_guardrails import GuardrailOutcome
                out = GuardrailOutcome(
                    verdict=Verdict.LIABLE,
                    bucket=ReportBucket.LIABLE_LIST,
                    trigger_facts="报告未针对用户全部申诉诉求作出实质回应，按 RPT-01 与口径17 归口 4-3-3",
                    policies_applied=["POLICY-17", "RPT-01"],
                )
            else:
                # Step 4B: 签名依赖条款护栏（口径34）
                sig_out = None
                for art in case.artifacts:
                    sig_out = evaluate_signature_state(clause_code, art)
                    if sig_out is not None:
                        break
                if sig_out is not None:
                    out = sig_out
                else:
                    # Step 4C: 通用口径40 四步判据 + 口径29 窄倒置 + 口径27/38 要素核验
                    spec = DEFAULT_CLAUSE_SPECS.get(
                        clause_code,
                        ClauseEvidenceSpec(frozenset(), (), ()),
                    )
                    req_elems = list(spec.required_elements)
                    if clause_code == "2-3-1" and self.pkg.switch_enabled(
                        "policy_04_sms_require_contract_and_penalty_inferred", True
                    ):
                        req_elems.extend(["contract_period", "penalty_terms"])

                    out = evaluate_policy_40_four_step(
                        clause_code=clause_code,
                        target_content_types=set(spec.target_content_types),
                        content_search_keywords=list(spec.keywords),
                        required_elements=req_elems,
                        case=case,
                        is_burden_reversed=(clause_code in BURDEN_REVERSED_CLAUSES),
                    )

            if out.reinspection_directive is not None:
                directives.append(out.reinspection_directive)

            assessments.append(
                LiabilityAssessment(
                    clause_code=clause_code,
                    clause_text=clause_text,
                    recall_channels=channels,
                    verdict=out.verdict,
                    report_bucket=out.bucket,
                    trigger_facts=out.trigger_facts,
                    current_gap=out.current_gap,
                    external_query_path=out.external_query_path,
                    policies_applied=out.policies_applied or [],
                    evidence_refs=out.evidence_refs or [],
                    reinspection_directive=out.reinspection_directive,
                )
            )

        # Step 5: 4-2-1 终裁（口径39 同案有实质有责条款时强制降级 + 口径41 三档分流）
        if defer_4_2_1:
            has_substantive_liable = any(a.verdict == Verdict.LIABLE for a in assessments)
            clause_def = self.pkg.get_clause("4-2-1")
            out_421 = evaluate_clause_4_2_1(
                agreement_artifacts=[a for a in agr_arts if a.status == EvidenceStatus.RECOGNIZED] or agr_arts,
                has_substantive_liable=has_substantive_liable,
                downgrade_enabled=self.pkg.switch_enabled("policy_39_downgrade_4_2_1_with_substantive_liable", True),
            )
            assessments.append(
                LiabilityAssessment(
                    clause_code="4-2-1",
                    clause_text=clause_def["clause_text"],
                    recall_channels=recalled["4-2-1"],
                    verdict=out_421.verdict,
                    report_bucket=out_421.bucket,
                    trigger_facts=out_421.trigger_facts,
                    current_gap=out_421.current_gap,
                    policies_applied=out_421.policies_applied or [],
                    evidence_refs=out_421.evidence_refs or [],
                )
            )

        # Step 6: 五态分桶 + 观察池准入过滤（口径33：召回集条款严禁入观察池）
        recalled_set = set(recalled.keys())
        liable_list = [a for a in assessments if a.report_bucket == ReportBucket.LIABLE_LIST]
        risk_list = [a for a in assessments if a.report_bucket == ReportBucket.RISK_LIST]
        process_log = [a for a in assessments if a.report_bucket == ReportBucket.PROCESS_LOG]
        safe_observe = [
            obs for obs in (observe_items or [])
            if not (obs.linked_clause_code and obs.linked_clause_code in recalled_set)
        ]

        summary_line = format_overall_summary_line(len(liable_list), len(risk_list), len(safe_observe))
        report = LiabilityReport(
            case_id=case.case_id,
            rev_no=rev_no,
            rule_package_version=self.pkg.version,
            audit_mode=case.audit_mode,
            liable_list=liable_list,
            risk_list=risk_list,
            observe_pool=safe_observe,
            process_log=process_log,
            overall_summary_line=summary_line,
            reinspection_directives=directives,
        )

        # 强制运行契约校验断言，确保引擎永不吐出违反契约的报告
        check = validate_liability_report(report, self.pkg, recalled_clause_codes=recalled_set)
        if not check.valid:
            raise AssertionError(f"Generated LiabilityReport violated contract: {check.violations}")

        return report
