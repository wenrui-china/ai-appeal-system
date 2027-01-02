"""三项基础技能（/design-principles、/project-goals、/empirical-research）工程落地护栏回归测试。"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from appeal_engine.audit_checks import (  # noqa: E402
    UNMASKED_PHONE_RE,
    check_rpt_10_phone_masking,
    mask_sensitive_text,
)
from appeal_engine.eval.runner import run_golden_set_eval  # noqa: E402
from appeal_engine.evidence.vlm_client import OpenAICompatibleVLMClient, VLMConfig  # noqa: E402
from appeal_engine.models import EvidenceLocator  # noqa: E402
from appeal_engine.rule_loader import (  # noqa: E402
    ProvinceChannelRuleNotConfiguredError,
    load_rule_package,
    resolve_province_rule_package,
)
from appeal_engine.storage import WorkbenchStorage  # noqa: E402


class TestGovernanceGuardrails(unittest.TestCase):
    def test_redline_4_evidence_locator_rejects_low_confidence_asr(self) -> None:
        clear_loc = EvidenceLocator(
            file_id="att_rec_1",
            logical_index=5,
            audio_start_ms=12000,
            audio_end_ms=18500,
            speaker_role="CUSTOMER",
            asr_confidence=0.92,
            quote="我当时明确说不需要办这个活动",
        )
        unclear_loc = EvidenceLocator(
            file_id="att_rec_1",
            logical_index=5,
            audio_start_ms=25000,
            audio_end_ms=28000,
            speaker_role="AGENT",
            asr_confidence=0.52,
            quote="（含糊）同意了吧",
        )
        self.assertTrue(clear_loc.is_verified_verbatim)
        self.assertFalse(unclear_loc.is_verified_verbatim)

    def test_redline_5_privacy_detection_covers_phone_and_id_card_and_presets_clean(self) -> None:
        # 合法校验码的测试用虚拟 18 位身份证号（GB 11643-1999: 11010519491231002X）
        sample_id = "11010519491231002X"
        res_id = check_rpt_10_phone_masking(f"经核查，用户证件号为 {sample_id}，已受理。")
        self.assertEqual(res_id.result, "FAIL")
        self.assertIn("身份证号", res_id.summary)

        # 随机 18 位工单流水号（非合法身份证校验码）不应误报
        res_order = check_rpt_10_phone_masking("工单号 202607270201043911 处理完毕。")
        self.assertEqual(res_order.result, "PASS")

        masked = mask_sensitive_text(f"手机 13812345678 证件 {sample_id}")
        self.assertIn("138****5678", masked)
        self.assertIn("110105********002X", masked)

        # 确认公开仓库的 showcase_presets.py 中无任何未脱敏 11 位手机号
        presets_src = (ROOT / "src/appeal_engine/intake/showcase_presets.py").read_text(encoding="utf-8")
        self.assertEqual(UNMASKED_PHONE_RE.findall(presets_src), [])

    def test_redline_6_storage_strictly_isolates_demo_presets_from_real_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            storage = WorkbenchStorage(Path(td) / "wb.db", Path(td) / "uploads")
            storage.save_case_result(
                case_id="REAL-001",
                title="真实工单",
                province_code="SD",
                audit_mode="MIIT_EXTERNAL",
                business_handle_date="2026-03-01",
                appeal_submitted_date="2026-04-01",
                report_filename="real.docx",
                rule_package_version="v3.0.0-sd",
                result_payload={
                    "is_showcase_restored": False,
                    "source_channel": "MIIT",
                    "attachment_audits": [{"overall_status": "COMPLIANT"}],
                    "liability_report": {"counts": {"liable": 1, "risk": 0}},
                },
            )
            storage.save_case_result(
                case_id="部-2026080402010644",
                title="演示复原工单",
                province_code="SD",
                audit_mode="MIIT_EXTERNAL",
                business_handle_date="2025-03-15",
                appeal_submitted_date="2026-08-04",
                report_filename="demo.docx",
                rule_package_version="v3.0.0-sd",
                result_payload={
                    "is_showcase_restored": True,
                    "source_channel": "MIIT",
                    "attachment_audits": [{"overall_status": "COMPLIANT"}] * 9,
                    "liability_report": {"counts": {"liable": 3, "risk": 1}},
                },
            )

            real_only = storage.list_cases(include_demo=False)
            self.assertEqual([c["case_id"] for c in real_only], ["REAL-001"])

            metrics = storage.get_real_case_metrics_summary(province_code="SD", source_channel="MIIT")
            self.assertEqual(metrics["real_case_count"], 1)
            self.assertEqual(metrics["liable_case_count"], 1)
            self.assertEqual(metrics["total_attachments"], 1)
            self.assertEqual(metrics["excluded_demo_preset_count"], 1)

    def test_principle_2_province_and_channel_rule_isolation(self) -> None:
        sd_pkg = resolve_province_rule_package(ROOT / "rules", "SD", "MIIT")
        jx_pkg = resolve_province_rule_package(ROOT / "rules", "JX", "MIIT")
        gz_pkg = resolve_province_rule_package(ROOT / "rules", "GZ", "MIIT")
        self.assertTrue(sd_pkg.exists() and jx_pkg.exists() and gz_pkg.exists())
        self.assertNotEqual(sd_pkg, jx_pkg)

        # 未配置省份 BJ 与非工信部渠道 HQ80/10086 仍必须硬拦截，严禁跨省/跨渠道静默套用
        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            resolve_province_rule_package(ROOT / "rules", "BJ", "MIIT")
        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            resolve_province_rule_package(ROOT / "rules", "SD", "HQ80")
        with self.assertRaises(ProvinceChannelRuleNotConfiguredError):
            resolve_province_rule_package(ROOT / "rules", "JX", "10086")

    def test_project_goals_vlm_client_retries_503_and_tracks_latency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = Path(td) / "sample.png"
            img_path.write_bytes(b"\x89PNG\r\n\x1a\nfake")

            client = OpenAICompatibleVLMClient(
                VLMConfig(
                    base_url="http://127.0.0.1:19999/v1",
                    max_concurrency=2,
                    max_retries=2,
                    retry_backoff_seconds=0.0,
                )
            )

            attempts = {"n": 0}

            class _FakeResp:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def read(self) -> bytes:
                    return json.dumps(
                        {
                            "choices": [
                                {
                                    "message": {
                                        "content": json.dumps(
                                            {
                                                "status": "RECOGNIZED",
                                                "content_types": ["ATT-SMS-OK"],
                                                "full_verbatim_text": "办理成功",
                                                "typography": "NOT_APPLICABLE",
                                                "signature_state": "NOT_APPLICABLE",
                                                "extracted_elements": {},
                                            }
                                        )
                                    }
                                }
                            ]
                        }
                    ).encode("utf-8")

            def _fake_urlopen(req, timeout=60):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise urllib.error.HTTPError(
                        req.full_url, 503, "Service Unavailable", hdrs=None, fp=io.BytesIO(b"busy")
                    )
                return _FakeResp()

            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                art = client.recognize_image(img_path, "att_1", 1, "附件1-告知短信.png")

            self.assertEqual(attempts["n"], 2)
            self.assertIn("vlm_latency_ms", art.extracted_elements)

    def test_project_goals_honest_eval_reports_exact_vs_partial_and_overtriggers(self) -> None:
        pkg = load_rule_package(
            ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json"
        )
        summary = run_golden_set_eval(pkg, ROOT / "eval/golden_set_sd_v1.json")
        self.assertEqual(summary.province_code, "SD")
        self.assertEqual(summary.source_channel, "MIIT")
        self.assertTrue(summary.eval_date)
        self.assertEqual(summary.real_liable_cases_count, 11)
        self.assertEqual(summary.real_non_liable_cases_count, 0)
        # 通道 0 边界收敛后：11 案山东原型达到 11/11 (100%) 案级完全一致、0 额外多报
        self.assertEqual(summary.real_exact_match_count, 11)
        self.assertEqual(summary.real_partial_match_count, 11)
        self.assertEqual(summary.real_extra_overtrigger_count, 0)
        self.assertEqual(summary.real_strict_clause_precision, 1.0)
        # 仅剩极简合成夹具（artifacts=[]）存在少量多报（从 27 条降至 9 条）
        self.assertLessEqual(summary.extra_overtrigger_count, 10)


if __name__ == "__main__":
    unittest.main()
