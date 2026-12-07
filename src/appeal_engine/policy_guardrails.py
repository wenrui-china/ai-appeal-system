"""核心执行口径确定性护栏实现（口径 13/27/29/31/33/34/36/37/38/39/40/41 与 21 对豁免）。"""

from __future__ import annotations

from dataclasses import dataclass

from .models import (
    AppealCaseContext,
    DisputeGranularity,
    EnterpriseReplyType,
    EvidenceArtifact,
    EvidenceStatus,
    ExternalVerifyStatus,
    LiabilityAssessment,
    ReportBucket,
    SignatureState,
    TargetedReinspectionDirective,
    TypographyConclusion,
    Verdict,
)
from .time_thresholds import is_over_six_months_since_handle, is_over_two_years_since_deactivation

# 口径29 窄范围举证责任倒置：仅限 4-4 节 4 条，严禁扩大至 4-4-1
BURDEN_REVERSED_CLAUSES = frozenset({"4-4-6", "4-4-7", "4-4-9", "4-4-10"})
# 口径40 举证不能 vs 事实不清四步判据适用 6 条
POLICY_40_CLAUSES = frozenset({"2-3-1", "3-4-2", "3-4-3", "3-3-4", "3-5-1", "4-2-2"})
# 口径38 告知/提醒类要素逐项达标条款
NOTICE_REMINDER_CLAUSES = frozenset({"2-3-1", "2-3-2", "2-3-3", "3-4-2", "3-4-3"})
# 口径34 签名依赖条款（一律不可凭图片直接定性本人签字或伪造）
SIGNATURE_DEPENDENT_CLAUSES = frozenset({"4-4-3", "4-4-5", "4-4-6"})


@dataclass
class GuardrailOutcome:
    verdict: Verdict
    bucket: ReportBucket
    trigger_facts: str
    current_gap: str = ""
    external_query_path: str = ""
    policies_applied: list[str] | None = None
    evidence_refs: list[str] | None = None
    reinspection_directive: TargetedReinspectionDirective | None = None


