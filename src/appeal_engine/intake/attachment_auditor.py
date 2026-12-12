"""逐附件 & 申诉报告工信部规则合规判定器 + 确定性模拟判责串联引擎。"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..api.schemas import serialize_liability_report
from ..audit_checks import (
    check_rpt_03_attachment_manifest,
    check_rpt_09_date_format_uniform,
    check_rpt_10_phone_masking,
)
from ..evaluator import DeterministicLiabilityEvaluator
from ..models import (
    AppealCaseContext,
    AuditMode,
    EvidenceArtifact,
    EvidenceStatus,
    ExternalVerifyResult,
    ExternalVerifyStatus,
    SignatureState,
    TypographyConclusion,
)
from ..rule_loader import CompiledRulePackage
from .attachment_processor import ProcessedAttachment
from .document_parser import ParsedReportDocument

TIME_HM_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?")
DURATION_RE = re.compile(r"(?:\d+\s*(?:分|秒|min|s)|0?\d:\d{2})")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d(?:\*{4}|\d{4})\d{4}(?!\d)")


def _lookup_clauses(pkg: CompiledRulePackage, clause_codes: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for code in clause_codes:
        c = pkg.clauses_by_code.get(code)
        if c:
            out.append(
                {
                    "clause_code": code,
                    "clause_text": c.get("clause_text", ""),
                    "severity_tier": c.get("severity_tier", ""),
                    "l1_category": c.get("l1_category", ""),
                }
            )
    return out


def _rule_result(
    pkg: CompiledRulePackage,
    rule: dict[str, Any],
    status: str,  # PASS | FAIL | PENDING_VERIFY | NOT_APPLICABLE
    reason: str,
    fix_suggestion: str = "",
) -> dict[str, Any]:
    mapped = _lookup_clauses(pkg, list(rule.get("mapped_clause_codes", [])))
    return {
        "rule_id": rule["rule_id"],
        "rule_name": rule.get("rule_name", ""),
        "dimension": rule.get("dimension", ""),
        "severity": rule.get("severity_effective", "MEDIUM"),
        "status": status,
        "reason": reason,
        "fix_suggestion": fix_suggestion if status in ("FAIL", "PENDING_VERIFY") else "",
        "mapped_clauses": mapped,
    }


def audit_main_report(
    pkg: CompiledRulePackage,
    report: ParsedReportDocument,
    actual_indices: list[int],
) -> dict[str, Any]:
    """针对主申诉报告（Word/TXT）执行全部已启用的 REPORT 维度稽核规则。"""
    text = report.full_text
    report_rules = [
        r for r in pkg.audit_rules_by_id.values()
        if r.get("enabled", True) and r.get("dimension") == "REPORT"
    ]
    report_rules.sort(key=lambda r: r["rule_id"])

    results: list[dict[str, Any]] = []
    for rule in report_rules:
        rid = rule["rule_id"]
        if rid == "RPT-10":
            res = check_rpt_10_phone_masking(text)
            results.append(_rule_result(pkg, rule, res.result, res.summary, res.fix_suggestion))
        elif rid == "RPT-09":
            res = check_rpt_09_date_format_uniform(text)
            st = "PENDING_VERIFY" if res.result == "NOT_CHECKED" else res.result
            results.append(_rule_result(pkg, rule, st, res.summary, res.fix_suggestion))
        elif rid == "RPT-03":
            if not report.declared_indices and actual_indices:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "FAIL",
                        f"已上传 {len(actual_indices)} 份附件（编号 {actual_indices}），但报告正文未声明任何「附件1~N」清单",
                        "请在报告正文或末尾补齐与上传材料一一对应的「附件1~N」证明材料清单。",
                    )
                )
            elif not report.declared_indices and not actual_indices:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "PENDING_VERIFY",
                        "报告未声明附件清单且当前未上传附件",
                        "请上传支撑证明附件并在报告中列明清单。",
                    )
                )
            else:
                res = check_rpt_03_attachment_manifest(report.declared_indices, actual_indices)
                results.append(_rule_result(pkg, rule, res.result, res.summary, res.fix_suggestion))
        elif rid == "RPT-04":
            missing = sorted(set(report.declared_indices) - set(actual_indices))
            if missing:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "FAIL",
                        f"报告正文引用的附件编号 {missing} 在本次上传材料中缺失",
                        f"请补传缺失的附件 {missing}，或核正报告中的附件引用编号。",
                    )
                )
            elif report.declared_indices:
                results.append(
                    _rule_result(pkg, rule, "PASS", f"报告引用的附件编号 {report.declared_indices} 均已归档上传")
                )
            else:
                results.append(
                    _rule_result(pkg, rule, "PENDING_VERIFY", "报告中未检测到显式附件引用编号（如「见附件1」）", "建议在核查事实句末标注「（见附件N）」。")
                )
        elif rid == "RPT-05":
            if report.declared_names:
                preview = "、".join(f"附件{k}:{v}" for k, v in list(report.declared_names.items())[:4])
                results.append(_rule_result(pkg, rule, "PASS", f"报告已标注附件名称/类型（{preview}）"))
            elif report.declared_indices:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "FAIL",
                        "报告仅写了附件编号，未明确标注对应证明材料类型/名称",
                        "建议写明如「附件1：业务受理单与电子服务协议」「附件2：办理成功告知短信」。",
                    )
                )
            else:
                results.append(_rule_result(pkg, rule, "PENDING_VERIFY", "未识别到附件清单表述", "请在报告末尾列出带名称的附件清单。"))
        elif rid == "RPT-06":
            if any(k in text for k in ("联系记录", "回访", "外呼", "致电", "联系用户", "与用户沟通", "回复用户")):
                results.append(_rule_result(pkg, rule, "PASS", "报告包含联系/回访沟通记录表述"))
            else:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "FAIL",
                        "报告正文未检索到联系用户/回访沟通记录表述",
                        "请补充投诉受理后的具体联系时间、沟通方案及用户反馈结果。",
                    )
                )
        elif rid == "RPT-01":
            has_appeal = any(k in text for k in ("申诉", "诉求", "用户反映", "用户称", "要求"))
            has_reply = any(k in text for k in ("经核查", "核查情况", "处理结果", "解释", "退费", "减免", "已回应"))
            if has_appeal and has_reply:
                results.append(_rule_result(pkg, rule, "PASS", "报告同时具备用户诉求描述与核查处理回应结构（建议人工抽查是否逐项全覆盖）"))
            else:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "FAIL",
                        "报告缺少明确的用户申诉诉求摘录或对应核查处理回应段落",
                        "请逐条对照工信部转办单原文，逐项给出核查结论，严禁遗漏任一诉求（防 4-3-3）。",
                    )
                )
        else:
            # RPT-02 / RPT-08 / RPT-12 属于高度语义一致性规则
            if len(text.strip()) < 40:
                results.append(
                    _rule_result(pkg, rule, "FAIL", "报告正文内容过短，不足以支撑完整事实核查", "请补充完整核查经过与依据。")
                )
            else:
                results.append(
                    _rule_result(
                        pkg,
                        rule,
                        "PENDING_VERIFY",
                        "需结合附件原文进行跨文档语义一致性复核（可接入 LLM 自动比对或人工确认）",
                        "请核对报告表述与全部附件中的时间、金额、套餐名称完全一致（防 4-3-1 / 4-3-2）。",
                    )
                )

    fail_list = [r for r in results if r["status"] == "FAIL"]
    pending_list = [r for r in results if r["status"] == "PENDING_VERIFY"]
    pass_list = [r for r in results if r["status"] == "PASS"]
    overall = "NON_COMPLIANT" if fail_list else ("RISK_PENDING" if pending_list else "COMPLIANT")

    return {
        "filename": report.filename,
        "title": report.title,
        "parse_engine": report.parse_engine,
        "declared_indices": report.declared_indices,
        "declared_names": report.declared_names,
        "inferred_handle_date": report.inferred_handle_date,
        "inferred_appeal_date": report.inferred_appeal_date,
        "warnings": report.warnings,
        "full_text": report.full_text,
        "overall_status": overall,
        "counts": {
            "total": len(results),
            "fail": len(fail_list),
            "pending": len(pending_list),
            "pass": len(pass_list),
        },
        "rules": results,
    }


def _evaluate_single_attachment_rule(
    pkg: CompiledRulePackage,
    rule: dict[str, Any],
    att: ProcessedAttachment,
    handle_dt: date | None,
) -> dict[str, Any]:
    rid = rule["rule_id"]
    text = att.extracted_text or ""
    elems = att.artifact.extracted_elements or {}
    has_text = bool(text.strip())
    is_post_2025_07 = bool(handle_dt and handle_dt >= date(2025, 7, 1))

    # 1. 通用图片/渲染页图清晰度硬门检 GEN-01
    if rid == "GEN-01":
        if att.image_quality is None:
            return _rule_result(pkg, rule, "NOT_APPLICABLE", "当前附件非图像/PDF渲染页，不适用图像分辨率门检")
        q = att.image_quality
        if q.get("passed"):
            return _rule_result(
                pkg,
                rule,
                "PASS",
                f"图像清晰可辨认：{q.get('width')}×{q.get('height')} px，清晰度指标 {q.get('sharpness_score')}",
            )
        return _rule_result(
            pkg,
            rule,
            "FAIL",
            f"图像清晰度/分辨率不达标：{'；'.join(q.get('failure_reasons', []))}",
            "请重新导出原始高清截图或高分辨率扫描件替换当前附件。",
        )

    # 2. 录音格式与可播放性 REC-04
    if rid == "REC-04":
        if att.audio_info is None:
            return _rule_result(pkg, rule, "NOT_APPLICABLE", "非音频文件（可能为通话记录截图）")
        a = att.audio_info
        if not a.get("playable_header"):
            return _rule_result(pkg, rule, "FAIL", a.get("summary", "音频文件损坏无法播放"), "请重新导出可正常播放的 MP3/MP4 录音文件。")
        if not a.get("format_valid_mp3_mp4"):
            return _rule_result(
                pkg,
                rule,
                "FAIL",
                a.get("summary", f"录音格式为 {a.get('extension')}，不符合 MP3/MP4 规范要求"),
                "建议转码为标准 MP3 或 MP4 格式后再随工单报送。",
            )
        return _rule_result(pkg, rule, "PASS", a.get("summary", "MP3/MP4 格式合规且文件头可正常播放"))

    # 3. 若音频未转写 / 图片无 VLM 识别文本，则对内容级规则诚实标记 PENDING_VERIFY（绝不编造 PASS 或乱判 FAIL）
    visual_only_rules = {"AGR-11", "AGR-15", "GEN-03", "AGR-10", "CERT-09A", "CERT-09B"}
    if rid in {"AGR-11", "AGR-15", "GEN-03"}:
        typo = att.artifact.typography
        if typo == TypographyConclusion.PROMINENT:
            return _rule_result(pkg, rule, "PASS", "视觉核验确认限制性条款已采用加粗/标红/下划线突出明示（口径41）")
        if typo == TypographyConclusion.NOT_PROMINENT:
            return _rule_result(
                pkg,
                rule,
                "FAIL",
                "视觉核验确认限制性条款未以加粗/标红/圈示等突出形式明示（4-2-1 风险）",
                "请核对原协议渲染件是否存在样式丢失，或补充办理录音证明已口头主动提醒。",
            )
        return _rule_result(
            pkg,
            rule,
            "PENDING_VERIFY",
            "排版突出明示必须由视觉模型（VLM）或人工基于渲染画面核验（口径39严禁凭PDF文本层属性判定）",
            "请接入 VLM 视觉模型或在预览图中人工确认违约责任/限制性条款是否加粗/标红。",
        )

    if rid == "AGR-10":
        if not any(k in (text + att.original_filename) for k in ("金融", "信用购", "分期", "保理", "橙分期")):
            return _rule_result(pkg, rule, "NOT_APPLICABLE", "非金融/信用购类协议，本条不适用")
        sig = att.artifact.signature_state
        if sig == SignatureState.CLEAR_HANDWRITING:
            return _rule_result(pkg, rule, "PASS", "视觉核验确认存在清晰手写金融业务确认签字")
        if sig == SignatureState.NO_AREA:
            return _rule_result(pkg, rule, "FAIL", "金融类协议未见用户签字/确认区域", "请补传带用户明确签字确认的金融协议原件。")
        return _rule_result(
            pkg,
            rule,
            "PENDING_VERIFY",
            f"当前签名状态为 {sig.value}，单凭当前材料无法核验是否本人亲签（口径34）",
            "请人工核对签字原件及营业厅办理录像，或配置 VLM 进行签名视觉复核。",
        )

    if rid == "CERT-09A":
        if elems.get("finance_desk_sign"):
            return _rule_result(pkg, rule, "PASS", f"已核验金融专席标识：{elems['finance_desk_sign']}")
        if not has_text and att.needs_ai_deep_parse:
            return _rule_result(
                pkg,
                rule,
                "PENDING_VERIFY",
                "现场照片尚未经过 VLM 视觉识别，无法确认画面是否出现「金融业务专席/信用购专席」标识牌",
                "请配置 VLM 接口自动核验，或人工核对现场全景照中是否清晰可见金融专席台卡（口径29 倒置条款 4-4-9）。",
            )
        return _rule_result(
            pkg,
            rule,
            "FAIL",
            "画面/识别结果中未见「金融业务专席」或「信用购专席」标识牌（4-4-9 举证倒置条款）",
            "请补传包含清晰金融业务专席标识牌的营业厅现场全景照。",
        )

    if rid == "CERT-09B":
        if elems.get("notice_display"):
            return _rule_result(pkg, rule, "PASS", f"已核验陈列告知书：{elems['notice_display']}")
        if not has_text and att.needs_ai_deep_parse:
            return _rule_result(
                pkg,
                rule,
                "PENDING_VERIFY",
                "现场照片尚未经过 VLM 视觉识别，无法确认是否陈列对应业务办理告知书",
                "请配置 VLM 接口或人工核对照片中是否统一陈列金融业务告知书。",
            )
        return _rule_result(
            pkg,
            rule,
            "FAIL",
            "画面/识别结果中未见本工单业务对应的统一陈列告知书",
            "请补传柜台清晰陈列金融风险告知书的现场照。",
        )

    if not has_text and att.needs_ai_deep_parse and rid not in visual_only_rules:
        kind_hint = "ASR 语音转写" if att.media_kind == "audio" else "VLM 视觉文字识别"
        return _rule_result(
            pkg,
            rule,
            "PENDING_VERIFY",
            f"尚未执行 {kind_hint}，无法对文本要素下结论（严禁无据误判）",
            f"请在页面顶部配置 {kind_hint} 接口后重跑，或附带同名 .txt 文本后重新上传。",
        )

    # 4. 办理成功告知短信 SMS-OK-*
    sms_ok_checks: dict[str, tuple[str, tuple[str, ...], str]] = {
        "SMS-OK-01": ("enterprise_name", ("中国移动", "移动公司", "山东移动", "10086"), "告知短信缺少运营商企业名称"),
        "SMS-OK-02": ("business_name", ("套餐", "副卡", "宽带", "合约", "业务", "流量包", "办理成功", "开通"), "告知短信缺少明确办理成功的业务名称"),
        "SMS-OK-03": ("tariff_standard", ("元", "资费", "月费", "免费"), "告知短信缺少业务资费标准说明"),
        "SMS-OK-04": ("handle_time", ("202", "年", "月", "日", ":"), "告知短信缺少业务办理时间"),
        "SMS-OK-05": ("channel", ("营业厅", "手厅", "掌厅", "APP", "10086", "渠道", "线上", "线下", "短信"), "告知短信缺少办理渠道信息"),
        "SMS-OK-06": ("effective_expire_time", ("生效", "立即生效", "次月生效"), "告知短信未明确记载业务生效时间"),
        "SMS-OK-07": ("effective_expire_time", ("失效", "到期", "有效期", "合约期", "截止", "月"), "告知短信未明确记载失效/到期时间或合约期限"),
        "SMS-OK-08": ("unsubscribe_method", ("退订", "取消", "0000", "解约", "QX"), "告知短信缺少退订/取消方式说明"),
    }
    if rid in sms_ok_checks:
        elem_key, kws, fail_msg = sms_ok_checks[rid]
        if elems.get(elem_key) and any(k in text for k in kws):
            return _rule_result(pkg, rule, "PASS", f"已在短信内容中检出对应要素（{elems.get(elem_key)}）")
        if any(k in text for k in kws):
            return _rule_result(pkg, rule, "PASS", "已在短信内容中检出对应表述")
        return _rule_result(pkg, rule, "FAIL", fail_msg, f"请核查完整告知短信原文是否缺失该项（触发 2-3-1 风险）。")

    if rid == "SMS-OK-10":
        if handle_dt and not is_post_2025_07:
            return _rule_result(pkg, rule, "NOT_APPLICABLE", f"办理日期 {handle_dt.isoformat()} 早于 2025-07-01，不适用方案编号强制要求")
        if elems.get("scheme_code"):
            return _rule_result(pkg, rule, "PASS", f"已检出资费方案编号：{elems['scheme_code']}")
        return _rule_result(
            pkg,
            rule,
            "FAIL",
            "2025-07-01 起办理凭证须在资费名称后标注方案编号，当前内容未检出方案编号",
            "请核对告知短信/资费凭证是否标注完整方案编号（防 2-3-4 / 2-3-1）。",
        )

    # 5. 电子协议/合同 AGR-*
    agr_checks: dict[str, tuple[tuple[str, ...], str, str]] = {
        "AGR-01": (("协议", "合同", "受理单", "承诺书"), "未检出协议/合同名称", "请补传包含完整标题页的电子协议。"),
        "AGR-02": (("202", "签订时间", "签署日期", "办理时间"), "未检出协议签订时间", "请核对协议落款或顶部是否记载完整签订日期。"),
        "AGR-03": (("签字", "签名", "验证码", "点击确认", "同意", "电子签"), "未检出用户确认方式（签字/验证码/点击确认）", "请补充带用户确认痕迹的受理单或验证码记录。"),
        "AGR-04": (("有效期", "合约期", "协议期", "期限", "12个月", "24个月", "36个月"), "未检出协议有效期或合约期表述", "请核查协议是否写明起止有效期/合约期。"),
        "AGR-05": (("套餐", "业务内容", "资费", "语音", "流量", "宽带", "服务内容"), "未检出明确的业务内容说明", "请补充完整的业务内容及资费说明页。"),
        "AGR-06": (("退订", "解约", "违约", "提前终止", "销户", "携号转网"), "未检出退订/解约/违约责任相关条款", "请核查协议是否缺失退订与提前解约说明（防 4-2-1/4-2-2）。"),
        "AGR-12": (("最低消费", "资费", "违约", "月费"), "未检出最低消费/资费构成及违约责任表述", "请核查协议资费与违约条款是否清晰。"),
        "AGR-14": (("清零", "结转", "扣费顺序", "优先使用", "流量"), "未检出流量清零规则或扣费顺序说明", "若涉及流量/金融套餐，请核对协议中的清零与扣费顺序条款。"),
    }
    if rid in agr_checks:
        kws, fail_msg, fix = agr_checks[rid]
        if any(k in text for k in kws):
            return _rule_result(pkg, rule, "PASS", "协议内容中已检出对应合规要素")
        return _rule_result(pkg, rule, "FAIL", fail_msg, fix)

    if rid == "AGR-08":
        if not any(k in text for k in ("吉祥号", "靓号", "优号")):
            return _rule_result(pkg, rule, "NOT_APPLICABLE", "协议未涉及吉祥号业务，不适用")
        if any(k in text for k in ("最低消费", "合约期", "在网")):
            return _rule_result(pkg, rule, "PASS", "已检出吉祥号最低消费/合约期条款")
        return _rule_result(pkg, rule, "FAIL", "吉祥号协议缺少最低消费/合约期条款", "请补充完整吉祥号专项协议。")

    if rid == "AGR-09":
        if not any(k in (text + att.original_filename) for k in ("金融", "信用购", "分期", "保理", "橙分期")):
            return _rule_result(pkg, rule, "NOT_APPLICABLE", "非金融/信用购业务，不适用")
        if any(k in text for k in ("还款", "征信", "违约", "金融")):
            return _rule_result(pkg, rule, "PASS", "已检出金融属性、还款责任及违约后果告知内容")
        return _rule_result(pkg, rule, "FAIL", "金融/信用购协议缺少金融属性、还款责任或违约后果充分告知", "请补传完整金融风险告知书与协议正文（防 4-4-5/4-4-6）。")

    if rid == "AGR-13":
        if handle_dt and not is_post_2025_07:
            return _rule_result(pkg, rule, "NOT_APPLICABLE", f"办理日期 {handle_dt.isoformat()} 早于 2025-07-01，不适用")
        if elems.get("scheme_code"):
            return _rule_result(pkg, rule, "PASS", f"协议中已标注方案编号：{elems['scheme_code']}")
        return _rule_result(pkg, rule, "FAIL", "协议资费名称后未检出方案编号", "请核对协议资费项是否规范标注方案编号（2-3-3）。")

    # 6. 通话录音 REC-*
    if rid == "REC-01":
        if TIME_HM_RE.search(text):
            return _rule_result(pkg, rule, "PASS", "已检出精确通话起止时间信息")
        return _rule_result(pkg, rule, "FAIL", "未在录音关联记录中检出精确起止时间", "请补充带精确起止时间的通话记录截图。")
    if rid == "REC-02":
        if PHONE_RE.search(text) or any(k in text for k in ("主叫", "被叫", "10086")):
            return _rule_result(pkg, rule, "PASS", "已检出主叫/被叫号码信息")
        return _rule_result(pkg, rule, "FAIL", "未检出主叫/被叫号码信息", "请补充包含主被叫号码的通话记录截图。")
    if rid == "REC-03":
        if DURATION_RE.search(text) or (att.audio_info and att.audio_info.get("duration_seconds")):
            dur = att.audio_info.get("duration_seconds") if att.audio_info else None
            return _rule_result(pkg, rule, "PASS", f"已检出通话时长信息{f'（约 {dur} 秒）' if dur else ''}")
        return _rule_result(pkg, rule, "FAIL", "未检出通话时长信息", "请补充完整通话时长截图或标准音频文件。")
    if rid == "REC-05":
        if len(text.strip()) >= 15:
            return _rule_result(pkg, rule, "PASS", f"转写文本语义完整可读（共 {len(text.strip())} 字）")
        return _rule_result(pkg, rule, "FAIL", "录音转写文本过短或不可理解", "请核查原录音是否存在严重噪声/截断。")
    if rid == "REC-06":
        if any(k in text for k in ("套餐", "资费", "月费", "合约", "违约", "告知", "办理", "流量", "分钟")):
            return _rule_result(pkg, rule, "PASS", "转写文本包含明确的业务资费/办理告知对话")
        return _rule_result(pkg, rule, "FAIL", "录音转写中未检出明确的业务资费/限制条件告知对话", "请核听原录音确认客服是否完整履行告知义务（防 1-1-5/2-2-1）。")
    if rid == "REC-07":
        if any(k in text for k in ("同意", "好的", "可以", "办吧", "确认", "行", "愿意")):
            return _rule_result(pkg, rule, "PASS", "转写文本中检出用户明确同意/确认表达")
        return _rule_result(pkg, rule, "FAIL", "录音转写中未检出用户明确同意办理的表态", "请核听原录音确认是否存在诱导或未征得明确同意情形（防 1-1-5）。")

    # 7. 月度账单 BILL-*
    bill_checks: dict[str, tuple[tuple[str, ...], str]] = {
        "BILL-01": (("月", "账期", "202"), "账单未检出所属月份/账期"),
        "BILL-02": (("13", "14", "15", "16", "17", "18", "19", "号码"), "账单未检出用户手机号码"),
        "BILL-03": (("主套餐", "套餐月费", "月固定费", "基本月费"), "账单未检出可归属主套餐的月费金额"),
        "BILL-04": (("增值", "代收费", "流量包", "语音包", "明细", "套餐外"), "账单未检出增值业务项目及费用明细"),
        "BILL-05": (("合计", "总费用", "消费总额", "本期应付", "总计"), "账单未检出当月总费用合计"),
    }
    if rid in bill_checks:
        kws, fail_msg = bill_checks[rid]
        if any(k in text for k in kws) or (rid == "BILL-02" and PHONE_RE.search(text)):
            return _rule_result(pkg, rule, "PASS", "账单中已检出对应必备要素")
        return _rule_result(pkg, rule, "FAIL", fail_msg, "请重新导出完整标准月度账单（防 3-5-1）。")

    # 8. 验证码 / 营销短信 VER-02/03
    if rid in ("VER-02", "VER-03"):
        if handle_dt and not is_post_2025_07:
            return _rule_result(pkg, rule, "NOT_APPLICABLE", f"办理日期 {handle_dt.isoformat()} 早于 2025-07-01，不适用")
        missing_parts = []
        if not any(k in text for k in ("中国移动", "移动", "10086")):
            missing_parts.append("企业名称")
        if not elems.get("scheme_code"):
            missing_parts.append("方案编号")
        if not any(k in text for k in ("元", "资费", "月费")):
            missing_parts.append("资费标准")
        if not any(k in text for k in ("生效", "合约", "有效期")):
            missing_parts.append("生效/合约期")
        if not any(k in text for k in ("退订", "违约", "销户", "携转")):
            missing_parts.append("退订/违约责任")
        if not missing_parts:
            return _rule_result(pkg, rule, "PASS", "2025-07-01 后验证码/确认说明必要信息要素齐全")
        return _rule_result(
            pkg,
            rule,
            "FAIL",
            f"办理说明/确认短信缺少要素：{'、'.join(missing_parts)}",
            "请核对验证码确认短信全文是否满足 40 号文及 2025-07-01 起的必要信息清单要求。",
        )

    # 9. CRM 业务受理/号码基本信息记录 CRM-01..16
    if rid.startswith("CRM-"):
        is_finance_crm = any(k in (text + att.original_filename) for k in ("金融", "信用购", "分期", "保理", "橙分期", "花呗"))
        is_free_gift_crm = any(k in text for k in ("免费赠送", "免费领", "赠送体验", "0元享", "0元购"))
        is_promo_crm = any(k in text for k in ("优惠活动", "打折", "减免", "返费", "赠费", "促销"))
        is_otp_crm = any(k in text for k in ("验证码", "二次确认", "短信确认"))

        if rid == "CRM-01":
            if any(k in text for k in ("客户名称", "用户姓名", "姓名", "户主", "机主", "联系人")):
                return _rule_result(pkg, rule, "PASS", "CRM 记录中已检出用户姓名字段")
            return _rule_result(pkg, rule, "FAIL", "CRM 记录未检出用户姓名/客户名称字段", "请核对截图是否完整截取客户名称栏位。")
        if rid == "CRM-02":
            if PHONE_RE.search(text) or any(k in text for k in ("服务号码", "手机号码", "业务号码", "用户号码", "号码")):
                return _rule_result(pkg, rule, "PASS", "CRM 记录中已检出办理业务的手机号码")
            return _rule_result(pkg, rule, "FAIL", "CRM 记录未检出办理业务的手机号码", "请补充带完整涉诉手机号码的 CRM 系统截图。")
        if rid == "CRM-03":
            if any(k in text for k in ("套餐", "产品名称", "业务名称", "主资费", "宽带", "副卡", "合约", "流量", "品牌")):
                return _rule_result(pkg, rule, "PASS", "CRM 记录中已明确标注业务/套餐名称")
            return _rule_result(pkg, rule, "FAIL", "CRM 记录未检出明确的业务/套餐名称", "请补充包含具体订购业务名称的受理记录。")
        if rid == "CRM-04":
            if TIME_HM_RE.search(text):
                return _rule_result(pkg, rule, "PASS", "CRM 记录中包含精确到分/秒的办理/入网时间")
            if any(k in text for k in ("入网时间", "办理时间", "受理时间", "生效时间", "开户时间", "202")):
                return _rule_result(pkg, rule, "FAIL", "CRM 记录仅有日期或时间字段，未见精确到秒的办理时间戳", "请导出包含精确到秒（HH:MM:SS）的业务受理日志。")
            return _rule_result(pkg, rule, "FAIL", "CRM 记录未检出办理时间", "请补充带精确办理时间的系统受理记录。")
        if rid == "CRM-05":
            if any(k in text for k in ("营业厅", "渠道", "10086", "手厅", "掌厅", "APP", "网厅", "工号", "受理点", "部门", "门店")):
                return _rule_result(pkg, rule, "PASS", "CRM 记录中已标注办理渠道/受理机构信息")
            return _rule_result(pkg, rule, "FAIL", "CRM 记录未检出办理渠道（营业厅/10086/APP等）", "请补充包含受理渠道或工号归属部门的截图。")
        if rid == "CRM-06":
            if any(k in text for k in ("正常", "在用", "已生效", "已开通", "已退订", "停机", "销户", "用户状态", "状态", "生效")):
                return _rule_result(pkg, rule, "PASS", "CRM 记录中已标注业务/号码当前状态")
            return _rule_result(pkg, rule, "FAIL", "CRM 记录未检出业务/号码当前状态", "请核对截图是否包含业务当前生效/退订状态栏。")
        if rid == "CRM-08":
            if any(k in text for k in ("订单", "流水", "受理", "订购", "CRM", "BOSS", "基本信息", "号码", "用户")):
                return _rule_result(pkg, rule, "PASS", "已提供规范的 CRM/系统记录凭证")
            return _rule_result(pkg, rule, "FAIL", "未检出规范的系统订购/受理凭证信息", "请从 CRM/BOSS 系统导出完整订购凭证截图。")
        if rid == "CRM-10":
            if not is_otp_crm or (handle_dt and handle_dt < date(2024, 8, 8)):
                return _rule_result(pkg, rule, "NOT_APPLICABLE", "非 2024-08-08 及以后验证码办理凭证，不适用")
            missing = [k for k, kws in [
                ("办理渠道", ("营业厅", "渠道", "APP", "10086")),
                ("资费标准", ("元", "资费", "月费")),
                ("合约期", ("合约", "期限", "月")),
                ("退订/违约责任", ("退订", "违约", "销户", "携转")),
            ] if not any(w in text for w in kws)]
            if not missing:
                return _rule_result(pkg, rule, "PASS", "验证码办理记录必要信息要素齐全")
            return _rule_result(pkg, rule, "FAIL", f"验证码办理记录缺少要素：{'、'.join(missing)}", "请核对完整验证码记录。")
        if rid == "CRM-11":
            if not is_free_gift_crm:
                return _rule_result(pkg, rule, "NOT_APPLICABLE", "当前记录未涉及免费赠送类业务，不适用")
            if any(k in text for k in ("在网", "合约期", "最低消费", "违约金")):
                return _rule_result(pkg, rule, "FAIL", "免费赠送业务记录中出现合约期/在网期限/最低消费等限制条件", "核查是否违反免费赠送不得附加限制条件规定（2-1-1）。")
            return _rule_result(pkg, rule, "PASS", "未见免费赠送附加限制性条件")
        if rid in ("CRM-12", "CRM-13"):
            if not is_promo_crm:
                return _rule_result(pkg, rule, "NOT_APPLICABLE", "当前记录未涉及优惠打折/减免返费活动，不适用")
            return _rule_result(pkg, rule, "PENDING_VERIFY", "涉及优惠活动，请人工核对系统记录与宣传承诺及无合约可选方案一致", f"请核验：{rule.get('rule_name', '')}")
        if rid in ("CRM-14", "CRM-15", "CRM-16"):
            if not is_finance_crm:
                return _rule_result(pkg, rule, "NOT_APPLICABLE", "非金融/信用购类业务记录，不适用")
            return _rule_result(pkg, rule, "PENDING_VERIFY", "金融类 CRM 记录需核验年龄/本人办理/合约全量留存与7天无理由退订", f"请核验：{rule.get('rule_name', '')}")

    # 10. 联系/回访/平台记录 CON-01..03
    if rid.startswith("CON-"):
        if "快速投诉" in text and "综合管理平台" not in text:
            return _rule_result(
                pkg,
                rule,
                "FAIL",
                "附件来源为「快速投诉管理平台」，按口径31不可等同省分综合管理平台",
                "请登录省分「综合管理平台」查询下行告知短信留存并补传截图。",
            )
        if rid == "CON-01":
            return _rule_result(pkg, rule, "PASS", "已检出联系用户的精确时间") if TIME_HM_RE.search(text) else _rule_result(pkg, rule, "FAIL", "联系记录未检出精确联系时间", "请补传带精确联系时间的系统截图。")
        if rid == "CON-02":
            return _rule_result(pkg, rule, "PASS", "已检出联系方式（电话/短信/外呼等）") if any(k in text for k in ("电话", "短信", "外呼", "致电", "微信", "10086")) else _rule_result(pkg, rule, "FAIL", "联系记录未标注联系方式", "请补充联系方式字段。")
        if rid == "CON-03":
            return _rule_result(pkg, rule, "PASS", "已检出联系结果记录") if any(k in text for k in ("接通", "未接", "拒接", "关机", "满意", "不满意", "已联系", "回复")) else _rule_result(pkg, rule, "FAIL", "联系记录未明确记录联系结果", "请补充接通/未接通/沟通结果。")

    # 11. 流量接近限量提醒 / 超套提醒短信 SMS-TR-* / SMS-OV-*
    if rid.startswith("SMS-TR-") or rid.startswith("SMS-OV-"):
        sms_rem_map: dict[str, tuple[tuple[str, ...], str]] = {
            "SMS-TR-01": (("中国移动", "移动", "10086"), "流量提醒短信缺少运营商企业名称"),
            "SMS-TR-02": (("13", "14", "15", "16", "17", "18", "19", "号码"), "流量提醒短信缺少接收号码"),
            "SMS-TR-03": ((":", "202", "年", "月"), "流量提醒短信缺少发送精确时间"),
            "SMS-TR-04": (("MB", "GB", "已用", "已使用", "流量"), "流量提醒短信缺少已使用流量数值"),
            "SMS-TR-05": (("%", "50%", "80%", "90%", "100%", "限量", "封顶"), "流量提醒短信缺少触达阈值比例说明"),
            "SMS-OV-01": (("中国移动", "移动", "10086"), "超套提醒短信缺少运营商企业名称"),
            "SMS-OV-02": (("13", "14", "15", "16", "17", "18", "19", "号码"), "超套提醒短信缺少接收手机号"),
            "SMS-OV-03": ((":", "202", "年", "月"), "超套提醒短信缺少发送精确时间"),
            "SMS-OV-04": (("流量", "语音", "短信", "套外", "超出"), "超套提醒短信缺少超出套餐类型说明"),
            "SMS-OV-05": (("元", "费用", "扣费", "计费"), "超套提醒短信缺少超出部分费用说明"),
        }
        if rid in sms_rem_map:
            kws, fail_msg = sms_rem_map[rid]
            if any(k in text for k in kws) or (rid in ("SMS-TR-02", "SMS-OV-02") and PHONE_RE.search(text)):
                return _rule_result(pkg, rule, "PASS", "提醒短信中已检出对应必备要素")
            return _rule_result(pkg, rule, "FAIL", fail_msg, "请核对提醒短信完整原文及近6个月逐月发送记录。")

    # 12. 资费公示 TAR-01..09
    if rid.startswith("TAR-"):
        tar_map: dict[str, tuple[tuple[str, ...], str]] = {
            "TAR-01": (("网厅", "手厅", "APP", "官网", "营业厅", "公示", "资费专区", "中国移动"), "资费公示缺少公示平台/渠道标识"),
            "TAR-02": (("202", "上线", "发布", "生效", "日期"), "资费公示缺少发布/上线时间"),
            "TAR-03": (("套餐", "业务", "方案", "名称", "资费"), "资费公示缺少套餐/业务名称"),
            "TAR-04": (("元", "月费", "资费标准", "分钟", "流量"), "资费公示缺少完整资费标准说明"),
        }
        if rid in tar_map:
            kws, fail_msg = tar_map[rid]
            if any(k in text for k in kws):
                return _rule_result(pkg, rule, "PASS", "资费公示材料中已检出对应要素")
            return _rule_result(pkg, rule, "FAIL", fail_msg, "请补传完整官方资费公示页截图。")

    # 13. 其他单附件规则兜底
    if has_text:
        return _rule_result(
            pkg,
            rule,
            "PENDING_VERIFY",
            f"已提取文本（{len(text)} 字），该条规则建议结合业务上下文人工复核或接入 LLM 精审",
            f"请对照规则要求核验：{rule.get('rule_name', '')}",
        )
    return _rule_result(
        pkg,
        rule,
        "PENDING_VERIFY",
        "未抽取到可机审文本内容，保留待人工核验",
        f"请人工核对：{rule.get('rule_name', '')}",
    )


def audit_single_attachment(
    pkg: CompiledRulePackage,
    att: ProcessedAttachment,
    handle_dt: date | None,
) -> dict[str, Any]:
    """针对单个上传附件，拉取规则包中全部匹配的 SINGLE_ATT 规则并逐条判定合规性。"""
    matched_rules = [
        r for r in pkg.audit_rules_by_id.values()
        if r.get("enabled", True)
        and r.get("dimension") == "SINGLE_ATT"
        and (
            att.att_type in r.get("target_att_codes", [])
            or ("ATT-ALL" in r.get("target_att_codes", []) and att.media_kind in ("image", "pdf"))
        )
    ]
    matched_rules.sort(key=lambda r: (0 if r["rule_id"] == "GEN-01" else 1, r["rule_id"]))

    rule_results = [_evaluate_single_attachment_rule(pkg, r, att, handle_dt) for r in matched_rules]

    fail_rules = [r for r in rule_results if r["status"] == "FAIL"]
    pending_rules = [r for r in rule_results if r["status"] == "PENDING_VERIFY"]
    pass_rules = [r for r in rule_results if r["status"] == "PASS"]
    na_rules = [r for r in rule_results if r["status"] == "NOT_APPLICABLE"]

    if fail_rules:
        overall = "NON_COMPLIANT"
    elif pending_rules:
        overall = "RISK_PENDING"
    else:
        overall = "COMPLIANT"

    # 汇总该附件违规直接关联的工信部判责条款
    violated_clause_map: dict[str, dict[str, Any]] = {}
    for r in fail_rules:
        for c in r.get("mapped_clauses", []):
            violated_clause_map.setdefault(c["clause_code"], c)

    return {
        "file_id": att.file_id,
        "logical_index": att.artifact.logical_index,
        "original_filename": att.original_filename,
        "archive_rel_path": att.archive_rel_path,
        "media_kind": att.media_kind,
        "media_type": att.media_type,
        "size_bytes": att.size_bytes,
        "page_count": att.page_count,
        "preview_file_id": att.preview_file_id,
        "att_type": att.att_type,
        "att_type_label": att.att_type_label,
        "parse_engine": att.parse_engine,
        "evidence_status": att.artifact.status.value,
        "typography": att.artifact.typography.value,
        "signature_state": att.artifact.signature_state.value,
        "image_quality": att.image_quality,
        "audio_info": att.audio_info,
        "extracted_text": att.extracted_text[:4000],
        "extracted_elements": att.artifact.extracted_elements,
        "notes": att.notes,
        "needs_ai_deep_parse": att.needs_ai_deep_parse,
        "overall_status": overall,
        "counts": {
            "total": len(rule_results),
            "fail": len(fail_rules),
            "pending": len(pending_rules),
            "pass": len(pass_rules),
            "na": len(na_rules),
        },
        "violated_clauses": list(violated_clause_map.values()),
        "rules": rule_results,
    }


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def audit_uploaded_case(
    pkg: CompiledRulePackage,
    case_id: str,
    report: ParsedReportDocument,
    processed_attachments: list[ProcessedAttachment],
    business_handle_date: str | None = None,
    appeal_submitted_date: str | None = None,
    audit_mode: str = "MIIT_EXTERNAL",
    policy_switches_override: dict[str, bool] | None = None,
    archive_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    端到端串联：
      1) 主报告（Word/TXT）REPORT 规则全检
      2) 每个上传附件的工信部 SINGLE_ATT 规则逐条判定
      3) 结合缺失声明附件 + 外部平台识别线索，执行确定性 M3 五态模拟判责
    """
    handle_dt = _parse_iso_date(business_handle_date or report.inferred_handle_date)
    appeal_dt = _parse_iso_date(appeal_submitted_date or report.inferred_appeal_date)

    actual_indices = [a.artifact.logical_index for a in processed_attachments]
    report_audit = audit_main_report(pkg, report, actual_indices)
    attachment_audits = [audit_single_attachment(pkg, a, handle_dt) for a in processed_attachments]

    # 构造确定性判责引擎的完整证据列表（包含报告中声明但缺失的附件 -> NOT_EXIST）
    artifacts: list[EvidenceArtifact] = [a.artifact for a in processed_attachments]
    actual_idx_set = set(actual_indices)
    for dec_idx in report.declared_indices:
        if dec_idx not in actual_idx_set:
            dec_name = report.declared_names.get(dec_idx, f"报告声明附件{dec_idx}")
            inferred_type = "ATT-SMS-OK" if any(k in dec_name for k in ("告知短信", "办理成功", "成功短信")) else "ATT-CRM"
            artifacts.append(
                EvidenceArtifact(
                    artifact_id=f"missing_att_{dec_idx}",
                    logical_index=dec_idx,
                    declared_name=dec_name,
                    status=EvidenceStatus.NOT_EXIST,
                    content_types=[inferred_type],
                )
            )

    # 从各附件与主报告中提取外部平台线索（如综合管理平台 vs 快速投诉管理平台、资费报送库）
    all_text = report.full_text + "\n" + "\n".join(a.extracted_text for a in processed_attachments)
    ext_map: dict[str, ExternalVerifyResult] = {}
    if "综合管理平台" in all_text and any(k in all_text for k in ("可查", "查得", "一致", "已留存")):
        ext_map["SMS_COMPREHENSIVE_PLATFORM"] = ExternalVerifyResult(
            adapter_type="SMS_COMPREHENSIVE_PLATFORM",
            status=ExternalVerifyStatus.HIT_MATCH,
            platform_name="省分综合管理平台",
            detail="材料中记载省分综合管理平台已查得对应告知短信",
        )
    elif "快速投诉" in all_text:
        ext_map["SMS_COMPREHENSIVE_PLATFORM"] = ExternalVerifyResult(
            adapter_type="SMS_COMPREHENSIVE_PLATFORM",
            status=ExternalVerifyStatus.HIT_MATCH,
            platform_name="快速投诉管理平台",
            detail="材料仅提及快速投诉管理平台，按口径31不可等同综合管理平台",
        )

    if any(k in all_text for k in ("资费报送库", "资费公示")) and any(a.att_type == "ATT-TAR" for a in processed_attachments):
        ext_map["TARIFF_PUBLICITY"] = ExternalVerifyResult(
            adapter_type="TARIFF_PUBLICITY",
            status=ExternalVerifyStatus.HIT_MATCH,
            platform_name="省分资费报送库",
            detail="已上传资费公示证明材料",
        )

    # 根据单附件违规项自动召回对应工信部判责条款进入 M3 评估
    extra_recalled: dict[str, list[str]] = {}
    for att_res in attachment_audits:
        for r in att_res["rules"]:
            if r["status"] in ("FAIL", "PENDING_VERIFY"):
                for c in r.get("mapped_clauses", []):
                    code = c["clause_code"]
                    if code in pkg.clauses_by_code and code != "4-2-1":
                        extra_recalled.setdefault(code, []).append(f"ATT:{att_res['logical_index']}:{r['rule_id']}")

    eff_pkg = pkg
    if policy_switches_override:
        from dataclasses import replace
        eff_pkg = replace(pkg, policy_switches={**pkg.policy_switches, **policy_switches_override})

    evaluator = DeterministicLiabilityEvaluator(eff_pkg)
    case_ctx = AppealCaseContext(
        case_id=case_id,
        province_code=eff_pkg.province_code,
        audit_mode=AuditMode(audit_mode),
        business_handle_date=handle_dt,
        appeal_submitted_date=appeal_dt,
        artifacts=artifacts,
        external_verifications=ext_map,
        reinspection_loop=2,
    )
    liability_report = evaluator.evaluate(case=case_ctx, extra_recalled=extra_recalled or None, rev_no=1)

    compliant_cnt = sum(1 for a in attachment_audits if a["overall_status"] == "COMPLIANT")
    non_compliant_cnt = sum(1 for a in attachment_audits if a["overall_status"] == "NON_COMPLIANT")
    pending_cnt = sum(1 for a in attachment_audits if a["overall_status"] == "RISK_PENDING")

    return {
        "case_id": case_id,
        "title": report.title,
        "province_code": eff_pkg.province_code,
        "rule_package_version": eff_pkg.version,
        "audit_mode": audit_mode,
        "business_handle_date": handle_dt.isoformat() if handle_dt else None,
        "appeal_submitted_date": appeal_dt.isoformat() if appeal_dt else None,
        "summary": {
            "report_status": report_audit["overall_status"],
            "report_fail_count": report_audit["counts"]["fail"],
            "attachment_total": len(attachment_audits),
            "attachment_compliant": compliant_cnt,
            "attachment_non_compliant": non_compliant_cnt,
            "attachment_pending": pending_cnt,
            "archive_filenames": (archive_meta or {}).get("archive_filenames", []),
            "nested_archives_unpacked": (archive_meta or {}).get("nested_archives_unpacked", 0),
        },
        "report_audit": report_audit,
        "attachment_audits": attachment_audits,
        "liability_report": serialize_liability_report(liability_report),
    }
