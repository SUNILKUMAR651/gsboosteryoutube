"""Stage 6: Nine-Factor Frame Quality Scoring."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class FrameQualityScores:
    sharpness_score: float
    blur_score: float
    visibility_score: float
    occlusion_ratio: float
    text_readability: float
    contrast_score: float
    glare_score: float
    resolution_score: float
    completeness_score: float
    overall_quality_score: float


def score_frame_quality(
    image: np.ndarray,
    board_confidence: float,
    occlusion_ratio: float,
    glare_ratio: float,
) -> FrameQualityScores:
    """Compute a normalized [0, 1] quality profile across 9 visual lecture metrics."""
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # 1. Sharpness (Laplacian variance scaled smoothly)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness_score = min(1.0, lap_var / 320.0)

    # 2. Motion blur estimate (Sobel gradient energy)
    gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    grad_mag = np.sqrt(gx * gx + gy * gy)
    high_grad_ratio = float(np.count_nonzero(grad_mag > 45.0)) / float(gray.size + 1e-6)
    blur_score = min(1.0, (sharpness_score * 0.65) + min(1.0, high_grad_ratio * 12.0) * 0.35)

    # 3. Board visibility
    visibility_score = max(0.0, min(1.0, board_confidence * (1.0 - occlusion_ratio)))

    # 4. Contrast score (RMS contrast)
    rms_contrast = float(np.std(gray)) / 64.0
    contrast_score = max(0.0, min(1.0, rms_contrast))

    # 5. Text readability (adaptive foreground stroke sharpness)
    edges = cv2.Canny(gray, 65, 165)
    edge_density = float(np.count_nonzero(edges)) / float(edges.size + 1e-6)
    readability_score = max(0.0, min(1.0, sharpness_score * 0.55 + contrast_score * 0.25 + min(1.0, edge_density * 14.0) * 0.2))

    # 6. Glare penalty
    glare_score = max(0.0, 1.0 - min(1.0, glare_ratio * 8.0))

    # 7. Resolution score (720p+ = 1.0)
    resolution_score = min(1.0, float(w * h) / float(1280 * 720))

    # 8. Completeness (higher when meaningful stroke density is visible and unobstructed)
    completeness_score = max(0.0, min(1.0, min(1.0, edge_density * 18.0) * (1.0 - occlusion_ratio)))

    overall = (
        sharpness_score * 0.22
        + blur_score * 0.14
        + visibility_score * 0.20
        + readability_score * 0.18
        + contrast_score * 0.08
        + glare_score * 0.06
        + resolution_score * 0.06
        + completeness_score * 0.06
    )

    return FrameQualityScores(
        sharpness_score=round(sharpness_score, 4),
        blur_score=round(blur_score, 4),
        visibility_score=round(visibility_score, 4),
        occlusion_ratio=round(occlusion_ratio, 4),
        text_readability=round(readability_score, 4),
        contrast_score=round(contrast_score, 4),
        glare_score=round(glare_score, 4),
        resolution_score=round(resolution_score, 4),
        completeness_score=round(completeness_score, 4),
        overall_quality_score=round(overall, 4),
    )