def evaluate_policy_40_four_step(
    clause_code: str,
    target_content_types: set[str],
    content_search_keywords: list[str],
    required_elements: list[str],
    case: AppealCaseContext,
    is_burden_reversed: bool = False,
) -> GuardrailOutcome:
    """
    口径40 四步判据 + 口径27/38 定向复核 + 口径29 窄范围举证责任倒置：
      Step ① status == NOT_EXIST（报告声明但归档缺失） -> 举证不能 -> LIABLE
      Step ② contentType 命中但 status == RECOG_FAILED -> 事实不清 -> RISK_PENDING
      Step ③ 类型不命中但任一附件全文出现目标内容 -> 错位上传/事实不清 -> RISK_PENDING
      Step ④ 类型与内容全案均未检出 -> 属口径40六条或口径29倒置4条则 LIABLE，否则（如4-4-1）RISK_PENDING
      当附件已识别时：逐要素核验 required_elements，未记载且 loop < max_loops 时生成定向复核指令。
    """
    searched_ids = [f"附件{a.logical_index}({a.artifact_id})" for a in case.artifacts]
    searched_summary = "、".join(searched_ids) if searched_ids else "无任何归档附件"

    # Step ①: 报告声明该类型附件但归档不存在
    declared_missing = [
        a for a in case.artifacts
        if a.status == EvidenceStatus.NOT_EXIST and (set(a.content_types) & target_content_types)
    ]
    if declared_missing:
        refs = [a.artifact_id for a in declared_missing]
        if clause_code in POLICY_40_CLAUSES or is_burden_reversed or clause_code in {"4-1-1", "4-1-2", "2-2-2", "2-2-3"}:
            return GuardrailOutcome(
                verdict=Verdict.LIABLE,
                bucket=ReportBucket.LIABLE_LIST,
                trigger_facts=f"报告声明了目标凭证但归档缺失（status=NOT_EXIST），属举证不能；已检索全案：{searched_summary}",
                policies_applied=["POLICY-40-STEP1"] + (["POLICY-29"] if is_burden_reversed else []),
                evidence_refs=refs,
            )
        return GuardrailOutcome(
            verdict=Verdict.RISK_PENDING,
            bucket=ReportBucket.RISK_LIST,
            trigger_facts=f"目标凭证归档不存在，但条款 {clause_code} 不属举证责任倒置范围（口径29对照边界）",
            current_gap="缺少目标凭证原件，需企业补充核查",
            policies_applied=["POLICY-29-GENERAL"],
            evidence_refs=refs,
        )

    # Step ②: contentType 命中目标凭证类型
    type_hits = [a for a in case.artifacts if set(a.content_types) & target_content_types]
    if type_hits:
        recognized_hits = [a for a in type_hits if a.status == EvidenceStatus.RECOGNIZED]
        if not recognized_hits:
            failed_refs = [f"附件{a.logical_index}({a.artifact_id})" for a in type_hits]
            return GuardrailOutcome(
                verdict=Verdict.RISK_PENDING,
                bucket=ReportBucket.RISK_LIST,
                trigger_facts=f"目标凭证已提交（{', '.join(failed_refs)}），但识别失败或画面模糊不可读",
                current_gap="属事实不清（非举证不能），请人工核对原件或补传高清截图",
                policies_applied=["POLICY-40-STEP2"],
                evidence_refs=[a.artifact_id for a in type_hits],
            )

        # 已识别 -> 逐要素核验 (口径27 / 口径38)
        missing_elems: list[str] = []
        present_elems: set[str] = set()
        for art in recognized_hits:
            for elem in required_elements:
                val = art.extracted_elements.get(elem)
                if val is not None and str(val).strip() != "":
                    present_elems.add(elem)
        missing_elems = [e for e in required_elements if e not in present_elems]

        if not missing_elems:
            return GuardrailOutcome(
                verdict=Verdict.NOT_LIABLE,
                bucket=ReportBucket.PROCESS_LOG,
                trigger_facts=f"已核验目标凭证（{', '.join(a.artifact_id for a in recognized_hits)}），全部必备要素齐全",
                policies_applied=["POLICY-38-PASS"],
                evidence_refs=[a.artifact_id for a in recognized_hits],
            )

        # 有要素未记载：若未超定向复核上限，触发 M3 -> M1 定向复核
        primary_art = recognized_hits[0]
        directive = None
        if case.reinspection_loop < case.max_reinspection_loops:
            directive = TargetedReinspectionDirective(
                clause_code=clause_code,
                target_artifact_id=primary_art.artifact_id,
                missing_elements=missing_elems,
                focus_question=f"请针对条款 {clause_code} 定向复核附件{primary_art.logical_index}，确认是否记载要素：{', '.join(missing_elems)}",
                loop_index=case.reinspection_loop + 1,
            )

        # 按口径38/40：告知/提醒类要素未记载不得判满足、落风险待核；窄倒置条款确认缺失未见要素时按口径29落有责
        if clause_code in NOTICE_REMINDER_CLAUSES:
            return GuardrailOutcome(
                verdict=Verdict.RISK_PENDING,
                bucket=ReportBucket.RISK_LIST,
                trigger_facts=f"凭证已存在（{primary_art.artifact_id}），但必要要素未记载：{', '.join(missing_elems)}",
                current_gap="告知/提醒类有记录不等于内容达标（口径38），需定向复核或人工确认缺失要素",
                policies_applied=["POLICY-38", "POLICY-40-ELEMENT"],
                evidence_refs=[a.artifact_id for a in recognized_hits],
                reinspection_directive=directive,
            )

        if is_burden_reversed and directive is None:
            return GuardrailOutcome(
                verdict=Verdict.LIABLE,
                bucket=ReportBucket.LIABLE_LIST,
                trigger_facts=f"经定向复核后仍未见举证倒置条款 {clause_code} 必备要素：{', '.join(missing_elems)}",
                policies_applied=["POLICY-27", "POLICY-29"],
                evidence_refs=[a.artifact_id for a in recognized_hits],
            )

        return GuardrailOutcome(
            verdict=Verdict.RISK_PENDING,
            bucket=ReportBucket.RISK_LIST,
            trigger_facts=f"已识别凭证中部分要素未记载：{', '.join(missing_elems)}",
            current_gap="不得默认判满足（口径27），需定向复核或人工补充核验",
            policies_applied=["POLICY-27"],
            evidence_refs=[a.artifact_id for a in recognized_hits],
            reinspection_directive=directive,
        )

    # Step ③: 类型未命中，跨全案 content 全文检索防错位上传
    if content_search_keywords:
        misplaced_hits = [
            a for a in case.artifacts
            if a.status == EvidenceStatus.RECOGNIZED
            and any(kw in a.full_verbatim_text for kw in content_search_keywords)
        ]
        if misplaced_hits:
            art = misplaced_hits[0]
            return GuardrailOutcome(
                verdict=Verdict.RISK_PENDING,
                bucket=ReportBucket.RISK_LIST,
                trigger_facts=f"未命中目标附件类型，但全文检索发现疑似内容出现在附件{art.logical_index}（{art.declared_name}）",
                current_gap=f"疑似出现在附件{art.logical_index}，但该附件类型不符，属事实不清，需人工确认位置（口径40第③步）",
                policies_applied=["POLICY-40-STEP3"],
                evidence_refs=[art.artifact_id],
            )

    # Step ④: 全案 contentType 与 content 均检索不到
    if clause_code in POLICY_40_CLAUSES or is_burden_reversed or clause_code in {"4-1-1", "4-1-2", "2-2-2", "2-2-3"}:
        return GuardrailOutcome(
            verdict=Verdict.LIABLE,
            bucket=ReportBucket.LIABLE_LIST,
            trigger_facts=f"全案检索（{searched_summary}）的 contentType 与全文 content 均未见目标凭证，属举证不能",
            policies_applied=["POLICY-40-STEP4"] + (["POLICY-29"] if is_burden_reversed else []),
            evidence_refs=[a.artifact_id for a in case.artifacts],
        )

    return GuardrailOutcome(
        verdict=Verdict.RISK_PENDING,
        bucket=ReportBucket.RISK_LIST,
        trigger_facts=f"全案未见 {clause_code} 对应支撑材料（已检索：{searched_summary}）",
        current_gap="一般条款材料未见 ≠ 事实不存在（口径29通用边界），归入风险待核需补充核查",
        policies_applied=["POLICY-29-GENERAL"],
        evidence_refs=[a.artifact_id for a in case.artifacts],
    )


