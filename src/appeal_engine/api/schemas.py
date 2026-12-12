"""API 请求/响应与 SSE 流式事件序列化契约（零外部依赖）。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from ..models import LiabilityReport


@dataclass
class SSEEvent:
    event: str  # evidence_ready | audit_ready | reinspection_triggered | completed
    data: dict[str, Any]


def format_sse_event(evt: SSEEvent) -> str:
    payload = json.dumps(evt.data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {evt.event}\ndata: {payload}\n\n"


def serialize_liability_report(report: LiabilityReport) -> dict[str, Any]:
    return {
        "case_id": report.case_id,
        "rev_no": report.rev_no,
        "rule_package_version": report.rule_package_version,
        "audit_mode": report.audit_mode.value,
        "overall_summary_line": report.overall_summary_line,
        "counts": {
            "liable": len(report.liable_list),
            "risk": len(report.risk_list),
            "observe": len(report.observe_pool),
            "process_log": len(report.process_log),
        },
        "liable_list": [
            {
                "clause_code": a.clause_code,
                "clause_text": a.clause_text,
                "recall_channels": a.recall_channels,
                "trigger_point": a.trigger_facts,
                "policies_applied": a.policies_applied,
                "evidence_refs": a.evidence_refs,
            }
            for a in report.liable_list
        ],
        "risk_list": [
            {
                "clause_code": a.clause_code,
                "clause_text": a.clause_text,
                "recall_channels": a.recall_channels,
                "trigger_fact": a.trigger_facts,
                "current_gap": a.current_gap,
                "external_query_path": a.external_query_path,
                "policies_applied": a.policies_applied,
                "evidence_refs": a.evidence_refs,
            }
            for a in report.risk_list
        ],
        "observe_pool": [
            {
                "item": o.item,
                "weak_clue": o.weak_clue,
                "reason_not_in_risk": o.reason_not_in_risk,
            }
            for o in report.observe_pool
        ],
        "process_log": [
            {
                "clause_code": a.clause_code,
                "clause_text": a.clause_text,
                "verdict": a.verdict.value,
                "recall_channels": a.recall_channels,
                "trigger_facts": a.trigger_facts,
                "exemption_applied": a.exemption_applied,
                "policies_applied": a.policies_applied,
                "evidence_refs": a.evidence_refs,
            }
            for a in report.process_log
        ],
        "reinspection_directives": [asdict(d) for d in report.reinspection_directives],
    }
