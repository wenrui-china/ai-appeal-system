"""本地零外部 API 依赖中英文 OCR 引擎封装（基于 RapidOCR / PP-OCRv4 ONNXRuntime）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

_OCR_ENGINE: Any = None
_OCR_INIT_ATTEMPTED: bool = False


@dataclass(frozen=True)
class LocalOCRResult:
    text: str
    line_count: int
    avg_confidence: float
    engine: str = "rapidocr-onnx"


def _get_ocr_engine() -> Any:
    global _OCR_ENGINE, _OCR_INIT_ATTEMPTED
    if _OCR_INIT_ATTEMPTED:
        return _OCR_ENGINE
    _OCR_INIT_ATTEMPTED = True
    try:
        from rapidocr import RapidOCR  # type: ignore

        _OCR_ENGINE = RapidOCR()
    except Exception:
        _OCR_ENGINE = None
    return _OCR_ENGINE


def run_local_ocr(image_path: str | Path) -> LocalOCRResult | None:
    """
    对本地图片执行离线中英文 OCR 文字识别（PP-OCRv4 ONNX）。
    - 自动识别宽条 CRM 表格、短信截图、账单、协议扫描页。
    - 环境未安装 rapidocr 或模型不可用时安全返回 None，不中断主流程。
    """
    engine = _get_ocr_engine()
    if engine is None:
        return None
    p = Path(image_path)
    if not p.exists():
        return None

    try:
        res = engine(str(p))
    except Exception:
        return None

    if res is None:
        return LocalOCRResult(text="", line_count=0, avg_confidence=0.0)

    # 兼容 RapidOCR v2/v3 返回对象（RapidOCROutput.txts / .scores）或旧版 (list, elapse)
    txts: list[str] = []
    scores: list[float] = []
    if hasattr(res, "txts") and res.txts:
        txts = [str(t).strip() for t in res.txts if str(t).strip()]
        raw_scores = getattr(res, "scores", None) or []
        scores = [float(s) for s in raw_scores if s is not None]
    elif isinstance(res, tuple) and res and isinstance(res[0], list):
        for item in res[0]:
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                t = str(item[1]).strip()
                if t:
                    txts.append(t)
                    try:
                        scores.append(float(item[2]))
                    except (TypeError, ValueError):
                        pass

    avg_conf = round(sum(scores) / len(scores), 4) if scores else 0.0
    return LocalOCRResult(
        text="\n".join(txts),
        line_count=len(txts),
        avg_confidence=avg_conf,
    )
