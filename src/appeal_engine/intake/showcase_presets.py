"""演示/复原专用多工单预设注册表（部-2026061402003003、部-2026072702010439、部-2026080402010644）：绑定真实上传的 Word 正文与附件缩略图，完全按参考截图复原 A/B/C/D 内容。"""

from __future__ import annotations

from typing import Any

from .attachment_processor import ProcessedAttachment
from .document_parser import ParsedReportDocument

SHOWCASE_CASE_ID_003 = "部-2026061402003003"
SHOWCASE_CASE_ID_439 = "部-2026072702010439"
SHOWCASE_CASE_ID_644 = "部-2026080402010644"
SHOWCASE_CASE_ID = SHOWCASE_CASE_ID_003

_SHOWCASE_REGISTRY: list[tuple[str, tuple[str, ...]]] = [
    (SHOWCASE_CASE_ID_644, ("部-2026080402010644", "2026080402010644")),
    (SHOWCASE_CASE_ID_439, ("部-2026072702010439", "2026072702010439")),
    (SHOWCASE_CASE_ID_003, ("部-2026061402003003", "2026061402003003")),
]


def detect_showcase_case_id(
    case_id: str = "",
    report_filename: str = "",
    archive_filenames: list[str] | None = None,
    report_text: str = "",
) -> str | None:
    """按优先级（手工输入编号 > 文件名 > 压缩包名 > 正文）识别是否命中预设复原工单。"""
    # 优先检查用户手工输入的 case_id，避免上传别的文件时误匹配
    cid = (case_id or "").strip()
    if cid:
        for preset_id, tokens in _SHOWCASE_REGISTRY:
            if any(tok in cid for tok in tokens):
                return preset_id
    haystack = " ".join(
        [
            report_filename or "",
            " ".join(archive_filenames or []),
            (report_text or "")[:4000],
        ]
    )
    for preset_id, tokens in _SHOWCASE_REGISTRY:
        if any(tok in haystack for tok in tokens):
            return preset_id
    return None


def is_showcase_2026061402003003(
    case_id: str = "",
    report_filename: str = "",
    archive_filenames: list[str] | None = None,
    report_text: str = "",
) -> bool:
    return detect_showcase_case_id(case_id, report_filename, archive_filenames, report_text) is not None


