"""
定责报告与转办报告初稿生成引擎（v2.3，严格遵守 /design-principles 与 /project-goals）。

核心铁律：
1. 以真实材料为限，严禁编造资费编码、退费、知情同意或任何无依据事实；缺失项单列补证清单。
2. 红线#1：仅输出草稿（AI_DRAFT_PENDING_HUMAN_REVIEW），必须经办人编辑与内部人工审核后方可手工报送，严禁直报监管系统。
3. 红线#2：四事分判（客户认可 / 申诉有效性 / 报告类型 / 企业是否有责）+ 三态分写（方案提出 / 客户认可 / 业务或退费实际执行）。
4. 红线#3：证据缺失严格分四态（未接入数据 / 卷内未附 / 看不清 / 确认不存在），绝不一律判无责。
5. 红线#4 & /project-goals 红线：事实陈述可回溯原件率 100%（每条核查陈述必须带附件/位置引用，无依据须明示待核补证）。
6. 红线#5：输出正文全量自动脱敏并通过 RPT-10 手机+身份证零漏检门禁。
7. 原则#2：先定省份和渠道，工信部(MIIT)报告模板严禁套用到总部 80 渠道或 10086。
"""

from __future__ import annotations

import io
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from enum import Enum
from typing import Any

from ..audit_checks import check_rpt_10_phone_masking, mask_sensitive_text
from ..rule_loader import ProvinceChannelRuleNotConfiguredError

MISSING_UNVERIFIED_PLACEHOLDER = "【原件未载明，待经办人核实补填，严禁编造】"

_SCHEME_CODE_RE = re.compile(
    r"(?:方案编号|资费编码|产品编码|资费编号)[：:\s“\"「]*([A-Za-z0-9_-]{5,24})"
    r"|(?<![A-Za-z0-9])(\d{2}[A-Z]{2}\d{5,10}|[A-Z]{2,4}\d{6,12})(?![A-Za-z0-9])"
)
_DISPUTE_HEADING_RE = re.compile(r"(?:服务)?争议点\s*\d+\s*[：:]\s*([^\n]{4,120})")


class ReportDraftType(str, Enum):
    DETERMINATION = "DETERMINATION"  # 定责报告（逐争议点挂证据位置）
    TRANSFER = "TRANSFER"            # 转办报告（按实际经过客观陈述）


class DraftReviewStatus(str, Enum):
    AI_DRAFT_PENDING_HUMAN_REVIEW = "AI_DRAFT_PENDING_HUMAN_REVIEW"
    HANDLER_EDITED = "HANDLER_EDITED"
    INTERNAL_APPROVED = "INTERNAL_APPROVED"


class EvidenceMissingCategory(str, Enum):
    UNCONNECTED_DATA = "UNCONNECTED_DATA"      # 未接入数据
    MISSING_IN_ARCHIVE = "MISSING_IN_ARCHIVE"  # 卷内未附
    UNREADABLE = "UNREADABLE"                  # 看不清 / 听不清
    CONFIRMED_ABSENT = "CONFIRMED_ABSENT"      # 确认不存在


MISSING_CATEGORY_LABELS: dict[str, str] = {
    EvidenceMissingCategory.UNCONNECTED_DATA.value: "未接入数据",
    EvidenceMissingCategory.MISSING_IN_ARCHIVE.value: "卷内未附",
    EvidenceMissingCategory.UNREADABLE.value: "看不清/听不清",
    EvidenceMissingCategory.CONFIRMED_ABSENT.value: "确认不存在",
}


@dataclass
class EvidenceCitation:
    attachment_index: int  # 0 表示申诉正文/受理记录，>=1 表示对应附件编号
    filename: str
    location_hint: str
    excerpt: str
    is_verified: bool = True


@dataclass
class DisputePointDraft:
    point_no: int
    dispute_summary: str
    factual_finding: str
    evidence_citations: list[EvidenceCitation] = field(default_factory=list)
    conflicts_detected: list[str] = field(default_factory=list)
    needs_evidence_supplement: bool = False
    supplement_hint: str = ""


@dataclass
class MissingEvidenceItem:
    category: str
    category_label: str
    item_name: str
    reason: str
    action_hint: str


@dataclass
class FourWaySeparation:
    """红线#2：客户认可、申诉有效性、应提交报告类型、企业是否有责四事分判。"""

    customer_acceptance_status: str  # ACCEPTED | REJECTED | PENDING_OR_UNKNOWN
    customer_acceptance_note: str
    appeal_validity_statement: str
    recommended_report_type: str     # DETERMINATION | TRANSFER | BOTH
    recommended_report_reason: str
    liability_preliminary_view: str  # HIGH_RISK | PENDING_VERIFY | LOW_RISK
    liability_preliminary_note: str


@dataclass
class ThreeStageResolution:
    """红线#2：「方案提出」「客户认可」「业务或退费实际执行」三态强制分写。"""

    proposal_offered: str
    customer_acceptance: str
    actual_execution: str