def evaluate_clause_2_3_2(case: AppealCaseContext) -> GuardrailOutcome:
    """
    口径31 + 口径33（覆盖通道0 0-5 字面冲突）：2-3-2 综合管理平台短信可查三分支精确裁决：
      1. 未验证 / 企业未提供综合管理平台查询结果 / 仅提供快速投诉管理平台 -> RISK_PENDING + 外部查询路径
      2. 企业侧综合管理平台已查确认无记录或内容不一致 -> LIABLE
      3. 综合管理平台查得且内容一致 -> NOT_LIABLE
    """
    ext = case.external_verifications.get("SMS_COMPREHENSIVE_PLATFORM")
    default_guide = (
        "请登录省分「综合管理平台」（注意：快速投诉管理平台 ≠ 综合管理平台，口径31），"
        "按涉诉手机号与业务办理日期查询下行告知短信留存记录并截图补传。"
    )

    if ext is None or ext.status in (ExternalVerifyStatus.ADAPTER_UNAVAILABLE, ExternalVerifyStatus.TIMEOUT):
        return GuardrailOutcome(
            verdict=Verdict.RISK_PENDING,
            bucket=ReportBucket.RISK_LIST,
            trigger_facts="2025-05-01 后新办业务触发 2-3-2 核验，但尚未获取综合管理平台查询结果",
            current_gap="缺少综合管理平台核验截图或接口回执（口径33第1分支）",
            external_query_path=ext.manual_fallback_guide if (ext and ext.manual_fallback_guide) else default_guide,
            policies_applied=["POLICY-31", "POLICY-33"],
        )

    if ext.platform_name and "快速投诉" in ext.platform_name:
        return GuardrailOutcome(
            verdict=Verdict.RISK_PENDING,
            bucket=ReportBucket.RISK_LIST,
            trigger_facts=f"提交的核验来源为「{ext.platform_name}」，不能等同于综合管理平台（口径31）",
            current_gap="平台名称不符，须补查综合管理平台",
            external_query_path=default_guide,
            policies_applied=["POLICY-31", "POLICY-33"],
        )

    if ext.status in (ExternalVerifyStatus.NOT_FOUND, ExternalVerifyStatus.HIT_MISMATCH):
        return GuardrailOutcome(
            verdict=Verdict.LIABLE,
            bucket=ReportBucket.LIABLE_LIST,
            trigger_facts=f"综合管理平台已核查，结果={ext.status.value}（{ext.detail or '无记录或与告知短信不一致'}）",
            policies_applied=["POLICY-33"],
        )

    return GuardrailOutcome(
        verdict=Verdict.NOT_LIABLE,
        bucket=ReportBucket.PROCESS_LOG,
        trigger_facts="综合管理平台已查得对应告知短信且内容一致",
        policies_applied=["POLICY-33"],
    )


