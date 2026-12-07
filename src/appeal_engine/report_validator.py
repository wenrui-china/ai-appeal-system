"""判责最终报告强约束契约校验器（代码级防幻觉与收口断言）。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import LiabilityReport, Verdict
from .rule_loader import CompiledRulePackage

CLAUSE_CODE_RE = re.compile(r"^[1-5]-\d{1,2}-\d{1,2}$")
DOC40_RULE_RE = re.compile(r"规则\s*\d+")
SUMMARY_COUNT_RE = re.compile(r"正式有责\s*(\d+)\s*条｜风险待核\s*(\d+)\s*条｜观察\s*(\d+)\s*条")


@dataclass
class ContractValidationResult:
    valid: bool
    violations: list[str] = field(default_factory=list)


def format_overall_summary_line(liable_n: int, risk_m: int, observe_k: int) -> str:
    if liable_n > 0:
        tendency = "高风险（存在确定有责项，建议补证整改后再报送）"
    elif risk_m > 0:
        tendency = "中风险（暂无确定有责项，存在待核缺口需人工确认或补证）"
    else:
        tendency = "低风险（当前材料未检出明确有责项或高危缺口）"
    return f"**整体责任倾向：{tendency}｜正式有责 {liable_n} 条｜风险待核 {risk_m} 条｜观察 {observe_k} 条**"


def validate_liability_report(
    report: LiabilityReport,
    pkg: CompiledRulePackage,
    recalled_clause_codes: set[str] | None = None,
) -> ContractValidationResult:
    """
    强校验判责最终报告契约：
      1. 汇总行 N/M/K 与三个列表长度绝对一致（报告契约）；
      2. 有责列表/风险列表所有条款码均合法属于 139 条标准集，严禁出现「规则N」（口径18/24）；
      3. 凡进入通道 0/A/B/C 召回集的条款严禁落入观察池（口径33）；
      4. 口径39：同案存在其他实质有责条款时，4-2-1 严禁并列出现在有责列表；
      5. 有责列表内条款严禁重复。
    """
    violations: list[str] = []

    # 1. N / M / K 计数强一致校验
    m = SUMMARY_COUNT_RE.search(report.overall_summary_line)
    if not m:
        violations.append(f"overall_summary_line 缺少强约束计数格式：{report.overall_summary_line!r}")
    else:
        n_decl, m_decl, k_decl = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if (n_decl, m_decl, k_decl) != (len(report.liable_list), len(report.risk_list), len(report.observe_pool)):
            violations.append(
                f"汇总行计数 ({n_decl}/{m_decl}/{k_decl}) 与实际表格行数 "
                f"({len(report.liable_list)}/{len(report.risk_list)}/{len(report.observe_pool)}) 不一致"
            )

    # 2. 有责列表与风险列表条款码合法性（禁出「规则N」、禁未知条款、禁重复）
    seen_liable: set[str] = set()
    for item in report.liable_list:
        if DOC40_RULE_RE.search(item.clause_code):
            violations.append(f"口径18违规：禁止将分类表规则「{item.clause_code}」作为正式有责条款")
        elif not CLAUSE_CODE_RE.match(item.clause_code) or item.clause_code not in pkg.clauses_by_code:
            violations.append(f"口径24违规：有责列表包含无效或非标准条款码「{item.clause_code}」")
        if item.clause_code in seen_liable:
            violations.append(f"有责列表存在重复条款码「{item.clause_code}」")
        seen_liable.add(item.clause_code)
        if item.verdict != Verdict.LIABLE:
            violations.append(f"有责列表条目 {item.clause_code} 状态必须为 LIABLE，实际为 {item.verdict}")

    for item in report.risk_list:
        if DOC40_RULE_RE.search(item.clause_code):
            violations.append(f"口径18违规：风险列表禁止直接输出「{item.clause_code}」")
        elif not CLAUSE_CODE_RE.match(item.clause_code) or item.clause_code not in pkg.clauses_by_code:
            violations.append(f"风险列表包含无效条款码「{item.clause_code}」")
        if item.verdict != Verdict.RISK_PENDING:
            violations.append(f"风险列表条目 {item.clause_code} 状态必须为 RISK_PENDING，实际为 {item.verdict}")

    # 3. 口径33：召回集条款严禁落入观察池
    if recalled_clause_codes:
        for obs in report.observe_pool:
            if obs.linked_clause_code and obs.linked_clause_code in recalled_clause_codes:
                violations.append(
                    f"口径33违规：已进入通道 0/A/B/C 召回集的条款「{obs.linked_clause_code}」不得进入观察池"
                )

    # 4. 口径39：同案存在其他实质有责条款时，4-2-1 不得并列进有责列表
    if pkg.switch_enabled("policy_39_downgrade_4_2_1_with_substantive_liable", True):
        substantive_liable = [c for c in seen_liable if c != "4-2-1"]
        if "4-2-1" in seen_liable and substantive_liable:
            violations.append(
                f"口径39违规：同案已存在实质有责条款 {substantive_liable}，形式条款 4-2-1 须降级为不成立，严禁并列进入有责列表"
            )

    return ContractValidationResult(valid=(len(violations) == 0), violations=violations)