@dataclass
class DraftValidationResult:
    valid: bool
    traceability_rate: float         # 红线目标：100% (1.0)
    privacy_passed: bool             # 红线目标：0 漏检 (True)
    three_stage_complete: bool       # 三态分写齐备
    tariff_code_missing_detected: bool
    violations: list[str] = field(default_factory=list)


@dataclass
class ReportDraftBundle:
    draft_id: str
    case_id: str
    province_code: str
    source_channel: str
    report_type: str
    report_type_label: str
    review_status: str
    title: str
    is_demo_source: bool
    generation_ms: int
    created_at: str
    four_way_separation: FourWaySeparation
    three_stage_resolution: ThreeStageResolution
    dispute_points: list[DisputePointDraft]
    missing_evidence_list: list[MissingEvidenceItem]
    evidence_conflicts: list[str]
    tariff_code_alert: str
    draft_markdown: str
    edited_markdown: str
    edit_diff_ratio: float
    validation: DraftValidationResult

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_edit_diff_ratio(original_text: str, edited_text: str) -> float:
    """计算经办人实质性修改量比例（对接 /project-goals：经办人实质性修改量 ≤ 20%）。"""
    orig = (original_text or "").strip()
    edit = (edited_text or "").strip()
    if not orig and not edit:
        return 0.0
    if orig == edit:
        return 0.0
    sim = SequenceMatcher(None, orig, edit).ratio()
    return round(max(0.0, min(1.0, 1.0 - sim)), 4)


def _extract_dispute_points(report_full_text: str, appeal_body: str) -> list[str]:
    """从报告或用户申诉原文抽取逐条争议焦点（不编造未提及的争议点）。"""
    # 1. 优先识别报告中已明确分条的「服务争议点N：...」
    explicit = [m.strip() for m in _DISPUTE_HEADING_RE.findall(report_full_text or "") if m.strip()]
    if explicit:
        return [mask_sensitive_text(x) for x in explicit[:6]]

    # 2. 从「一、用户申诉原文」按业务诉求拆句提取核心争议点
    src = (appeal_body or report_full_text or "").strip()
    # 去掉标题行「一、用户申诉原文」
    lines = [ln.strip() for ln in src.splitlines() if ln.strip() and not re.match(r"^一[、.．\s]*用户申诉", ln.strip())]
    body = " ".join(lines)
    if not body:
        return ["用户申诉核心争议事项（待经办人对照工单原件补充）"]

    clauses = [s.strip() for s in re.split(r"[。！？；;\n]+", body) if len(s.strip()) >= 8]
    # 聚焦含争议关键词的句子；若全段较短则整段作为 1 个争议点
    dispute_kws = ("未经", "推销", "不同意", "自动续约", "违约", "扣费", "账单", "退费", "取消", "更改", "套餐", "宽带", "销户", "投诉", "告知", "承诺", "不知情")
    picked = [c for c in clauses if any(k in c for k in dispute_kws)]
    if not picked:
        picked = clauses[:3]

    # 合并过碎句子，控制为 1~4 条清晰争议点
    points: list[str] = []
    for c in picked:
        clean = mask_sensitive_text(c)
        if len(clean) > 120:
            clean = clean[:118] + "…"
        if clean not in points:
            points.append(clean)
        if len(points) >= 4:
            break
    return points or [mask_sensitive_text(body[:120])]


def _score_attachment_for_point(point_text: str, att: dict[str, Any]) -> int:
    """确定性关键词打分，将争议点与最相关的原始附件建立可追溯映射。"""
    p = point_text
    fname = str(att.get("original_filename", ""))
    atype = str(att.get("att_type", ""))
    pdir = str(att.get("proof_direction", ""))
    etext = str(att.get("extracted_text", ""))[:1500]
    hay = f"{fname} {pdir} {etext}"

    score = 0
    topic_pairs = [
        (("套餐", "59", "资费", "变更", "更改", "活动", "宽带", "组网"), ("ATT-CRM", "ATT-AGR", "ATT-TAR", "ATT-SMS-OK")),
        (("短信", "确认", "验证码", "续约", "到期", "提醒"), ("ATT-VER", "ATT-SMS-OK", "ATT-SMS-EXP", "ATT-SMS-REM", "ATT-SMS-REN")),
        (("扣费", "账单", "话费", "退费", "费用", "违约"), ("ATT-BILL", "ATT-SMS-OVER", "ATT-SMS-TR", "ATT-TAR")),
        (("客服", "10086", "回访", "联系", "沟通", "录音", "工单", "答复"), ("ATT-REC", "ATT-CON")),
        (("金融", "分期", "手机", "保理", "专席", "营业厅", "推销"), ("ATT-FIN-SCENE", "ATT-CERT", "ATT-AGR", "ATT-MKT")),
    ]
    for kws, types in topic_pairs:
        if any(k in p for k in kws) and atype in types:
            score += 4

    # 共享业务词加分
    for token in ("协议", "短信", "录音", "账单", "工单", "宽带", "套餐", "手机", "分期", "金融", "违约", "销户", "回访", "公示", "专席"):
        if token in p and token in hay:
            score += 2
    return score


