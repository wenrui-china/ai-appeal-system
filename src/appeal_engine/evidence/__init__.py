"""M1 多模态证据抽取、清晰度门禁、VLM 解析与 27 项质检模块。"""

from .image_quality import ImageQualityReport, assess_image_quality
from .pdf_renderer import ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY, RenderedPage, render_pdf_to_pngs
from .quality_gate import QualityCheckItem, QualityGateReport, evaluate_27_item_quality_gate
from .vlm_client import OpenAICompatibleVLMClient, VLMConfig, build_vlm_recognition_prompt, parse_vlm_json_to_artifact

__all__ = [
    "ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY",
    "ImageQualityReport",
    "OpenAICompatibleVLMClient",
    "QualityCheckItem",
    "QualityGateReport",
    "RenderedPage",
    "VLMConfig",
    "assess_image_quality",
    "build_vlm_recognition_prompt",
    "evaluate_27_item_quality_gate",
    "parse_vlm_json_to_artifact",
    "render_pdf_to_pngs",
]
