"""v2.4 前置无效举证复核（四类无效证明 + 六要素明显不一致）与多省规则动态路由测试。"""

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
from appeal_engine.precheck import (  # noqa: E402
    InvalidAppealClaimType,
    InvalidPrecheckAdvisory,
    review_invalid_appeal_precheck,
)
from appeal_engine.rule_loader import (  # noqa: E402
    MultiProvinceRuleRegistry,
    ProvinceChannelRuleNotConfiguredError,
)


def _mock_case(
    full_text: str = "",
    att_names: list[str] | None = None,
    handle_date: str = "2026-03-25",
) -> dict:
    atts = [
        {
            "logical_index": i + 1,
            "original_filename": nm,
            "att_type": "ATT-CRM" if "客户状态" in nm else "ATT-CON",
            "evidence_status": "RECOGNIZED",
            "extracted_text": f"{nm} 涉诉号码 138****5678 59元畅享套餐",
        }
        for i, nm in enumerate(att_names or ["附件1-近1月反映问题记录截图.png"])
    ]
    return {
        "case_id": "SD-PRECHK-001",
        "province_code": "SD",
        "source_channel": "MIIT",
        "business_handle_date": handle_date,
        "report_audit": {"full_text": full_text or "涉诉号码138****5678，近1月反映问题记录0条记录，涉59元畅享套餐。"},
        "attachment_audits": atts,
    }