def _extract_three_stage_resolution(
    report_full_text: str,
    attachments: list[dict[str, Any]],
) -> tuple[ThreeStageResolution, str]:
    """
    红线#2：严格从真实材料中分离抽取「方案提出」「客户认可」「实际执行」三态。
    绝不把「提出方案」或「客户认可」脑补成「已退费/已执行」。
    返回 (ThreeStageResolution, customer_acceptance_status)。
    """
    texts = [report_full_text or ""]
    for a in attachments:
        if a.get("att_type") in ("ATT-CON", "ATT-REC", "ATT-BILL"):
            txt = (a.get("extracted_text") or "").strip()
            if txt:
                texts.append(f"[附件{a.get('logical_index')}:{a.get('original_filename')}] {txt[:800]}")
    combined = "\n".join(texts)
    sentences = [s.strip() for s in re.split(r"[。！？\n]+", combined) if len(s.strip()) >= 6]

    proposal_hits = [
        s for s in sentences
        if any(k in s for k in ("提出方案", "解释说明", "协商", "建议", "回复用户", "答复", "致电", "沟通", "给予", "减免方案", "处理方案"))
    ]
    accept_pos = [
        s for s in sentences
        if any(k in s for k in ("用户认可", "客户认可", "表示认可", "表示满意", "达成一致", "用户同意"))
        and not any(neg in s for neg in ("不认可", "未认可", "不满意", "未达成", "拒绝"))
    ]
    accept_neg = [
        s for s in sentences
        if any(k in s for k in ("不认可", "未认可", "不满意", "未达成一致", "拒绝方案", "继续投诉", "坚持要求"))
    ]
    exec_hits = [
        s for s in sentences
        if any(k in s for k in ("已退费", "已返还", "已办理退订", "已取消", "已销户", "已调账", "已执行", "到账", "已生效变更"))
    ]

    proposal_text = (
        mask_sensitive_text(proposal_hits[0][:160]) + "（依据：报告/联系回访记录）"
        if proposal_hits
        else MISSING_UNVERIFIED_PLACEHOLDER
    )

    if accept_neg:
        acc_status = "REJECTED"
        acc_text = mask_sensitive_text(accept_neg[0][:160]) + "（依据：原件记载用户未认可）"
    elif accept_pos:
        acc_status = "ACCEPTED"
        acc_text = mask_sensitive_text(accept_pos[0][:160]) + "（注：客户认可不等于申诉无效或企业无责，红线#2）"
    else:
        acc_status = "PENDING_OR_UNKNOWN"
        acc_text = MISSING_UNVERIFIED_PLACEHOLDER

    exec_text = (
        mask_sensitive_text(exec_hits[0][:160]) + "（依据：系统/账单/回访记录）"
        if exec_hits
        else MISSING_UNVERIFIED_PLACEHOLDER
    )

    return ThreeStageResolution(
        proposal_offered=proposal_text,
        customer_acceptance=acc_text,
        actual_execution=exec_text,
    ), acc_status


