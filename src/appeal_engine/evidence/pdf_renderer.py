"""PDF 250DPI 页图渲染与局部裁剪器（严格执行口径39：禁用 PDF 文本层样式提取）。"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

# 口径39 硬约束常量：全局禁止依赖 PDF 文本层字体/加粗属性判定排版强调
ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY: bool = False


@dataclass(frozen=True)
class RenderedPage:
    page_number: int
    image_path: Path
    width: int
    height: int
    dpi: int
    sha256: str


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def render_pdf_to_pngs(
    pdf_path: str | Path,
    output_dir: str | Path,
    dpi: int = 250,
    max_edge_px: int = 3000,
) -> list[RenderedPage]:
    """
    将 PDF 逐页渲染为高清 PNG 页图供 VLM 视觉模型观测（口径39）。
    优先级：PyMuPDF (fitz) -> pdftoppm (Poppler) -> 抛出明确环境依赖提示。
    """
    src = Path(pdf_path)
    out = Path(output_dir)
    if not src.exists():
        raise FileNotFoundError(f"PDF not found: {src}")
    out.mkdir(parents=True, exist_ok=True)

    # 通道 1: PyMuPDF (推荐生产方式，自动限幅防 OOM)
    try:
        import fitz  # type: ignore

        doc = fitz.open(src)
        pages: list[RenderedPage] = []
        zoom = dpi / 72.0
        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            scale = zoom
            max_dim = max(rect.width * scale, rect.height * scale)
            if max_dim > max_edge_px:
                scale = max_edge_px / max(rect.width, rect.height)
            mat = fitz.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img_path = out / f"{src.stem}_page_{idx:03d}.png"
            pix.save(str(img_path))
            pages.append(
                RenderedPage(
                    page_number=idx,
                    image_path=img_path,
                    width=pix.width,
                    height=pix.height,
                    dpi=dpi,
                    sha256=_file_sha256(img_path),
                )
            )
        doc.close()
        return pages
    except ImportError:
        pass

    # 通道 2: Poppler pdftoppm CLI 兜底
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = out / f"{src.stem}_page"
        subprocess.run(
            [pdftoppm, "-png", "-r", str(dpi), str(src), str(prefix)],
            check=True,
            capture_output=True,
        )
        from .image_quality import read_image_dimensions

        rendered: list[RenderedPage] = []
        for idx, img_path in enumerate(sorted(out.glob(f"{src.stem}_page-*.png")), start=1):
            w, h = read_image_dimensions(img_path)
            rendered.append(
                RenderedPage(
                    page_number=idx,
                    image_path=img_path,
                    width=w,
                    height=h,
                    dpi=dpi,
                    sha256=_file_sha256(img_path),
                )
            )
        return rendered

    raise RuntimeError(
        "PDF 渲染需要 PyMuPDF (`pip install pymupdf`) 或系统 `pdftoppm` 工具（口径39禁止退化为 PDF 文本层解析）。"
    )


def crop_page_tile(
    image_path: str | Path,
    bbox_norm: tuple[float, float, float, float],
    output_path: str | Path,
    pad_ratio: float = 0.04,
) -> Path:
    """
    M3 -> M1 定向复核高分辨率局部区域裁剪器。
    bbox_norm: (x1, y1, x2, y2) 归一化 0~1 坐标。
    """
    try:
        from PIL import Image  # type: ignore
    except ImportError as exc:
        raise RuntimeError("局部裁剪需要 Pillow (`pip install pillow`)。") from exc

    img = Image.open(image_path)
    w, h = img.size
    x1, y1, x2, y2 = bbox_norm
    px1 = max(0, int((x1 - pad_ratio) * w))
    py1 = max(0, int((y1 - pad_ratio) * h))
    px2 = min(w, int((x2 + pad_ratio) * w))
    py2 = min(h, int((y2 + pad_ratio) * h))
    cropped = img.crop((px1, py1, px2, py2))
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    cropped.save(out)
    return out
