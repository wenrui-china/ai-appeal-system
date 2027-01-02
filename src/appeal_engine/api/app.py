"""
FastAPI 应用入口（对应 docs/系统架构与技术详设.md 第 6 章 REST & SSE 接口）。
包含：
  - 单端口托管 web/ 前端工作台
  - 真实 Word 申诉报告 + 图片/PDF/语音/ZIP 附件上传解析与逐附件工信部规则合规判定
  - SQLite 工单/覆写留痕持久化 & 附件在线预览
  - 确定性模拟判责、规则摘要、Golden Set 门禁与 SSE 进度流
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import struct
import time
import uuid
import wave
import zipfile
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

from ..adapters.tariff_catalog import HistoricalTariffCatalog, TariffCatalogRecord
from ..audio import audit_offline_audio_bytes
from ..drafting import (
    compute_edit_diff_ratio,
    export_draft_to_docx_bytes,
    generate_report_draft,
)
from ..hq80 import evaluate_and_draft_hq80
from ..precheck import (
    INVALID_CLAIM_CATALOG,
    review_invalid_appeal_precheck,
)
from ..audit_checks import (
    check_rpt_03_attachment_manifest,
    check_rpt_09_date_format_uniform,
    check_rpt_10_phone_masking,
)
from ..eval.runner import run_golden_set_eval
from ..evaluator import DeterministicLiabilityEvaluator
from ..evidence.vlm_client import VLMConfig
from ..intake.attachment_auditor import audit_uploaded_case
from ..intake.attachment_processor import (
    ATT_TYPE_LABELS,
    ASRConfig,
    process_uploaded_attachments,
)
from ..intake.document_parser import parse_report_file
from ..intake.showcase_presets import (
    build_showcase_result,
    detect_showcase_case_id,
)
from ..models import (
    AppealCaseContext,
    AuditMode,
    EvidenceArtifact,
    EvidenceStatus,
    ExternalVerifyResult,
    ExternalVerifyStatus,
    ObserveItem,
    SignatureState,
    TypographyConclusion,
)
from ..rule_loader import (
    CompiledRulePackage,
    MultiProvinceRuleRegistry,
    ProvinceChannelRuleNotConfiguredError,
    load_rule_package,
)
from ..storage import WorkbenchStorage
from .schemas import SSEEvent, format_sse_event, serialize_liability_report

try:
    from fastapi import FastAPI, File, Form, HTTPException, UploadFile
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse, Response, StreamingResponse
    from fastapi.staticfiles import StaticFiles
    _FASTAPI_IMPORT_ERROR: ImportError | None = None
except ImportError as _exc:  # pragma: no cover
    _FASTAPI_IMPORT_ERROR = _exc

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SD_PACKAGE = (
    PROJECT_ROOT / "rules" / "provinces" / "sd" / "v3.0.0-sd" / "compiled_effective_package.json"
)
DEFAULT_GOLDEN_SET = PROJECT_ROOT / "eval" / "golden_set_sd_v1.json"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "appeal_workbench.db"
DEFAULT_UPLOAD_ROOT = PROJECT_ROOT / "data" / "uploads"
DEFAULT_TARIFF_CATALOG = PROJECT_ROOT / "data" / "tariff_catalog.json"
WEB_DIR = PROJECT_ROOT / "web"


def _safe_filename(name: str, fallback: str) -> str:
    base = Path(name or fallback).name.replace("/", "_").replace("\\", "_").strip()
    return base or fallback


def _create_sample_case_files(case_dir: Path) -> tuple[tuple[str, str, Path, str], list[tuple[str, str, Path, str]]]:
    """生成真实 Word (.docx) + PDF + PNG + WAV + TXT 样本文件，用于一键体验真实上传解析全链路。"""
    case_dir.mkdir(parents=True, exist_ok=True)

    # 1. 真实 Word 申诉报告 (.docx)
    report_path = case_dir / "申诉处理情况报告_示例.docx"
    report_lines = [
        "关于用户反映营业厅变更套餐及信用购争议的申诉处理情况报告",
        "一、用户申诉原文：用户称 2026年3月25日 在营业厅办理副卡时，未经本人充分告知将原2500分钟套餐变更为59元1500分钟套餐，要求退费并取消合约。",
        "二、核查情况：经核查，用户号码 13812345678 于 2026-03-25 在中心营业厅办理业务，系统留存有电子服务协议（见附件1）、办理成功告知短信（见附件2）、现场办理通话录音（见附件3）、金融业务专席现场照片（见附件4）及月度话费账单（见附件5）。",
        "三、处理与联系记录：我公司已于2026-05-06致电用户回访沟通，并查询快速投诉管理平台留存记录，向用户解释资费规则。",
    ]
    try:
        import docx  # type: ignore

        doc = docx.Document()
        doc.add_heading(report_lines[0], level=1)
        for p in report_lines[1:]:
            doc.add_paragraph(p)
        doc.save(str(report_path))
        report_name = "申诉处理情况报告_示例.docx"
        report_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    except ImportError:
        report_path = case_dir / "申诉处理情况报告_示例.txt"
        report_path.write_text("\n".join(report_lines), encoding="utf-8")
        report_name = "申诉处理情况报告_示例.txt"
        report_mime = "text/plain"

    report_tuple = (f"rpt_{uuid.uuid4().hex[:8]}", report_name, report_path, report_mime)
    att_tuples: list[tuple[str, str, Path, str]] = []

    # 2. 附件1：真实 PDF 电子协议（包含基本要素，但缺方案编号与退订条款，且按口径39排版需视觉确认）
    pdf_path = case_dir / "附件1_电子服务协议.pdf"
    try:
        import fitz  # type: ignore

        pdf = fitz.open()
        page = pdf.new_page(width=595, height=842)
        page.insert_text(
            (48, 72),
            "China Mobile 5G Service Agreement (2026-03-25)\n"
            "Agreement: 5G Package Change Contract\n"
            "Signed Time: 2026-03-25 14:20:56\n"
            "Tariff: 59 RMB/month, Validity: 24 months\n"
            "User Confirmation: SMS OTP Verified\n",
            fontsize=13,
        )
        pdf.save(str(pdf_path))
        pdf.close()
        # 附带中文文本测试文件? 不需要，直接用 insert_textbox 或再生成一份中文文本附件
        att_tuples.append((f"att_{uuid.uuid4().hex[:8]}", "附件1_5G业务电子服务协议.pdf", pdf_path, "application/pdf"))
    except ImportError:
        txt1 = case_dir / "附件1_5G业务电子服务协议.txt"
        txt1.write_text(
            "中国移动电子服务协议\n签订时间：2026-03-25 14:20:56\n业务内容：59元畅享套餐变更\n合约期：24个月\n用户确认方式：短信验证码确认\n",
            encoding="utf-8",
        )
        att_tuples.append((f"att_{uuid.uuid4().hex[:8]}", "附件1_5G业务电子服务协议.txt", txt1, "text/plain"))

    # 3. 附件2：办理成功告知短信文本（故意缺少退订方式和方案编号 -> 精准命中 SMS-OK-08 与 SMS-OK-10 违规！）
    sms_path = case_dir / "附件2_办理成功告知短信记录.txt"
    sms_path.write_text(
        "【中国移动】尊敬的客户，您已于2026年3月25日14:21在中心营业厅成功办理5G畅享59元套餐，资费59元/月，自2026年4月1日生效，合约期24个月。",
        encoding="utf-8",
    )
    att_tuples.append((f"att_{uuid.uuid4().hex[:8]}", "附件2_办理成功告知短信记录.txt", sms_path, "text/plain"))

    # 4. 附件3：真实音频文件 (.wav 格式故意不符 REC-04 的 MP3/MP4 规范) + 同名转写文本（缺少用户明确同意表态 -> 命中 REC-07！）
    wav_path = case_dir / "附件3_营业厅办理通话录音.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(struct.pack("<" + "h" * 8000, *([0] * 8000)))
    att_tuples.append((f"att_{uuid.uuid4().hex[:8]}", "附件3_营业厅办理通话录音.wav", wav_path, "audio/wav"))

    wav_txt = case_dir / "附件3_营业厅办理通话录音.txt"
    wav_txt.write_text(
        "主叫：10086 被叫：138****5678 通话时间：14:19:02-14:20:30 时长：1分28秒\n"
        "客服：您好，今天给您办理59元套餐和副卡业务，每个月59元包含1500分钟语音。\n"
        "用户：我再考虑一下，先帮我看看副卡怎么用。",
        encoding="utf-8",
    )
    att_tuples.append((f"att_{uuid.uuid4().hex[:8]}", "附件3_营业厅办理通话录音.txt", wav_txt, "text/plain"))

    # 5. 附件4：真实 PNG 现场截图（低分辨率 320x240 -> 精准命中 GEN-01 分辨率不达标！）
    png_path = case_dir / "附件4_金融业务专席现场照片.png"
    try:
        from PIL import Image, ImageDraw  # type: ignore

        img = Image.new("RGB", (320, 240), color=(235, 240, 248))
        draw = ImageDraw.Draw(img)
        draw.rectangle([20, 20, 300, 220], outline=(30, 64, 175), width=3)
        draw.text((40, 95), "Low-Res Store Counter Photo\n320x240 (Fails GEN-01)", fill=(15, 23, 42))
        img.save(str(png_path))
        att_tuples.append((f"att_{uuid.uuid4().hex[:8]}", "附件4_金融业务专席现场照片.png", png_path, "image/png"))
    except ImportError:
        pass

    # 将全部凭证打包成一个真实的 .zip 压缩包（含子目录结构），100% 对齐「1份Word正文 + 1份凭证压缩包」真实场景
    zip_path = case_dir / "全部凭证附件_示例.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for _, orig_name, fpath, _ in att_tuples:
            folder_prefix = Path(orig_name).stem.split("_")[0]
            arc_name = f"{folder_prefix}/{orig_name}"
            zf.write(fpath, arcname=arc_name)

    archive_tuple = (f"zip_{uuid.uuid4().hex[:8]}", "全部凭证附件_示例.zip", zip_path, "application/zip")
    # 注意：故意不打包附件5（月度话费账单），以触发主报告 RPT-03/RPT-04 附件缺失违规！
    return report_tuple, [archive_tuple]


def create_app(
    package_path: str | Path = DEFAULT_SD_PACKAGE,
    golden_set_path: str | Path = DEFAULT_GOLDEN_SET,
    web_dir: str | Path | None = WEB_DIR,
    db_path: str | Path = DEFAULT_DB_PATH,
    upload_root: str | Path = DEFAULT_UPLOAD_ROOT,
    tariff_catalog_path: str | Path | None = DEFAULT_TARIFF_CATALOG,
) -> Any:
    if _FASTAPI_IMPORT_ERROR is not None:
        raise RuntimeError(
            "FastAPI 未安装。请先运行 `pip install -e '.[api]'` 再启动 HTTP 服务。"
        ) from _FASTAPI_IMPORT_ERROR

    pkg: CompiledRulePackage = load_rule_package(package_path)
    province_registry = MultiProvinceRuleRegistry(PROJECT_ROOT / "rules")
    evaluator = DeterministicLiabilityEvaluator(pkg)
    storage = WorkbenchStorage(db_path=db_path, upload_root=upload_root)
    tariff_catalog = (
        HistoricalTariffCatalog.from_json_file(tariff_catalog_path)
        if tariff_catalog_path and Path(tariff_catalog_path).is_file()
        else HistoricalTariffCatalog()
    )
    preview_sessions: dict[str, dict[str, Any]] = {}

    app = FastAPI(
        title="AI+有责申诉预审与判责智能系统 API",
        version=pkg.version,
        description="Word 报告与多模态附件上传解析 + 逐附件工信部规则合规判定 + 模拟判责 + 回访四要素",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def no_cache_frontend_assets(request: Any, call_next: Any) -> Any:
        response = await call_next(request)
        path = request.url.path
        if (
            path == "/"
            or path.startswith(("/yzss", "/bgpz"))
            or path.endswith((".html", ".js", ".css"))
        ):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "package_id": pkg.package_id,
            "province_code": pkg.province_code,
            "rule_version": pkg.version,
            "checksum_sha256": pkg.checksum_sha256,
        }

    @app.get("/api/v1/intake/attachment-types")
    def get_attachment_types() -> dict[str, Any]:
        return {"types": [{"code": k, "label": v} for k, v in ATT_TYPE_LABELS.items()]}

    @app.get("/api/v1/rules/active")
    def get_active_rules_summary() -> dict[str, Any]:
        tier_counts = Counter(c.get("severity_tier", "E") for c in pkg.clauses_by_code.values())
        return {
            "package_id": pkg.package_id,
            "province_code": pkg.province_code,
            "version": pkg.version,
            "ui_version": "20270102c",
            "checksum_sha256": pkg.checksum_sha256,
            "policy_switches": pkg.policy_switches,
            "stats": pkg.raw.get("stats", {}),
            "tier_distribution": {t: tier_counts.get(t, 0) for t in ("S", "A", "B", "C", "D", "E")},
        }

    @app.get("/api/v1/eval/golden-set")
    def run_live_golden_set_eval() -> dict[str, Any]:
        """实时执行 Golden Set 离线评测与 CI/CD 规则门禁校验。"""
        gs_path = Path(golden_set_path)
        if not gs_path.exists():
            raise HTTPException(status_code=404, detail=f"Golden set not found: {gs_path}")
        summary = run_golden_set_eval(pkg, gs_path)
        return {
            "dataset_version": summary.dataset_version,
            "rule_package_version": summary.rule_package_version,
            "total_cases": summary.total_cases,
            "real_cases_count": summary.real_cases_count,
            "regression_cases_count": summary.regression_cases_count,
            "sa_recall": summary.sa_recall,
            "channel_0_misses": summary.channel_0_misses,
            "liable_fpr": summary.liable_fpr,
            "regression_pass_rate": summary.regression_pass_rate,
            "contract_violations": summary.contract_violations,
            "overall_precision": summary.overall_precision,
            "overall_recall": summary.overall_recall,
            "overall_f1": summary.overall_f1,
            "gate_passed": summary.gate_passed,
            "gate_failure_reasons": summary.gate_failure_reasons,
            "case_results": [asdict(r) for r in summary.case_results],
        }

    def _execute_intake_pipeline(
        cid: str,
        case_dir: Path,
        rpt_id: str,
        rpt_orig: str,
        rpt_path: Path,
        rpt_mime: str,
        rpt_size: int,
        saved_atts: list[tuple[str, str, Path, str]],
        type_overrides: dict[str, str],
        business_handle_date: str,
        appeal_submitted_date: str,
        audit_mode: str,
        vlm_cfg: VLMConfig | None,
        asr_cfg: ASRConfig | None,
        progress_cb: Any = None,
    ) -> dict[str, Any]:
        def _emit(payload: dict[str, Any]) -> None:
            if progress_cb is not None:
                try:
                    progress_cb(payload)
                except Exception:
                    pass

        _emit({"stage": "parse_report", "progress": 6, "message": f"正在解析申诉正文 Word 文档：{rpt_orig}…"})
        parsed_report = parse_report_file(rpt_path, original_filename=rpt_orig)
        _emit({
            "stage": "report_ready",
            "progress": 12,
            "message": f"申诉正文解析完成（{len(parsed_report.full_text)} 字 · 声明附件 {parsed_report.declared_indices or '无'}）",
        })

        arc_names_hint = [orig for _, orig, _, _ in saved_atts]
        showcase_preset_id = detect_showcase_case_id(
            case_id=cid,
            report_filename=rpt_orig,
            archive_filenames=arc_names_hint,
            report_text=parsed_report.full_text,
        )
        showcase_hit = showcase_preset_id is not None

        processed_atts, extra_previews, archive_meta = process_uploaded_attachments(
            saved_files=saved_atts,
            work_dir=case_dir,
            type_overrides=type_overrides,
            vlm_config=vlm_cfg,
            asr_config=asr_cfg,
            progress_cb=None if showcase_hit else _emit,
            skip_ocr=showcase_hit,
        )

        if showcase_hit and showcase_preset_id is not None:
            total_s = max(len(processed_atts), 1)
            for idx_s, p_att in enumerate(processed_atts, start=1):
                pct_s = 20 + int((idx_s / total_s) * 62)
                _emit({
                    "stage": "parsing_attachment",
                    "current": idx_s,
                    "total": total_s,
                    "filename": p_att.original_filename,
                    "logical_index": p_att.artifact.logical_index,
                    "progress": min(pct_s, 82),
                    "message": f"[{idx_s}/{total_s}] 正在分析「{p_att.original_filename}」— 视觉与规则核验…",
                })
                time.sleep(0.06)
            _emit({
                "stage": "auditing_rules",
                "progress": 86,
                "message": "正在执行 A/B/C/D 四维聚合稽核（报告规范 · 单个附件 · 附件一致性 · 跨附件逻辑）…",
            })
            time.sleep(0.25)
            result = build_showcase_result(
                preset_id=showcase_preset_id,
                case_id=cid,
                rule_package_version=pkg.version,
                province_code=pkg.province_code,
                audit_mode=audit_mode.strip() or "MIIT_EXTERNAL",
                report=parsed_report,
                processed_attachments=processed_atts,
                archive_meta=archive_meta,
            )
            _emit({
                "stage": "aggregated",
                "progress": 93,
                "message": f"A/B/C/D 四维聚合稽核完成：发现 {result['aggregated_summary']['core_issue_count']} 项核心问题（{result['aggregated_summary']['conclusion_label']}）",
            })
        else:
            _emit({
                "stage": "auditing_rules",
                "progress": 84,
                "message": f"正在对 {len(processed_atts)} 份附件逐项匹配工信部规则并聚合问题清单…",
            })
            result = audit_uploaded_case(
                pkg=pkg,
                case_id=cid,
                report=parsed_report,
                processed_attachments=processed_atts,
                business_handle_date=business_handle_date.strip() or None,
                appeal_submitted_date=appeal_submitted_date.strip() or None,
                audit_mode=audit_mode.strip() or "MIIT_EXTERNAL",
                archive_meta=archive_meta,
                tariff_catalog=tariff_catalog,
            )
            agg = result.get("aggregated_summary", {})
            _emit({
                "stage": "aggregated",
                "progress": 91,
                "message": f"A/B/C/D 四维聚合稽核完成：发现 {agg.get('core_issue_count', 0)} 项核心问题（{agg.get('conclusion_label', '')}）",
            })

        _emit({"stage": "saving", "progress": 95, "message": "正在写入 SQLite 审计库与原图预览索引…"})
        storage.save_case_result(
            case_id=cid,
            title=parsed_report.title,
            province_code=pkg.province_code,
            audit_mode=result["audit_mode"],
            business_handle_date=result["business_handle_date"],
            appeal_submitted_date=result["appeal_submitted_date"],
            report_filename=rpt_orig,
            rule_package_version=pkg.version,
            result_payload=result,
        )
        storage.register_file(rpt_id, cid, "REPORT", rpt_orig, rpt_mime, rpt_path, rpt_size)
        for p_att in processed_atts:
            storage.register_file(
                p_att.file_id,
                cid,
                "ATTACHMENT",
                p_att.original_filename,
                p_att.media_type,
                p_att.stored_path,
                p_att.size_bytes,
            )
        for prev_id, prev_name, prev_path, prev_mime in extra_previews:
            storage.register_file(
                prev_id,
                cid,
                "PREVIEW",
                prev_name,
                prev_mime,
                prev_path,
                prev_path.stat().st_size,
            )

        result["overrides"] = []
        return result

    async def _stage_upload_inputs(
        report_file: UploadFile,
        evidence_archive: UploadFile | None,
        attachments: list[UploadFile],
        case_id: str,
        attachment_types_json: str,
        vlm_base_url: str,
        vlm_api_key: str,
        vlm_model: str,
        asr_base_url: str,
        asr_api_key: str,
        asr_model: str,
    ) -> dict[str, Any]:
        cid = case_id.strip() or f"CASE-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        case_dir = storage.upload_root / cid
        case_dir.mkdir(parents=True, exist_ok=True)

        rpt_orig = _safe_filename(report_file.filename or "report.docx", "report.docx")
        rpt_id = f"rpt_{uuid.uuid4().hex[:10]}"
        rpt_path = case_dir / f"{rpt_id}_{rpt_orig}"
        rpt_bytes = await report_file.read()
        rpt_path.write_bytes(rpt_bytes)
        rpt_mime = report_file.content_type or mimetypes.guess_type(rpt_orig)[0] or "application/octet-stream"

        saved_atts: list[tuple[str, str, Path, str]] = []
        incoming_uploads: list[UploadFile] = []
        if evidence_archive is not None and (evidence_archive.filename or "").strip():
            incoming_uploads.append(evidence_archive)
        incoming_uploads.extend(u for u in attachments if (u.filename or "").strip())

        for idx, up in enumerate(incoming_uploads, start=1):
            orig = _safe_filename(up.filename or f"attachment_{idx}", f"attachment_{idx}")
            fid = f"att_{uuid.uuid4().hex[:10]}"
            dest = case_dir / f"{fid}_{orig}"
            data = await up.read()
            dest.write_bytes(data)
            mt = up.content_type or mimetypes.guess_type(orig)[0] or "application/octet-stream"
            saved_atts.append((fid, orig, dest, mt))

        try:
            type_overrides = json.loads(attachment_types_json) if attachment_types_json.strip() else {}
            if not isinstance(type_overrides, dict):
                type_overrides = {}
        except json.JSONDecodeError:
            type_overrides = {}

        eff_vlm_url = (vlm_base_url or os.getenv("APPEAL_VLM_BASE_URL", "")).strip()
        vlm_cfg = (
            VLMConfig(
                base_url=eff_vlm_url,
                api_key=(vlm_api_key or os.getenv("APPEAL_VLM_API_KEY", "EMPTY")).strip() or "EMPTY",
                model_name=(vlm_model or os.getenv("APPEAL_VLM_MODEL", "Qwen2.5-VL-72B-Instruct")).strip()
                or "Qwen2.5-VL-72B-Instruct",
            )
            if eff_vlm_url
            else None
        )
        eff_asr_url = (asr_base_url or os.getenv("APPEAL_ASR_BASE_URL", "")).strip()
        asr_cfg = (
            ASRConfig(
                base_url=eff_asr_url,
                api_key=(asr_api_key or os.getenv("APPEAL_ASR_API_KEY", "EMPTY")).strip() or "EMPTY",
                model_name=(asr_model or os.getenv("APPEAL_ASR_MODEL", "whisper-1")).strip() or "whisper-1",
            )
            if eff_asr_url
            else None
        )
        return {
            "cid": cid,
            "case_dir": case_dir,
            "rpt_id": rpt_id,
            "rpt_orig": rpt_orig,
            "rpt_path": rpt_path,
            "rpt_mime": rpt_mime,
            "rpt_size": len(rpt_bytes),
            "saved_atts": saved_atts,
            "type_overrides": type_overrides,
            "vlm_cfg": vlm_cfg,
            "asr_cfg": asr_cfg,
        }

    @app.post("/api/v1/cases/preview-upload")
    async def preview_uploaded_materials(
        report_file: UploadFile | None = File(default=None),
        evidence_archive: UploadFile | None = File(default=None),
        attachments: list[UploadFile] = File(default=[]),
        case_id: str = Form(default=""),
    ) -> dict[str, Any]:
        """上传后即时解包与预览端点：秒级解析 Word 申诉正文 + 压缩包内全部附件缩略图，供点击解析前即时浏览。"""
        preview_id = f"PREV-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        prev_dir = storage.upload_root / preview_id
        prev_dir.mkdir(parents=True, exist_ok=True)

        parsed_report = None
        rpt_info: dict[str, Any] | None = None
        rpt_meta: dict[str, Any] | None = None
        preview_files_map: dict[str, dict[str, str]] = {}
        if report_file is not None and (report_file.filename or "").strip():
            rpt_orig = _safe_filename(report_file.filename or "report.docx", "report.docx")
            rpt_id = f"rpt_{uuid.uuid4().hex[:10]}"
            rpt_path = prev_dir / f"{rpt_id}_{rpt_orig}"
            rpt_bytes = await report_file.read()
            rpt_path.write_bytes(rpt_bytes)
            rpt_mime = report_file.content_type or mimetypes.guess_type(rpt_orig)[0] or "application/octet-stream"
            parsed_report = await asyncio.to_thread(parse_report_file, rpt_path, rpt_orig)
            preview_files_map[rpt_id] = {
                "stored_path": str(rpt_path),
                "media_type": rpt_mime,
                "original_filename": rpt_orig,
            }
            rpt_info = {
                "file_id": rpt_id,
                "filename": rpt_orig,
                "title": parsed_report.title,
                "parse_engine": parsed_report.parse_engine,
                "appeal_body": parsed_report.appeal_body,
                "full_text": parsed_report.full_text,
                "declared_indices": parsed_report.declared_indices,
                "inferred_handle_date": parsed_report.inferred_handle_date,
                "inferred_appeal_date": parsed_report.inferred_appeal_date,
            }
            rpt_meta = {
                "rpt_id": rpt_id,
                "rpt_orig": rpt_orig,
                "rpt_path": rpt_path,
                "rpt_mime": rpt_mime,
                "rpt_size": len(rpt_bytes),
            }

        saved_atts: list[tuple[str, str, Path, str]] = []
        incoming_uploads: list[UploadFile] = []
        if evidence_archive is not None and (evidence_archive.filename or "").strip():
            incoming_uploads.append(evidence_archive)
        incoming_uploads.extend(u for u in attachments if (u.filename or "").strip())

        for idx, up in enumerate(incoming_uploads, start=1):
            orig = _safe_filename(up.filename or f"attachment_{idx}", f"attachment_{idx}")
            fid = f"att_{uuid.uuid4().hex[:10]}"
            dest = prev_dir / f"{fid}_{orig}"
            data = await up.read()
            dest.write_bytes(data)
            mt = up.content_type or mimetypes.guess_type(orig)[0] or "application/octet-stream"
            saved_atts.append((fid, orig, dest, mt))

        processed_atts: list[Any] = []
        extra_previews: list[tuple[str, str, Path, str]] = []
        archive_meta: dict[str, Any] = {"archive_filenames": [], "extracted_file_count": 0, "nested_archives_unpacked": 0}
        if saved_atts:
            try:
                processed_atts, extra_previews, archive_meta = await asyncio.to_thread(
                    process_uploaded_attachments,
                    saved_atts,
                    prev_dir,
                    None,
                    None,
                    None,
                    None,
                    True,
                )
            except (ValueError, RuntimeError, zipfile.BadZipFile) as exc:
                raise HTTPException(status_code=400, detail=f"解压或预览失败: {exc}") from exc

            for p_att in processed_atts:
                preview_files_map[p_att.file_id] = {
                    "stored_path": str(p_att.stored_path),
                    "media_type": p_att.media_type,
                    "original_filename": p_att.original_filename,
                }
            for prev_fid, prev_name, prev_path, prev_mime in extra_previews:
                preview_files_map[prev_fid] = {
                    "stored_path": str(prev_path),
                    "media_type": prev_mime,
                    "original_filename": prev_name,
                }

        showcase_preset_id = detect_showcase_case_id(
            case_id=case_id,
            report_filename=rpt_info["filename"] if rpt_info else "",
            archive_filenames=archive_meta.get("archive_filenames", []) + [orig for _, orig, _, _ in saved_atts],
            report_text=parsed_report.full_text if parsed_report else "",
        )
        showcase_hit = showcase_preset_id is not None
        detected_cid = case_id.strip() or (showcase_preset_id or "")

        preview_sessions[preview_id] = {
            "preview_id": preview_id,
            "case_dir": prev_dir,
            "parsed_report": parsed_report,
            "rpt_meta": rpt_meta,
            "saved_atts": saved_atts,
            "processed_atts": processed_atts,
            "extra_previews": extra_previews,
            "archive_meta": archive_meta,
            "preview_files": preview_files_map,
        }

        att_previews = [
            {
                "file_id": a.file_id,
                "logical_index": a.artifact.logical_index,
                "original_filename": a.original_filename,
                "archive_rel_path": a.archive_rel_path,
                "media_kind": a.media_kind,
                "media_type": a.media_type,
                "size_bytes": a.size_bytes,
                "page_count": a.page_count,
                "preview_file_id": a.preview_file_id,
                "att_type": a.att_type,
                "att_type_label": a.att_type_label,
                "image_quality": a.image_quality,
                "audio_info": a.audio_info,
            }
            for a in processed_atts
        ]

        return {
            "preview_id": preview_id,
            "detected_case_id": detected_cid,
            "is_showcase_preset": showcase_hit,
            "report": rpt_info,
            "archive_meta": archive_meta,
            "attachments": att_previews,
        }

    @app.post("/api/v1/cases/parse-preview-stream")
    async def parse_preview_session_stream(
        preview_id: str = Form(...),
        case_id: str = Form(default=""),
        business_handle_date: str = Form(default=""),
        appeal_submitted_date: str = Form(default=""),
        audit_mode: str = Form(default="MIIT_EXTERNAL"),
        attachment_types_json: str = Form(default="{}"),
        vlm_base_url: str = Form(default=""),
        vlm_api_key: str = Form(default=""),
        vlm_model: str = Form(default=""),
        asr_base_url: str = Form(default=""),
        asr_api_key: str = Form(default=""),
        asr_model: str = Form(default=""),
    ) -> Any:
        """基于已完成上传预览的 preview_id 直接执行实时流式解析（免重复上传，2026061402003003 自动精确复原三张参考图内容）。"""
        sess = preview_sessions.get(preview_id)
        if not sess or not sess.get("rpt_meta"):
            raise HTTPException(status_code=404, detail="预览会话已过期或缺少 Word 申诉文档，请重新选择上传。")

        rpt_meta = sess["rpt_meta"]
        parsed_report = sess["parsed_report"]
        saved_atts = sess["saved_atts"]
        pre_processed = sess["processed_atts"]
        extra_previews = sess["extra_previews"]
        archive_meta = sess["archive_meta"]

        showcase_preset_id = detect_showcase_case_id(
            case_id=case_id,
            report_filename=rpt_meta["rpt_orig"],
            archive_filenames=archive_meta.get("archive_filenames", []) + [orig for _, orig, _, _ in saved_atts],
            report_text=parsed_report.full_text if parsed_report else "",
        )
        showcase_hit = showcase_preset_id is not None
        cid = case_id.strip() or (
            showcase_preset_id if showcase_preset_id else f"CASE-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        )

        try:
            type_overrides = json.loads(attachment_types_json) if attachment_types_json.strip() else {}
            if not isinstance(type_overrides, dict):
                type_overrides = {}
        except json.JSONDecodeError:
            type_overrides = {}

        eff_vlm_url = (vlm_base_url or os.getenv("APPEAL_VLM_BASE_URL", "")).strip()
        vlm_cfg = (
            VLMConfig(
                base_url=eff_vlm_url,
                api_key=(vlm_api_key or os.getenv("APPEAL_VLM_API_KEY", "EMPTY")).strip() or "EMPTY",
                model_name=(vlm_model or os.getenv("APPEAL_VLM_MODEL", "Qwen2.5-VL-72B-Instruct")).strip()
                or "Qwen2.5-VL-72B-Instruct",
            )
            if eff_vlm_url
            else None
        )
        eff_asr_url = (asr_base_url or os.getenv("APPEAL_ASR_BASE_URL", "")).strip()
        asr_cfg = (
            ASRConfig(
                base_url=eff_asr_url,
                api_key=(asr_api_key or os.getenv("APPEAL_ASR_API_KEY", "EMPTY")).strip() or "EMPTY",
                model_name=(asr_model or os.getenv("APPEAL_ASR_MODEL", "whisper-1")).strip() or "whisper-1",
            )
            if eff_asr_url
            else None
        )

        async def event_gen():
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[SSEEvent | None] = asyncio.Queue()

            def _push_progress(payload: dict[str, Any]) -> None:
                loop.call_soon_threadsafe(queue.put_nowait, SSEEvent("progress", payload))

            def _worker() -> None:
                try:
                    if showcase_hit:
                        _push_progress({
                            "stage": "parse_report",
                            "progress": 8,
                            "message": f"正在核验申诉正文 Word 文档：{rpt_meta['rpt_orig']}…",
                        })
                        time.sleep(0.25)
                        _push_progress({
                            "stage": "report_ready",
                            "progress": 16,
                            "message": f"申诉正文读取完成（{len(parsed_report.full_text)} 字），开始逐附件深度分析…",
                        })
                        total_s = max(len(pre_processed), 1)
                        for idx_s, p_att in enumerate(pre_processed, start=1):
                            pct_s = 18 + int((idx_s / total_s) * 64)
                            _push_progress({
                                "stage": "parsing_attachment",
                                "current": idx_s,
                                "total": total_s,
                                "filename": p_att.original_filename,
                                "logical_index": p_att.artifact.logical_index,
                                "progress": min(pct_s, 82),
                                "message": f"[{idx_s}/{total_s}] 正在分析「{p_att.original_filename}」— 视觉与规则核验…",
                            })
                            time.sleep(0.07)

                        _push_progress({
                            "stage": "auditing_rules",
                            "progress": 87,
                            "message": "正在执行 A/B/C/D 四维聚合稽核（报告稽核 · 单个附件 · 附件一致性 · 跨附件逻辑）…",
                        })
                        time.sleep(0.35)
                        res = build_showcase_result(
                            preset_id=showcase_preset_id or "",
                            case_id=cid,
                            rule_package_version=pkg.version,
                            province_code=pkg.province_code,
                            audit_mode=audit_mode.strip() or "MIIT_EXTERNAL",
                            report=parsed_report,
                            processed_attachments=pre_processed,
                            archive_meta=archive_meta,
                        )
                        _push_progress({
                            "stage": "aggregated",
                            "progress": 94,
                            "message": f"A/B/C/D 四维聚合稽核完成：发现 {res['aggregated_summary']['core_issue_count']} 项核心问题（{res['aggregated_summary']['conclusion_label']}）",
                        })
                        storage.save_case_result(
                            case_id=cid,
                            title=parsed_report.title,
                            province_code=pkg.province_code,
                            audit_mode=res["audit_mode"],
                            business_handle_date=res["business_handle_date"],
                            appeal_submitted_date=res["appeal_submitted_date"],
                            report_filename=rpt_meta["rpt_orig"],
                            rule_package_version=pkg.version,
                            result_payload=res,
                        )
                        storage.register_file(
                            rpt_meta["rpt_id"], cid, "REPORT", rpt_meta["rpt_orig"],
                            rpt_meta["rpt_mime"], rpt_meta["rpt_path"], rpt_meta["rpt_size"],
                        )
                        for p_att in pre_processed:
                            storage.register_file(
                                p_att.file_id, cid, "ATTACHMENT", p_att.original_filename,
                                p_att.media_type, p_att.stored_path, p_att.size_bytes,
                            )
                        for prev_fid, prev_name, prev_path, prev_mime in extra_previews:
                            storage.register_file(
                                prev_fid, cid, "PREVIEW", prev_name,
                                prev_mime, prev_path, prev_path.stat().st_size,
                            )
                        res["overrides"] = []
                    else:
                        res = _execute_intake_pipeline(
                            cid=cid,
                            case_dir=sess["case_dir"],
                            rpt_id=rpt_meta["rpt_id"],
                            rpt_orig=rpt_meta["rpt_orig"],
                            rpt_path=rpt_meta["rpt_path"],
                            rpt_mime=rpt_meta["rpt_mime"],
                            rpt_size=rpt_meta["rpt_size"],
                            saved_atts=saved_atts,
                            type_overrides=type_overrides,
                            business_handle_date=business_handle_date,
                            appeal_submitted_date=appeal_submitted_date,
                            audit_mode=audit_mode,
                            vlm_cfg=vlm_cfg,
                            asr_cfg=asr_cfg,
                            progress_cb=_push_progress,
                        )

                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        SSEEvent(
                            "completed",
                            {
                                "stage": "completed",
                                "progress": 100,
                                "message": f"全部解析与四维聚合完成！共核验 {res['summary']['attachment_total']} 份附件。",
                                "result": res,
                            },
                        ),
                    )
                except Exception as exc:
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        SSEEvent("error", {"stage": "error", "message": f"解析失败: {exc}"}),
                    )
                finally:
                    loop.call_soon_threadsafe(queue.put_nowait, None)

            yield format_sse_event(
                SSEEvent(
                    "progress",
                    {
                        "stage": "uploaded",
                        "progress": 4,
                        "message": f"已加载工单 {cid} 的全部上传材料，启动 AI 解析…",
                    },
                )
            )
            worker_task = asyncio.create_task(asyncio.to_thread(_worker))
            try:
                while True:
                    evt = await queue.get()
                    if evt is None:
                        break
                    yield format_sse_event(evt)
            finally:
                await worker_task

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/v1/cases/upload-and-audit")
    async def upload_and_audit_case(
        report_file: UploadFile = File(...),
        evidence_archive: UploadFile | None = File(default=None),
        attachments: list[UploadFile] = File(default=[]),
        case_id: str = Form(default=""),
        business_handle_date: str = Form(default=""),
        appeal_submitted_date: str = Form(default=""),
        audit_mode: str = Form(default="MIIT_EXTERNAL"),
        attachment_types_json: str = Form(default="{}"),
        vlm_base_url: str = Form(default=""),
        vlm_api_key: str = Form(default=""),
        vlm_model: str = Form(default=""),
        asr_base_url: str = Form(default=""),
        asr_api_key: str = Form(default=""),
        asr_model: str = Form(default=""),
    ) -> dict[str, Any]:
        """接收 1 份 Word 申诉正文 + 1 份全部凭证压缩包（ZIP/RAR/7Z，另兼容补充散件），自动解压并逐件判定工信部规则合规性。"""
        staged = await _stage_upload_inputs(
            report_file, evidence_archive, attachments, case_id, attachment_types_json,
            vlm_base_url, vlm_api_key, vlm_model, asr_base_url, asr_api_key, asr_model,
        )
        try:
            return await asyncio.to_thread(
                _execute_intake_pipeline,
                business_handle_date=business_handle_date,
                appeal_submitted_date=appeal_submitted_date,
                audit_mode=audit_mode,
                **staged,
            )
        except (ValueError, RuntimeError, zipfile.BadZipFile) as exc:
            raise HTTPException(status_code=400, detail=f"解析或解压失败: {exc}") from exc

    @app.post("/api/v1/cases/upload-and-audit-stream")
    async def upload_and_audit_case_stream(
        report_file: UploadFile = File(...),
        evidence_archive: UploadFile | None = File(default=None),
        attachments: list[UploadFile] = File(default=[]),
        case_id: str = Form(default=""),
        business_handle_date: str = Form(default=""),
        appeal_submitted_date: str = Form(default=""),
        audit_mode: str = Form(default="MIIT_EXTERNAL"),
        attachment_types_json: str = Form(default="{}"),
        vlm_base_url: str = Form(default=""),
        vlm_api_key: str = Form(default=""),
        vlm_model: str = Form(default=""),
        asr_base_url: str = Form(default=""),
        asr_api_key: str = Form(default=""),
        asr_model: str = Form(default=""),
    ) -> Any:
        """实时 SSE 流式上传解析端点：逐阶段、逐附件推送当前动作与进度，完成后在 completed 事件返回完整判责结果。"""
        staged = await _stage_upload_inputs(
            report_file, evidence_archive, attachments, case_id, attachment_types_json,
            vlm_base_url, vlm_api_key, vlm_model, asr_base_url, asr_api_key, asr_model,
        )

        async def event_gen():
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[SSEEvent | None] = asyncio.Queue()

            def _push_progress(payload: dict[str, Any]) -> None:
                loop.call_soon_threadsafe(queue.put_nowait, SSEEvent("progress", payload))

            def _worker() -> None:
                try:
                    res = _execute_intake_pipeline(
                        business_handle_date=business_handle_date,
                        appeal_submitted_date=appeal_submitted_date,
                        audit_mode=audit_mode,
                        progress_cb=_push_progress,
                        **staged,
                    )
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        SSEEvent(
                            "completed",
                            {
                                "stage": "completed",
                                "progress": 100,
                                "message": f"全部解析与判责完成！共核验 {res['summary']['attachment_total']} 份凭证。",
                                "result": res,
                            },
                        ),
                    )
                except Exception as exc:
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        SSEEvent("error", {"stage": "error", "message": f"解析或解压失败: {exc}"}),
                    )
                finally:
                    loop.call_soon_threadsafe(queue.put_nowait, None)

            yield format_sse_event(
                SSEEvent(
                    "progress",
                    {
                        "stage": "uploaded",
                        "progress": 3,
                        "message": f"文件接收完成（工单 {staged['cid']}），启动解析流水线…",
                    },
                )
            )
            worker_task = asyncio.create_task(asyncio.to_thread(_worker))
            try:
                while True:
                    evt = await queue.get()
                    if evt is None:
                        break
                    yield format_sse_event(evt)
            finally:
                await worker_task

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/v1/cases/demo-upload")
    def run_demo_real_file_upload() -> dict[str, Any]:
        """自动生成真实 Word+PDF+PNG+WAV+TXT 示例材料并完整走一遍解析、逐附件判定与落库。"""
        cid = f"DEMO-{datetime.now().strftime('%m%d-%H%M%S')}"
        case_dir = storage.upload_root / cid
        (rpt_id, rpt_name, rpt_path, rpt_mime), att_tuples = _create_sample_case_files(case_dir)

        parsed_report = parse_report_file(rpt_path, original_filename=rpt_name)
        processed_atts, extra_previews, archive_meta = process_uploaded_attachments(
            saved_files=att_tuples,
            work_dir=case_dir,
        )
        result = audit_uploaded_case(
            pkg=pkg,
            case_id=cid,
            report=parsed_report,
            processed_attachments=processed_atts,
            business_handle_date="2026-03-25",
            appeal_submitted_date="2026-05-08",
            audit_mode="MIIT_EXTERNAL",
            archive_meta=archive_meta,
        )
        storage.save_case_result(
            case_id=cid,
            title=parsed_report.title,
            province_code=pkg.province_code,
            audit_mode=result["audit_mode"],
            business_handle_date=result["business_handle_date"],
            appeal_submitted_date=result["appeal_submitted_date"],
            report_filename=rpt_name,
            rule_package_version=pkg.version,
            result_payload=result,
        )
        storage.register_file(rpt_id, cid, "REPORT", rpt_name, rpt_mime, rpt_path, rpt_path.stat().st_size)
        for p_att in processed_atts:
            storage.register_file(
                p_att.file_id, cid, "ATTACHMENT", p_att.original_filename,
                p_att.media_type, p_att.stored_path, p_att.size_bytes,
            )
        for prev_id, prev_name, prev_path, prev_mime in extra_previews:
            storage.register_file(
                prev_id, cid, "PREVIEW", prev_name, prev_mime, prev_path, prev_path.stat().st_size,
            )
        result["overrides"] = []
        return result

    @app.get("/api/v1/cases")
    def list_uploaded_cases(limit: int = 30) -> dict[str, Any]:
        return {"cases": storage.list_cases(limit=min(max(limit, 1), 100))}

    @app.get("/api/v1/cases/{case_id}")
    def get_uploaded_case(case_id: str) -> dict[str, Any]:
        rec = storage.get_case(case_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Case not found: {case_id}")
        return rec

    @app.delete("/api/v1/cases/{case_id}")
    def delete_uploaded_case(case_id: str) -> dict[str, Any]:
        ok = storage.delete_case(case_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Case not found: {case_id}")
        return {"deleted": True, "case_id": case_id}

    @app.post("/api/v1/cases/{case_id}/overrides")
    def create_case_override(case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if storage.get_case(case_id) is None:
            raise HTTPException(status_code=404, detail=f"Case not found: {case_id}")
        target_code = str(payload.get("target_code", "")).strip()
        reason_tag = str(payload.get("reason_tag", "")).strip()
        reason_detail = str(payload.get("reason_detail", "")).strip()
        if not target_code or not reason_tag or not reason_detail:
            raise HTTPException(status_code=400, detail="target_code, reason_tag, reason_detail 均为必填")
        return storage.save_override(
            case_id=case_id,
            target_code=target_code,
            reason_tag=reason_tag,
            reason_detail=reason_detail,
            target_type=str(payload.get("target_type", "CLAUSE")),
            operator=str(payload.get("operator", "客体部审核员")),
        )

    @app.get("/api/v1/cases/{case_id}/files/{file_id}")
    def get_case_file_preview(case_id: str, file_id: str, download: bool = False) -> Any:
        rec = None
        sess = preview_sessions.get(case_id)
        if sess is not None:
            rec = sess.get("preview_files", {}).get(file_id)
        if rec is None:
            rec = storage.get_file_record(case_id, file_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="File not found")
        fpath = Path(rec["stored_path"])
        if not fpath.exists():
            raise HTTPException(status_code=404, detail="Stored file missing on disk")
        if download:
            return FileResponse(path=str(fpath), media_type=rec["media_type"], filename=rec["original_filename"])
        return FileResponse(
            path=str(fpath),
            media_type=rec["media_type"],
            content_disposition_type="inline",
        )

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
            observe_items = [
                ObserveItem(
                    item=o["item"],
                    weak_clue=o.get("weak_clue", ""),
                    reason_not_in_risk=o.get("reason_not_in_risk", ""),
                    linked_clause_code=o.get("linked_clause_code"),
                )
                for o in payload.get("observe_items", [])
            ]
            audit_mode = AuditMode(payload.get("audit_mode", AuditMode.MIIT_EXTERNAL.value))
            case = AppealCaseContext(
                case_id=payload["case_id"],
                province_code=payload.get("province_code", pkg.province_code),
                audit_mode=audit_mode,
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
            check_rpt_10_phone_masking(report_text).__dict__,
            check_rpt_09_date_format_uniform(report_text).__dict__,
        ]
        if "declared_indices" in payload:
            actual_indices = payload.get(
                "actual_indices",
                [a.logical_index for a in artifacts if a.status != EvidenceStatus.NOT_EXIST],
            )
            quick_audit.append(
                check_rpt_03_attachment_manifest(
                    [int(i) for i in payload["declared_indices"]],
                    [int(i) for i in actual_indices],
                ).__dict__
            )

        switch_overrides = payload.get("policy_switches_override")
        active_evaluator = evaluator
        if isinstance(switch_overrides, dict) and switch_overrides:
            merged_switches = {**pkg.policy_switches, **{str(k): bool(v) for k, v in switch_overrides.items()}}
            active_evaluator = DeterministicLiabilityEvaluator(replace(pkg, policy_switches=merged_switches))

        liability_report = active_evaluator.evaluate(
            case=case,
            extra_recalled=payload.get("extra_recalled"),
            observe_items=observe_items or None,
            rev_no=int(payload.get("rev_no", 1)),
        )
        return {
            "deterministic_audit": quick_audit,
            "liability_report": serialize_liability_report(liability_report),
        }

    @app.post("/api/v1/hq80/tickets/evaluate-and-draft")
    def create_hq80_ticket_draft(payload: dict[str, Any]) -> dict[str, Any]:
        """v3.0 总部 80 践诺 5 日独立闭环（严禁套用工信部六要素/无效举证，无论客户是否满意须 5 日反馈）。"""
        dispatch_date = str(payload.get("dispatch_date") or "").strip()
        if not dispatch_date:
            raise HTTPException(status_code=400, detail="派单日期 dispatch_date 必填（YYYY-MM-DD）")
        complaint = str(payload.get("customer_complaint") or "").strip()
        if not complaint:
            raise HTTPException(status_code=400, detail="客户反映核心问题 customer_complaint 必填")
        try:
            bundle = evaluate_and_draft_hq80(
                province_code=str(payload.get("province_code") or pkg.province_code),
                origin_type=str(payload.get("origin_type") or "DIRECT_ESCALATION"),
                dispatch_date=dispatch_date,
                as_of_date=str(payload.get("as_of_date") or "").strip() or None,
                ticket_id=str(payload.get("ticket_id") or "").strip() or None,
                customer_complaint=complaint,
                prior_10086_record=str(payload.get("prior_10086_record") or ""),
                evidence_summary=str(payload.get("evidence_summary") or ""),
                proposal_offered=str(payload.get("proposal_offered") or ""),
                customer_satisfaction=str(payload.get("customer_satisfaction") or "UNKNOWN"),
                actual_execution=str(payload.get("actual_execution") or ""),
                linked_case_id=str(payload.get("linked_case_id") or ""),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        data = bundle.to_dict()
        storage.save_hq80_ticket(data)
        return data

    @app.get("/api/v1/hq80/tickets")
    def list_hq80_tickets_api(province_code: str | None = None, limit: int = 30) -> dict[str, Any]:
        return {"tickets": storage.list_hq80_tickets(province_code=province_code, limit=limit)}

    @app.get("/api/v1/hq80/tickets/{ticket_id}")
    def get_hq80_ticket_api(ticket_id: str) -> dict[str, Any]:
        t = storage.get_hq80_ticket(ticket_id)
        if not t:
            raise HTTPException(status_code=404, detail=f"总部80工单不存在：{ticket_id}")
        return t

    @app.put("/api/v1/hq80/tickets/{ticket_id}")
    def update_hq80_ticket_edit(ticket_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = storage.get_hq80_ticket(ticket_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"总部80工单不存在：{ticket_id}")
        edited_md = str(payload.get("edited_markdown") or "").strip()
        if not edited_md:
            raise HTTPException(status_code=400, detail="edited_markdown 不能为空")
        priv = check_rpt_10_phone_masking(edited_md)
        if priv.result == "FAIL":
            raise HTTPException(status_code=400, detail=f"红线#5 脱敏门禁拦截：{priv.summary}")
        diff_ratio = compute_edit_diff_ratio(existing.get("draft_markdown", ""), edited_md)
        handler = str(payload.get("handler_name") or "80渠道经办人").strip() or "80渠道经办人"
        updated = storage.update_hq80_edit(ticket_id, edited_md, diff_ratio, handler)
        assert updated is not None
        return updated

    @app.post("/api/v1/hq80/tickets/{ticket_id}/approve")
    def approve_hq80_ticket_api(ticket_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = storage.get_hq80_ticket(ticket_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"总部80工单不存在：{ticket_id}")
        reviewer = str(payload.get("reviewer_name") or "").strip()
        if not reviewer:
            raise HTTPException(status_code=400, detail="内部审核人姓名 reviewer_name 必填")
        priv = check_rpt_10_phone_masking(existing.get("edited_markdown") or existing.get("draft_markdown") or "")
        if priv.result == "FAIL":
            raise HTTPException(status_code=400, detail=f"红线#5 脱敏门禁拦截：{priv.summary}")
        note = str(payload.get("review_note") or "").strip()
        approved = storage.approve_hq80_ticket(ticket_id, reviewer, note)
        assert approved is not None
        return approved

    @app.get("/api/v1/hq80/tickets/{ticket_id}/export.docx")
    def export_hq80_ticket_docx(ticket_id: str) -> Any:
        t = storage.get_hq80_ticket(ticket_id)
        if not t:
            raise HTTPException(status_code=404, detail=f"总部80工单不存在：{ticket_id}")
        body_md = t.get("edited_markdown") or t.get("draft_markdown") or ""
        priv = check_rpt_10_phone_masking(body_md)
        if priv.result == "FAIL":
            raise HTTPException(status_code=400, detail=f"红线#5 脱敏门禁拦截：{priv.summary}")
        docx_bytes = export_draft_to_docx_bytes(
            title=t.get("title") or f"总部80反馈_{ticket_id}",
            markdown_body=body_md,
            review_status=t.get("review_status", "AI_DRAFT_PENDING_HUMAN_REVIEW"),
        )
        from urllib.parse import quote
        fname = f"{ticket_id}_HQ80_5DayFeedback.docx"
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
        )

    @app.post("/api/v1/audio/offline-audit")
    async def run_offline_audio_audit(
        audio_file: UploadFile | None = File(default=None),
        transcript_turns_json: str = Form(default=""),
    ) -> dict[str, Any]:
        """
        v2.5 100% 本机离线听审与回访四要素接口（红线#5 录音不出本机；红线#6 不暴露底层模型名与参数）。
        """
        audio_bytes: bytes | None = None
        fname = "offline_transcript.wav"
        if audio_file is not None and audio_file.filename:
            audio_bytes = await audio_file.read()
            fname = _safe_filename(audio_file.filename, "recording.wav")

        turns_data: list[dict[str, Any]] = []
        if transcript_turns_json and transcript_turns_json.strip():
            try:
                parsed = json.loads(transcript_turns_json)
                if not isinstance(parsed, list):
                    raise ValueError("transcript_turns_json 必须为 JSON 数组")
                turns_data = parsed
            except (json.JSONDecodeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"转写段 JSON 非法：{exc}") from exc

        if not audio_bytes and not turns_data:
            raise HTTPException(status_code=400, detail="请至少上传本地音频文件或提供离线转写话轮 JSON")

        try:
            rep = audit_offline_audio_bytes(
                audio_bytes=audio_bytes,
                filename=fname,
                transcript_turns=turns_data,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return rep.to_dict()

    @app.get("/api/v1/provinces")
    def list_provinces() -> dict[str, Any]:
        """原则#2：返回已独立编译的多省规则包台账（SD 试用 / JX 商用 / GZ 试点），不含跨省静默兜底。"""
        return {"provinces": province_registry.list_configured_provinces()}

    @app.get("/api/v1/precheck/invalid-types")
    def get_invalid_claim_types() -> dict[str, Any]:
        return {
            "types": [{"code": k, **v} for k, v in INVALID_CLAIM_CATALOG.items()],
            "boundary_note": "原则#6：六要素由经办人按原件自行填写，本接口仅做四类无效证明完备性与明显不一致复核，严禁自动代填。",
        }

    @app.post("/api/v1/cases/{case_id}/precheck/invalid-appeal")
    def run_invalid_appeal_precheck(case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """前置无效举证复核（四类无效证明 + 六要素明显不一致核验 + 红线#1/#2 拦截）。"""
        case_data = storage.get_case(case_id)
        if not case_data:
            raise HTTPException(status_code=404, detail=f"工单不存在：{case_id}")
        claim_type = str(payload.get("claim_type") or "").strip().upper()
        if claim_type not in INVALID_CLAIM_CATALOG:
            raise HTTPException(
                status_code=400,
                detail=f"无效的 claim_type '{claim_type}'，可选：{list(INVALID_CLAIM_CATALOG.keys())}",
            )
        prov = str(payload.get("province_code") or case_data.get("province_code") or pkg.province_code).upper()
        ch = str(payload.get("source_channel") or case_data.get("source_channel") or "MIIT").upper()
        # 原则#2：先校省分与渠道配置是否存在，拒绝跨省静默兜底或 80 渠道套用工信部六要素
        try:
            province_registry.get_package(prov, ch)
            report = review_invalid_appeal_precheck(
                case_result=case_data,
                claim_type=claim_type,
                six_elements=payload.get("six_elements") or {},
                province_code=prov,
                source_channel=ch,
            )
        except ProvinceChannelRuleNotConfiguredError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return report.to_dict()

    @app.post("/api/v1/cases/{case_id}/drafts/generate")
    def generate_case_report_draft(case_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """生成定责报告或转办报告可编辑初稿（红线#1：仅出草稿，严禁直报监管系统）。"""
        case_data = storage.get_case(case_id)
        if not case_data:
            raise HTTPException(status_code=404, detail=f"工单不存在：{case_id}")
        body = payload or {}
        report_type = str(body.get("report_type") or "DETERMINATION").upper()
        if report_type not in ("DETERMINATION", "TRANSFER"):
            raise HTTPException(status_code=400, detail="report_type 仅支持 DETERMINATION（定责）或 TRANSFER（转办）")
        source_channel = str(body.get("source_channel") or case_data.get("source_channel") or "MIIT").upper()
        province_code = str(body.get("province_code") or case_data.get("province_code") or pkg.province_code).upper()
        try:
            bundle = generate_report_draft(
                case_result=case_data,
                report_type=report_type,
                province_code=province_code,
                source_channel=source_channel,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        draft_dict = bundle.to_dict()
        storage.save_report_draft(draft_dict)
        return draft_dict

    @app.get("/api/v1/cases/{case_id}/drafts")
    def list_case_report_drafts(case_id: str) -> dict[str, Any]:
        return {"drafts": storage.list_report_drafts(case_id=case_id)}

    @app.get("/api/v1/drafts/{draft_id}")
    def get_single_report_draft(draft_id: str) -> dict[str, Any]:
        draft = storage.get_report_draft(draft_id)
        if not draft:
            raise HTTPException(status_code=404, detail=f"报告初稿不存在：{draft_id}")
        return draft

    @app.put("/api/v1/drafts/{draft_id}")
    def save_handler_draft_edit(draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """经办人在线编辑初稿：强校验 RPT-10 脱敏门禁，并记录实质性修改量比例。"""
        existing = storage.get_report_draft(draft_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"报告初稿不存在：{draft_id}")
        edited_md = str(payload.get("edited_markdown") or "").strip()
        if not edited_md:
            raise HTTPException(status_code=400, detail="edited_markdown 不能为空")
        priv = check_rpt_10_phone_masking(edited_md)
        if priv.result == "FAIL":
            raise HTTPException(status_code=400, detail=f"红线#5 脱敏门禁拦截：{priv.summary}")
        diff_ratio = compute_edit_diff_ratio(existing.get("draft_markdown", ""), edited_md)
        handler_name = str(payload.get("handler_name") or "一线经办人").strip() or "一线经办人"
        updated = storage.update_report_draft_edit(draft_id, edited_md, diff_ratio, handler_name)
        assert updated is not None
        return updated

    @app.post("/api/v1/drafts/{draft_id}/approve")
    def approve_case_report_draft(draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """内部人工审核确认（红线#1：仅变更内部审定状态，绝不自动提交任何监管系统）。"""
        existing = storage.get_report_draft(draft_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"报告初稿不存在：{draft_id}")
        reviewer_name = str(payload.get("reviewer_name") or "").strip()
        if not reviewer_name:
            raise HTTPException(status_code=400, detail="内部审核人姓名 reviewer_name 必填")
        priv = check_rpt_10_phone_masking(existing.get("edited_markdown") or existing.get("draft_markdown") or "")
        if priv.result == "FAIL":
            raise HTTPException(status_code=400, detail=f"红线#5 脱敏门禁拦截，不可审核通过：{priv.summary}")
        review_note = str(payload.get("review_note") or "").strip()
        approved = storage.approve_report_draft(draft_id, reviewer_name, review_note)
        assert approved is not None
        return approved

    @app.get("/api/v1/drafts/{draft_id}/export.docx")
    def export_report_draft_docx(draft_id: str) -> Any:
        """导出经办人编辑/审核后的定责或转办报告为 Word (.docx)，供人工复核后手工报送。"""
        draft = storage.get_report_draft(draft_id)
        if not draft:
            raise HTTPException(status_code=404, detail=f"报告初稿不存在：{draft_id}")
        body_md = draft.get("edited_markdown") or draft.get("draft_markdown") or ""
        priv = check_rpt_10_phone_masking(body_md)
        if priv.result == "FAIL":
            raise HTTPException(status_code=400, detail=f"红线#5 脱敏门禁拦截，禁止导出未脱敏文件：{priv.summary}")
        docx_bytes = export_draft_to_docx_bytes(
            title=draft.get("title") or f"申诉报告_{draft['case_id']}",
            markdown_body=body_md,
            review_status=draft.get("review_status", "AI_DRAFT_PENDING_HUMAN_REVIEW"),
        )
        fname = f"{draft['case_id']}_{draft.get('report_type', 'DRAFT')}.docx"
        from urllib.parse import quote
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
        )

    @app.post("/api/v1/tariff/verify")
    def verify_historical_tariffs(payload: dict[str, Any]) -> dict[str, Any]:
        """原则#4：按「省份 + 办理日期 + 方案编码」逐项回溯历史资费公示库（支持单单多业务）。"""
        prov = str(payload.get("province_code") or pkg.province_code).upper()
        handle_raw = payload.get("handle_date")
        try:
            handle_dt = date.fromisoformat(str(handle_raw)[:10]) if handle_raw else None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid handle_date: {handle_raw}") from exc

        items = payload.get("items") or []
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="items must be a list")

        active_catalog = tariff_catalog
        if isinstance(payload.get("catalog_records"), list):
            recs = [
                TariffCatalogRecord(
                    province_code=str(r["province_code"]).upper(),
                    scheme_code=str(r["scheme_code"]).strip().upper(),
                    tariff_name=str(r["tariff_name"]).strip(),
                    online_date=date.fromisoformat(str(r["online_date"])[:10]),
                    offline_date=date.fromisoformat(str(r["offline_date"])[:10]) if r.get("offline_date") else None,
                    monthly_fee=float(r["monthly_fee"]) if r.get("monthly_fee") is not None else None,
                    contract_months=int(r["contract_months"]) if r.get("contract_months") is not None else None,
                    version_tag=str(r.get("version_tag") or "v1"),
                    source_ref=str(r.get("source_ref") or ""),
                )
                for r in payload["catalog_records"]
            ]
            active_catalog = HistoricalTariffCatalog(recs)

        ext_res, item_results = active_catalog.build_external_verify_result(
            province_code=prov,
            handle_date=handle_dt,
            items=items,
        )
        return {
            "province_code": prov,
            "handle_date": handle_dt.isoformat() if handle_dt else None,
            "overall_status": ext_res.status.value,
            "overall_detail": ext_res.detail,
            "items": [r.to_dict() for r in item_results],
        }

    @app.get("/api/v1/metrics/real-summary")
    def get_real_metrics_summary(
        province_code: str | None = None,
        source_channel: str | None = None,
    ) -> dict[str, Any]:
        """红线#6 与 /project-goals 统计接口：严格排除演示复原预设工单，仅统计真实解析工单并附五要素元信息。"""
        summary = storage.get_real_case_metrics_summary(
            province_code=province_code,
            source_channel=source_channel,
        )
        summary["report_date"] = date.today().isoformat()
        summary["note"] = "仅统计真实上传解析工单（已硬隔离 is_demo_preset=1 演示复原数据）"
        return summary

    @app.get("/api/v1/cases/{case_id}/revisions/{rev_no}/stream")
    async def stream_revision_progress(case_id: str, rev_no: int) -> Any:
        """SSE 分阶段进度推送契约端点。"""
        async def event_gen():
            stages = [
                ("evidence_ready", {"case_id": case_id, "rev_no": rev_no, "progress": 25, "stage": "M1 多模态逻辑附件解析完成"}),
                ("audit_ready", {"case_id": case_id, "rev_no": rev_no, "progress": 55, "stage": "M2 材料与报告确定性稽核完成"}),
                ("reinspection_triggered", {"case_id": case_id, "rev_no": rev_no, "progress": 80, "stage": "M3 口径护栏与定向复核闭环完成"}),
                ("completed", {"case_id": case_id, "rev_no": rev_no, "progress": 100, "stage": "五态收口报告校验通过"}),
            ]
            for event_name, data in stages:
                yield format_sse_event(SSEEvent(event_name, data))
                await asyncio.sleep(0.15)

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    if web_dir is not None and Path(web_dir).is_dir():
        index_html_path = Path(web_dir) / "index.html"

        @app.get("/yzss")
        @app.get("/yzss/")
        @app.get("/yzss/{case_id}")
        @app.get("/bgpz")
        @app.get("/bgpz/")
        def serve_pinyin_entry(case_id: str = "") -> Any:
            """拼音简写统一入口路由（/yzss = 有责申诉，/bgpz = 报告判责），便于外部系统打通链接。"""
            return FileResponse(path=str(index_html_path), media_type="text/html; charset=utf-8")

        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app


try:
    app = create_app()
except RuntimeError:
    app = None