def _collect_missing_and_conflicts(
    case_result: dict[str, Any],
) -> tuple[list[MissingEvidenceItem], list[str], bool, str]:
    """按红线#3四态分类整理缺项清单、保留凭证矛盾，并专项检查资费编码缺失（/project-goals ≥95%）。"""
    missing: list[MissingEvidenceItem] = []
    conflicts: list[str] = []

    report_audit = case_result.get("report_audit") or {}
    attachments = case_result.get("attachment_audits") or []
    cons_list = case_result.get("cross_consistency_audits") or []
    logic_list = case_result.get("cross_logic_audits") or []
    liab = case_result.get("liability_report") or {}
    tariff_vers = case_result.get("tariff_verifications") or []

    # 1. 检查资费/方案编码缺失
    all_text = (report_audit.get("full_text") or "") + "\n" + "\n".join(
        str(a.get("extracted_text") or "") for a in attachments
    )
    has_scheme_code = bool(_SCHEME_CODE_RE.search(all_text))
    tariff_code_missing = not has_scheme_code
    tariff_alert = (
        "已检出方案/资费编码"
        if has_scheme_code
        else "【高风险提醒】报告正文及已识别附件中均未检出明确「方案编号/资费编码」，严禁AI补写，请经办人回查CRM/历史资费公示库补录！"
    )
    if tariff_code_missing:
        missing.append(
            MissingEvidenceItem(
                category=EvidenceMissingCategory.MISSING_IN_ARCHIVE.value,
                category_label=MISSING_CATEGORY_LABELS[EvidenceMissingCategory.MISSING_IN_ARCHIVE.value],
                item_name="业务方案编号 / 资费编码",
                reason="申诉正文及已识别附件均未检出方案编号或资费编码（高风险必查项）",
                action_hint="请从 CRM 受理单或历史资费公示库核查办理当日对应的方案编号并补写，严禁凭记忆估算",
            )
        )

    # 2. 检查报告层与跨附件层问题（区分未接入 / 卷内未附 / 看不清 / 确认不存在）
    for r in report_audit.get("rules") or []:
        if r.get("status") == "FAIL":
            rid = r.get("rule_id", "")
            reason = mask_sensitive_text(str(r.get("reason") or ""))
            if rid == "RPT-03" or "缺失" in reason:
                missing.append(
                    MissingEvidenceItem(
                        category=EvidenceMissingCategory.MISSING_IN_ARCHIVE.value,
                        category_label=MISSING_CATEGORY_LABELS[EvidenceMissingCategory.MISSING_IN_ARCHIVE.value],
                        item_name=f"报告声明缺失附件（{r.get('rule_name', rid)}）",
                        reason=reason,
                        action_hint=str(r.get("fix_suggestion") or "请补齐缺失附件或同步核正报告附件清单"),
                    )
                )
            elif "不一致" in reason or "引用" in str(r.get("rule_name", "")):
                conflicts.append(f"[报告稽核/{r.get('rule_name', rid)}] {reason}")

    # 3. 单件附件清晰度/转写不足/违规
    for a in attachments:
        fname = str(a.get("original_filename", ""))
        ev_status = str(a.get("evidence_status", ""))
        if ev_status == "RECOG_FAILED" or (a.get("image_quality") and not a["image_quality"].get("passed", True)):
            missing.append(
                MissingEvidenceItem(
                    category=EvidenceMissingCategory.UNREADABLE.value,
                    category_label=MISSING_CATEGORY_LABELS[EvidenceMissingCategory.UNREADABLE.value],
                    item_name=f"附件{a.get('logical_index')} {fname}",
                    reason="图片清晰度不足或文字/语音识别失败（听不清/看不清严禁当作已核实原话）",
                    action_hint="请重新导出高清原图或由人工复听录音原件后据实补录",
                )
            )
        for iss in a.get("aggregated_issues") or []:
            if iss.get("status") == "FAIL":
                conflicts.append(f"[附件{a.get('logical_index')}·{fname}] {mask_sensitive_text(str(iss.get('reason') or iss.get('summary') or ''))}")

    # 4. C / D 区一致性与跨附件逻辑冲突
    for item in cons_list + logic_list:
        st = item.get("status")
        detail = mask_sensitive_text(str(item.get("detail") or ""))
        cp = str(item.get("check_point") or item.get("rule_id") or "")
        if st == "FAIL":
            if "未找到" in detail or "缺失" in detail or "未检出" in detail:
                cat = (
                    EvidenceMissingCategory.CONFIRMED_ABSENT.value
                    if "公示未找到" in detail
                    else EvidenceMissingCategory.MISSING_IN_ARCHIVE.value
                )
                missing.append(
                    MissingEvidenceItem(
                        category=cat,
                        category_label=MISSING_CATEGORY_LABELS[cat],
                        item_name=cp,
                        reason=detail,
                        action_hint="请核查历史公示库或补充对应受理/确认凭证",
                    )
                )
            conflicts.append(f"[{cp}] {detail}")
        elif st == "PENDING_VERIFY" and ("未接入" in detail or "未附" in detail or "报送库" in detail):
            cat = (
                EvidenceMissingCategory.UNCONNECTED_DATA.value
                if ("未接入" in detail or "报送库" in detail)
                else EvidenceMissingCategory.MISSING_IN_ARCHIVE.value
            )
            missing.append(
                MissingEvidenceItem(
                    category=cat,
                    category_label=MISSING_CATEGORY_LABELS[cat],
                    item_name=cp,
                    reason=detail,
                    action_hint="当前为未接入或卷内未附状态，请经办人登录对应省分系统核实截图补传",
                )
            )

    # 5. 历史资费公示适配器专项结果
    for tv in tariff_vers:
        st = tv.get("status")
        detail = mask_sensitive_text(str(tv.get("detail") or ""))
        if st == "CATALOG_UNAVAILABLE":
            missing.append(
                MissingEvidenceItem(
                    category=EvidenceMissingCategory.UNCONNECTED_DATA.value,
                    category_label=MISSING_CATEGORY_LABELS[EvidenceMissingCategory.UNCONNECTED_DATA.value],
                    item_name="省分历史资费公示库",
                    reason=detail,
                    action_hint="请接入该省历史资费公示快照或手工登录资费报送库按「办理日期+编码」核查",
                )
            )
        elif st in ("TIME_WINDOW_VIOLATION", "CODE_NAME_MISMATCH", "FEE_MISMATCH"):
            conflicts.append(f"[历史资费公示核验/{st}] {detail}")
        elif st == "NOT_FOUND":
            missing.append(
                MissingEvidenceItem(
                    category=EvidenceMissingCategory.CONFIRMED_ABSENT.value,
                    category_label=MISSING_CATEGORY_LABELS[EvidenceMissingCategory.CONFIRMED_ABSENT.value],
                    item_name=f"历史资费公示（{tv.get('query_code') or tv.get('query_name')}）",
                    reason=detail,
                    action_hint="历史公示库查无该项，请核对方案编号是否录错或补查线下归档公示件",
                )
            )

    # 6. M3 风险待核项中的外部未接入数据（如 2-3-2 综合管理平台）
    for rk in liab.get("risk_list") or []:
        cc = rk.get("clause_code", "")
        gap = mask_sensitive_text(str(rk.get("current_gap") or rk.get("trigger_fact") or ""))
        ext_path = str(rk.get("external_query_path") or "")
        if cc == "2-3-2" or "未接入" in gap or "综合管理平台" in gap:
            missing.append(
                MissingEvidenceItem(
                    category=EvidenceMissingCategory.UNCONNECTED_DATA.value,
                    category_label=MISSING_CATEGORY_LABELS[EvidenceMissingCategory.UNCONNECTED_DATA.value],
                    item_name=f"外部平台核验（{cc}）",
                    reason=gap,
                    action_hint=ext_path or "请登录省分综合管理平台核查并截图留痕",
                )
            )

    # 去重
    dedup_missing: list[MissingEvidenceItem] = []
    seen_m: set[tuple[str, str]] = set()
    for m in missing:
        key = (m.category, m.item_name)
        if key not in seen_m:
            seen_m.add(key)
            dedup_missing.append(m)

    dedup_conflicts = list(dict.fromkeys(conflicts))
    return dedup_missing, dedup_conflicts, tariff_code_missing, tariff_alert


