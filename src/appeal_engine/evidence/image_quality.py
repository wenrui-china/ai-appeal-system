"""GEN-01 图片分辨率与 Laplacian 清晰度前置门禁（防模糊图误判为举证不能）。"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ImageQualityReport:
    passed: bool
    width: int
    height: int
    laplacian_variance: float | None
    blur_warning: bool
    resolution_warning: bool
    reason: str


def read_image_dimensions(path: str | Path) -> tuple[int, int]:
    """零依赖读取 PNG / JPEG / BMP 图像宽高（用于轻量分辨率门禁）。"""
    p = Path(path)
    data = p.read_bytes()
    # PNG: signature (8) + IHDR len (4) + 'IHDR' (4) + width (4) + height (4)
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    # BMP
    if len(data) >= 26 and data[:2] == b"BM":
        w, h = struct.unpack("<ii", data[18:26])
        return abs(int(w)), abs(int(h))
    # JPEG: parse SOF0/SOF2 markers
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            i += 2
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                return int(w), int(h)
            if i + 2 > len(data):
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if seg_len < 2:
                break
            i += seg_len
    return 0, 0


def compute_laplacian_variance_from_grid(gray_grid: list[list[float]]) -> float:
    """
    纯 Python 计算二维灰度矩阵的离散 4-邻域拉普拉斯方差（核心清晰度指标）：
      L(x, y) = g(x-1,y) + g(x+1,y) + g(x,y-1) + g(x,y+1) - 4*g(x,y)
    方差越低表示图像边缘越平缓/越模糊。
    """
    rows = len(gray_grid)
    if rows < 3 or len(gray_grid[0]) < 3:
        return 0.0
    cols = len(gray_grid[0])
    vals: list[float] = []
    for r in range(1, rows - 1):
        prev_row = gray_grid[r - 1]
        cur_row = gray_grid[r]
        next_row = gray_grid[r + 1]
        for c in range(1, cols - 1):
            lap = prev_row[c] + next_row[c] + cur_row[c - 1] + cur_row[c + 1] - 4.0 * cur_row[c]
            vals.append(lap)
    if not vals:
        return 0.0
    mean = sum(vals) / len(vals)
    return sum((v - mean) ** 2 for v in vals) / len(vals)


def _try_compute_file_laplacian(path: Path) -> float | None:
    try:
        from PIL import Image  # type: ignore

        img = Image.open(path).convert("L")
        # 降采样至宽 <= 512 加速计算并保持跨尺寸可比性
        if img.width > 512:
            ratio = 512.0 / img.width
            img = img.resize((512, max(3, int(img.height * ratio))))
        pixels = list(img.getdata())
        w, h = img.size
        grid = [pixels[r * w : (r + 1) * w] for r in range(h)]
        return round(compute_laplacian_variance_from_grid(grid), 2)
    except ImportError:
        return None


def assess_image_quality(
    image_path: str | Path,
    min_width: int = 400,
    min_height: int = 300,
    blur_threshold: float = 80.0,
    gray_grid_override: list[list[float]] | None = None,
) -> ImageQualityReport:
    """
    执行 GEN-01 图片清晰度与分辨率预检。
    若清晰度不达标，标记 blur_warning=True，供口径40/41 将识别失败收口为「风险待核」而非「举证不能」。
    """
    p = Path(image_path)
    w, h = read_image_dimensions(p) if p.exists() else (0, 0)
    # 兼容宽屏 CRM 横条截图（如 1669x292）与竖屏长短信截图（如 360x1200）：
    # 只要总像素达到 min_width*min_height 且长边 >= min_width、短边 >= 120px，不误判低分辨率
    min_pixels = min_width * min_height
    min_short_edge = min(120, min_height)
    if w > 0 and h > 0:
        is_valid_strip = max(w, h) >= min_width and min(w, h) >= min_short_edge and (w * h) >= min_pixels
        res_warn = (w < min_width or h < min_height) and not is_valid_strip
    else:
        res_warn = gray_grid_override is None

    lap_var: float | None
    if gray_grid_override is not None:
        lap_var = round(compute_laplacian_variance_from_grid(gray_grid_override), 2)
        if w == 0 and h == 0:
            h = len(gray_grid_override)
            w = len(gray_grid_override[0]) if h else 0
            res_warn = w < min_width or h < min_height
    elif p.exists():
        lap_var = _try_compute_file_laplacian(p)
    else:
        lap_var = None

    blur_warn = lap_var is not None and lap_var < blur_threshold
    passed = (not res_warn) and (not blur_warn)

    reasons: list[str] = []
    if res_warn:
        reasons.append(f"分辨率过低 ({w}x{h} < {min_width}x{min_height})")
    if blur_warn:
        reasons.append(f"拉普拉斯清晰度方差过低 ({lap_var} < {blur_threshold})")
    reason = "；".join(reasons) if reasons else f"清晰度与分辨率达标 ({w}x{h}, laplacian={lap_var})"

    return ImageQualityReport(
        passed=passed,
        width=w,
        height=h,
        laplacian_variance=lap_var,
        blur_warning=blur_warn,
        resolution_warning=res_warn,
        reason=reason,
    )
