"""提交前材料与报告确定性稽核检查器（覆盖稽核规则表_v5 确定性计算子集）。"""

from __future__ import annotations

import re
from datetime import date

from .models import AuditCheckResult

# 中国大陆 11 位未脱敏手机号正则
UNMASKED_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
# 常见报告内日期格式分类
DATE_PATTERNS: dict[str, re.Pattern[str]] = {
    "ISO_DASH": re.compile(r"(?<!\d)20\d{2}-\d{1,2}-\d{1,2}(?!\d)"),
    "SLASH": re.compile(r"(?<!\d)20\d{2}/\d{1,2}/\d{1,2}(?!\d)"),
    "DOT": re.compile(r"(?<!\d)20\d{2}\.\d{1,2}\.\d{1,2}(?!\d)"),
    "CN_CHAR": re.compile(r"(?<!\d)20\d{2}年\d{1,2}月\d{1,2}日"),
}


def check_rpt_10_phone_masking(report_text: str) -> AuditCheckResult:
    """RPT-10：检查报告正文是否存在未脱敏的 11 位手机号。"""
    hits = UNMASKED_PHONE_RE.findall(report_text)
    if hits:
        masked_preview = [f"{p[:3]}****{p[-4:]}" for p in dict.fromkeys(hits)]
        return AuditCheckResult(
            rule_id="RPT-10",
            result="FAIL",
            summary=f"报告正文发现 {len(hits)} 处未脱敏 11 位手机号（示例：{', '.join(masked_preview[:3])}）",
            fix_suggestion="请将报告中全部用户手机号脱敏为 138****5678 格式后再提交",
        )
    return AuditCheckResult(
        rule_id="RPT-10",
        result="PASS",
        summary="报告正文未检出明文 11 位手机号，脱敏合规",
    )


def check_rpt_09_date_format_uniform(report_text: str) -> AuditCheckResult:
    """RPT-09：检查报告中日期表述格式是否统一。"""
    styles_found = {name: pat.findall(report_text) for name, pat in DATE_PATTERNS.items()}
    active_styles = {k: v for k, v in styles_found.items() if v}
    if not active_styles:
        return AuditCheckResult(
            rule_id="RPT-09",
            result="NOT_CHECKED",
            summary="报告正文未识别到标准日期表述",
        )
    if len(active_styles) > 1:
        detail = "; ".join(f"{k}({v[0]})" for k, v in active_styles.items())
        return AuditCheckResult(
            rule_id="RPT-09",
            result="FAIL",
            summary=f"报告正文混用 {len(active_styles)} 种日期格式：{detail}",
            fix_suggestion="建议全文统一为 YYYY年MM月DD日 或 YYYY-MM-DD 格式",
        )
    return AuditCheckResult(
        rule_id="RPT-09",
        result="PASS",
        summary=f"报告正文日期格式统一（{next(iter(active_styles.keys()))}）",
    )


def check_rpt_03_attachment_manifest(
    declared_indices: list[int],
    actual_indices: list[int],
) -> AuditCheckResult:
    """RPT-03：检查报告声明附件编号与实际归档逻辑附件编号是否一一对应、无缺失无多出。"""
    if len(declared_indices) != len(set(declared_indices)):
        return AuditCheckResult(
            rule_id="RPT-03",
            result="FAIL",
            summary=f"报告声明附件编号存在重复：{declared_indices}",
            fix_suggestion="请修正报告中的重复附件编号，确保 1~N 一一对应",
        )
    dec_set, act_set = set(declared_indices), set(actual_indices)
    missing = sorted(dec_set - act_set)
    extra = sorted(act_set - dec_set)
    if missing or extra:
        return AuditCheckResult(
            rule_id="RPT-03",
            result="FAIL",
            summary=f"报告声明与实际附件编号不一致：缺少编号 {missing}，多出编号 {extra}",
            fix_suggestion="请补齐缺失附件或同步更新报告中的证明材料清单编号",
        )
    return AuditCheckResult(
        rule_id="RPT-03",
        result="PASS",
        summary=f"报告声明与实际逻辑附件编号完全一致（共 {len(dec_set)} 份）",
    )


def check_tariff_online_window(
    rule_id: str,
    handle_date: date | None,
    online_date: date | None,
    offline_date: date | None,
) -> AuditCheckResult:
    """LOGIC-02 / TAR-AGR-WINDOW / TAR-RPT-WINDOW / TAR-SMS-WINDOW：办理日期须处于公示上下线闭区间内。"""
    if handle_date is None or online_date is None:
        return AuditCheckResult(
            rule_id=rule_id,
            result="NOT_CHECKED",
            summary="缺少办理日期或资费公示上线日期，保留未核验（禁止凭缺失材料判异常）",
        )
    if handle_date < online_date:
        return AuditCheckResult(
            rule_id=rule_id,
            result="FAIL",
            summary=f"办理日期 {handle_date.isoformat()} 早于资费公示上线日期 {online_date.isoformat()}",
            fix_suggestion="请核对是否匹配了正确的资费方案版本或核查是否存在未公示先销售情形",
        )
    if offline_date is not None and handle_date > offline_date:
        return AuditCheckResult(
            rule_id=rule_id,
            result="FAIL",
            summary=f"办理日期 {handle_date.isoformat()} 晚于资费公示下线日期 {offline_date.isoformat()}",
            fix_suggestion="请核对业务办理日期或确认对应资费是否已超期下线",
        )
    return AuditCheckResult(
        rule_id=rule_id,
        result="PASS",
        summary=f"办理日期 {handle_date.isoformat()} 位于公示上下线区间 [{online_date.isoformat()}, {offline_date.isoformat() if offline_date else '在售'}] 内",
    )


def check_installment_amount_consistency(
    declared_total: float,
    monthly_amount: float,
    periods: int,
    extra_fee: float = 0.0,
    tolerance: float = 1.0,
) -> AuditCheckResult:
    """识别质量清单 #11 & LOGIC-07/11/25：分期金额硬核算（合计 ≈ Σ分期×期数 + 费率）。"""
    expected = round(monthly_amount * periods + extra_fee, 2)
    diff = abs(round(declared_total - expected, 2))
    if diff > tolerance:
        return AuditCheckResult(
            rule_id="LOGIC-11",
            result="FAIL",
            summary=f"分期合计金额 {declared_total:.2f} 与 分期×期数+费用 ({monthly_amount:.2f}×{periods}+{extra_fee:.2f}={expected:.2f}) 差额 {diff:.2f} 元超出容差 {tolerance:.2f}",
            fix_suggestion="存在金额差额未闭合（口径36），请核对协议/保理分期明细并补充差额说明，不得隐瞒",
        )
    return AuditCheckResult(
        rule_id="LOGIC-11",
        result="PASS",
        summary=f"分期金额验算闭合（声明 {declared_total:.2f} vs 验算 {expected:.2f}，差额 {diff:.2f} 元）",
    )