def evaluate_clause_4_2_1(
    agreement_artifacts: list[EvidenceArtifact],
    has_substantive_liable: bool,
    downgrade_enabled: bool = True,
) -> GuardrailOutcome:
    """
    口径39 + 口径41：4-2-1 限制性条款突出明示按 VLM 渲染画面三档定性 + 实质条款并存降级。
      ① typography == PROMINENT -> NOT_LIABLE（记入检查过程，不进观察池）
      ② typography == NOT_PROMINENT -> 同案存在实质有责条款时降级为 NOT_LIABLE；仅实质全不成立时 LIABLE
      ③ typography == INDETERMINABLE 或未产出「排版强调」节 -> RISK_PENDING（严禁反向推定未突出明示）
    """
    if not agreement_artifacts:
        return GuardrailOutcome(
            verdict=Verdict.RISK_PENDING,
            bucket=ReportBucket.RISK_LIST,
            trigger_facts="未找到可核验排版的协议/受理单渲染画面",
            current_gap="现有附件无法确认是否突出明示，需人工核对协议原件（口径41第③档）",
            policies_applied=["POLICY-41"],
        )

    # 优先检查是否有明确渲染结论
    valid_typo_arts = [a for a in agreement_artifacts if a.has_typography_section]
    if not valid_typo_arts:
        return GuardrailOutcome(
            verdict=Verdict.RISK_PENDING,
            bucket=ReportBucket.RISK_LIST,
            trigger_facts="协议/受理单未产出 VLM 渲染画面「排版强调」小节，严禁将未提加粗反向推定为未突出明示",
            current_gap="需人工核对协议原件或触发 VLM 渲染页图复核（口径39/41）",
            policies_applied=["POLICY-39", "POLICY-41"],
            evidence_refs=[a.artifact_id for a in agreement_artifacts],
        )

    if any(a.typography == TypographyConclusion.PROMINENT for a in valid_typo_arts):
        refs = [a.artifact_id for a in valid_typo_arts if a.typography == TypographyConclusion.PROMINENT]
        return GuardrailOutcome(
            verdict=Verdict.NOT_LIABLE,
            bucket=ReportBucket.PROCESS_LOG,
            trigger_facts=f"限制性条款已在渲染画面中突出明示（加粗/标红/下划线），见 {refs}；另须独立核验主动提醒动作",
            policies_applied=["POLICY-41-TIER1"],
            evidence_refs=refs,
        )

    if any(a.typography == TypographyConclusion.NOT_PROMINENT for a in valid_typo_arts):
        refs = [a.artifact_id for a in valid_typo_arts if a.typography == TypographyConclusion.NOT_PROMINENT]
        if has_substantive_liable and downgrade_enabled:
            return GuardrailOutcome(
                verdict=Verdict.NOT_LIABLE,
                bucket=ReportBucket.PROCESS_LOG,
                trigger_facts=f"协议渲染画面未突出明示（{refs}），但同案已存在实质缺失型有责条款，受口径39约束降级为不成立（不进有责列表与观察池）",
                policies_applied=["POLICY-39-DOWNGRADE", "POLICY-41-TIER2"],
                evidence_refs=refs,
            )
        return GuardrailOutcome(
            verdict=Verdict.LIABLE,
            bucket=ReportBucket.LIABLE_LIST,
            trigger_facts=f"画面清晰可穷举，限制性条款与正文同样式未突出明示（{refs}），且同案无其他实质有责条款",
            policies_applied=["POLICY-41-TIER2"],
            evidence_refs=refs,
        )

    return GuardrailOutcome(
        verdict=Verdict.RISK_PENDING,
        bucket=ReportBucket.RISK_LIST,
        trigger_facts="协议渲染画面模糊/翻拍/缺条款页，VLM 判定为无法判断（INDETERMINABLE）",
        current_gap="现有附件无法确认是否突出明示，需人工核对协议原件（口径41第③档）",
        policies_applied=["POLICY-41-TIER3"],
        evidence_refs=[a.artifact_id for a in valid_typo_arts],
    )


