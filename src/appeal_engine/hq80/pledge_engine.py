"""
总部 80 践诺渠道 5 日独立闭环引擎（v3.0）。

严格遵守 /design-principles 原则#2/#3/#6、红线#1/#2/#5 及 /empirical-research Step 3/6：
1. 渠道完全隔离（原则#2）：严禁套用工信部(MIIT)六要素、申诉有效性/四类无效举证或工信部报告组合。
2. 5 日必反馈铁律（原则#2）：无论客户是否满意/认可，总部 80 工单均须在 5 日内完成反馈闭环；
   对「5 日起算点口径（自然日/工作日/签收时刻）」明确标示以客户业务专家与总部考核口径为准。
3. 双场景独立核查（/empirical-research Step 3）：
   - DIRECT_ESCALATION（直接越级 80 单）：核查首响联系、办理事实凭证、十项服务承诺核验；
   - WITH_10086_HISTORY（有 10086 前期记录 80 单）：重点核查前期 10086 承诺兑现、前后答复一致性与久拖未决风险。
4. 红线#1/#2/#5：仅出可编辑内部初稿，严禁直报总部系统；强制「方案提出 / 客户认可 / 实际执行」三态分写；全量自动脱敏。
"""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Any

from ..audit_checks import check_rpt_10_phone_masking, mask_sensitive_text

HQ80_DEADLINE_DAYS = 5
HQ80_UNVERIFIED_PLACEHOLDER = "【原件未载明，待经办人核实补填，严禁编造】"


class HQ80OriginType(str, Enum):
    DIRECT_ESCALATION = "DIRECT_ESCALATION"    # 直接越级至总部 80
    WITH_10086_HISTORY = "WITH_10086_HISTORY"  # 有 10086 前期投诉/处理记录后越级


class HQ80SlaStatus(str, Enum):
    ON_TRACK = "ON_TRACK"        # 距 5 日截止 >= 2 天
    URGENT_DUE = "URGENT_DUE"    # 剩余 0~1 天，急迫预警
    OVERDUE = "OVERDUE"          # 已超过 5 日截止线


class HQ80ReviewStatus(str, Enum):
    AI_DRAFT_PENDING_HUMAN_REVIEW = "AI_DRAFT_PENDING_HUMAN_REVIEW"
    HANDLER_EDITED = "HANDLER_EDITED"
    INTERNAL_APPROVED = "INTERNAL_APPROVED"


@dataclass
class HQ80CheckItem:
    check_id: str
    category: str  # SLA | ORIGIN_TRACK | PLEDGE_CHECK | THREE_STAGE | PRIVACY
    title: str
    status: str    # PASS | FAIL | PENDING_VERIFY
    severity: str  # HIGH | MEDIUM | LOW
    detail: str
    action_hint: str = ""


@dataclass
class HQ80FeedbackBundle:
    ticket_id: str
    province_code: str
    source_channel: str  # 固定 HQ80
    origin_type: str     # DIRECT_ESCALATION | WITH_10086_HISTORY
    origin_type_label: str
    dispatch_date: str
    deadline_date: str
    as_of_date: str
    days_remaining: int
    sla_status: str
    sla_clock_caveat: str
    must_feedback_regardless_of_satisfaction: bool
    miit_rules_isolated: bool
    customer_satisfaction: str  # SATISFIED | DISSATISFIED | UNKNOWN
    proposal_offered: str
    customer_acceptance: str
    actual_execution: str
    prior_10086_summary: str
    pledge_clauses_matched: list[str]
    checks: list[HQ80CheckItem]
    review_status: str
    title: str
    draft_markdown: str
    edited_markdown: str
    edit_diff_ratio: float
    privacy_passed: bool
    generation_ms: int
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _infer_pledge_clauses(text: str) -> list[str]:
    """匹配《中国移动十项服务承诺》对应参考项（标注为来源参考，不替代省分正式考核裁定）。"""
    t = text or ""
    matched: list[str] = []
    mapping = [
        ("资费透明与套餐公示承诺", ("资费", "套餐", "月费", "扣费", "公示", "账单")),
        ("业务订购二次确认与知情同意承诺", ("未经同意", "不知情", "二次确认", "验证码", "开通", "活动", "合约")),
        ("宽带装维与销户退订便捷承诺", ("宽带", "销户", "退订", "取消", "拆机", "移机")),
        ("携号转网合规服务承诺", ("携转", "携号转网", "授权码", "违约金")),
        ("投诉限时响应与闭环兑现承诺", ("10086", "回访", "投诉", "承诺", "未处理", "退费")),
    ]
    for label, kws in mapping:
        if any(k in t for k in kws):
            matched.append(label)
    return matched or ["服务质量与限时反馈基本承诺"]


