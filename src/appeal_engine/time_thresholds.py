"""确定性时间门槛与动态滚动窗口计算模块（严格对齐工信申综〔2025〕40 号 V2.0）。"""

from __future__ import annotations

from datetime import date
from typing import Any

# 工信申综〔2025〕40 号关键时间锚点常量
DOC40_MILESTONES: dict[str, date] = {
    "AGREEMENT_436_START": date(2017, 2, 1),       # 第68条 436号文协议保存分界
    "CONFIRM_128_START": date(2023, 1, 1),         # 第7条 128号文三种确认与告知短信起点
    "ONLINE_UNSUB_START": date(2024, 10, 1),       # 第81条 常用电信业务线上退订/销户
    "ANTI_FRAUD_OLD_CUTOFF": date(2025, 3, 1),     # 第65/66/67条 涉诈关停旧场景豁免分界
    "SMS_PLATFORM_START": date(2025, 5, 1),        # 第4/33条 综合管理平台短信可查 2-3-2
    "DUAL_NOTICE_AND_CODE_START": date(2025, 7, 1),# 第6/37/40/41/42条 方案编号/双通知
    "ONSITE_SIGN_START": date(2025, 10, 1),        # 第9/12/13/14条 现场签字/禁代填/电话双留存
    "IVR_INBOUND_CODE_START": date(2026, 1, 1),    # 第9条 用户呼入IVR播报+按键输入验证码
}


def add_months(d: date, months: int) -> date:
    """按自然月偏移日期（月末日期向目标月最后一天钳位）。"""
    total = (d.year * 12 + (d.month - 1)) + months
    year, month_zero = divmod(total, 12)
    month = month_zero + 1
    # 计算目标月天数
    if month == 12:
        next_m = date(year + 1, 1, 1)
    else:
        next_m = date(year, month + 1, 1)
    last_day = (next_m - date(year, month, 1)).days
    return date(year, month, min(d.day, last_day))


def months_between(start: date, end: date) -> float:
    """计算两日期间经过的近似自然月数（精确比较是否超过 N 个月）。"""
    if end < start:
        return -months_between(end, start)
    full_months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        full_months -= 1
    rem_days = (end - add_months(start, full_months)).days
    return full_months + rem_days / 30.0


def recent_natural_months(anchor: date, count: int, include_anchor_month: bool = True) -> list[str]:
    """
    返回以 anchor 为基准的近 N 个自然月列表（格式 YYYY-MM，升序）。
    - 近 6 个月告知/提醒短信（第23/26条）：申诉当月 + 前 5 个完整自然月 -> count=6, include_anchor_month=True
    - 近 5 个月账单（第46/47条）：前 5 个已出账自然月 -> count=5, include_anchor_month=False
    """
    if count <= 0:
        return []
    offset_start = 0 if include_anchor_month else -1
    months: list[str] = []
    for i in range(count):
        dt = add_months(date(anchor.year, anchor.month, 1), offset_start - i)
        months.append(f"{dt.year:04d}-{dt.month:02d}")
    months.reverse()
    return months


def check_monthly_coverage(required_months: list[str], covered_months: set[str]) -> list[str]:
    """口径7：逐月核对提醒短信或近5个月账单，返回缺失月份列表（升序）。"""
    return [m for m in required_months if m not in covered_months]


def is_within_agreement_retention(contract_expire_date: date, appeal_date: date) -> bool:
    """规则31 / 4-1-1：协议续存时限 = 协议有效期结束起第 5 个月内。"""
    retention_deadline = add_months(contract_expire_date, 5)
    return appeal_date <= retention_deadline


def is_over_six_months_since_handle(handle_date: date, appeal_date: date) -> bool:
    """规则12：业务办理时间距申诉时间是否超过 6 个月（用于 2-3-1 告知短信豁免前置判断）。"""
    return appeal_date > add_months(handle_date, 6)


def is_over_two_years_since_deactivation(deactivation_date: date, appeal_date: date) -> bool:
    """规则85：离网或欠费拆机是否超过 2 年（用于 4-1-1 / 4-1-2 协议举证豁免判断）。"""
    return appeal_date > add_months(deactivation_date, 24)


def evaluate_clause_time_threshold(
    time_threshold: dict[str, Any],
    anchor_date: date | None,
) -> tuple[bool, str]:
    """
    判定某条款在给定锚点日期下是否落入生效时间区间。
    返回 (is_applicable, reason)。
    若条款无时间门槛或缺少锚点日期，默认返回 (True, ...) 交给后续举证/风险待核处理（严禁静默跳过）。
    """
    if not time_threshold or not time_threshold.get("has_threshold"):
        return True, "条款无生效时间门槛限制"

    if anchor_date is None:
        return True, "工单缺少关键时间锚点，暂按适用进入后续核查（禁止静默跳过）"

    mode = time_threshold.get("mode")
    if mode == "EFFECTIVE_FROM":
        eff_date = date.fromisoformat(time_threshold["effective_from"])
        if anchor_date < eff_date:
            return False, f"锚点日期 {anchor_date.isoformat()} 早于条款生效日 {eff_date.isoformat()}，不适用"
        return True, f"锚点日期 {anchor_date.isoformat()} >= 生效日 {eff_date.isoformat()}，适用"

    if mode == "EFFECTIVE_BEFORE":
        cutoff = date.fromisoformat(time_threshold["cutoff_date"])
        if anchor_date >= cutoff:
            return False, f"锚点日期 {anchor_date.isoformat()} 不早于截止日 {cutoff.isoformat()}，不适用"
        return True, f"锚点日期 {anchor_date.isoformat()} < 截止日 {cutoff.isoformat()}，适用"

    return True, f"自定义时间规则({time_threshold.get('raw', '')})需人工或业务规则细化核验"
