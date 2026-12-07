"""
FastAPI 应用入口骨架（对应 docs/系统架构与技术详设.md 第 6 章 REST & SSE 接口）。
生产运行需安装可选依赖：pip install -e ".[api]"
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from ..audit_checks import check_rpt_09_date_format_uniform, check_rpt_10_phone_masking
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
from ..rule_loader import CompiledRulePackage, load_rule_package
from .schemas import SSEEvent, format_sse_event, serialize_liability_report

DEFAULT_SD_PACKAGE = (
    Path(__file__).resolve().parents[3]
    / "rules"
    / "provinces"
    / "sd"
    / "v3.0.0-sd"
    / "compiled_effective_package.json"
)


def create_app(package_path: str | Path = DEFAULT_SD_PACKAGE) -> Any:
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.responses import StreamingResponse
    except ImportError as exc:
        raise RuntimeError(
            "FastAPI 未安装。请先运行 `pip install -e '.[api]'` 再启动 HTTP 服务。"
        ) from exc

    pkg: CompiledRulePackage = load_rule_package(package_path)
    evaluator = DeterministicLiabilityEvaluator(pkg)

    app = FastAPI(
        title="AI+有责申诉预审与判责智能系统 API",
        version=pkg.version,
        description="提交前材料合规预审 + 工信部口径模拟判责 + 回访四要素上报",
    )

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "package_id": pkg.package_id,
            "province_code": pkg.province_code,
            "rule_version": pkg.version,
            "checksum_sha256": pkg.checksum_sha256,
        }

    @app.get("/api/v1/rules/active")
    def get_active_rules_summary() -> dict[str, Any]:
        return {
            "package_id": pkg.package_id,
            "province_code": pkg.province_code,
            "version": pkg.version,
            "checksum_sha256": pkg.checksum_sha256,
            "policy_switches": pkg.policy_switches,
            "stats": pkg.raw.get("stats", {}),
        }

    @app.post("/api/v1/cases/evaluate-deterministic")
    def evaluate_case_deterministic(payload: dict[str, Any]) -> dict[str, Any]:
        """执行确定性规则与口径评估，返回强约束五态报告与定向复核指令。"""
        try:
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
                for a in payload.get("artifacts", [])
            ]
            ext_map = {
                k: ExternalVerifyResult(
                    adapter_type=k,
                    status=ExternalVerifyStatus(v["status"]),
                    platform_name=v.get("platform_name", ""),
                    detail=v.get("detail", ""),
                    manual_fallback_guide=v.get("manual_fallback_guide", ""),
                )
                for k, v in payload.get("external_verifications", {}).items()
            }
            case = AppealCaseContext(
                case_id=payload["case_id"],
                province_code=payload.get("province_code", pkg.province_code),
                business_handle_date=date.fromisoformat(payload["business_handle_date"]) if payload.get("business_handle_date") else None,
                appeal_submitted_date=date.fromisoformat(payload["appeal_submitted_date"]) if payload.get("appeal_submitted_date") else None,
                dispute_type_tags=set(payload.get("dispute_type_tags", [])),
                artifacts=artifacts,
                external_verifications=ext_map,
                reinspection_loop=int(payload.get("reinspection_loop", 0)),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid case payload: {exc}") from exc

        report_text = payload.get("report_text", "")
        quick_audit = [
            check_rpt_09_date_format_uniform(report_text).__dict__,
            check_rpt_10_phone_masking(report_text).__dict__,
        ]
        liability_report = evaluator.evaluate(
            case=case,
            extra_recalled=payload.get("extra_recalled"),
            rev_no=int(payload.get("rev_no", 1)),
        )
        return {
            "deterministic_audit": quick_audit,
            "liability_report": serialize_liability_report(liability_report),
        }

    @app.get("/api/v1/cases/{case_id}/revisions/{rev_no}/stream")
    def stream_revision_progress(case_id: str, rev_no: int) -> Any:
        """SSE 分阶段进度推送契约示例端点（生产环境对接异步任务队列事件流）。"""
        def event_gen():
            yield format_sse_event(SSEEvent("evidence_ready", {"case_id": case_id, "rev_no": rev_no, "progress": 25}))
            yield format_sse_event(SSEEvent("audit_ready", {"case_id": case_id, "rev_no": rev_no, "progress": 55}))
            yield format_sse_event(SSEEvent("completed", {"case_id": case_id, "rev_no": rev_no, "progress": 100}))

        return StreamingResponse(event_gen(), media_type="text/event-stream")

    return app


try:
    app = create_app()
except RuntimeError:
    app = None
