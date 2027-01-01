"""定责与转办报告初稿生成引擎 + 人工审核状态机 + Word 导出端到端测试（v2.3）。"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from appeal_engine.api.app import create_app  # noqa: E402
from appeal_engine.drafting import (  # noqa: E402
    MISSING_UNVERIFIED_PLACEHOLDER,
    DraftReviewStatus,
    ReportDraftType,
    compute_edit_diff_ratio,
    export_draft_to_docx_bytes,
    generate_report_draft,
)
from appeal_engine.rule_loader import ProvinceChannelRuleNotConfiguredError  # noqa: E402


def _sample_case_result() -> dict:
    return {
        "case_id": "SD-20260901-0088",
        "title": "关于用户反映套餐变更与违约扣费的申诉处理情况报告",
        "province_code": "SD",
        "source_channel": "MIIT",
        "business_handle_date": "2026-04-12",
        "appeal_submitted_date": "2026-09-01",
        "is_showcase_restored": False,
        "aggregated_summary": {"core_issue_count": 2, "conclusion": "FAIL"},
        "report_audit": {
            "full_text": (
                "一、用户申诉原文\n"
                "本人号码13812345678在营业厅更换SIM卡时工作人员推销三年免费领手机活动，后续本人更改59元套餐后仍每月扣费，要求取消并退费。\n"
                "二、申诉核查情况\n"
                "服务争议点1：营业厅办理三年免费领手机活动是否充分告知\n"
                "服务争议点2：更改59元套餐后是否产生违约扣费\n"
                "经联系，客服已向用户提出减免方案，用户表示不认可并继续投诉。\n"
            ),
            "appeal_body": "本人号码13812345678在营业厅更换SIM卡时工作人员推销三年免费领手机活动，后续本人更改59元套餐后仍每月扣费，要求取消并退费。",
            "rules": [
                {"rule_id": "RPT-10", "rule_name": "号码脱敏", "status": "FAIL", "reason": "报告中存在未脱敏完整手机号"},
            ],
        },
        "attachment_audits": [
            {
                "file_id": "att_1",
                "logical_index": 1,
                "original_filename": "附件1-办理购机活动协议.pdf",
                "media_kind": "pdf",
                "page_count": 2,
                "att_type": "ATT-AGR",
                "proof_direction": "用于证明业务办理确认过程及用户确认",
                "evidence_status": "RECOGNIZED",
                "extracted_text": "用户于2026年4月12日签署购机活动协议，月费59元，手机号13812345678。",
                "aggregated_issues": [],
            },
            {
                "file_id": "att_2",
                "logical_index": 2,
                "original_filename": "附件2-5月话费账单.png",
                "media_kind": "image",
                "page_count": 1,
                "att_type": "ATT-BILL",
                "proof_direction": "用于证明用户账单周期与费用明细",
                "evidence_status": "RECOG_FAILED",
                "image_quality": {"passed": False, "width": 200, "height": 120},
                "extracted_text": "",
                "aggregated_issues": [
                    {"rule_id": "GEN-01", "status": "FAIL", "reason": "图片模糊无法辨认账单明细"}
                ],
            },
        ],
        "cross_consistency_audits": [],
        "cross_logic_audits": [
            {
                "rule_id": "TAR-DB-NAME",
                "check_point": "套餐办理历史资费公示存在性校验",
                "status": "PENDING_VERIFY",
                "detail": "省份 SD 尚未接入历史资费公示库快照（未接入数据）",
            }
        ],
        "tariff_verifications": [
            {
                "status": "CATALOG_UNAVAILABLE",
                "detail": "省份 SD 尚未接入历史资费公示库快照（未接入数据，保留待核）",
            }
        ],
        "liability_report": {
            "counts": {"liable": 1, "risk": 1, "observe": 0},
            "liable_list": [{"clause_code": "2-3-1", "clause_text": "未发送办理成功告知短信"}],
            "risk_list": [{"clause_code": "2-3-2", "current_gap": "缺少综合管理平台核验截图"}],
        },
    }


class TestReportDraftGenerator(unittest.TestCase):
    def test_determination_draft_enforces_all_redlines_and_100pct_traceability(self) -> None:
        bundle = generate_report_draft(_sample_case_result(), report_type=ReportDraftType.DETERMINATION.value)
        self.assertEqual(bundle.review_status, DraftReviewStatus.AI_DRAFT_PENDING_HUMAN_REVIEW.value)
        self.assertEqual(bundle.province_code, "SD")
        self.assertEqual(bundle.source_channel, "MIIT")
        # 红线#4 & /project-goals：100% 回溯原件
        self.assertTrue(bundle.validation.valid, bundle.validation.violations)
        self.assertEqual(bundle.validation.traceability_rate, 1.0)
        # 红线#5：输出正文彻底脱敏，不含原始 13812345678
        self.assertTrue(bundle.validation.privacy_passed)
        self.assertNotIn("13812345678", bundle.draft_markdown)
        self.assertIn("138****5678", bundle.draft_markdown)
        # 资费编码缺失检出
        self.assertTrue(bundle.validation.tariff_code_missing_detected)
        # 红线#2：四事分判 + 三态分写（未执行的退费严禁编造，必须落占位提示）
        self.assertEqual(bundle.four_way_separation.customer_acceptance_status, "REJECTED")
        self.assertIn("监管方", bundle.four_way_separation.appeal_validity_statement)
        self.assertEqual(bundle.three_stage_resolution.actual_execution, MISSING_UNVERIFIED_PLACEHOLDER)
        # 红线#3：缺项分态包含 UNCONNECTED_DATA、MISSING_IN_ARCHIVE、UNREADABLE
        cats = {m.category for m in bundle.missing_evidence_list}
        self.assertIn("UNCONNECTED_DATA", cats)
        self.assertIn("MISSING_IN_ARCHIVE", cats)
        self.assertIn("UNREADABLE", cats)
        # 2 个争议点逐点附证据位置
        self.assertEqual(len(bundle.dispute_points), 2)
        self.assertGreaterEqual(len(bundle.dispute_points[0].evidence_citations), 1)

    def test_transfer_draft_and_channel_80_blocked(self) -> None:
        tr = generate_report_draft(_sample_case_result(), report_type=ReportDraftType.TRANSFER.value)
        self.assertEqual(tr.report_type, "TRANSFER")
        self.assertIn("按事实时间线陈述", tr.draft_markdown)
        self.assertTrue(tr.validation.valid)

        # 原则#2：总部 80 渠道严禁套用工信部模板
        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            generate_report_draft(_sample_case_result(), report_type="DETERMINATION", source_channel="HQ80")

    def test_edit_diff_ratio_and_docx_export(self) -> None:
        orig = "一、用户申诉原文\n用户反映套餐变更争议。\n二、核查结论\n经核查见附件1。"
        minor_edit = "一、用户申诉原文\n用户反映套餐变更争议。\n二、核查结论\n经核查见附件1，已与用户沟通解释。"
        ratio = compute_edit_diff_ratio(orig, minor_edit)
        self.assertGreater(ratio, 0.0)
        self.assertLess(ratio, 0.25)

        docx_bytes = export_draft_to_docx_bytes("定责报告测试", minor_edit, "INTERNAL_APPROVED")
        # Word .docx 为合法 ZIP 文件（PK\x03\x04）
        self.assertTrue(docx_bytes.startswith(b"PK\x03\x04"))

    def test_fastapi_draft_lifecycle_edit_privacy_gate_approve_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            app = create_app(
                web_dir=None,
                db_path=td_path / "test.db",
                upload_root=td_path / "uploads",
                tariff_catalog_path=None,
            )

            async def _asgi_req(method: str, path: str, body_obj: dict | None = None) -> tuple[int, bytes]:
                raw_body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8") if body_obj is not None else b""
                headers = [(b"content-type", b"application/json"), (b"content-length", str(len(raw_body)).encode("utf-8"))]
                scope = {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": method,
                    "scheme": "http",
                    "path": path,
                    "raw_path": path.encode("utf-8"),
                    "query_string": b"",
                    "headers": headers,
                    "server": ("127.0.0.1", 8081),
                    "client": ("127.0.0.1", 12345),
                }
                sent = False
                done = asyncio.Event()

                async def receive():
                    nonlocal sent
                    if not sent:
                        sent = True
                        return {"type": "http.request", "body": raw_body, "more_body": False}
                    await done.wait()
                    return {"type": "http.disconnect"}

                status_code = 0
                chunks: list[bytes] = []

                async def send(msg):
                    nonlocal status_code
                    if msg["type"] == "http.response.start":
                        status_code = msg["status"]
                    elif msg["type"] == "http.response.body":
                        chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            done.set()

                await app(scope, receive, send)
                return status_code, b"".join(chunks)

            async def scenario() -> None:
                # 1) 先跑一键示例生成一份真实入库工单
                st_demo, b_demo = await _asgi_req("POST", "/api/v1/cases/demo-upload")
                self.assertEqual(st_demo, 200, b_demo.decode("utf-8", errors="replace"))
                cid = json.loads(b_demo.decode("utf-8"))["case_id"]

                # 2) 生成定责报告初稿
                st_gen, b_gen = await _asgi_req(
                    "POST",
                    f"/api/v1/cases/{cid}/drafts/generate",
                    {"report_type": "DETERMINATION", "source_channel": "MIIT"},
                )
                self.assertEqual(st_gen, 200, b_gen.decode("utf-8", errors="replace"))
                draft = json.loads(b_gen.decode("utf-8"))
                did = draft["draft_id"]
                self.assertEqual(draft["review_status"], "AI_DRAFT_PENDING_HUMAN_REVIEW")
                self.assertEqual(draft["validation"]["traceability_rate"], 1.0)

                # 3) 尝试保存含明文 11 位手机号的修改 -> 红线#5 脱敏门禁必须拦截 (400)
                st_bad, b_bad = await _asgi_req(
                    "PUT",
                    f"/api/v1/drafts/{did}",
                    {"edited_markdown": draft["draft_markdown"] + "\n补充联系号码：13987654321", "handler_name": "李工"},
                )
                self.assertEqual(st_bad, 400, b_bad.decode("utf-8", errors="replace"))

                # 4) 保存合规脱敏修改 -> 状态变为 HANDLER_EDITED 且计算修改量比例
                st_ok, b_ok = await _asgi_req(
                    "PUT",
                    f"/api/v1/drafts/{did}",
                    {"edited_markdown": draft["draft_markdown"] + "\n经办人补充核实：已复核原件139****4321。", "handler_name": "李工"},
                )
                self.assertEqual(st_ok, 200, b_ok.decode("utf-8", errors="replace"))
                edited = json.loads(b_ok.decode("utf-8"))
                self.assertEqual(edited["review_status"], "HANDLER_EDITED")
                self.assertGreater(edited["edit_diff_ratio"], 0.0)

                # 5) 内部人工审核确认 -> INTERNAL_APPROVED
                st_app, b_app = await _asgi_req(
                    "POST",
                    f"/api/v1/drafts/{did}/approve",
                    {"reviewer_name": "王组长", "review_note": "事实与原件核对无误，同意导出手工报送"},
                )
                self.assertEqual(st_app, 200, b_app.decode("utf-8", errors="replace"))
                approved = json.loads(b_app.decode("utf-8"))
                self.assertEqual(approved["review_status"], "INTERNAL_APPROVED")

                # 6) 导出 Word (.docx)
                st_exp, b_exp = await _asgi_req("GET", f"/api/v1/drafts/{did}/export.docx")
                self.assertEqual(st_exp, 200)
                self.assertTrue(b_exp.startswith(b"PK\x03\x04"))

            asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