class TestV24PrecheckAndMultiProvince(unittest.TestCase):
    def test_multi_province_registry_isolates_sd_jx_gz_and_blocks_unknown(self) -> None:
        reg = MultiProvinceRuleRegistry(ROOT / "rules")
        provs = {p["province_code"]: p for p in reg.list_configured_provinces()}
        self.assertEqual(set(provs.keys()), {"GZ", "JX", "SD"})
        # 江西启用 12 条南昌定制规则（200/200），山东与贵州关闭（188/200）
        self.assertEqual(provs["JX"]["audit_rules_enabled"], 200)
        self.assertTrue(provs["JX"]["policy_switches"]["enable_nanchang_custom_audit_rules"])
        self.assertEqual(provs["SD"]["audit_rules_enabled"], 188)
        self.assertFalse(provs["SD"]["policy_switches"]["enable_nanchang_custom_audit_rules"])
        self.assertEqual(provs["GZ"]["audit_rules_enabled"], 188)
        self.assertFalse(provs["GZ"]["policy_switches"]["policy_04_sms_require_contract_and_penalty_inferred"])

        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            reg.get_package("ZJ", "MIIT")
        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            reg.get_package("SD", "HQ80")

    def test_redline_2_rejects_customer_acceptance_as_invalid_appeal(self) -> None:
        rep = review_invalid_appeal_precheck(
            case_result=_mock_case(),
            claim_type=InvalidAppealClaimType.INVALID_NO_PRIOR_COMPLAINT.value,
            six_elements={
                "phone_number": "138****5678",
                "complaint_date": "2026-04-10",
                "business_involved": "59元畅享套餐",
                "claim_reason_note": "客户已认可我方退费方案并表示满意，故提请认定申诉无效",
            },
        )
        self.assertEqual(
            rep.advisory,
            InvalidPrecheckAdvisory.SUGGEST_REJECT_INVALID_CLAIM_USE_NORMAL_REPORT.value,
        )
        self.assertTrue(any(c.check_id == "REDLINE-02-ACCEPT" and c.status == "FAIL" for c in rep.checks))

    def test_six_elements_catches_phone_date_and_business_inconsistencies(self) -> None:
        rep = review_invalid_appeal_precheck(
            case_result=_mock_case(handle_date="2026-05-01"),
            claim_type=InvalidAppealClaimType.INVALID_NO_PRIOR_COMPLAINT.value,
            six_elements={
                "phone_number": "139****9999",     # 跨案错号
                "complaint_date": "2026-04-01",    # 早于办理日 2026-05-01
                "business_involved": "国际漫游包",  # 卷内未提及
            },
        )
        self.assertEqual(rep.inconsistency_count, 3)
        self.assertEqual(rep.advisory, InvalidPrecheckAdvisory.SUGGEST_SUPPLEMENT_PROOF.value)
        ids = {c.check_id for c in rep.checks if c.status == "FAIL"}
        self.assertTrue({"SIX-PHONE-MATCH", "SIX-DATE-ORDER", "SIX-BIZ-MATCH"}.issubset(ids))

    def test_valid_invalid_proof_pass_and_channel_80_blocked(self) -> None:
        rep = review_invalid_appeal_precheck(
            case_result=_mock_case(),
            claim_type=InvalidAppealClaimType.INVALID_NO_PRIOR_COMPLAINT.value,
            six_elements={
                "phone_number": "138****5678",
                "complaint_date": "2026-04-10",
                "business_involved": "59元畅享套餐",
                "claim_reason_note": "近1月全渠道查无先行投诉记录",
            },
        )
        self.assertEqual(rep.advisory, InvalidPrecheckAdvisory.SUGGEST_SUBMIT_INVALID_PROOF.value)
        self.assertEqual(rep.inconsistency_count, 0)
        self.assertIn("监管方", rep.regulatory_boundary_notice)
        # 十五日起算口径须留给专家确认
        self.assertTrue(any("十五日" in n for n in rep.expert_escalation_notes))

        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            review_invalid_appeal_precheck(
                case_result=_mock_case(),
                claim_type=InvalidAppealClaimType.INVALID_NO_PRIOR_COMPLAINT.value,
                source_channel="HQ80",
            )

    def test_fastapi_provinces_and_precheck_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            app = create_app(
                web_dir=None,
                db_path=td_path / "test.db",
                upload_root=td_path / "uploads",
                tariff_catalog_path=None,
            )

            async def _req(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
                scope = {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": method,
                    "scheme": "http",
                    "path": path,
                    "raw_path": path.encode("utf-8"),
                    "query_string": b"",
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("utf-8"))],
                    "server": ("127.0.0.1", 8081),
                    "client": ("127.0.0.1", 12345),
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
                return status, json.loads(b"".join(chunks).decode("utf-8"))

            async def scenario() -> None:
                st_p, data_p = await _req("GET", "/api/v1/provinces")
                self.assertEqual(st_p, 200)
                self.assertEqual({p["province_code"] for p in data_p["provinces"]}, {"SD", "JX", "GZ"})

                st_t, data_t = await _req("GET", "/api/v1/precheck/invalid-types")
                self.assertEqual(st_t, 200)
                self.assertEqual(len(data_t["types"]), 4)

                st_d, data_d = await _req("POST", "/api/v1/cases/demo-upload")
                self.assertEqual(st_d, 200)
                cid = data_d["case_id"]

                # 正常复核（江西规则包）
                st_ok, data_ok = await _req(
                    "POST",
                    f"/api/v1/cases/{cid}/precheck/invalid-appeal",
                    {
                        "claim_type": "INVALID_DUPLICATE_OR_SETTLED",
                        "province_code": "JX",
                        "source_channel": "MIIT",
                        "six_elements": {
                            "phone_number": "138****5678",
                            "complaint_date": "2026-05-06",
                            "business_involved": "59元",
                        },
                    },
                )
                self.assertEqual(st_ok, 200, data_ok)
                self.assertEqual(data_ok["province_code"], "JX")

                # 总部 80 渠道调用工信部前置复核 -> 硬拦截 400
                st_80, _ = await _req(
                    "POST",
                    f"/api/v1/cases/{cid}/precheck/invalid-appeal",
                    {
                        "claim_type": "INVALID_NO_PRIOR_COMPLAINT",
                        "province_code": "SD",
                        "source_channel": "HQ80",
                    },
                )
                self.assertEqual(st_80, 400)

            asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