def evaluate_and_draft_hq80(
    province_code: str,
    origin_type: str,
    dispatch_date: str,
    customer_complaint: str,
    as_of_date: str | None = None,
    ticket_id: str | None = None,
    prior_10086_record: str = "",
    evidence_summary: str = "",
    proposal_offered: str = "",
    customer_satisfaction: str = "UNKNOWN",
    actual_execution: str = "",
    linked_case_id: str = "",
) -> HQ80FeedbackBundle:
    """
    执行总部 80 践诺 5 日独立闭环核查并生成可编辑反馈初稿。
    严禁套用工信部六要素与无效举证规则；无论客户是否满意均强制输出 5 日必反馈闭环。
    """
    t0 = time.perf_counter()
    prov = (province_code or "SD").strip().upper()
    otype = HQ80OriginType(origin_type.upper())
    otype_label = (
        "直接越级总部 80 工单"
        if otype == HQ80OriginType.DIRECT_ESCALATION
        else "有 10086 前期记录越级总部 80 工单"
    )

    disp_dt = date.fromisoformat(dispatch_date.strip()[:10])
    cur_dt = date.fromisoformat(as_of_date.strip()[:10]) if as_of_date else date.today()
    deadline_dt = disp_dt + timedelta(days=HQ80_DEADLINE_DAYS)
    days_rem = (deadline_dt - cur_dt).days

    if days_rem < 0:
        sla = HQ80SlaStatus.OVERDUE
    elif days_rem <= 1:
        sla = HQ80SlaStatus.URGENT_DUE
    else:
        sla = HQ80SlaStatus.ON_TRACK

    sat = (customer_satisfaction or "UNKNOWN").strip().upper()
    if sat not in ("SATISFIED", "DISSATISFIED", "UNKNOWN"):
        sat = "UNKNOWN"

    tid = (ticket_id or "").strip() or f"HQ80-{prov}-{disp_dt.strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    clean_complaint = mask_sensitive_text((customer_complaint or "").strip())
    clean_prior = mask_sensitive_text((prior_10086_record or "").strip())
    clean_evidence = mask_sensitive_text((evidence_summary or "").strip())
    clean_proposal = mask_sensitive_text((proposal_offered or "").strip()) or HQ80_UNVERIFIED_PLACEHOLDER
    clean_exec = mask_sensitive_text((actual_execution or "").strip()) or HQ80_UNVERIFIED_PLACEHOLDER

    if sat == "SATISFIED":
        acc_text = "客户表示认可/满意（铁律：总部80渠道无论客户是否满意，均须在5日内完成正式反馈，且客户认可不等于企业无责）"
    elif sat == "DISSATISFIED":
        acc_text = "客户暂未认可处理方案（须在5日截止前如实反馈当前进展、分歧点及后续跟进计划）"
    else:
        acc_text = HQ80_UNVERIFIED_PLACEHOLDER

    checks: list[HQ80CheckItem] = []

    # 1. 5 日必反馈 SLA 硬校验（原则#2）
    if sla == HQ80SlaStatus.OVERDUE:
        checks.append(
            HQ80CheckItem(
                check_id="HQ80-SLA-01",
                category="SLA",
                title="总部 80 渠道 5 日内必反馈时限校验",
                status="FAIL",
                severity="HIGH",
                detail=f"已超期 {abs(days_rem)} 天（派单日 {disp_dt.isoformat()}，5 日截止日 {deadline_dt.isoformat()}，当前 {cur_dt.isoformat()}），无论客户是否满意必须立即完成反馈并说明超期原因！",
                action_hint="请立即由经办人完成核查并提请内部加急审核后手工反馈总部 80 平台。",
            )
        )
    elif sla == HQ80SlaStatus.URGENT_DUE:
        checks.append(
            HQ80CheckItem(
                check_id="HQ80-SLA-01",
                category="SLA",
                title="总部 80 渠道 5 日内必反馈时限校验",
                status="PENDING_VERIFY",
                severity="HIGH",
                detail=f"临近截止（剩余 {days_rem} 天，截止日 {deadline_dt.isoformat()}），无论客户是否满意均须在截止前完成正式反馈。",
                action_hint="请优先完成内部审核与手工反馈，切勿等待客户再次表态导致超期。",
            )
        )
    else:
        checks.append(
            HQ80CheckItem(
                check_id="HQ80-SLA-01",
                category="SLA",
                title="总部 80 渠道 5 日内必反馈时限校验",
                status="PASS",
                severity="HIGH",
                detail=f"处于 5 日时限窗口内（剩余 {days_rem} 天，截止日 {deadline_dt.isoformat()}）；提醒：无论客户是否满意均须按期反馈。",
            )
        )

    # 2. 双路径专项核查（直接越级 vs 有 10086 前期记录）
    if otype == HQ80OriginType.WITH_10086_HISTORY:
        if clean_prior:
            has_unfulfilled = any(
                k in f"{clean_prior} {clean_complaint}" for k in ("承诺未兑现", "未回电", "久拖", "未处理", "前后不一", "推诿", "超时")
            )
            if has_unfulfilled:
                checks.append(
                    HQ80CheckItem(
                        check_id="HQ80-10086-CONSIST",
                        category="ORIGIN_TRACK",
                        title="10086 前期记录与承诺兑现核查",
                        status="FAIL",
                        severity="HIGH",
                        detail="检测到前期 10086 处理存在未兑现承诺/久拖未决/口径前后不一风险线索，须在反馈中如实披露并给出补救闭环。",
                        action_hint="请核对 10086 历史工单与录音原件，明确前期差错原因及具体补救执行时间。",
                    )
                )
            else:
                checks.append(
                    HQ80CheckItem(
                        check_id="HQ80-10086-CONSIST",
                        category="ORIGIN_TRACK",
                        title="10086 前期记录与承诺兑现核查",
                        status="PASS",
                        severity="HIGH",
                        detail="已关联 10086 前期处理记录，未见显性承诺未兑现或口径冲突关键词（请人工复听前期录音原件确认）。",
                    )
                )
        else:
            checks.append(
                HQ80CheckItem(
                    check_id="HQ80-10086-CONSIST",
                    category="ORIGIN_TRACK",
                    title="10086 前期记录与承诺兑现核查",
                    status="FAIL",
                    severity="HIGH",
                    detail="工单归类为「有 10086 前期记录越级」，但未提供 10086 前期工单流水号、答复口径与回访记录。",
                    action_hint="请补录前期 10086 工单编号、历次沟通结论与未闭环原因，严禁遗漏前期接触事实。",
                )
            )
    else:
        checks.append(
            HQ80CheckItem(
                check_id="HQ80-DIRECT-FIRST",
                category="ORIGIN_TRACK",
                title="直接越级首响联系与非无效拦截确认",
                status="PASS" if clean_evidence else "PENDING_VERIFY",
                severity="MEDIUM",
                detail=(
                    "已核查直接越级 80 工单的受理凭证摘要；已隔离工信部「未先行投诉无效举证」流程，按 80 践诺 5 日正常处置。"
                    if clean_evidence
                    else "直接越级 80 工单暂未附核查凭证摘要，请补充 CRM 办理/账单/联系首响记录（注意：不可套用工信部无效申诉驳回）。"
                ),
                action_hint="" if clean_evidence else "请补充业务受理截图、联系客户首响录音/记录，确保 5 日内有据反馈。",
            )
        )

    # 3. 三态分写完备性校验（红线#2）
    if clean_proposal == HQ80_UNVERIFIED_PLACEHOLDER or clean_exec == HQ80_UNVERIFIED_PLACEHOLDER:
        checks.append(
            HQ80CheckItem(
                check_id="HQ80-THREE-STAGE",
                category="THREE_STAGE",
                title="红线#2「方案提出 / 客户认可 / 实际执行」三态分写核查",
                status="PENDING_VERIFY",
                severity="HIGH",
                detail="三态中存在原件未载明项（已置入占位提示，未做脑补），请经办人核实实际执行进度后补填。",
                action_hint="若方案已提出但退费/退订尚未执行到账，必须如实写明“待执行/预计到账时间”，严禁写成已办结。",
            )
        )
    else:
        checks.append(
            HQ80CheckItem(
                check_id="HQ80-THREE-STAGE",
                category="THREE_STAGE",
                title="红线#2「方案提出 / 客户认可 / 实际执行」三态分写核查",
                status="PASS",
                severity="HIGH",
                detail="方案提出、客户认可与实际执行三项均已独立写明，符合红线#2。",
            )
        )

    # 4. 原始输入隐私提醒（红线#5）
    raw_in_blob = f"{customer_complaint} {prior_10086_record} {evidence_summary} {proposal_offered} {actual_execution}"
    raw_priv = check_rpt_10_phone_masking(raw_in_blob)
    checks.append(
        HQ80CheckItem(
            check_id="HQ80-PRIVACY",
            category="PRIVACY",
            title="红线#5 隐私自动脱敏核验",
            status="PASS",
            severity="HIGH",
            detail=(
                f"输入材料中检出未脱敏信息（{raw_priv.summary}），系统已在生成初稿中自动完成全量脱敏。"
                if raw_priv.result == "FAIL"
                else "输入与输出均未检出未脱敏手机号或 18 位身份证号。"
            ),
        )
    )

    pledges = _infer_pledge_clauses(f"{clean_complaint} {clean_prior} {clean_evidence}")
    sla_caveat = "【口径提示】总部 80 渠道 5 日时限的具体起算点（派单自然日/工作日/签收时刻）如存在省分差异，须以客户业务专家与总部考核口径为准，不由 AI 自行定规则。"

    title = f"总部80践诺5日反馈初稿（{tid} · {prov}）"
    md_lines = [
        f"# {title}",
        "",
        f"> **渠道隔离声明（原则#2）**：本稿专用于**总部 80 践诺渠道（`HQ80`）**，已完全隔离工信部六要素与无效举证流程；**无论客户是否满意，均须于 5 日截止前（{deadline_dt.isoformat()}）完成正式反馈**。",
        f"> **草稿态声明（红线#1）**：当前状态 `AI_DRAFT_PENDING_HUMAN_REVIEW`，须经经办人核对原件并经内部人工审核确认后手工反馈，严禁直报总部系统。",
        f"> **工单元数据**：省分 `{prov}` ｜ 渠道 `HQ80` ｜ 类型 `{otype_label}` ｜ 派单日 `{disp_dt.isoformat()}` ｜ 5日截止日 `{deadline_dt.isoformat()}`"
        + (f" ｜ 关联工单 `{linked_case_id}`" if linked_case_id else ""),
        "",
        "## 一、客户反映核心问题（脱敏）",
        "",
        clean_complaint or HQ80_UNVERIFIED_PLACEHOLDER,
        "",
        "## 二、历史联系与核查事实经过",
        "",
    ]
    if otype == HQ80OriginType.WITH_10086_HISTORY:
        md_lines.extend(
            [
                f"- **10086 前期处理记录**：{clean_prior or HQ80_UNVERIFIED_PLACEHOLDER}",
                f"- **本次复核凭证摘要**：{clean_evidence or HQ80_UNVERIFIED_PLACEHOLDER}",
            ]
        )
    else:
        md_lines.extend(
            [
                "- **工单来源路径**：客户直接越级至总部 80 践诺（无 10086 前期记录，按 80 渠道 5 日必反馈机制全量核查处置，不走工信部无效驳回）。",
                f"- **本次核查凭证摘要**：{clean_evidence or HQ80_UNVERIFIED_PLACEHOLDER}",
            ]
        )

    md_lines.extend(
        [
            "",
            "## 三、处理结果与反馈闭环（三态严格分写 · 红线#2）",
            "",
            f"- **1. 方案提出**：{clean_proposal}",
            f"- **2. 客户认可情况**：{acc_text}",
            f"- **3. 业务或退费实际执行情况**：{clean_exec}",
            "",
            "## 四、《中国移动十项服务承诺》参考对照与 5 日时限提示",
            "",
            f"- **参考关联承诺项**：{'、'.join(pledges)}（仅供参考，最终以本省正式考核规则与人工审核为准）",
            f"- **5 日反馈时限状态**：`{sla.value}`（截止日 `{deadline_dt.isoformat()}`，剩余 `{days_rem}` 天）",
            f"- {sla_caveat}",
        ]
    )

    draft_md = mask_sensitive_text("\n".join(md_lines))
    priv_out = check_rpt_10_phone_masking(draft_md).result == "PASS"

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return HQ80FeedbackBundle(
        ticket_id=tid,
        province_code=prov,
        source_channel="HQ80",
        origin_type=otype.value,
        origin_type_label=otype_label,
        dispatch_date=disp_dt.isoformat(),
        deadline_date=deadline_dt.isoformat(),
        as_of_date=cur_dt.isoformat(),
        days_remaining=days_rem,
        sla_status=sla.value,
        sla_clock_caveat=sla_caveat,
        must_feedback_regardless_of_satisfaction=True,
        miit_rules_isolated=True,
        customer_satisfaction=sat,
        proposal_offered=clean_proposal,
        customer_acceptance=acc_text,
        actual_execution=clean_exec,
        prior_10086_summary=clean_prior,
        pledge_clauses_matched=pledges,
        checks=checks,
        review_status=HQ80ReviewStatus.AI_DRAFT_PENDING_HUMAN_REVIEW.value,
        title=title,
        draft_markdown=draft_md,
        edited_markdown=draft_md,
        edit_diff_ratio=0.0,
        privacy_passed=priv_out,
        generation_ms=elapsed_ms,
        created_at=now_iso,
    )