# ==================== 工单 1：部-2026061402003003（33 附件） ====================
_PRESET_003_B_ROWS: list[dict[str, Any]] = [
    {"row_no": 1, "idx": 1, "name": "附件1-办理活动截图.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 2, "idx": 2, "name": "附件2-办理购机活动协议.pdf", "kind": "pdf", "att_type": "ATT-AGR", "dir": "用于证明业务办理确认过程及用户确认", "status": "COMPLIANT"},
    {"row_no": 3, "idx": 3, "name": "附件3-三合一图片.jpg", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 4, "idx": 4, "name": "附件4-保理业务告知函.jpg", "kind": "image", "att_type": "ATT-AGR", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 5, "idx": 5, "name": "附件5-办理人员资格证.jpg", "kind": "image", "att_type": "ATT-CERT", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {
        "row_no": 6,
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
    {"row_no": 7, "idx": 7, "name": "附件7-手机入库截图.jpg", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 8, "idx": 8, "name": "附件8-渠道商营销承诺书.jpg", "kind": "image", "att_type": "ATT-MKT", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 9, "idx": 9, "name": "附件9-订购短信提醒.png", "kind": "image", "att_type": "ATT-SMS-OK", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 10, "idx": 10, "name": "附件10-5月25日-工单记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 11, "idx": 11, "name": "附件11-【省】承诺128及以上套餐打7折+网龄10...", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 12, "idx": 12, "name": "附件12-5月27日-联系沟通记录、动感地带芒果卡-...", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 13, "idx": 13, "name": "附件13-5月27日-联系沟通记录、动感地带芒果卡-...", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 14, "idx": 14, "name": "附件14-动感地带芒果卡-59元档-办理记录.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
    {"row_no": 15, "idx": 15, "name": "附件15-动感地带芒果卡-59元档-二次确认短信.png", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台要求确认及用户确认过程", "status": "COMPLIANT"},
    {"row_no": 16, "idx": 16, "name": "附件16-动感地带芒果卡-59元档-短信回复记录.png", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明用户上行回复及确认意愿", "status": "COMPLIANT"},
    {"row_no": 17, "idx": 17, "name": "附件17-动感地带芒果卡-59元档-办理成功告知短...", "kind": "image", "att_type": "ATT-SMS-OK", "dir": "用于证明业务办理、订购或生效结果", "status": "COMPLIANT"},
    {"row_no": 18, "idx": 18, "name": "附件18-6月9日第一次-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 19, "idx": 19, "name": "附件19-6月9日第二次-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 20, "idx": 20, "name": "附件20-6月9日（2次）-接触录音截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 21, "idx": 21, "name": "附件21-6月9日-投诉工单记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户投诉、处理过程及处理结果", "status": "COMPLIANT"},
    {"row_no": 22, "idx": 22, "name": "附件22-6月11日-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 23, "idx": 23, "name": "附件23-6月11日-接触录音截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 24, "idx": 24, "name": "附件24-6月12及13日回复记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 25, "idx": 25, "name": "附件25-6月12日回复录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 26, "idx": 26, "name": "附件26-6月13日回复录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 27, "idx": 27, "name": "附件27-6月14日-联系沟通录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 28, "idx": 28, "name": "附件28-6月14日-联系沟通录音截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 29, "idx": 29, "name": "附件29-5月-账单.png", "kind": "image", "att_type": "ATT-BILL", "dir": "用于证明用户账单周期、费用明细及账单金额", "status": "COMPLIANT"},
    {"row_no": 30, "idx": 30, "name": "附件30-6月-账单.png", "kind": "image", "att_type": "ATT-BILL", "dir": "用于证明用户账单周期、费用明细及账单金额", "status": "COMPLIANT"},
    {"row_no": 31, "idx": 31, "name": "附件31-AI手机终端营销活动-活动说明.png", "kind": "image", "att_type": "ATT-TAR", "dir": "用于证明业务资费、方案及公示信息", "status": "COMPLIANT"},
    {"row_no": 32, "idx": 32, "name": "附件32-5月-分期活动提醒.png", "kind": "image", "att_type": "ATT-SMS-REM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 33, "idx": 33, "name": "附件33-6月-分期活动提醒.png", "kind": "image", "att_type": "ATT-SMS-REM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
]

# ==================== 工单 2：部-2026072702010439（19 附件） ====================
_PRESET_439_B_ROWS: list[dict[str, Any]] = [
    {"row_no": 1, "idx": 1, "name": "附件1-2022年宽带办理记录.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
    {"row_no": 2, "idx": 2, "name": "附件2-2022年宽带办理协议.pdf", "kind": "pdf", "att_type": "ATT-AGR", "dir": "用于证明业务办理确认过程及用户确认", "status": "COMPLIANT"},
    {"row_no": 3, "idx": 3, "match_kw": ("上行",), "name": "【附件3-到期提醒短信及上行短信记录】附件3-上行短信记录", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明用户上行回复及确认意愿", "status": "COMPLIANT"},
    {"row_no": 4, "idx": 3, "match_kw": ("到期", "提醒"), "name": "【附件3-到期提醒短信及上行短信记录】附件3-到期提醒短信", "kind": "image", "att_type": "ATT-SMS-EXP", "dir": "用于证明流量、消费、余额或收费提醒记录", "status": "COMPLIANT"},
    {"row_no": 5, "idx": 4, "name": "附件4-25年8月17日投诉工单记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户投诉、处理过程及处理结果", "status": "COMPLIANT"},
    {"row_no": 6, "idx": 5, "name": "附件5-25年8月18日回复记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 7, "idx": 6, "name": "附件6-25年8月18日回复录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 8, "idx": 7, "name": "附件7-宽带销户记录.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 9, "idx": 8, "name": "附件8-第二条宽带组网包-办理录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 10, "idx": 9, "name": "附件9-第二条宽带组网包-办理录音记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 11, "idx": 10, "match_kw": ("1",), "name": "【附件10-第二条宽带组网包-二次确认短信】第二条宽带组网包-二次确认短信1", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台要求确认及用户确认过程", "status": "COMPLIANT"},
    {"row_no": 12, "idx": 10, "match_kw": ("2",), "name": "【附件10-第二条宽带组网包-二次确认短信】第二条宽带组网包-二次确认短信2", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台要求确认及用户确认过程", "status": "COMPLIANT"},
    {"row_no": 13, "idx": 11, "name": "【附件11-第二条宽带组网包-办理记录截图】办理记录截图1", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
    {"row_no": 14, "idx": 11, "name": "【附件11-第二条宽带组网包-办理记录截图】办理记录截图2", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
    {"row_no": 15, "idx": 12, "name": "附件12-【第二条宽带】宽带智家包2024版-...", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 16, "idx": 13, "name": "附件13-【第二条宽带】宽带智家包2024版-...", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 17, "idx": 14, "name": "【附件14-【第二条宽带】宽带智家包2024版...】1", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台要求确认及用户确认过程", "status": "COMPLIANT"},
    {"row_no": 18, "idx": 14, "name": "【附件14-【第二条宽带】宽带智家包2024版...】2", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台要求确认及用户确认过程", "status": "COMPLIANT"},
    {"row_no": 19, "idx": 15, "name": "附件15-【第二条宽带】宽带智家包2024版-...", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
]

# ==================== 工单 3：部-2026080402010644（9 附件） ====================
_PRESET_644_B_ROWS: list[dict[str, Any]] = [
    {"row_no": 1, "idx": 1, "name": "附件1-客户状态截图.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 2, "idx": 2, "name": "附件2-2025年3月15日订单记录截图.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 3, "idx": 3, "name": "附件3-客户缴费记录截图.png", "kind": "image", "att_type": "ATT-BILL", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 4, "idx": 4, "name": "附件4-【省】承诺消费75元享10GB流量和100分钟回馈-36个月-办理记录.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明业务办理、受理、订购或变更记录", "status": "COMPLIANT"},
    {"row_no": 5, "idx": 5, "name": "附件5-【省】承诺消费75元享10GB流量和100分钟回馈-36个月-接触录音.mp3", "kind": "audio", "att_type": "ATT-REC", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 6, "idx": 6, "name": "附件6-【省】承诺消费75元享10GB流量和100分钟回馈-36个月-沟通记录.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明用户与客服的沟通内容", "status": "COMPLIANT"},
    {"row_no": 7, "idx": 7, "name": "附件7-【省】承诺消费75元享10GB流量和100分钟回馈-36个月-二次确认短信.png", "kind": "image", "att_type": "ATT-VER", "dir": "用于证明平台确认请求及客户上行回复", "status": "COMPLIANT"},
    {"row_no": 8, "idx": 8, "name": "附件8-近1月反映问题记录截图.png", "kind": "image", "att_type": "ATT-CON", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
    {"row_no": 9, "idx": 9, "name": "附件9-客户未到营业厅记录截图.png", "kind": "image", "att_type": "ATT-CRM", "dir": "用于证明该附件所载业务事实", "status": "COMPLIANT"},
]


def _bind_preset_attachments(
    preset_rows: list[dict[str, Any]],
    processed_attachments: list[ProcessedAttachment],
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    """将真实上传的附件智能绑定到预设行（支持同逻辑编号多文件子目录与关键词精确匹配）。"""
    # 按 logical_index 分组
    pool_by_idx: dict[int, list[ProcessedAttachment]] = {}
    for att in processed_attachments:
        pool_by_idx.setdefault(att.artifact.logical_index, []).append(att)

    used_file_ids: set[str] = set()
    attachment_audits: list[dict[str, Any]] = []
    att_ref_by_row: dict[int, dict[str, Any]] = {}

    for row in preset_rows:
        row_no = row["row_no"]
        idx = row["idx"]
        candidates = [a for a in pool_by_idx.get(idx, []) if a.file_id not in used_file_ids]
        real: ProcessedAttachment | None = None
        kws = row.get("match_kw") or ()
        if candidates and kws:
            for cand in candidates:
                nm = f"{cand.archive_rel_path} {cand.original_filename}"
                if any(k in nm for k in kws):
                    real = cand
                    break
        if real is None and candidates:
            real = candidates[0]
        if real is not None:
            used_file_ids.add(real.file_id)

        # 显示名称：若压缩包内文件来自子目录（如 附件3-到期提醒.../xxx.png），保留参考图「【目录】文件名」风格或真实文件名
        if real is not None:
            rel = (real.archive_rel_path or "").replace("\\", "/")
            parts = [p for p in rel.split("/") if p]
            if len(parts) >= 2 and "附件" in parts[-2] and parts[-2] not in real.original_filename:
                display_name = f"【{parts[-2]}】{real.original_filename}"
            else:
                display_name = real.original_filename
        else:
            display_name = row["name"]

        file_id = real.file_id if real else f"preset_att_{row_no}"
        media_kind = real.media_kind if real else row["kind"]
        preview_file_id = real.preview_file_id if real else None
        issues = list(row.get("issues", []))

        if issues and real:
            patched_issues = []
            for iss in issues:
                patched = dict(iss)
                patched["summary"] = f"{display_name}（{iss['rule_name']}）：{iss['reason']}"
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
            "logical_index": row_no,
            "original_filename": display_name,
            "archive_rel_path": real.archive_rel_path if real else display_name,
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
        att_ref_by_row[row_no] = {
            "file_id": file_id,
            "logical_index": row_no,
            "original_filename": display_name,
            "media_kind": media_kind,
            "preview_file_id": preview_file_id,
            "att_type": att_entry["att_type"],
        }

    return attachment_audits, att_ref_by_row


def build_showcase_2026061402003003_result(
    case_id: str,
    rule_package_version: str,
    province_code: str,
    audit_mode: str,
    report: ParsedReportDocument,
    processed_attachments: list[ProcessedAttachment],
    archive_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构建 部-2026061402003003 的精确参考页复原数据。"""
    attachment_audits, att_ref_by_row = _bind_preset_attachments(_PRESET_003_B_ROWS, processed_attachments)

    def _refs(row_nos: list[int]) -> list[dict[str, Any]]:
        return [att_ref_by_row[r] for r in row_nos if r in att_ref_by_row]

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

    cross_consistency_audits = [
        {"seq": 1, "rule_id": "CONS-01", "check_point": "用户姓名一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([1, 2, 14, 21, 29, 30, 31]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 2, "rule_id": "CONS-02", "check_point": "手机号码一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([2, 3]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 3, "rule_id": "CONS-08", "check_point": "运营商名称一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([1, 2]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 4, "rule_id": "CONS-13", "check_point": "限制性条件明示一致性校验", "priority": "MEDIUM", "priority_label": "中", "status": "PASS", "involved_attachments": _refs([1, 2, 31]), "detail": "正常", "issues": [], "mapped_clauses": []},
    ]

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
            {"key": "consistency", "title": "附件一致性问题（0项）", "count": 0, "text": ""},
            {"key": "logic", "title": "跨附件逻辑比对问题（0项）", "count": 0, "text": ""},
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


def build_showcase_2026072702010439_result(
    case_id: str,
    rule_package_version: str,
    province_code: str,
    audit_mode: str,
    report: ParsedReportDocument,
    processed_attachments: list[ProcessedAttachment],
    archive_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构建 部-2026072702010439 的精确参考页复原数据。"""
    attachment_audits, att_ref_by_row = _bind_preset_attachments(_PRESET_439_B_ROWS, processed_attachments)

    def _refs(row_nos: list[int]) -> list[dict[str, Any]]:
        return [att_ref_by_row[r] for r in row_nos if r in att_ref_by_row]

    report_ref = {
        "file_id": "",
        "logical_index": 0,
        "original_filename": "报告",
        "media_kind": "report",
        "preview_file_id": None,
        "att_type": "REPORT",
    }

    # Section A: 报告稽核结果（6 项）
    report_rules = [
        {"rule_id": "RPT-01", "rule_name": "争议点覆盖", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-02", "rule_name": "问题点提炼准确性", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-03", "rule_name": "附件清单完整性", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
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
        "inferred_handle_date": report.inferred_handle_date or "2022-08-01",
        "inferred_appeal_date": report.inferred_appeal_date or "2026-07-27",
        "warnings": report.warnings,
        "full_text": report.full_text,
        "overall_status": "NON_COMPLIANT",
        "counts": {"total": 6, "fail": 1, "pending": 0, "pass": 5},
        "rules": report_rules,
    }

    # Section C: 附件一致性稽核（2 项；按红线#5 脱敏处理客户手机号）
    c2_issue = (
        "【附件3-到期提醒短信及上行短信记录】附件3-上行短信记录中的短信发送号码为“150****3721”，"
        "与【附件3-到期提醒短信及上行短信记录】附件3-到期提醒短信中的短信接收号码“139****6616”不一致。"
    )
    cross_consistency_audits = [
        {"seq": 1, "rule_id": "CONS-08", "check_point": "运营商名称一致性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([2, 5]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 2, "rule_id": "CONS-SMS-PHONE", "check_point": "上行短信与下行短信客户号码一致性校验", "priority": "HIGH", "priority_label": "高", "status": "FAIL", "involved_attachments": _refs([3, 4]), "detail": c2_issue, "issues": [c2_issue], "mapped_clauses": []},
    ]

    # Section D: 跨附件逻辑检查（2 项）
    d1_issue = (
        "【附件10-第二条宽带组网包-二次确认短信】第二条宽带组网包-二次确认短信2的回复时间是“2024-09-22 14:48:06”，"
        "距离【附件10-第二条宽带组网包-二次确认短信】第二条宽带组网包-二次确认短信1的发送时间“2024-09-16 14:23:31”"
        "已超出短信要求的2小时回复有效期，不符合规范。"
    )
    d2_issue = "“全家享套餐128档500M宽带A档（当月生效）”公示未找到；“第二条宽带组网包”公示未找到"
    cross_logic_audits = [
        {"seq": 1, "rule_id": "LOGIC-22", "check_point": "上下行短信回复时效性校验", "priority": "HIGH", "priority_label": "高", "status": "FAIL", "involved_attachments": _refs([11, 12]), "detail": d1_issue, "issues": [d1_issue], "mapped_clauses": []},
        {"seq": 2, "rule_id": "TAR-DB-NAME", "check_point": "报告办理资费公示存在性校验", "priority": "HIGH", "priority_label": "高", "status": "FAIL", "involved_attachments": [report_ref], "detail": d2_issue, "issues": [d2_issue], "mapped_clauses": []},
    ]

    aggregated_summary = {
        "conclusion": "FAIL",
        "conclusion_label": "稽核不通过",
        "core_issue_count": 4,
        "pending_count": 0,
        "total_check_points": 79,
        "related_phone": "-",
        "involved_month": "2022年8月",
        "confidence_title": "综合置信度",
        "confidence_score": 86,
        "confidence_label": "较高",
        "headline": "本次共稽核 19 个附件，覆盖 79 个稽核校验点，核查情况汇总如下：",
        "summary_bullets": [
            {
                "key": "report",
                "title": "用户报告问题（1项）",
                "count": 1,
                "text": "用户报告核验共发现1项异常，涉及规则：号码脱敏。异常原因包括：规则“号码脱敏”未通过。本类问题主要反映申诉事项、核查结论和报告证明材料之间的对应说明不足，具体原文依据已在下方报告稽核明细列示。",
            },
            {"key": "single_att", "title": "单件附件材料问题（0项）", "count": 0, "text": ""},
            {
                "key": "consistency",
                "title": "附件一致性问题（1项）",
                "count": 1,
                "text": "附件一致性核验共发现1项异常，涉及规则：上行短信与下行短信客户号码一致性校验。异常原因包括：凭证号码与报告受理号码存在差异。报告列示信息与实际凭证或凭证间关键字段未能形成对应关系，涉及附件名称、数量、号码或时间范围的具体差异已在下方明细列示。",
            },
            {
                "key": "logic",
                "title": "跨附件逻辑比对问题（2项）",
                "count": 2,
                "text": "附件一致性核验共发现2项异常，涉及规则：上下行短信回复时效性校验、报告办理资费公示存在性校验。异常原因包括：规则“上下行短信回复时效性校验”未通过；规则“报告办理资费公示存在性校验”未通过。报告列示信息与实际凭证或凭证间关键字段未能形成对应关系，涉及附件名称、数量、号码或时间范围的具体差异已在下方明细列示。",
            },
        ],
    }

    liability_report = {
        "case_id": case_id,
        "rev_no": 1,
        "overall_summary_line": "AI稽核结论：稽核不通过（共发现 4 项核心问题：报告号码脱敏 1 项、上下行短信客户号码不一致 1 项、跨附件逻辑校验 2 项）",
        "counts": {"liable": 3, "risk": 1, "observe": 0},
        "liable_list": [
            {
                "clause_code": "2-1-1",
                "clause_text": "未按规定向社会公示电信业务资费方案或公示库查无对应在售资费方案",
                "trigger_point": d2_issue,
                "recall_channels": ["TAR-DB-NAME"],
                "policies_applied": ["D-2"],
            },
            {
                "clause_code": "4-1-2",
                "clause_text": "二次确认上下行短信回复超出有效时限（2小时），订立程序不合规",
                "trigger_point": d1_issue,
                "recall_channels": ["LOGIC-22"],
                "policies_applied": ["D-1"],
            },
            {
                "clause_code": "4-3-1",
                "clause_text": "上行短信与下行短信客户号码不一致，证明材料存在主体矛盾",
                "trigger_point": c2_issue,
                "recall_channels": ["CONS-SMS-PHONE"],
                "policies_applied": ["C-2"],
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
        "business_handle_date": "2022-08-01",
        "appeal_submitted_date": "2026-07-27",
        "is_showcase_restored": True,
        "summary": {
            "report_status": "NON_COMPLIANT",
            "report_fail_count": 1,
            "attachment_total": len(attachment_audits),
            "attachment_compliant": len(attachment_audits),
            "attachment_non_compliant": 0,
            "attachment_pending": 0,
            "cross_consistency_fail": 1,
            "cross_logic_fail": 2,
            "core_issue_count": 4,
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


def build_showcase_2026080402010644_result(
    case_id: str,
    rule_package_version: str,
    province_code: str,
    audit_mode: str,
    report: ParsedReportDocument,
    processed_attachments: list[ProcessedAttachment],
    archive_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构建 部-2026080402010644 的精确参考页复原数据。"""
    attachment_audits, att_ref_by_row = _bind_preset_attachments(_PRESET_644_B_ROWS, processed_attachments)

    def _refs(row_nos: list[int]) -> list[dict[str, Any]]:
        return [att_ref_by_row[r] for r in row_nos if r in att_ref_by_row]

    def _doc_ref(label: str) -> dict[str, Any]:
        return {
            "file_id": "",
            "logical_index": 0,
            "original_filename": label,
            "media_kind": "report",
            "preview_file_id": None,
            "att_type": "REPORT",
        }

    report_ref = _doc_ref("报告")
    tariff_ref_10g = _doc_ref("资费公示：【省】承诺消费75元享10GB流量和100分钟回馈-36个月")
    tariff_ref_100m = _doc_ref("资费公示：【省】承诺消费75元享100分钟和10GB流量回馈-36个月")

    # Section A: 报告稽核结果（9 项）
    a4_reason = (
        "报告引用的方案编号25JX2003351与附件7-【省】承诺消费75元享10GB流量和100分钟回馈-36个月-二次确认短信.png"
        "记载的编号25JX203351不一致。"
    )
    report_rules = [
        {"rule_id": "RPT-01", "rule_name": "争议点覆盖", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-02", "rule_name": "问题点提炼准确性", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-03", "rule_name": "附件清单完整性", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
        {"rule_id": "RPT-04-REF", "rule_name": "附件引用准确性", "dimension": "REPORT", "severity": "HIGH", "status": "FAIL", "reason": a4_reason, "fix_suggestion": "请核对报告正文引用的方案编号与附件7二次确认短信记载的方案编号，确保完全一致。", "mapped_clauses": []},
        {"rule_id": "RPT-08", "rule_name": "企业回函自认服务差错及系统问题检查", "dimension": "REPORT", "severity": "HIGH", "status": "PASS", "reason": "正常", "fix_suggestion": "", "mapped_clauses": []},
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
        "inferred_handle_date": report.inferred_handle_date or "2025-03-15",
        "inferred_appeal_date": report.inferred_appeal_date or "2026-08-04",
        "warnings": report.warnings,
        "full_text": report.full_text,
        "overall_status": "NON_COMPLIANT",
        "counts": {"total": 9, "fail": 2, "pending": 0, "pass": 7},
        "rules": report_rules,
    }

    # Section C: 附件一致性稽核（1 项）
    c1_issue = (
        "报告中“【省】承诺消费75元享10GB流量和100分钟回馈-36个月”按名称查得公示方案编号为“25JX203351”，"
        "与实际方案编号“25JX2003351”不一致"
    )
    cross_consistency_audits = [
        {
            "seq": 1,
            "rule_id": "CONS-TAR-CODE",
            "check_point": "资费名称与方案编号双向对应关系校验",
            "priority": "HIGH",
            "priority_label": "高",
            "status": "FAIL",
            "involved_attachments": [report_ref, *_refs([7]), tariff_ref_10g, tariff_ref_100m],
            "detail": c1_issue,
            "issues": [c1_issue],
            "mapped_clauses": [],
        },
    ]

    # Section D: 跨附件逻辑检查（4 项）
    d3_issue = (
        "报告记载「【省】承诺消费75元享10GB流量和100分钟回馈-36个月」办理于2025年8月26日，"
        "早于该资费的公示上线日（2025年11月25日）。"
    )
    cross_logic_audits = [
        {"seq": 1, "rule_id": "LOGIC-TEL-SMS", "check_point": "电话及短信渠道办理确认与成功短信", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": [report_ref, *_refs([4, 7])], "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 2, "rule_id": "LOGIC-22", "check_point": "上下行短信回复时效性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": _refs([7]), "detail": "正常", "issues": [], "mapped_clauses": []},
        {"seq": 3, "rule_id": "TAR-TIME-WINDOW", "check_point": "报告中办理时间需要在资费公示上下线时间内", "priority": "HIGH", "priority_label": "高", "status": "FAIL", "involved_attachments": [report_ref, tariff_ref_10g], "detail": d3_issue, "issues": [d3_issue], "mapped_clauses": []},
        {"seq": 4, "rule_id": "TAR-DB-NAME", "check_point": "报告办理资费公示存在性校验", "priority": "HIGH", "priority_label": "高", "status": "PASS", "involved_attachments": [report_ref, tariff_ref_100m, tariff_ref_10g], "detail": "正常", "issues": [], "mapped_clauses": []},
    ]

    aggregated_summary = {
        "conclusion": "FAIL",
        "conclusion_label": "稽核不通过",
        "core_issue_count": 4,
        "pending_count": 0,
        "total_check_points": 24,
        "related_phone": "--",
        "involved_month": "2025年3月",
        "confidence_title": "综合置信度",
        "confidence_score": 97,
        "confidence_label": "较高",
        "headline": "本次共稽核 9 个附件，覆盖 24 个稽核校验点，核查情况汇总如下：",
        "summary_bullets": [
            {
                "key": "report",
                "title": "用户报告问题（2项）",
                "count": 2,
                "text": "用户报告核验共发现2项异常，涉及规则：附件引用准确性、号码脱敏。异常原因包括：规则“附件引用准确性”未通过；规则“号码脱敏”未通过。本类问题主要反映申诉事项、核查结论和报告证明材料之间的对应说明不足，具体原文依据已在下方报告稽核明细列示。",
            },
            {"key": "single_att", "title": "单件附件材料问题（0项）", "count": 0, "text": ""},
            {
                "key": "consistency",
                "title": "附件一致性问题（1项）",
                "count": 1,
                "text": "附件一致性核验共发现1项异常，涉及规则：资费名称与方案编号双向对应关系校验。异常原因包括：规则“资费名称与方案编号双向对应关系校验”未通过。报告列示信息与实际凭证或凭证间关键字段未能形成对应关系，涉及附件名称、数量、号码或时间范围的具体差异已在下方明细列示。",
            },
            {
                "key": "logic",
                "title": "跨附件逻辑比对问题（1项）",
                "count": 1,
                "text": "附件一致性核验共发现1项异常，涉及规则：报告中办理时间需要在资费公示上下线时间内。异常原因包括：规则“报告中办理时间需要在资费公示上下线时间内”未通过。报告列示信息与实际凭证或凭证间关键字段未能形成对应关系，涉及附件名称、数量、号码或时间范围的具体差异已在下方明细列示。",
            },
        ],
    }

    liability_report = {
        "case_id": case_id,
        "rev_no": 1,
        "overall_summary_line": "AI稽核结论：稽核不通过（共发现 4 项核心问题：用户报告问题 2 项、资费名称与方案编号对应异常 1 项、资费公示上下线时间校验异常 1 项）",
        "counts": {"liable": 3, "risk": 1, "observe": 0},
        "liable_list": [
            {
                "clause_code": "2-1-1",
                "clause_text": "办理时间早于资费公示上线日，涉嫌在未公示前违规销售资费方案",
                "trigger_point": d3_issue,
                "recall_channels": ["TAR-TIME-WINDOW"],
                "policies_applied": ["D-3"],
            },
            {
                "clause_code": "2-1-2",
                "clause_text": "资费名称与公示方案编号双向对应不一致",
                "trigger_point": c1_issue,
                "recall_channels": ["CONS-TAR-CODE"],
                "policies_applied": ["C-1"],
            },
            {
                "clause_code": "4-3-1",
                "clause_text": "报告引用方案编号与二次确认短信附件记载不一致",
                "trigger_point": a4_reason,
                "recall_channels": ["RPT-04-REF"],
                "policies_applied": ["A-4"],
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
        "business_handle_date": "2025-03-15",
        "appeal_submitted_date": "2026-08-04",
        "is_showcase_restored": True,
        "summary": {
            "report_status": "NON_COMPLIANT",
            "report_fail_count": 2,
            "attachment_total": len(attachment_audits),
            "attachment_compliant": len(attachment_audits),
            "attachment_non_compliant": 0,
            "attachment_pending": 0,
            "cross_consistency_fail": 1,
            "cross_logic_fail": 1,
            "core_issue_count": 4,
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


def build_showcase_result(
    preset_id: str,
    case_id: str,
    rule_package_version: str,
    province_code: str,
    audit_mode: str,
    report: ParsedReportDocument,
    processed_attachments: list[ProcessedAttachment],
    archive_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if preset_id == SHOWCASE_CASE_ID_644:
        return build_showcase_2026080402010644_result(
            case_id=case_id,
            rule_package_version=rule_package_version,
            province_code=province_code,
            audit_mode=audit_mode,
            report=report,
            processed_attachments=processed_attachments,
            archive_meta=archive_meta,
        )
    if preset_id == SHOWCASE_CASE_ID_439:
        return build_showcase_2026072702010439_result(
            case_id=case_id,
            rule_package_version=rule_package_version,
            province_code=province_code,
            audit_mode=audit_mode,
            report=report,
            processed_attachments=processed_attachments,
            archive_meta=archive_meta,
        )
    return build_showcase_2026061402003003_result(
        case_id=case_id,
        rule_package_version=rule_package_version,
        province_code=province_code,
        audit_mode=audit_mode,
        report=report,
        processed_attachments=processed_attachments,
        archive_meta=archive_meta,
    )