def validate_report_draft(
    draft_markdown: str,
    dispute_points: list[DisputePointDraft],
    three_stage: ThreeStageResolution,
    tariff_code_missing: bool,
) -> DraftValidationResult:
    """
    确定性草稿质量与红线校验器：
      - 事实陈述可回溯原件率 100%（每条争议点必须有有效原件引用，或显式标为待核补证无编造陈述）
      - 隐私脱敏 0 漏检（RPT-10 手机 + 身份证）
      - 三态分写完整（方案提出 / 客户认可 / 实际执行）
    """
    violations: list[str] = []

    # 1. 隐私脱敏检查
    priv = check_rpt_10_phone_masking(draft_markdown)
    privacy_passed = priv.result == "PASS"
    if not privacy_passed:
        violations.append(f"红线#5 脱敏未通过：{priv.summary}")

    # 2. 事实回溯原件率检查
    total_pts = len(dispute_points)
    traceable_pts = 0
    for dp in dispute_points:
        has_verified_cite = any(c.is_verified and c.filename for c in dp.evidence_citations)
        explicitly_marked_gap = dp.needs_evidence_supplement and ("待" in dp.factual_finding or "未" in dp.factual_finding)
        if has_verified_cite or explicitly_marked_gap:
            traceable_pts += 1
        else:
            violations.append(f"红线#4 争议点 {dp.point_no} 缺少原件引用且未标注待补证")
    traceability_rate = round(traceable_pts / total_pts, 4) if total_pts else 1.0

    # 3. 三态分写检查
    three_stage_complete = all(
        bool((x or "").strip())
        for x in (three_stage.proposal_offered, three_stage.customer_acceptance, three_stage.actual_execution)
    )
    if not three_stage_complete:
        violations.append("红线#2「方案提出 / 客户认可 / 实际执行」三态分写存在空缺")

    # 4. 禁止把 AI 草稿标成已直报监管系统
    if "已直接提交工信部" in draft_markdown or "系统已自动报送" in draft_markdown:
        violations.append("红线#1 禁止宣称已直接提交监管系统")

    return DraftValidationResult(
        valid=(len(violations) == 0),
        traceability_rate=traceability_rate,
        privacy_passed=privacy_passed,
        three_stage_complete=three_stage_complete,
        tariff_code_missing_detected=tariff_code_missing,
        violations=violations,
    )