def evaluate_signature_state(clause_code: str, artifact: EvidenceArtifact) -> GuardrailOutcome | None:
    """
    口径34：签名依赖条款（4-4-3 / 4-4-5 / 4-4-6）与签名六态强约束。
    无论手写/脱敏/遮挡/裁切/无签名区/识别失败，单凭图片无法核验本人亲签，一律落 RISK_PENDING。
    """
    if clause_code not in SIGNATURE_DEPENDENT_CLAUSES:
        return None
    if artifact.signature_state == SignatureState.NOT_APPLICABLE:
        return None
    return GuardrailOutcome(
        verdict=Verdict.RISK_PENDING,
        bucket=ReportBucket.RISK_LIST,
        trigger_facts=f"附件{artifact.logical_index}签名状态为 {artifact.signature_state.value}，单凭图片无法核验是否本人亲签",
        current_gap="签名身份不可核验，风险待核，提示人工审核（严禁直接认定本人签字或代签/伪造，口径34）",
        policies_applied=["POLICY-34"],
        evidence_refs=[artifact.artifact_id],
    )


def evaluate_billing_dispute_matrix(case: AppealCaseContext) -> tuple[bool, str]:
    """
    口径37（补充/取代口径15）：收费争议两维判定矩阵（争议粒度 × 企业答复类型）。
    返回 (require_full_5_months_bills, explanation)。
    注意：不影响通道 A-1 召回，仅界定 3-3-4 / 3-5-1 的举证范围与成立态。
    """
    if case.enterprise_reply_type == EnterpriseReplyType.FULL_DENIAL or case.dispute_granularity == DisputeGranularity.ALL:
        return True, "企业完全否认或用户质疑全部费用，须提供近 5 个月完整账单（规则23 / 第46项第一情形）"
    if case.enterprise_reply_type == EnterpriseReplyType.EVIDENCE_PROVIDED and case.dispute_granularity in (
        DisputeGranularity.SPECIFIC_BUSINESS,
        DisputeGranularity.SPECIFIC_MONTH,
        DisputeGranularity.SPECIFIC_AMOUNT,
    ):
        return False, "特定业务/月份/金额争议且企业已提供针对性计费依据，不强制核查无关月份账单（口径37）"
    return True, "局部确认但尚未闭合争议计费依据，仍需核验对应周期账单"


def check_exemptions(clause_code: str, case: AppealCaseContext) -> tuple[bool, str, str]:
    """
    21 对豁免边界前置过滤器（严守不得扩大原则 + 规则57/60 自提有瑕疵豁免失效）。
    返回 (is_exempted, exemption_rule_code, reason)。
    """
    # 规则12：超半年业务仅豁免 2-3-1 告知短信举证，绝不豁免 4-1-1 协议保存与 3-3-4/3-5-1 账单（口径13）
    if clause_code == "2-3-1" and case.business_handle_date and case.appeal_submitted_date:
        if is_over_six_months_since_handle(case.business_handle_date, case.appeal_submitted_date):
            sms_arts = [a for a in case.artifacts if "ATT-SMS-OK" in a.content_types and a.status == EvidenceStatus.RECOGNIZED]
            if any(a.has_defect for a in sms_arts):
                return False, "", "超半年但企业自提告知短信存在瑕疵，豁免失效（规则57/60边界）"
            if not sms_arts:
                return True, "DOC40-R12", "办理距申诉超半年且未提供告知短信，豁免 2-3-1 举证（不豁免 4-1-1 与账单，口径13）"

    # 规则60：不允许改套餐争议未提供告知短信豁免 2-3-1（但一旦提供且有问题仍有责）
    if clause_code == "2-3-1" and "DENY_PLAN_CHANGE" in case.dispute_type_tags:
        sms_arts = [a for a in case.artifacts if "ATT-SMS-OK" in a.content_types and a.status == EvidenceStatus.RECOGNIZED]
        if any(a.has_defect for a in sms_arts):
            return False, "", "不允许改套餐争议中企业自提告知短信且有问题，规则60豁免失效仍有责"
        if not sms_arts:
            return True, "DOC40-R60", "不允许改套餐争议且未提供告知短信，依规则60豁免 2-3-1"

    # 规则85：离网或欠费拆机超 2 年豁免 4-1-1 / 4-1-2
    if clause_code in {"4-1-1", "4-1-2"} and case.deactivation_date and case.appeal_submitted_date:
        if is_over_two_years_since_deactivation(case.deactivation_date, case.appeal_submitted_date):
            return True, "DOC40-R85", "号码离网/欠费拆机已超 2 年，依规则85豁免协议举证义务"

    # 规则47：信控/免费服务功能开通豁免 2-2-2
    if clause_code == "2-2-2" and "CREDIT_CONTROL_OR_FREE_FUNC" in case.dispute_type_tags:
        return True, "DOC40-R47", "仅限信控等不收费功能开通，依规则47豁免 2-2-2"

    return False, "", ""
