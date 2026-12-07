#!/usr/bin/env python3
"""
离线 Golden Set 评测与 CI/CD 规则发布门禁执行器。
运行后输出终端汇总并生成 docs/离线评测与基线报告.md；门禁不通过时返回非 0 退出码。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from appeal_engine.eval.runner import EvalGateSummary, run_golden_set_eval  # noqa: E402
from appeal_engine.rule_loader import load_rule_package  # noqa: E402


def render_markdown_report(summary: EvalGateSummary, pkg_checksum: str) -> str:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status_badge = "✅ PASS（允许灰度/发布）" if summary.gate_passed else "❌ BLOCKED（门禁阻断）"
    lines = [
        "# AI+有责申诉离线评测与规则门禁基线报告",
        "",
        f"> **评测时间**：{now_iso}  ",
        f"> **数据集版本**：`{summary.dataset_version}`（真实山东定责脱敏原型 {summary.real_cases_count} 案 + 高危口径防回归 {summary.regression_cases_count} 案 = 共 **{summary.total_cases}** 案）  ",
        f"> **规则包版本**：`{summary.rule_package_version}`（SHA-256: `{pkg_checksum[:16]}…`）  ",
        f"> **CI/CD 门禁判定**：**{status_badge}**",
        "",
        "---",
        "",
        "## 1. 核心指标与发布门禁对照",
        "",
        "| 评测指标 | 实测结果 | 发布阻断门禁阈值 | 门禁结论 |",
        "| :--- | :---: | :---: | :---: |",
        f"| **S/A 级核心条款召回率 (Recall)** | **{summary.sa_recall:.2%}** | ≥ 98.00% | {'✅' if summary.sa_recall >= 0.98 else '❌'} |",
        f"| **通道 0 每案必查漏召回数** | **{summary.channel_0_misses}** | = 0 | {'✅' if summary.channel_0_misses == 0 else '❌'} |",
        f"| **有责列表误报率 (FPR)** | **{summary.liable_fpr:.2%}** | ≤ 10.00% | {'✅' if summary.liable_fpr <= 0.10 else '❌'} |",
        f"| **口径专项防回归集通过率** | **{summary.regression_pass_rate:.2%}** | = 100.00% | {'✅' if summary.regression_pass_rate >= 1.0 else '❌'} |",
        f"| **报告契约校验违规数** | **{summary.contract_violations}** | = 0 | {'✅' if summary.contract_violations == 0 else '❌'} |",
        f"| **全量条款 Precision / Recall / F1** | **{summary.overall_precision:.2%} / {summary.overall_recall:.2%} / {summary.overall_f1:.2%}** | 参考监控 | — |",
        "",
        "---",
        "",
        "## 2. 逐案评测明细（真实山东原型 + 口径防回归）",
        "",
        "| 用例 ID | 类型 | 场景说明 | 期望有责 | 实测有责 | 期望风险 | 实测风险 | 结论 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |",
    ]
    for r in summary.case_results:
        badge = "✅" if r.passed else f"❌ ({'; '.join(r.failure_reasons)})"
        lines.append(
            f"| `{r.eval_case_id}` | {r.category} | {r.description} | "
            f"`{', '.join(r.expected_liable) or '—'}` | `{', '.join(r.predicted_liable) or '—'}` | "
            f"`{', '.join(r.expected_risk) or '—'}` | `{', '.join(r.predicted_risk) or '—'}` | {badge} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run offline Golden Set eval and regression gate.")
    parser.add_argument(
        "--package",
        default=str(ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json"),
    )
    parser.add_argument(
        "--dataset",
        default=str(ROOT / "eval/golden_set_sd_v1.json"),
    )
    parser.add_argument(
        "--report-out",
        default=str(ROOT / "docs/离线评测与基线报告.md"),
    )
    args = parser.parse_args()

    pkg = load_rule_package(args.package)
    summary = run_golden_set_eval(pkg, args.dataset)

    md = render_markdown_report(summary, pkg.checksum_sha256)
    out = Path(args.report_out)
    out.write_text(md, encoding="utf-8")

    print(
        f"[EVAL] cases={summary.total_cases} | S/A recall={summary.sa_recall:.2%} | "
        f"FPR={summary.liable_fpr:.2%} | reg_pass={summary.regression_pass_rate:.2%} | "
        f"gate={'PASS' if summary.gate_passed else 'BLOCKED'}"
    )
    if not summary.gate_passed:
        for reason in summary.gate_failure_reasons:
            print(f"  [BLOCK] {reason}")
        return 1
    print(f"[OK] Baseline eval report -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