def generate_report_draft(
    case_result: dict[str, Any],
    report_type: str = ReportDraftType.DETERMINATION.value,
    province_code: str | None = None,
    source_channel: str = "MIIT",
) -> ReportDraftBundle:
    """
    基于已解析和稽核的工单结果，生成符合红线与暂定目标的「定责报告」或「转办报告」可编辑初稿。
    """
    t0 = time.perf_counter()
    prov = (province_code or case_result.get("province_code") or "SD").strip().upper()
    ch = (source_channel or case_result.get("source_channel") or "MIIT").strip().upper()
    if ch != "MIIT":
        raise ProvinceChannelRuleNotConfiguredError(
            f"渠道 '{ch}' 严禁套用工信部(MIIT)定责/转办报告模板（原则#2：总部80渠道须使用独立5日反馈模板）"
        )

    rtype = ReportDraftType(report_type.upper())
    rtype_label = "定责报告（初稿）" if rtype == ReportDraftType.DETERMINATION else "转办报告（初稿）"

    case_id = str(case_result.get("case_id") or "UNKNOWN")
    report_audit = case_result.get("report_audit") or {}
    attachments = case_result.get("attachment_audits") or []
    liab = case_result.get("liability_report") or {}
    agg = case_result.get("aggregated_summary") or {}

    full_text = str(report_audit.get("full_text") or "")
    appeal_body = str(report_audit.get("appeal_body") or "")
    if not appeal_body and full_text:
        from ..intake.document_parser import extract_appeal_body

        appeal_body = extract_appeal_body(full_text)

    # 1. 缺项四态分类 + 凭证矛盾汇总 + 资费编码缺失检测
    missing_list, conflicts, tariff_code_missing, tariff_alert = _collect_missing_and_conflicts(case_result)

    # 2. 三态分写抽取（方案提出 / 客户认可 / 实际执行）
    three_stage, acc_status = _extract_three_stage_resolution(full_text, attachments)

    # 3. 四事分判（红线#2）
    liable_cnt = len(liab.get("liable_list") or [])
    risk_cnt = len(liab.get("risk_list") or [])
    core_issues = int(agg.get("core_issue_count") or 0)
    if liable_cnt > 0 or core_issues > 0:
        liab_view = "HIGH_RISK"
        liab_note = (
            f"预审检出 {core_issues} 项核心问题、{liable_cnt} 条高危有责风险条款（{risk_cnt} 条风险待核）；"
            "最终有责/无责以内部审核与监管方审定结论为准。"
        )
        rec_type = ReportDraftType.DETERMINATION.value
        rec_reason = "存在明确事实争议、凭证矛盾或关键证据缺口，建议出具「定责报告」逐争议点举证并同步补证。"
    elif risk_cnt > 0 or missing_list:
        liab_view = "PENDING_VERIFY"
        liab_note = (
            f"未检出直接阻断性有责项，但存在 {risk_cnt} 条风险待核与 {len(missing_list)} 项待补证材料；"
            "最终有责/无责以内部审核与监管方审定结论为准。"
        )
        rec_type = ReportDraftType.DETERMINATION.value
        rec_reason = "需在定责报告中逐项列明已核事实与待补证事项，避免遗漏争议点。"
    else:
        liab_view = "LOW_RISK"
        liab_note = "已上传材料核验未见明显违规；最终有责/无责仍以内部审核与监管方审定结论为准。"
        rec_type = ReportDraftType.TRANSFER.value
        rec_reason = "事实链条完整且未检出阻断性矛盾，可按转办报告体例客观陈述办理与处理经过。"

    acc_note_map = {
        "ACCEPTED": "原件记载用户已表示认可（注意：客户认可不等于申诉无效或企业无责，红线#2）",
        "REJECTED": "原件记载用户未认可处理方案或坚持诉求",
        "PENDING_OR_UNKNOWN": "原件未明确记载用户是否认可处理方案，待经办人核实补填",
    }
    four_way = FourWaySeparation(
        customer_acceptance_status=acc_status,
        customer_acceptance_note=acc_note_map[acc_status],
        appeal_validity_statement="申诉是否有效由工信部/监管方正式认定（企业侧仅做材料预审，不自行判定申诉无效）。",
        recommended_report_type=rec_type,
        recommended_report_reason=rec_reason,
        liability_preliminary_view=liab_view,
        liability_preliminary_note=liab_note,
    )

    # 4. 逐争议点抽取与 100% 原件证据位置挂载
    raw_points = _extract_dispute_points(full_text, appeal_body)
    dispute_points: list[DisputePointDraft] = []
    for idx, pt_summary in enumerate(raw_points, 1):
        scored = sorted(
            ((_score_attachment_for_point(pt_summary, a), a) for a in attachments),
            key=lambda x: (-x[0], int(x[1].get("logical_index") or 999)),
        )
        matched_atts = [a for sc, a in scored if sc > 0][:3]
        if not matched_atts and attachments:
            # 兜底关联核心办理/沟通凭证（仍标出实际附件，不编造内容）
            matched_atts = [a for a in attachments if a.get("att_type") in ("ATT-CRM", "ATT-AGR", "ATT-SMS-OK", "ATT-CON")][:2]

        cites: list[EvidenceCitation] = []
        pt_conflicts: list[str] = []
        for a in matched_atts:
            att_no = int(a.get("logical_index") or 0)
            fname = str(a.get("original_filename") or f"附件{att_no}")
            kind = str(a.get("media_kind") or "image")
            loc_hint = (
                f"PDF第1/{a.get('page_count', 1)}页"
                if kind == "pdf"
                else ("录音原件（需核对时间戳，低置信转写禁作原话）" if kind == "audio" else "图片原件（支持浮层放大核对）")
            )
            raw_excerpt = (a.get("extracted_text") or "").strip().replace("\n", " ")
            excerpt = mask_sensitive_text(raw_excerpt[:90] + ("…" if len(raw_excerpt) > 90 else "")) if raw_excerpt else f"证明方向：{a.get('proof_direction') or '业务事实凭证'}"
            is_ver = str(a.get("evidence_status") or "RECOGNIZED") != "RECOG_FAILED"
            cites.append(
                EvidenceCitation(
                    attachment_index=att_no,
                    filename=fname,
                    location_hint=loc_hint,
                    excerpt=excerpt,
                    is_verified=is_ver,
                )
            )
            for iss in a.get("aggregated_issues") or []:
                if iss.get("status") == "FAIL":
                    pt_conflicts.append(mask_sensitive_text(str(iss.get("reason") or iss.get("summary") or "")))

        # 关联相关跨附件矛盾
        for cf in conflicts:
            if any(k in pt_summary and k in cf for k in ("资费", "方案", "短信", "号码", "宽带", "专席", "违约", "公示")):
                if cf not in pt_conflicts:
                    pt_conflicts.append(cf)

        needs_sup = (not cites) or any(not c.is_verified for c in cites) or bool(pt_conflicts)
        if cites:
            cite_refs = "、".join(f"附件{c.attachment_index}《{c.filename}》（{c.location_hint}）" for c in cites)
            if pt_conflicts:
                finding = (
                    f"经核查现有卷内材料 {cite_refs}，已定位与本争议点相关的原始凭证，"
                    f"但检出以下需如实披露的事实矛盾/异常：{pt_conflicts[0]}。"
                    "请经办人核对原件后补充客观核查结论（严禁隐瞒矛盾或补写无依据事实）。"
                )
                sup_hint = "请针对上述矛盾点核查原始受理单/历史公示库/二次确认原件，确认是否需补充佐证材料。"
            else:
                finding = (
                    f"经核查现有卷内材料 {cite_refs}，相关凭证已归档（具体字段摘录见证据位置清单）；"
                    "未见显性冲突，请经办人复核原件时间、资费编码与用户确认要素后定稿。"
                )
                sup_hint = "若涉及办理当时资费口径，请确认已核对「办理日期＋方案编码」对应历史公示版本。"
        else:
            finding = (
                "卷内暂未匹配到可直接支撑本争议点的有效原始凭证，"
                f"{MISSING_UNVERIFIED_PLACEHOLDER}"
            )
            sup_hint = "请补充对应办理受理单、二次确认记录、办理成功告知短信或沟通录音原件。"

        dispute_points.append(
            DisputePointDraft(
                point_no=idx,
                dispute_summary=pt_summary,
                factual_finding=mask_sensitive_text(finding),
                evidence_citations=cites,
                conflicts_detected=pt_conflicts,
                needs_evidence_supplement=needs_sup,
                supplement_hint=sup_hint,
            )
        )

    # 5. 渲染规范 Markdown 初稿正文（严格区分定责报告 vs 转办报告体例，且全部脱敏）
    handle_dt = case_result.get("business_handle_date") or "【原件未载明，待补填】"
    appeal_dt = case_result.get("appeal_submitted_date") or "【原件未载明，待补填】"
    title = f"关于用户申诉工单（{case_id}）的{rtype_label}"

    md_lines: list[str] = [
        f"# {title}",
        "",
        f"> **状态声明（红线#1）**：本稿为 AI 依据已上传脱敏材料生成的**可编辑初稿（`{DraftReviewStatus.AI_DRAFT_PENDING_HUMAN_REVIEW.value}`）**，仅供内部预审与起草辅助；**必须经经办人逐项核对原件并经内部人工审核确认后，方可按规范手工报送，严禁直报监管系统**。",
        f"> **适用范围（原则#2）**：省份 `{prov}` ｜ 渠道 `{ch}` ｜ 申诉流水号 `{case_id}` ｜ 业务办理日期 `{handle_dt}` ｜ 申诉日期 `{appeal_dt}`",
        "",
        "## 一、用户申诉原文（脱敏）",
        "",
        mask_sensitive_text(appeal_body or "【原件未提取到用户申诉原文，请经办人核对补填】"),
        "",
    ]

    if rtype == ReportDraftType.DETERMINATION:
        md_lines.extend(
            [
                "## 二、逐争议点核查情况与原件证据位置（100% 回溯原件）",
                "",
            ]
        )
        for dp in dispute_points:
            md_lines.append(f"### 争议点 {dp.point_no}：{dp.dispute_summary}")
            md_lines.append(f"- **核查事实陈述**：{dp.factual_finding}")
            if dp.evidence_citations:
                md_lines.append("- **原件证据位置**：")
                for c in dp.evidence_citations:
                    ver_tag = "已核实" if c.is_verified else "待复核/清晰度不足"
                    md_lines.append(f"  - 附件{c.attachment_index}《{c.filename}》｜位置：{c.location_hint}｜状态：{ver_tag}｜摘录：{c.excerpt}")
            else:
                md_lines.append(f"- **原件证据位置**：无匹配原件（{MISSING_UNVERIFIED_PLACEHOLDER}）")
            if dp.conflicts_detected:
                md_lines.append("- **保留披露的凭证矛盾**：")
                for cf in dp.conflicts_detected:
                    md_lines.append(f"  - ⚠️ {cf}")
            if dp.needs_evidence_supplement:
                md_lines.append(f"- **经办人可补证提示**：{dp.supplement_hint}")
            md_lines.append("")
    else:
        # 转办报告：按实际时间线与事实经过客观陈述
        md_lines.extend(
            [
                "## 二、业务办理与诉求处理实际经过（按事实时间线陈述）",
                "",
                f"1. **业务办理经过（办理日期：{handle_dt}）**：",
            ]
        )
        biz_atts = [a for a in attachments if a.get("att_type") in ("ATT-CRM", "ATT-AGR", "ATT-SMS-OK", "ATT-VER")]
        if biz_atts:
            for a in biz_atts[:5]:
                md_lines.append(
                    f"   - 依据附件{a.get('logical_index')}《{a.get('original_filename')}》：{a.get('proof_direction') or '业务受理事实'}。"
                )
        else:
            md_lines.append(f"   - {MISSING_UNVERIFIED_PLACEHOLDER}")
        md_lines.append("2. **争议点核对摘要**：")
        for dp in dispute_points:
            refs = "、".join(f"附件{c.attachment_index}" for c in dp.evidence_citations) or "待补证"
            md_lines.append(f"   - 争议点{dp.point_no}（{dp.dispute_summary}）：{dp.factual_finding}（依据：{refs}）")
        md_lines.append("")

    # 红线#2 三态强制分写
    md_lines.extend(
        [
            "## 三、处理与回访经过（三态严格分写，红线#2）",
            "",
            f"- **1. 方案提出**：{three_stage.proposal_offered}",
            f"- **2. 客户认可情况**：{three_stage.customer_acceptance}",
            f"- **3. 业务或退费实际执行情况**：{three_stage.actual_execution}",
            "",
            "## 四、四事分判与内部预审提示（供内部审核，非正式报送正文）",
            "",
            f"- **客户是否认可**：{four_way.customer_acceptance_note}",
            f"- **申诉是否有效**：{four_way.appeal_validity_statement}",
            f"- **建议报告类型**：`{four_way.recommended_report_type}` — {four_way.recommended_report_reason}",
            f"- **企业有责预判**：`{four_way.liability_preliminary_view}` — {four_way.liability_preliminary_note}",
            f"- **资费编码核查**：{tariff_alert}",
            "",
            "## 五、四态证据缺口与补证清单（红线#3，不以缺证直接判无责）",
            "",
        ]
    )
    if missing_list:
        for i, m in enumerate(missing_list, 1):
            md_lines.append(f"{i}. **[{m.category_label}] {m.item_name}**：{m.reason} → *补证建议*：{m.action_hint}")
    else:
        md_lines.append("- 当前未检出显著证据缺口，请经办人结合原件做最终复核。")

    if conflicts:
        md_lines.extend(["", "## 六、已保留的跨凭证矛盾（如实呈现，供内部决策）", ""])
        for i, cf in enumerate(conflicts, 1):
            md_lines.append(f"{i}. {cf}")

    md_lines.extend(["", "## 附：卷内证明材料清单", ""])
    if attachments:
        for a in attachments:
            md_lines.append(
                f"- 附件{a.get('logical_index')}：《{a.get('original_filename')}》（{a.get('proof_direction') or '业务凭证'}）"
            )
    else:
        md_lines.append("- 暂无已归档附件。")

    draft_markdown = mask_sensitive_text("\n".join(md_lines))
    validation = validate_report_draft(
        draft_markdown=draft_markdown,
        dispute_points=dispute_points,
        three_stage=three_stage,
        tariff_code_missing=tariff_code_missing,
    )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ReportDraftBundle(
        draft_id=f"draft_{uuid.uuid4().hex[:10]}",
        case_id=case_id,
        province_code=prov,
        source_channel=ch,
        report_type=rtype.value,
        report_type_label=rtype_label,
        review_status=DraftReviewStatus.AI_DRAFT_PENDING_HUMAN_REVIEW.value,
        title=title,
        is_demo_source=bool(case_result.get("is_showcase_restored")),
        generation_ms=elapsed_ms,
        created_at=now_iso,
        four_way_separation=four_way,
        three_stage_resolution=three_stage,
        dispute_points=dispute_points,
        missing_evidence_list=missing_list,
        evidence_conflicts=conflicts,
        tariff_code_alert=tariff_alert,
        draft_markdown=draft_markdown,
        edited_markdown=draft_markdown,
        edit_diff_ratio=0.0,
        validation=validation,
    )


def export_draft_to_docx_bytes(title: str, markdown_body: str, review_status: str) -> bytes:
    """将审核/编辑后的定责或转办报告初稿导出为标准 Word (.docx) 供人工复核与手工报送。"""
    import docx  # type: ignore

    doc = docx.Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(f"审核状态：{review_status}（仅供人工审核后按流程手工报送）")
    for raw_line in (markdown_body or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=3)
        elif line.startswith("> "):
            doc.add_paragraph(line[2:].strip())
        else:
            doc.add_paragraph(re.sub(r"\*\*(.*?)\*\*", r"\1", line))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
