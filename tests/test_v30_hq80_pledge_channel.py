"""v3.0 总部 80 践诺 5 日独立闭环引擎与全生命周期 API 测试。"""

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
from appeal_engine.hq80 import (  # noqa: E402
    HQ80_UNVERIFIED_PLACEHOLDER,
    HQ80OriginType,
    HQ80SlaStatus,
    evaluate_and_draft_hq80,
)


class TestV30HQ80PledgeChannel(unittest.TestCase):
    def test_1_direct_escalation_5day_sla_and_miit_isolation(self) -> None:
        # 派单日 2027-01-01，当前 2027-01-07 -> 超期 1 天，且客户表示满意仍必须 5 日内反馈！
        rep = evaluate_and_draft_hq80(
            province_code="SD",
            origin_type=HQ80OriginType.DIRECT_ESCALATION.value,
            dispatch_date="2027-01-01",
            as_of_date="2027-01-07",
            customer_complaint="用户号码13812345678直接越级反映套餐资费扣费问题。",
            customer_satisfaction="SATISFIED",
            proposal_offered="提出退还多扣费方案",
            actual_execution="",
        )
        self.assertEqual(rep.source_channel, "HQ80")
        self.assertTrue(rep.must_feedback_regardless_of_satisfaction)
        self.assertTrue(rep.miit_rules_isolated)
        self.assertEqual(rep.deadline_date, "2027-01-06")
        self.assertEqual(rep.days_remaining, -1)
        self.assertEqual(rep.sla_status, HQ80SlaStatus.OVERDUE.value)
        # 红线#2：未执行的退费严禁脑补
        self.assertEqual(rep.actual_execution, HQ80_UNVERIFIED_PLACEHOLDER)
        self.assertIn("无论客户是否满意", rep.customer_acceptance)
        # 红线#5：输出脱敏
        self.assertTrue(rep.privacy_passed)
        self.assertNotIn("13812345678", rep.draft_markdown)
        self.assertIn("138****5678", rep.draft_markdown)
        # 绝不套用工信部六要素/无效举证
        self.assertNotIn("无效举证", rep.draft_markdown.replace("已完全隔离工信部六要素与无效举证流程", ""))

    def test_2_with_10086_history_flags_missing_prior_and_unfulfilled_promise(self) -> None:
        # 缺少前期 10086 记录 -> FAIL
        rep_miss = evaluate_and_draft_hq80(
            province_code="JX",
            origin_type=HQ80OriginType.WITH_10086_HISTORY.value,
            dispatch_date="2027-01-01",
            as_of_date="2027-01-03",
            customer_complaint="前期10086未解决导致越级。",
            prior_10086_record="",
        )
        self.assertEqual(rep_miss.sla_status, HQ80SlaStatus.ON_TRACK.value)
        self.assertTrue(any(c.check_id == "HQ80-10086-CONSIST" and c.status == "FAIL" for c in rep_miss.checks))

        # 含前期承诺未兑现线索 -> FAIL 提示披露
        rep_unful = evaluate_and_draft_hq80(
            province_code="GZ",
            origin_type=HQ80OriginType.WITH_10086_HISTORY.value,
            dispatch_date="2027-01-01",
            as_of_date="2027-01-05",
            customer_complaint="要求取消宽带附加包并退费。",
            prior_10086_record="前期工单承诺48小时处理但承诺未兑现且未回电。",
            evidence_summary="CRM及前期录音已复核",
            proposal_offered="退费并取消附加包",
            actual_execution="已退费到账并完成取消",
        )
        self.assertEqual(rep_unful.sla_status, HQ80SlaStatus.URGENT_DUE.value)
        self.assertTrue(any(c.check_id == "HQ80-10086-CONSIST" and c.status == "FAIL" for c in rep_unful.checks))
        self.assertTrue(any(c.check_id == "HQ80-THREE-STAGE" and c.status == "PASS" for c in rep_unful.checks))

    def test_3_fastapi_hq80_full_lifecycle_privacy_gate_approve_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            app = create_app(
                web_dir=None,
                db_path=td_path / "test.db",
                upload_root=td_path / "uploads",
                tariff_catalog_path=None,
            )

            async def _req(method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
                scope = {
                    "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                    "method": method, "scheme": "http", "path": path,
                    "raw_path": path.encode("utf-8"), "query_string": b"",
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("utf-8"))],
                    "server": ("127.0.0.1", 8081), "client": ("127.0.0.1", 12345),
                }
                sent = False
                done = asyncio.Event()

                async def receive():
                    nonlocal sent
                    if not sent:
                        sent = True
                        return {"type": "http.request", "body": raw, "more_body": False}
                    await done.wait()
                    return {"type": "http.disconnect"}

                status = 0
                chunks: list[bytes] = []

                async def send(msg):
                    nonlocal status
                    if msg["type"] == "http.response.start":
                        status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            done.set()

                await app(scope, receive, send)
                return status, b"".join(chunks)

            async def scenario() -> None:
                st_c, b_c = await _req(
                    "POST",
                    "/api/v1/hq80/tickets/evaluate-and-draft",
                    {
                        "province_code": "SD",
                        "origin_type": "DIRECT_ESCALATION",
                        "dispatch_date": "2027-01-01",
                        "as_of_date": "2027-01-03",
                        "customer_complaint": "直接越级反映宽带拆机退费问题。",
                        "customer_satisfaction": "SATISFIED",
                    },
                )
                self.assertEqual(st_c, 200, b_c.decode("utf-8", errors="replace"))
                t = json.loads(b_c.decode("utf-8"))
                tid = t["ticket_id"]

                # 列表可查
                st_l, b_l = await _req("GET", "/api/v1/hq80/tickets")
                self.assertEqual(st_l, 200)
                self.assertEqual(len(json.loads(b_l.decode("utf-8"))["tickets"]), 1)

                # 明文手机号修改被 RPT-10 拦截 (400)
                st_bad, _ = await _req(
                    "PUT",
                    f"/api/v1/hq80/tickets/{tid}",
                    {"edited_markdown": t["draft_markdown"] + "\n号码13911112222", "handler_name": "赵工"},
                )
                self.assertEqual(st_bad, 400)

                # 脱敏修改成功 -> HANDLER_EDITED
                st_ok, b_ok = await _req(
                    "PUT",
                    f"/api/v1/hq80/tickets/{tid}",
                    {"edited_markdown": t["draft_markdown"] + "\n补充核实：139****2222已于1月3日沟通。", "handler_name": "赵工"},
                )
                self.assertEqual(st_ok, 200)
                self.assertEqual(json.loads(b_ok.decode("utf-8"))["review_status"], "HANDLER_EDITED")

                # 内部人工审核 -> INTERNAL_APPROVED
                st_app, b_app = await _req(
                    "POST",
                    f"/api/v1/hq80/tickets/{tid}/approve",
                    {"reviewer_name": "李主任", "review_note": "同意导出手工反馈总部80"},
                )
                self.assertEqual(st_app, 200)
                self.assertEqual(json.loads(b_app.decode("utf-8"))["review_status"], "INTERNAL_APPROVED")

                # 导出 Word (.docx)
                st_exp, b_exp = await _req("GET", f"/api/v1/hq80/tickets/{tid}/export.docx")
                self.assertEqual(st_exp, 200)
                self.assertTrue(b_exp.startswith(b"PK\x03\x04"))

            asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
