import struct
import tempfile
import unittest
from pathlib import Path

from appeal_engine.evidence.image_quality import assess_image_quality, compute_laplacian_variance_from_grid
from appeal_engine.evidence.pdf_renderer import ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY
from appeal_engine.evidence.quality_gate import evaluate_27_item_quality_gate
from appeal_engine.evidence.vlm_client import build_vlm_recognition_prompt, parse_vlm_json_to_artifact
from appeal_engine.models import EvidenceStatus, SignatureState, TargetedReinspectionDirective, TypographyConclusion


def _make_minimal_png(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


class TestEvidencePipeline(unittest.TestCase):
    def test_policy_39_pdf_text_layer_hard_disabled(self) -> None:
        self.assertFalse(ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY)

    def test_gen_01_laplacian_blur_and_resolution_gate(self) -> None:
        # 均匀纯色图 -> 拉普拉斯方差=0 (极度模糊)
        flat_grid = [[128.0 for _ in range(10)] for _ in range(10)]
        self.assertEqual(compute_laplacian_variance_from_grid(flat_grid), 0.0)

        # 高对比度棋盘格 -> 高方差 (清晰)
        sharp_grid = [[255.0 if (r + c) % 2 == 0 else 0.0 for c in range(10)] for r in range(10)]
        self.assertGreater(compute_laplacian_variance_from_grid(sharp_grid), 1000.0)

        with tempfile.TemporaryDirectory() as td:
            lo_res = Path(td) / "lo.png"
            hi_res = Path(td) / "hi.png"
            lo_res.write_bytes(_make_minimal_png(200, 150))
            hi_res.write_bytes(_make_minimal_png(1200, 900))

            rep_lo = assess_image_quality(lo_res, gray_grid_override=flat_grid)
            self.assertFalse(rep_lo.passed)
            self.assertTrue(rep_lo.resolution_warning)
            self.assertTrue(rep_lo.blur_warning)

            rep_hi = assess_image_quality(hi_res, gray_grid_override=sharp_grid)
            self.assertTrue(rep_hi.passed)

            # 真实宽屏 CRM 横条截图（1669x292，总像素 487k、高清晰度）不应被误判低分辨率
            wide_crm = Path(td) / "wide_crm.png"
            wide_crm.write_bytes(_make_minimal_png(1669, 292))
            rep_wide = assess_image_quality(wide_crm, gray_grid_override=sharp_grid)
            self.assertTrue(rep_wide.passed, rep_wide.reason)

    def test_vlm_parser_and_27_item_quality_gate(self) -> None:
        directive = TargetedReinspectionDirective("4-4-9", "art_3", ["finance_desk_sign"], "查专席标识牌", 1)
        prompt = build_vlm_recognition_prompt("金融专席照片", reinspection=directive)
        self.assertIn("定向复核指令 Loop 1", prompt)
        self.assertIn("图中未见XX", prompt)

        raw_vlm = {
            "status": "RECOGNIZED",
            "content_types": ["ATT-AGR", "ATT-FIN-SCENE"],
            "typography": "PROMINENT",
            "signature_state": "masked",
            "full_verbatim_text": "协议条款含违约责任，方案号1?3800",
            "uncertain_digits": [{"raw": "1?3800", "candidates": ["103800", "183800"]}],
            "claimed_vs_visible": [{"claimed": "金融专席", "visible": "图中未见金融业务专席标识"}],
            "extracted_elements": {"phone_number": "138****5678", "business_name": "5G畅享"},
        }
        art = parse_vlm_json_to_artifact(raw_vlm, "art_1", 1, "协议及专席照", "Qwen2.5-VL-72B")
        self.assertEqual(art.status, EvidenceStatus.RECOGNIZED)
        self.assertEqual(art.typography, TypographyConclusion.PROMINENT)
        self.assertEqual(art.signature_state, SignatureState.MASKED)
        self.assertIn("signature_audit_warning", art.extracted_elements)

        gate = evaluate_27_item_quality_gate("CASE-Q27", [1], [art])
        self.assertEqual(len(gate.items), 27)
        self.assertTrue(gate.ready_for_liability_audit)
        self.assertGreaterEqual(gate.score_pct, 95.0)


if __name__ == "__main__":
    unittest.main()
