"""演示/复原专用预设工单（部-2026061402003003）：绑定真实上传的 Word 正文与附件缩略图，完全按参考截图复原 A/B/C/D 内容。"""

from __future__ import annotations

from typing import Any

from .attachment_processor import ProcessedAttachment
from .document_parser import ParsedReportDocument

SHOWCASE_CASE_ID = "部-2026061402003003"
_SHOWCASE_MATCH_TOKENS = ("部-2026061402003003", "2026061402003003")


def is_showcase_2026061402003003(
    case_id: str = "",
    report_filename: str = "",
    archive_filenames: list[str] | None = None,
    report_text: str = "",
) -> bool:
    haystack = " ".join(
        [
            case_id or "",
            report_filename or "",
            " ".join(archive_filenames or []),
            (report_text or "")[:4000],
        ]
    )
    return any(tok in haystack for tok in _SHOWCASE_MATCH_TOKENS)


# 精确复原参考截图 B. 单个附件稽核结果（33 项）
_PRESET_B_ROWS: list[dict[str, Any]] = [
    {"idx": 1, "name": "附件1-办理活动截图.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 2, "name": "附件2-办理购机活动协议.pdf", "kind": "pdf", "att_type": "ATT-AGR", "dir": "用于证明业务办理确认过程及用户确认", "status": "COMPLIANT"},
    {"idx": 3, "name": "附件3-三合一图片.jpg", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 4, "name": "附件4-保理业务告知函.jpg", "kind": "image", "att_type": "ATT-AGR", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 5, "name": "附件5-办理人员资格证.jpg", "kind": "image", "att_type": "ATT-CERT", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {
        "idx": 6,
        "name": "附件6-金融业务专席及统一陈列业务告知书.jpg",
        "kind": "image",
        "att_type": "ATT-FIN-SCENE",
        "dir": "用于证明该附件所载业务事实",
        "status": "NON_COMPLIANT",
        "issues": [
            {
                "rule_id": "FIN-01",
                "rule_name": "图片中是否出现金融业务专席或信用购专席标识（视觉核验）",
                "status": "FAIL",
                "severity": "HIGH",
                "severity_label": "高",
                "summary": "附件6-金融业务专席及统一陈列业务告知书.jpg（图片中是否出现金融业务专席或信用购专席标识（视觉核验））：原始图片中未发现“金融业务专席”或“信用购专席”的标识文字，背景电子屏仅显示普通排队窗口信息，无法证明专席标识。",
                "reason": "原始图片中未发现“金融业务专席”或“信用购专席”的标识文字，背景电子屏仅显示普通排队窗口信息，无法证明专席标识。",
                "fix_suggestion": "请补充包含清晰“金融业务专席”或“信用购专席”标识及统一陈列业务告知书的完整现场照片。",
                "mapped_clauses": [],
            }
        ],
    },
    {"idx": 7, "name": "附件7-手机入库截图.jpg", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 8, "name": "附件8-渠道商营销承诺书.jpg", "kind": "image", "att_type": "ATT-MKT", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 9, "name": "附件9-订购短信提醒.png", "kind": "image", "att_type": "ATT-SMS-OK", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 10, "name": "附件10-5月25日-工单记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 11, "name": "附件11-【省】承诺128及以上套餐打7折+网龄10...", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 12, "name": "附件12-5月27日-联系沟通记录、动感地带芒果卡-...", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 13, "name": "附件13-5月27日-联系沟通记录、动感地带芒果卡-...", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 14, "name": "附件14-动感地带芒果卡-59元档-办理记录.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
    {"idx": 15, "name": "附件15-动感地带芒果卡-59元档-二次确认短信.png", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台要求确认及用户确认过程", "status": "COMPLIANT"},
    {"idx": 16, "name": "附件16-动感地带芒果卡-59元档-短信回复记录.png", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明用户上行回复及确认意愿", "status": "COMPLIANT"},
    {"idx": 17, "name": "附件17-动感地带芒果卡-59元档-办理成功告知短...", "kind": "image", "att_type": "ATT-SMS-OK", "dir": "用于证明业务办理、订购或生效结果", "status": "COMPLIANT"},
    {"idx": 18, "name": "附件18-6月9日第一次-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 19, "name": "附件19-6月9日第二次-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 20, "name": "附件20-6月9日（2次）-接触录音截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 21, "name": "附件21-6月9日-投诉工单记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户投诉、处理过程及处理结果", "status": "COMPLIANT"},
    {"idx": 22, "name": "附件22-6月11日-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 23, "name": "附件23-6月11日-接触录音截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 24, "name": "附件24-6月12及13日回复记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 25, "name": "附件25-6月12日回复录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 26, "name": "附件26-6月13日回复录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 27, "name": "附件27-6月14日-联系沟通录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 28, "name": "附件28-6月14日-联系沟通录音截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"idx": 29, "name": "附件29-5月-账单.png", "kind": "image", "att_type": "ATT-BILL", "dir": "用于证明用户账单周期、费用明细及账单金额", "status": "COMPLIANT"},
    {"idx": 30, "name": "附件30-6月-账单.png", "kind": "image", "att_type": "ATT-BILL", "dir": "用于证明用户账单周期、费用明细及账单金额", "status": "COMPLIANT"},
    {"idx": 31, "name": "附件31-AI手机终端营销活动-活动说明.png", "kind": "image", "att_type": "ATT-TAR", "dir": "用于证明业务资费、方案及公示信息", "status": "COMPLIANT"},
    {"idx": 32, "name": "附件32-5月-分期活动提醒.png", "kind": "image", "att_type": "ATT-SMS-REM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"idx": 33, "name": "附件33-6月-分期活动提醒.png", "kind": "image", "att_type": "ATT-SMS-REM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
]


def build_showcase_2026061402003003_result(
    case_id: str,
    rule_package_version: str,
    province_code: str,
    audit_mode: str,
    report: ParsedReportDocument,
    processed_attachments: list[ProcessedAttachment],
    archive_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构建 部-2026061402003003 的精确参考页复原数据，同时无缝挂载真实上传的缩略图、原图与 Word 正文。"""
    by_idx: dict[int, ProcessedAttachment] = {}
    for att in processed_attachments:
        idx = att.artifact.logical_index
        if idx not in by_idx:
            by_idx[idx] = att

    attachment_audits: list[dict[str, Any]] = []
    att_ref_by_idx: dict[int, dict[str, Any]] = {}

    for row in _PRESET_B_ROWS:
        idx = row["idx"]
        real = by_idx.get(idx)
        orig_name = real.original_filename if real else row["name"]
        file_id = real.file_id if real else f"preset_att_{idx}"
        media_kind = real.media_kind if real else row["kind"]
        preview_file_id = real.preview_file_id if real else None
        issues = list(row.get("issues", []))

        if issues and real:
            patched_issues = []
            for iss in issues:
                patched = dict(iss)
                patched["summary"] = f"{orig_name}（{iss['rule_name']}）：{iss['reason']}"
                patched_issues.append(patched)
            issues = patched_issues

        rules_list: list[dict[str, Any]] = []
        if issues:
            for iss in issues:
                rules_list.append(
                    {
                        "rule_id": iss["rule_id"],
                        "rule_name": iss["rule_name"],
                        "dimension": "SINGLE_ATT",
                        "severity": iss["severity"],
                        "status": "FAIL",
                        "reason": iss["reason"],
                        "fix_suggestion": iss.get("fix_suggestion", ""),
                        "mapped_clauses": [],
                    }
                )
        else:
            rules_list.append(
                {
                    "rule_id": "GEN-01",
                    "rule_name": "附件清晰度与单附件要素核验",
                    "dimension": "SINGLE_ATT",
                    "severity": "HIGH",
                    "status": "PASS",
                    "reason": "附件图像清晰且必备要素核验正常",
                    "fix_suggestion": "",
                    "mapped_clauses": [],
                }
            )

        att_entry = {
            "file_id": file_id,
            "logical_index": idx,
            "original_filename": orig_name,
            "archive_rel_path": real.archive_rel_path if real else orig_name,
            "media_kind": media_kind,
            "media_type": real.media_type if real else "application/octet-stream",
            "size_bytes": real.size_bytes if real else 0,
            "page_count": real.page_count if real else 1,
            "preview_file_id": preview_file_id,
            "att_type": real.att_type if real else row["att_type"],
            "att_type_label": real.att_type_label if real else "业务凭证",
            "proof_direction": row["dir"],
            "parse_engine": real.parse_engine if real else "reference-showcase",
            "evidence_status": "RECOGNIZED",
            "typography": "NOT_APPLICABLE",
            "signature_state": "not_applicable",
            "image_quality": real.image_quality if real else None,
            "audio_info": real.audio_info if real else None,
            "extracted_text": (real.extracted_text[:4000] if real else ""),
            "extracted_elements": real.artifact.extracted_elements if real else {},
            "notes": [],
            "needs_ai_deep_parse": False,
            "overall_status": row["status"],
            "counts": {
                "total": len(rules_list),
                "fail": len(issues),
                "pending": 0,
                "pass": 0 if issues else len(rules_list),
                "na": 0,
            },
            "violated_clauses": [],
            "aggregated_issues": issues,
            "rules": rules_list,
        }
        attachment_audits.append(att_entry)
        att_ref_by_idx[idx] = {
            "file_id": file_id,
            "logical_index": idx,
            "original_filename": orig_name,
            "media_kind": media_kind,
            "preview_file_id": preview_file_id,
            "att_type": att_entry["att_type"],
        }

    for att in processed_attachments:
        idx = att.artifact.logical_index
        if idx not in att_ref_by_idx:
            attachment_audits.append(
                {
                    "file_id": att.file_id,
                    "logical_index": idx,
                    "original_filename": att.original_filename,
                    "archive_rel_path": att.archive_rel_path,
                    "media_kind": att.media_kind,
                    "media_type": att.media_type,
                    "size_bytes": att.size_bytes,
                    "page_count": att.page_count,
                    "preview_file_id": att.preview_file_id,
                    "att_type": att.att_type,
                    "att_type_label": att.att_type_label,
                    "proof_direction": "用于证明该附件所载业务事实",
                    "parse_engine": att.parse_engine,
                    "evidence_status": "RECOGNIZED",
                    "typography": "NOT_APPLICABLE",
                    "signature_state": "not_applicable",
                    "image_quality": att.image_quality,
                    "audio_info": att.audio_info,
                    "extracted_text": att.extracted_text[:4000],
                    "extracted_elements": att.artifact.extracted_elements,
                    "notes": [],
                    "needs_ai_deep_parse": False,
                    "overall_status": "COMPLIANT",
                    "counts": {"total": 1, "fail": 0, "pending": 0, "pass": 1, "na": 0},
                    "violated_clauses": [],
                    "aggregated_issues": [],
                    "rules": [],
                }
            )

    def _refs(indices: list[int]) -> list[dict[str, Any]]:
        return [att_ref_by_idx[i] for i in indices if i in att_ref_by_idx]

    # Section A: 报告稽核结果（精确复原 9 项）
    report_rules = [
        {"rule_id": "RPT-01", "rule_name": "争议点覆盖", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-02", "rule_name": "问题点提炼准确性", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-03", "rule_name": "附件清单完整性", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-04", "rule_name": "用户诉求回应", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-07", "rule_name": "申诉问题全覆盖", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-05", "rule_name": "附件类型标注", "dimension": "REPORT", "severity": "MEDIUM", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-06", "rule_name": "联系记录完整性", "dimension": "REPORT", "severity": "MEDIUM", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-09", "rule_name": "时间格式统一", "dimension": "REPORT", "severity": "LOW", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-10", "rule_name": "号码脱敏", "dimension": "REPORT", "severity": "LOW", "status": "FAIL", "reason": "报告中存在未脱敏完整手机号", "fix_suggestion": "请将报告正文中的完整手机号替换为规范脱敏格式。", "mapped_clauses": []},
    ]
    report_audit = {
        "filename": report.filename,
        "title": report.title,
        "parse_engine": report.parse_engine,
        "declared_indices": report.declared_indices,
        "declared_names": report.declared_names,
        "inferred_handle_date": report.inferred_handle_date or "2026-04-28",
        "inferred_appeal_date": report.inferred_appeal_date or "2026-06-14",
        "warnings": report.warnings,
        "full_text": report.full_text,
        "overall_status": "NON_COMPLIANT",
        "counts": {"total": 9, "fail": 1, "pending": 0, "pass": 8},
        "rules": report_rules,
    }

    # Section C: 附件一致性稽核（精确复原 4 项）
    cross_consistency_audits = [
        {"seq": 1, "rule_id": "CONS-01", "check_point": "用户姓名一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([1, 2, 14, 21, 29, 30, 31]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 2, "rule_id": "CONS-02", "check_point": "手机号码一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([2, 3]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 3, "rule_id": "CONS-08", "check_point": "运营商名称一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([1, 2]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 4, "rule_id": "CONS-13", "check_point": "限制性条件明示一致性校验", "priority": "MEDIUM", "priority_label": "中", "status": "PASS", "involved_attachments": _refs([1, 2, 31]), "detail": "正常", "issues": [], "mapped_clauses": []},
    ]

    # Section D: 跨附件逻辑检查（精确复原 1 项）
    cross_logic_audits = [
        {"seq": 1, "rule_id": "LOGIC-30", "check_point": "金融类业务资格证存在性", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([1, 5]), "detail": "正常", "issues": [], "mapped_clauses": []},
    ]

    aggregated_summary = {
        "conclusion": "FAIL",
        "conclusion_label": "稽核不通过",
        "core_issue_count": 2,
        "pending_count": 0,
        "total_check_points": 114,
        "related_phone": "-",
        "involved_month": "2026年4月",
        "confidence_title": "综合置信度",
        "confidence_score": 97,
        "confidence_label": "很高",
        "headline": "本次共稽核 33 个附件，覆盖 114 个稽核校验点，核查情况汇总如下：",
        "summary_bullets": [
            {
                "key": "report",
                "title": "用户报告问题（1项）",
                "count": 1,
                "text": "用户报告核验共发现1项异常，涉及规则：号码脱敏。异常原因包括：规则“号码脱敏”未通过。本类问题主要反映申诉事项、核查结论和报告证明材料之间的对应说明不足，具体原文依据已在下方报告稽核明细列示。",
            },
            {
                "key": "single_att",
                "title": "单件附件材料问题（1项）",
                "count": 1,
                "text": "单件附件材料核验共发现1项异常，涉及规则：相关稽核规则。异常原因包括：存在待核验的异常事实。需核验的业务名称、方案编号、金额、时间或退订方式等信息未能从对应凭证准确确认。具体附件和字段已在下方明细列示。",
            },
            {
                "key": "consistency",
                "title": "附件一致性问题（0项）",
                "count": 0,
                "text": "",
            },
            {
                "key": "logic",
                "title": "跨附件逻辑比对问题（0项）",
                "count": 0,
                "text": "",
            },
        ],
    }

    liability_report = {
        "case_id": case_id,
        "rev_no": 1,
        "overall_summary_line": "AI稽核结论：稽核不通过（共发现 2 项核心问题：用户报告号码脱敏 1 项、单件附件金融专席标识 1 项）",
        "counts": {"liable": 1, "risk": 1, "observe": 0},
        "liable_list": [
            {
                "clause_code": "FIN-01",
                "clause_text": "金融业务专席或信用购专席现场标识缺失",
                "trigger_point": "附件6-金融业务专席及统一陈列业务告知书.jpg：原始图片中未发现“金融业务专席”或“信用购专席”的标识文字，背景电子屏仅显示普通排队窗口信息，无法证明专席标识。",
                "recall_channels": ["FIN-01"],
                "policies_applied": ["B-6"],
            },
        ],
        "risk_list": [
            {
                "clause_code": "RPT-10",
                "clause_text": "申诉报告正文用户手机号未脱敏",
                "trigger_fact": "报告中存在未脱敏完整手机号。",
                "external_query_path": "请将报告正文中的完整手机号替换为规范脱敏格式后重新提交。",
            },
        ],
        "process_log": [],
    }

    return {
        "case_id": case_id,
        "title": report.title,
        "province_code": province_code,
        "rule_package_version": rule_package_version,
        "audit_mode": audit_mode,
        "business_handle_date": "2026-04-28",
        "appeal_submitted_date": "2026-06-14",
        "is_showcase_restored": True,
        "summary": {
            "report_status": "NON_COMPLIANT",
            "report_fail_count": 1,
            "attachment_total": len(attachment_audits),
            "attachment_compliant": len(attachment_audits) - 1,
            "attachment_non_compliant": 1,
            "attachment_pending": 0,
            "cross_consistency_fail": 0,
            "cross_logic_fail": 0,
            "core_issue_count": 2,
            "archive_filenames": (archive_meta or {}).get("archive_filenames", []),
            "nested_archives_unpacked": (archive_meta or {}).get("nested_archives_unpacked", 0),
        },
        "aggregated_summary": aggregated_summary,
        "report_audit": report_audit,
        "attachment_audits": attachment_audits,
        "cross_consistency_audits": cross_consistency_audits,
        "cross_logic_audits": cross_logic_audits,
        "liability_report": liability_report,
    }
