"""Stage 4: Non-generative Image Enhancement & Board Normalization.

Always preserves original raw frames alongside enhanced outputs.
Never uses generative AI to invent or alter mathematical symbols.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


@dataclass
class EnhancementConfig:
    denoise_strength: int = 5
    clahe_clip_limit: float = 2.2
    sharpen_amount: float = 0.45
    normalize_background: bool = True
    upscale_min_width: int = 1280


@dataclass
class EnhancementResult:
    enhanced_image: np.ndarray
    ocr_binary_image: np.ndarray
    glare_ratio: float
    enhanced_path: Optional[str] = None


def detect_glare_ratio(image: np.ndarray) -> float:
    """Measure fraction of saturated specular glare pixels in the board frame."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    glare_mask = (hsv[:, :, 2] > 246) & (hsv[:, :, 1] < 18)
    # Only count large concentrated glare patches, not normal white board backgrounds
    if float(np.mean(hsv[:, :, 2])) > 200:
        # On a whiteboard, glare appears as localized clipped patches near high gradient dropoffs
        return round(float(np.count_nonzero(hsv[:, :, 2] >= 254)) / float(image.shape[0] * image.shape[1]), 4)
    return round(float(np.count_nonzero(glare_mask)) / float(image.shape[0] * image.shape[1]), 4)


def enhance_board_image(
    image: np.ndarray,
    board_type: str = "whiteboard",
    output_path: Optional[Path] = None,
    config: Optional[EnhancementConfig] = None,
) -> EnhancementResult:
    """Apply deterministic contrast, illumination cleanup, denoising, and sharpening."""
    cfg = config or EnhancementConfig()
    work = image.copy()

    # Optional non-generative bicubic upscaling if source resolution is low
    h, w = work.shape[:2]
    if 0 < w < cfg.upscale_min_width:
        scale = min(2.0, cfg.upscale_min_width / float(w))
        work = cv2.resize(work, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)

    # Mild edge-preserving denoising
    work = cv2.bilateralFilter(work, d=5, sigmaColor=28, sigmaSpace=28)

    glare_ratio = detect_glare_ratio(work)

    # Color & contrast normalization via CLAHE on L channel
    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=cfg.clahe_clip_limit, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    norm_bgr = cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)

    if cfg.normalize_background and board_type == "whiteboard":
        gray = cv2.cvtColor(norm_bgr, cv2.COLOR_BGR2GRAY)
        bg = cv2.GaussianBlur(gray, (51, 51), 0)
        divided = cv2.divide(gray, np.maximum(bg, 1), scale=255)
        # Blend normalized luminance back to preserve ink colors cleanly
        norm_hsv = cv2.cvtColor(norm_bgr, cv2.COLOR_BGR2HSV)
        norm_hsv[:, :, 2] = cv2.addWeighted(norm_hsv[:, :, 2], 0.45, divided, 0.55, 0)
        norm_bgr = cv2.cvtColor(norm_hsv, cv2.COLOR_HSV2BGR)
    elif cfg.normalize_background and board_type == "blackboard":
        # Boost foreground chalk strokes without clipping dark background
        gray = cv2.cvtColor(norm_bgr, cv2.COLOR_BGR2GRAY)
        bg = cv2.GaussianBlur(gray, (51, 51), 0)
        chalk_boost = cv2.subtract(gray, cv2.multiply(bg, 0.65).astype(np.uint8))
        norm_bgr = cv2.addWeighted(norm_bgr, 0.72, cv2.cvtColor(chalk_boost, cv2.COLOR_GRAY2BGR), 0.35, 0)

    # Gentle deterministic unsharp mask
    gaussian = cv2.GaussianBlur(norm_bgr, (0, 0), sigmaX=1.2)
    sharpened = cv2.addWeighted(norm_bgr, 1.0 + cfg.sharpen_amount, gaussian, -cfg.sharpen_amount, 0)

    # Adaptive binary image for classical OCR pass
    gray_sharp = cv2.cvtColor(sharpened, cv2.COLOR_BGR2GRAY)
    if board_type in {"blackboard", "smart_board"} and float(np.mean(gray_sharp)) < 110:
        gray_sharp = cv2.bitwise_not(gray_sharp)
    ocr_bin = cv2.adaptiveThreshold(
        gray_sharp, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), sharpened)

    return EnhancementResult(
        enhanced_image=sharpened,
        ocr_binary_image=ocr_bin,
        glare_ratio=glare_ratio,
        enhanced_path=str(output_path) if output_path else None,
    )
