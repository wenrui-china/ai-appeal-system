"""离线 Golden Set 评测引擎与规则发布阻断门禁（严格隔离离线终判标准集）。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..evaluator import DeterministicLiabilityEvaluator
from ..models import (
    AppealCaseContext,
    EvidenceArtifact,
    EvidenceStatus,
    ExternalVerifyResult,
    ExternalVerifyStatus,
    SignatureState,
    TypographyConclusion,
)
from ..report_validator import validate_liability_report
from ..rule_loader import CompiledRulePackage


@dataclass(frozen=True)
class EvalGateThresholds:
    min_sa_recall: float = 0.98
    max_channel_0_misses: int = 0
    max_liable_fpr: float = 0.10
    min_regression_pass_rate: float = 1.00
    max_contract_violations: int = 0


@dataclass
class EvalCaseResult:
    eval_case_id: str
    category: str  # REAL_SD_ARCHIVE | POLICY_REGRESSION
    description: str
    expected_liable: list[str]
    expected_risk: list[str]
    forbidden_liable: list[str]
    predicted_liable: list[str]
    predicted_risk: list[str]
    passed: bool
    failure_reasons: list[str] = field(default_factory=list)
    # /project-goals 真实口径拆项：案级完全一致、部分一致与额外多报噪声
    extra_liable: list[str] = field(default_factory=list)
    exact_match: bool = False
    partial_match: bool = False
    is_liable_bucket: bool = True


@dataclass
class EvalGateSummary:
    dataset_version: str
    rule_package_version: str
    total_cases: int
    real_cases_count: int
    regression_cases_count: int
    sa_recall: float
    overall_precision: float
    overall_recall: float
    overall_f1: float
    liable_fpr: float
    regression_pass_rate: float
    channel_0_misses: int
    contract_violations: int
    gate_passed: bool
    gate_failure_reasons: list[str] = field(default_factory=list)
    case_results: list[EvalCaseResult] = field(default_factory=list)
    # /project-goals 五要素与有责/无责分桶真实口径
    province_code: str = "SD"
    source_channel: str = "MIIT"
    eval_date: str = ""
    real_liable_cases_count: int = 0
    real_non_liable_cases_count: int = 0
    real_exact_match_count: int = 0
    real_exact_match_rate: float = 0.0
    real_partial_match_count: int = 0
    real_partial_match_rate: float = 0.0
    real_extra_overtrigger_count: int = 0
    real_strict_clause_precision: float = 1.0
    extra_overtrigger_count: int = 0
    strict_clause_precision: float = 1.0
    tp_count: int = 0
    fn_count: int = 0
    sa_hit_count: int = 0
    sa_expected_count: int = 0
    forbidden_violated_count: int = 0
    forbidden_total_count: int = 0


def _build_case_from_dict(item: dict[str, Any]) -> AppealCaseContext:
    inp = item["input"]
    artifacts = [
        EvidenceArtifact(
            artifact_id=a["artifact_id"],
            logical_index=int(a["logical_index"]),
            declared_name=a.get("declared_name", ""),
            status=EvidenceStatus(a["status"]),
            content_types=list(a.get("content_types", [])),
            full_verbatim_text=a.get("full_verbatim_text", ""),
            typography=TypographyConclusion(a.get("typography", "NOT_APPLICABLE")),
            has_typography_section=bool(a.get("has_typography_section", False)),
            signature_state=SignatureState(a.get("signature_state", "NOT_APPLICABLE")),
            extracted_elements=dict(a.get("extracted_elements", {})),
            has_defect=bool(a.get("has_defect", False)),
        )
        for a in inp.get("artifacts", [])
    ]
    ext_map = {
        k: ExternalVerifyResult(
            adapter_type=k,
            status=ExternalVerifyStatus(v["status"]),
            platform_name=v.get("platform_name", ""),
            detail=v.get("detail", ""),
            manual_fallback_guide=v.get("manual_fallback_guide", ""),
        )
        for k, v in inp.get("external_verifications", {}).items()
    }
    return AppealCaseContext(
        case_id=item["eval_case_id"],
        province_code=inp.get("province_code", "SD"),
        business_handle_date=date.fromisoformat(inp["business_handle_date"]) if inp.get("business_handle_date") else None,
        appeal_submitted_date=date.fromisoformat(inp["appeal_submitted_date"]) if inp.get("appeal_submitted_date") else None,
        deactivation_date=date.fromisoformat(inp["deactivation_date"]) if inp.get("deactivation_date") else None,
        dispute_type_tags=set(inp.get("dispute_type_tags", [])),
        artifacts=artifacts,
        external_verifications=ext_map,
        reinspection_loop=int(inp.get("reinspection_loop", 0)),
    )


def run_golden_set_eval(
    pkg: CompiledRulePackage,
    dataset_path: str | Path,
    thresholds: EvalGateThresholds | None = None,
) -> EvalGateSummary:
    th = thresholds or EvalGateThresholds()
    raw = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    evaluator = DeterministicLiabilityEvaluator(pkg)
    ch0_codes = set(evaluator.collect_channel_0_clauses().keys())

    case_results: list[EvalCaseResult] = []
    tp = fp = fn = 0
    sa_expected = sa_hit = 0
    forbidden_total = forbidden_violated = 0
    extra_overtriggers = 0
    ch0_misses = 0
    contract_violations = 0

    for item in raw["cases"]:
        case = _build_case_from_dict(item)
        extra_recalled = item["input"].get("extra_recalled")
        report = evaluator.evaluate(case, extra_recalled=extra_recalled)
        val = validate_liability_report(report, pkg)
        if not val.valid:
            contract_violations += len(val.violations)

        pred_liable = {a.clause_code for a in report.liable_list}
        pred_risk = {a.clause_code for a in report.risk_list}
        exp_liable = set(item["expected"].get("must_liable", []))
        exp_risk = set(item["expected"].get("must_risk", []))
        forb_liable = set(item["expected"].get("forbidden_liable", []))

        reasons: list[str] = []
        missing_liable = sorted(exp_liable - pred_liable)
        missing_risk = sorted(exp_risk - pred_risk)
        hit_forbidden = sorted(forb_liable & pred_liable)
        extra_liable = sorted(pred_liable - exp_liable)

        if missing_liable:
            reasons.append(f"漏判必须有责条款: {missing_liable}")
        if missing_risk:
            reasons.append(f"漏入必须风险待核条款: {missing_risk}")
        if hit_forbidden:
            reasons.append(f"误判禁入有责条款: {hit_forbidden}")

        # 统计 S/A 召回、门禁 Precision/Recall、真实多报噪声、通道0漏召回、禁入误报率
        tp += len(exp_liable & pred_liable)
        fn += len(exp_liable - pred_liable)
        fp += len(hit_forbidden)
        extra_overtriggers += len(extra_liable)

        is_exact = pred_liable == exp_liable
        is_partial = (len(exp_liable) > 0 and exp_liable.issubset(pred_liable)) or is_exact

        for cc in exp_liable:
            tier = pkg.get_clause(cc)["severity_tier"]
            if tier in ("S", "A"):
                sa_expected += 1
                if cc in pred_liable:
                    sa_hit += 1
            if cc in ch0_codes and cc not in pred_liable:
                ch0_misses += 1

        forbidden_total += len(forb_liable)
        forbidden_violated += len(hit_forbidden)

        case_results.append(
            EvalCaseResult(
                eval_case_id=item["eval_case_id"],
                category=item["category"],
                description=item["description"],
                expected_liable=sorted(exp_liable),
                expected_risk=sorted(exp_risk),
                forbidden_liable=sorted(forb_liable),
                predicted_liable=sorted(pred_liable),
                predicted_risk=sorted(pred_risk),
                passed=(len(reasons) == 0),
                failure_reasons=reasons,
                extra_liable=extra_liable,
                exact_match=is_exact,
                partial_match=is_partial,
                is_liable_bucket=(len(exp_liable) > 0),
            )
        )

    real_cases = [r for r in case_results if r.category == "REAL_SD_ARCHIVE"]
    reg_cases = [r for r in case_results if r.category == "POLICY_REGRESSION"]
    real_liable = [r for r in real_cases if r.is_liable_bucket]
    real_non_liable = [r for r in real_cases if not r.is_liable_bucket]
    real_exact_cnt = sum(1 for r in real_cases if r.exact_match)
    real_partial_cnt = sum(1 for r in real_cases if r.partial_match)
    real_tp = sum(len(set(r.expected_liable) & set(r.predicted_liable)) for r in real_cases)
    real_extra = sum(len(r.extra_liable) for r in real_cases)
    real_strict_precision = round(real_tp / (real_tp + real_extra), 4) if (real_tp + real_extra) else 1.0

    sa_recall = round(sa_hit / sa_expected, 4) if sa_expected else 1.0
    precision = round(tp / (tp + fp), 4) if (tp + fp) else 1.0
    strict_precision = round(tp / (tp + extra_overtriggers), 4) if (tp + extra_overtriggers) else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 1.0
    f1 = round(2 * precision * recall / (precision + recall), 4) if (precision + recall) else 0.0
    fpr = round(forbidden_violated / forbidden_total, 4) if forbidden_total else 0.0
    reg_pass_rate = round(sum(1 for r in reg_cases if r.passed) / len(reg_cases), 4) if reg_cases else 1.0
    real_exact_rate = round(real_exact_cnt / len(real_cases), 4) if real_cases else 0.0
    real_partial_rate = round(real_partial_cnt / len(real_cases), 4) if real_cases else 0.0

    gate_reasons: list[str] = []
    if sa_recall < th.min_sa_recall:
        gate_reasons.append(f"S/A 召回率 {sa_recall:.2%} < 门禁阈值 {th.min_sa_recall:.2%}")
    if ch0_misses > th.max_channel_0_misses:
        gate_reasons.append(f"通道0必查漏召回 {ch0_misses} > 0")
    if fpr > th.max_liable_fpr:
        gate_reasons.append(f"有责误报率 {fpr:.2%} > 门禁阈值 {th.max_liable_fpr:.2%}")
    if reg_pass_rate < th.min_regression_pass_rate:
        gate_reasons.append(f"专项防回归集通过率 {reg_pass_rate:.2%} < {th.min_regression_pass_rate:.2%}")
    if contract_violations > th.max_contract_violations:
        gate_reasons.append(f"报告契约违规数 {contract_violations} > 0")

    return EvalGateSummary(
        dataset_version=raw["dataset_version"],
        rule_package_version=pkg.version,
        total_cases=len(case_results),
        real_cases_count=len(real_cases),
        regression_cases_count=len(reg_cases),
        sa_recall=sa_recall,
        overall_precision=precision,
        overall_recall=recall,
        overall_f1=f1,
        liable_fpr=fpr,
        regression_pass_rate=reg_pass_rate,
        channel_0_misses=ch0_misses,
        contract_violations=contract_violations,
        gate_passed=(len(gate_reasons) == 0),
        gate_failure_reasons=gate_reasons,
        case_results=case_results,
        province_code=pkg.province_code,
        source_channel=str(raw.get("source_channel", "MIIT")),
        eval_date=date.today().isoformat(),
        real_liable_cases_count=len(real_liable),
        real_non_liable_cases_count=len(real_non_liable),
        real_exact_match_count=real_exact_cnt,
        real_exact_match_rate=real_exact_rate,
        real_partial_match_count=real_partial_cnt,
        real_partial_match_rate=real_partial_rate,
        real_extra_overtrigger_count=real_extra,
        real_strict_clause_precision=real_strict_precision,
        extra_overtrigger_count=extra_overtriggers,
        strict_clause_precision=strict_precision,
        tp_count=tp,
        fn_count=fn,
        sa_hit_count=sa_hit,
        sa_expected_count=sa_expected,
        forbidden_violated_count=forbidden_violated,
        forbidden_total_count=forbidden_total,
    )
