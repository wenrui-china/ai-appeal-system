"""
前置无效举证复核引擎（v2.4，严格遵守 /design-principles 原则#2/#6、红线#1/#2/#3/#5 与 /project-goals）。

核心定位：
1. 严守原则#6：一线表示六要素「自己写就行」，本模块严禁做成六要素自动代填工具，仅核查经办人已填六要素与卷内原件的明显不一致。
2. 聚焦四类无效举证证明完备性核验：
   - INVALID_NO_PRIOR_COMPLAINT：未向企业先行投诉 / 未满处理时限越级申诉
   - INVALID_NON_PERSONAL_OR_UNVERIFIED_IDENTITY：非本人申诉且无合法授权委托 / 机主身份不符
   - INVALID_DUPLICATE_OR_SETTLED：重复申诉 / 同一事项已依法受理或办结且无新增诉求
   - INVALID_OUT_OF_SCOPE_OR_EXPIRED：非电信服务争议 / 非本企业业务 / 超出受理范围
3. 严守红线#1 & #2：
   - 申诉是否有效由工信部/监管方正式认定，本模块仅输出「前置复核辅助建议」，绝不自行宣称“申诉已无效”；
   - 显式拦截将「客户已认可 / 已退费」错当无效申诉理由提交（客户认可 ≠ 申诉无效 ≠ 企业无责）。
4. 严守原则#2：工信部六要素与无效举证复核严禁套用到总部 80 渠道（80 渠道无论客户是否满意须 5 日内反馈）。
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from ..audit_checks import check_rpt_10_phone_masking, mask_sensitive_text
from ..rule_loader import ProvinceChannelRuleNotConfiguredError

_PHONE_MASK_OR_FULL_RE = re.compile(r"(?<!\d)(1[3-9]\d(?:\*{4}|\d{4})\d{4})(?!\d)")
_DATE_RE = re.compile(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?")


class InvalidAppealClaimType(str, Enum):
    INVALID_NO_PRIOR_COMPLAINT = "INVALID_NO_PRIOR_COMPLAINT"
    INVALID_NON_PERSONAL_OR_UNVERIFIED_IDENTITY = "INVALID_NON_PERSONAL_OR_UNVERIFIED_IDENTITY"
    INVALID_DUPLICATE_OR_SETTLED = "INVALID_DUPLICATE_OR_SETTLED"
    INVALID_OUT_OF_SCOPE_OR_EXPIRED = "INVALID_OUT_OF_SCOPE_OR_EXPIRED"


class InvalidPrecheckAdvisory(str, Enum):
    SUGGEST_SUBMIT_INVALID_PROOF = "SUGGEST_SUBMIT_INVALID_PROOF"
    SUGGEST_SUPPLEMENT_PROOF = "SUGGEST_SUPPLEMENT_PROOF"
    SUGGEST_REJECT_INVALID_CLAIM_USE_NORMAL_REPORT = "SUGGEST_REJECT_INVALID_CLAIM_USE_NORMAL_REPORT"


INVALID_CLAIM_CATALOG: dict[str, dict[str, Any]] = {
    InvalidAppealClaimType.INVALID_NO_PRIOR_COMPLAINT.value: {
        "label": "一、未向企业先行投诉 / 未满处理时限越级",
        "description": "核查卷内是否附全渠道（10086/热线/营业厅/线上）近阶段无投诉记录截图，并反向排查是否存在已有投诉工单矛盾。",
        "required_proofs": ["全渠道历史投诉查询零记录截图", "查询时间窗覆盖声明（注：十五日起算口径以监管/客户专家确认为准）"],
    },
    InvalidAppealClaimType.INVALID_NON_PERSONAL_OR_UNVERIFIED_IDENTITY.value: {
        "label": "二、非本人申诉且无合法授权委托",
        "description": "核查是否附 CRM 实名登记机主信息截图与身份不符比对依据，严禁仅凭听感猜测。",
        "required_proofs": ["CRM实名登记机主信息截图（脱敏）", "申诉人与机主不符且无委托书说明"],
    },
    InvalidAppealClaimType.INVALID_DUPLICATE_OR_SETTLED.value: {
        "label": "三、重复申诉 / 同一事项已受理或已办结",
        "description": "核查是否附历史同事项工单号与结案处理凭证，并反向排查本次是否存在新增事实或新增诉求。",
        "required_proofs": ["历史同事项工单/申诉流水号及结案记录", "无新增事实与新增诉求逐项比对说明"],
    },
    InvalidAppealClaimType.INVALID_OUT_OF_SCOPE_OR_EXPIRED.value: {
        "label": "四、非本企业业务 / 非电信服务争议 / 超出范围",
        "description": "核查是否附号段归属/第三方扣费主体/非电信服务争议客观归属证明。",
        "required_proofs": ["号段归属或业务主体归属系统截图", "非本企业/非电信服务争议客观说明"],
    },
}


@dataclass
class SixElementsInput:
    """经办人手工填写的六要素（AI 仅做一致性复核，严禁自动代填）。"""

    complainant_name: str = ""
    phone_number: str = ""
    province_city: str = ""
    complaint_date: str = ""
    business_involved: str = ""
    appeal_request: str = ""
    claim_reason_note: str = ""


@dataclass
class PrecheckCheckItem:
    check_id: str
    dimension: str  # INVALID_PROOF | SIX_ELEMENTS | REDLINE_GUARD
    title: str
    status: str     # PASS | FAIL | PENDING_VERIFY
    severity: str   # HIGH | MEDIUM | LOW
    detail: str
    missing_category: str = ""  # UNCONNECTED_DATA | MISSING_IN_ARCHIVE | UNREADABLE | CONFIRMED_ABSENT | ""
    action_hint: str = ""


@dataclass
class InvalidPrecheckReport:
    precheck_id: str
    case_id: str
    province_code: str
    source_channel: str
    claim_type: str
    claim_type_label: str
    advisory: str
    advisory_label: str
    regulatory_boundary_notice: str
    passed_count: int
    fail_count: int
    pending_count: int
    inconsistency_count: int
    checks: list[PrecheckCheckItem]
    expert_escalation_notes: list[str]
    generation_ms: int
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _norm_masked_phone(raw: str) -> str:
    s = re.sub(r"\s+", "", raw or "")
    if len(s) == 11 and s.isdigit():
        return f"{s[:3]}****{s[-4:]}"
    return s


def _extract_phones_from_case(case_result: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    texts = [str((case_result.get("report_audit") or {}).get("full_text") or "")]
    for a in case_result.get("attachment_audits") or []:
        texts.append(str(a.get("extracted_text") or ""))
    for t in texts:
        for m in _PHONE_MASK_OR_FULL_RE.findall(t):
            out.add(_norm_masked_phone(m))
    return out


def _parse_iso(raw: str) -> date | None:
    s = (raw or "").strip()
    if not s:
        return None
    m = _DATE_RE.search(s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def review_invalid_appeal_precheck(
    case_result: dict[str, Any],
    claim_type: str,
    six_elements: SixElementsInput | dict[str, Any] | None = None,
    province_code: str | None = None,
    source_channel: str = "MIIT",
) -> InvalidPrecheckReport:
    """
    执行前置无效举证复核（四类无效证明完备性 + 六要素明显不一致核验 + 红线拦截）。
    """
    t0 = time.perf_counter()
    prov = (province_code or case_result.get("province_code") or "SD").strip().upper()
    ch = (source_channel or case_result.get("source_channel") or "MIIT").strip().upper()
    if ch != "MIIT":
        raise ProvinceChannelRuleNotConfiguredError(
            f"渠道 '{ch}' 严禁套用工信部(MIIT)六要素与无效举证复核流程（原则#2：总部80渠道无论客户是否满意均须5日内反馈）"
        )

    ctype = InvalidAppealClaimType(claim_type.upper())
    meta = INVALID_CLAIM_CATALOG[ctype.value]
    if isinstance(six_elements, dict):
        se = SixElementsInput(
            complainant_name=str(six_elements.get("complainant_name") or ""),
            phone_number=str(six_elements.get("phone_number") or ""),
            province_city=str(six_elements.get("province_city") or ""),
            complaint_date=str(six_elements.get("complaint_date") or ""),
            business_involved=str(six_elements.get("business_involved") or ""),
            appeal_request=str(six_elements.get("appeal_request") or ""),
            claim_reason_note=str(six_elements.get("claim_reason_note") or ""),
        )
    elif isinstance(six_elements, SixElementsInput):
        se = six_elements
    else:
        se = SixElementsInput()

    case_id = str(case_result.get("case_id") or "UNKNOWN")
    report_text = str((case_result.get("report_audit") or {}).get("full_text") or "")
    attachments = case_result.get("attachment_audits") or []
    att_names = " ".join(str(a.get("original_filename") or "") for a in attachments)
    att_texts = "\n".join(str(a.get("extracted_text") or "") for a in attachments)
    all_text = f"{report_text}\n{att_names}\n{att_texts}"

    checks: list[PrecheckCheckItem] = []
    expert_notes: list[str] = []
    hard_contradiction = False

    # ==================== A. 红线#2 拦截：严禁把「客户已认可/已退费」当无效申诉 ====================
    reason_and_req = f"{se.claim_reason_note} {se.appeal_request}"
    if any(k in reason_and_req for k in ("客户已认可", "用户已认可", "用户满意", "已退费结案", "已和解撤诉")):
        hard_contradiction = True
        checks.append(
            PrecheckCheckItem(
                check_id="REDLINE-02-ACCEPT",
                dimension="REDLINE_GUARD",
                title="红线#2 拦截：客户认可/退费不等于申诉无效",
                status="FAIL",
                severity="HIGH",
                detail="无效理由中提及「客户认可/满意/已退费」，按红线#2 客户认可不等于申诉无效或企业无责，不可据此提交无效举证。",
                action_hint="请改走正常定责报告或转办报告，并在报告中三态分写「方案提出 / 客户认可 / 实际执行」。",
            )
        )

    # ==================== B. 四类无效证明专项核验 ====================
    if ctype == InvalidAppealClaimType.INVALID_NO_PRIOR_COMPLAINT:
        has_zero_record_proof = any(
            k in all_text for k in ("无投诉记录", "未查询到投诉", "近1月反映问题记录", "无反映问题", "未向企业投诉", "查询结果为空", "0条记录")
        )
        has_existing_complaint = any(
            k in all_text for k in ("投诉工单记录", "10086投诉", "已受理投诉", "反映问题工单号")
        ) and not any(k in all_text for k in ("无投诉记录", "近1月反映问题记录截图", "0条记录"))
        if has_existing_complaint:
            hard_contradiction = True
            checks.append(
                PrecheckCheckItem(
                    check_id="INV-01-CONTRADICT",
                    dimension="INVALID_PROOF",
                    title="反向排查：卷内存在既有投诉工单记录",
                    status="FAIL",
                    severity="HIGH",
                    detail="卷内附件/正文存在投诉工单记录，与「未向企业先行投诉」主张直接矛盾。",
                    action_hint="请核对历史投诉时间与本次申诉事项是否同一；若已先行投诉，应撤回无效举证改出定责/转办报告。",
                )
            )
        if has_zero_record_proof:
            checks.append(
                PrecheckCheckItem(
                    check_id="INV-01-PROOF",
                    dimension="INVALID_PROOF",
                    title="全渠道无先行投诉查询截图核验",
                    status="PASS",
                    severity="HIGH",
                    detail="卷内已检出无投诉/近阶段反映问题查询记录线索，支撑先行投诉核查。",
                )
            )
        else:
            checks.append(
                PrecheckCheckItem(
                    check_id="INV-01-PROOF",
                    dimension="INVALID_PROOF",
                    title="全渠道无先行投诉查询截图核验",
                    status="FAIL",
                    severity="HIGH",
                    detail="卷内未检出 10086/热线/营业厅/线上全渠道「无投诉记录」系统查询截图。",
                    missing_category="MISSING_IN_ARCHIVE",
                    action_hint="请补充包含涉诉号码、查询起止日期及零记录结果的客服系统完整截图。",
                )
            )
        expert_notes.append("【口径提示】如涉及「未满十五日处理时限」起算点争议，须交客户业务专家或以监管回执口径确认，不由 AI 自行定规则。")

    elif ctype == InvalidAppealClaimType.INVALID_NON_PERSONAL_OR_UNVERIFIED_IDENTITY:
        has_crm_owner = any(
            k in all_text for k in ("客户状态", "机主姓名", "实名登记", "户主", "开户人", "号码基本信息")
        ) or any(a.get("att_type") == "ATT-CRM" for a in attachments)
        has_mismatch_note = any(
            k in f"{all_text} {se.claim_reason_note}" for k in ("非本人", "机主不符", "无授权", "无委托书", "他人代办", "非机主")
        )
        if has_crm_owner:
            checks.append(
                PrecheckCheckItem(
                    check_id="INV-02-CRM",
                    dimension="INVALID_PROOF",
                    title="CRM 实名机主登记信息证明",
                    status="PASS",
                    severity="HIGH",
                    detail="卷内已附 CRM 机主/客户基本信息凭证（请确保脱敏后保留可比对姓氏/脱敏号段）。",
                )
            )
        else:
            checks.append(
                PrecheckCheckItem(
                    check_id="INV-02-CRM",
                    dimension="INVALID_PROOF",
                    title="CRM 实名机主登记信息证明",
                    status="FAIL",
                    severity="HIGH",
                    detail="缺少 CRM 实名机主登记截图，仅凭主观判断无法向监管证明非本人申诉。",
                    missing_category="MISSING_IN_ARCHIVE",
                    action_hint="请补充 CRM 实名登记机主信息截图（脱敏证件号与完整手机号）。",
                )
            )
        checks.append(
            PrecheckCheckItem(
                check_id="INV-02-AUTH",
                dimension="INVALID_PROOF",
                title="无合法授权委托核实说明",
                status="PASS" if has_mismatch_note else "PENDING_VERIFY",
                severity="MEDIUM",
                detail="已载明非机主/无授权委托核实情况。" if has_mismatch_note else "未明确说明是否已核实不存在书面授权委托书。",
                missing_category="" if has_mismatch_note else "MISSING_IN_ARCHIVE",
                action_hint="" if has_mismatch_note else "请在举证说明中明确核实未收到机主授权委托书及代诉关系证明。",
            )
        )

    elif ctype == InvalidAppealClaimType.INVALID_DUPLICATE_OR_SETTLED:
        has_prev_order = bool(re.search(r"(?:部-\d{10,}|历史工单|前次申诉|原工单|重复申诉|已办结)", f"{all_text} {se.claim_reason_note}"))
        has_new_claim = any(k in f"{se.appeal_request} {se.claim_reason_note}" for k in ("新增诉求", "新产生扣费", "二次扣费", "新增违约金"))
        if has_new_claim:
            hard_contradiction = True
            checks.append(
                PrecheckCheckItem(
                    check_id="INV-03-NEW-DEMAND",
                    dimension="INVALID_PROOF",
                    title="反向排查：存在新增事实或新增诉求",
                    status="FAIL",
                    severity="HIGH",
                    detail="本次申诉包含新增事实或新增诉求，不符合「同一事项重复申诉」无效条件。",
                    action_hint="建议改出正常定责/转办报告，针对新增诉求逐项举证回应。",
                )
            )
        checks.append(
            PrecheckCheckItem(
                check_id="INV-03-HISTORY",
                dimension="INVALID_PROOF",
                title="历史同事项工单号与办结凭证",
                status="PASS" if has_prev_order else "FAIL",
                severity="HIGH",
                detail="已关联历史工单号/前次申诉办结记录。" if has_prev_order else "卷内缺少历史同事项申诉流水号及结案回执证明。",
                missing_category="" if has_prev_order else "MISSING_IN_ARCHIVE",
                action_hint="" if has_prev_order else "请补充前次同事项申诉流水号、办结时间及原处理结案截图。",
            )
        )

    elif ctype == InvalidAppealClaimType.INVALID_OUT_OF_SCOPE_OR_EXPIRED:
        has_scope_proof = any(
            k in f"{all_text} {se.claim_reason_note}" for k in ("非本企业", "第三方", "携出", "非电信服务", "归属地", "非移动号码", "超出受理范围", "司法诉讼")
        )
        checks.append(
            PrecheckCheckItem(
                check_id="INV-04-SCOPE",
                dimension="INVALID_PROOF",
                title="非本企业业务 / 非电信服务争议归属证明",
                status="PASS" if has_scope_proof else "FAIL",
                severity="HIGH",
                detail="已提供业务归属/非电信服务争议客观说明与凭证线索。" if has_scope_proof else "卷内缺少号段归属、携出记录或第三方收费主体等客观证明。",
                missing_category="" if has_scope_proof else "MISSING_IN_ARCHIVE",
                action_hint="" if has_scope_proof else "请补充号段归属系统截图、携号转网记录或第三方代收主体证明。",
            )
        )

    # ==================== C. 六要素明显不一致复核（严禁自动代填，只查明显矛盾） ====================
    inconsistency_count = 0
    # 1. 隐私脱敏校验（经办人填写的六要素亦不得含未脱敏敏感信息）
    se_blob = " ".join([se.complainant_name, se.phone_number, se.province_city, se.business_involved, se.appeal_request, se.claim_reason_note])
    # 若仅填了待比对号码，重点检查申诉理由/诉求中是否泄露身份证或多余明文手机号
    priv_note = check_rpt_10_phone_masking(f"{se.appeal_request} {se.claim_reason_note}")
    if priv_note.result == "FAIL":
        checks.append(
            PrecheckCheckItem(
                check_id="SIX-PRIVACY",
                dimension="SIX_ELEMENTS",
                title="六要素文本隐私脱敏复核（红线#5）",
                status="FAIL",
                severity="HIGH",
                detail=f"六要素诉求/理由字段含未脱敏信息：{priv_note.summary}",
                action_hint="对外提交前请按 138****5678 / 身份证前6后4位完成脱敏。",
            )
        )

    # 2. 涉诉手机号码一致性比对（防止跨案凭证混用）
    case_phones = _extract_phones_from_case(case_result)
    if se.phone_number.strip():
        norm_in_phone = _norm_masked_phone(se.phone_number)
        if case_phones:
            if norm_in_phone in case_phones:
                checks.append(
                    PrecheckCheckItem(
                        check_id="SIX-PHONE-MATCH",
                        dimension="SIX_ELEMENTS",
                        title="六要素涉诉号码与卷内凭证一致性",
                        status="PASS",
                        severity="HIGH",
                        detail=f"经办人填写号码（{norm_in_phone}）与卷内凭证提取号码一致，未见跨案混用。",
                    )
                )
            else:
                inconsistency_count += 1
                checks.append(
                    PrecheckCheckItem(
                        check_id="SIX-PHONE-MATCH",
                        dimension="SIX_ELEMENTS",
                        title="六要素涉诉号码与卷内凭证一致性",
                        status="FAIL",
                        severity="HIGH",
                        detail=f"明显不一致：经办人填写号码 {norm_in_phone} 未出现在卷内已识别号码集合（{'、'.join(sorted(case_phones)[:3])}），疑似跨案凭证混用！",
                        action_hint="请立即核对是否错传其他工单附件或录错涉诉手机号。",
                    )
                )
        else:
            checks.append(
                PrecheckCheckItem(
                    check_id="SIX-PHONE-MATCH",
                    dimension="SIX_ELEMENTS",
                    title="六要素涉诉号码与卷内凭证一致性",
                    status="PENDING_VERIFY",
                    severity="MEDIUM",
                    detail="卷内附件暂未抽取出可比对号码（可能图片未 OCR 或脱敏过深），请人工复核号码一致。",
                    missing_category="UNREADABLE",
                )
            )

    # 3. 投诉/申诉日期与业务办理日期先后逻辑校验
    comp_dt = _parse_iso(se.complaint_date)
    handle_dt = _parse_iso(str(case_result.get("business_handle_date") or ""))
    if comp_dt and handle_dt:
        if comp_dt < handle_dt:
            inconsistency_count += 1
            checks.append(
                PrecheckCheckItem(
                    check_id="SIX-DATE-ORDER",
                    dimension="SIX_ELEMENTS",
                    title="六要素投诉日期与业务办理日期时序一致性",
                    status="FAIL",
                    severity="HIGH",
                    detail=f"明显不一致：六要素投诉日期（{comp_dt.isoformat()}）早于卷内业务办理日期（{handle_dt.isoformat()}），存在时间倒置。",
                    action_hint="请核实办理日期与投诉日期录入是否有误，或是否错配历史业务受理单。",
                )
            )
        else:
            checks.append(
                PrecheckCheckItem(
                    check_id="SIX-DATE-ORDER",
                    dimension="SIX_ELEMENTS",
                    title="六要素投诉日期与业务办理日期时序一致性",
                    status="PASS",
                    severity="MEDIUM",
                    detail=f"时序正常：业务办理日期（{handle_dt.isoformat()}）早于或等于投诉日期（{comp_dt.isoformat()}）。",
                )
            )

    # 4. 涉及业务名称与卷内材料一致性
    if se.business_involved.strip():
        biz = se.business_involved.strip()
        tokens = [t for t in re.split(r"[\s、,，/]+", biz) if len(t) >= 2]
        if tokens and any(t in all_text for t in tokens):
            checks.append(
                PrecheckCheckItem(
                    check_id="SIX-BIZ-MATCH",
                    dimension="SIX_ELEMENTS",
                    title="六要素涉及业务与卷内凭证一致性",
                    status="PASS",
                    severity="MEDIUM",
                    detail=f"涉及业务「{mask_sensitive_text(biz)}」在卷内材料中有对应记载。",
                )
            )
        else:
            inconsistency_count += 1
            checks.append(
                PrecheckCheckItem(
                    check_id="SIX-BIZ-MATCH",
                    dimension="SIX_ELEMENTS",
                    title="六要素涉及业务与卷内凭证一致性",
                    status="FAIL",
                    severity="HIGH",
                    detail=f"明显不一致：六要素填写的涉及业务「{mask_sensitive_text(biz)}」在卷内报告及附件识别文本中未检出，请排查是否张冠李戴或漏传凭证。",
                    action_hint="请对照原件核对业务名称或补传对应业务受理单。",
                )
            )

    # 5. 检查卷内低清晰度附件提醒（红线#3 看不清）
    blurry = [
        a for a in attachments
        if a.get("evidence_status") == "RECOG_FAILED" or (a.get("image_quality") and not a["image_quality"].get("passed", True))
    ]
    if blurry:
        checks.append(
            PrecheckCheckItem(
                check_id="INV-IMG-BLUR",
                dimension="INVALID_PROOF",
                title="无效举证截图清晰度复核（红线#3）",
                status="PENDING_VERIFY",
                severity="MEDIUM",
                detail=f"检出 {len(blurry)} 份附件清晰度不足或识别失败，提交监管可能导致无效举证被退回。",
                missing_category="UNREADABLE",
                action_hint="请重新导出高清系统原图替换模糊截图。",
            )
        )

    # ==================== D. 综合辅助建议（严格非终裁，仅辅助参考） ====================
    passed_cnt = sum(1 for c in checks if c.status == "PASS")
    fail_cnt = sum(1 for c in checks if c.status == "FAIL")
    pending_cnt = sum(1 for c in checks if c.status == "PENDING_VERIFY")

    if hard_contradiction:
        advisory = InvalidPrecheckAdvisory.SUGGEST_REJECT_INVALID_CLAIM_USE_NORMAL_REPORT.value
        advisory_label = "不建议提无效举证（存在实质矛盾，建议改出定责/转办报告）"
    elif fail_cnt > 0 or pending_cnt > 0:
        advisory = InvalidPrecheckAdvisory.SUGGEST_SUPPLEMENT_PROOF.value
        advisory_label = "建议先补证/核正不一致项后再决定是否提交无效举证"
    else:
        advisory = InvalidPrecheckAdvisory.SUGGEST_SUBMIT_INVALID_PROOF.value
        advisory_label = "无效举证要点与六要素核验一致，可经人工审核后提交监管认定"

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return InvalidPrecheckReport(
        precheck_id=f"prechk_{uuid.uuid4().hex[:10]}",
        case_id=case_id,
        province_code=prov,
        source_channel=ch,
        claim_type=ctype.value,
        claim_type_label=meta["label"],
        advisory=advisory,
        advisory_label=advisory_label,
        regulatory_boundary_notice="申诉是否有效由工信部/监管方正式认定；本结果仅为内部前置复核辅助建议，不替代人工审核与监管回执。",
        passed_count=passed_cnt,
        fail_count=fail_cnt,
        pending_count=pending_cnt,
        inconsistency_count=inconsistency_count,
        checks=checks,
        expert_escalation_notes=expert_notes,
        generation_ms=elapsed_ms,
        created_at=now_iso,
    )
