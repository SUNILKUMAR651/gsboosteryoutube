"""Stage 5: Teacher Occlusion Detection and Cross-Frame Recovery.

Detects foreground obstructions (e.g. teacher standing in front of board) and recovers
occluded regions from verified adjacent unobstructed frames without hallucinating missing text.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np


@dataclass
class OcclusionAnalysis:
    occlusion_ratio: float
    occlusion_mask: np.ndarray  # 255 where occluded, 0 where clear
    occluded_bboxes: List[List[float]]  # normalized [x, y, w, h]
    mask_path: Optional[str] = None


def detect_teacher_occlusion(
    current_bgr: np.ndarray,
    reference_bgr: Optional[np.ndarray] = None,
    board_type: str = "whiteboard",
    mask_output_path: Optional[Path] = None,
) -> OcclusionAnalysis:
    """
    Detect teacher/presenter occlusion using skin-tone segmentation, large foreground silhouettes,
    and temporal background deviation against an unobstructed reference frame.
    """
    h, w = current_bgr.shape[:2]
    hsv = cv2.cvtColor(current_bgr, cv2.COLOR_BGR2HSV)
    ycrcb = cv2.cvtColor(current_bgr, cv2.COLOR_BGR2YCrCb)

    # Skin region heuristic (YCrCb)
    skin_mask = cv2.inRange(ycrcb, np.array([0, 133, 77]), np.array([255, 173, 127]))

    # Large non-board solid foreground blobs (e.g. presenter clothing/torso)
    gray = cv2.cvtColor(current_bgr, cv2.COLOR_BGR2GRAY)
    if board_type == "whiteboard":
        # Very dark/colorful large regions that aren't thin writing strokes
        non_white = (gray < 145) | (hsv[:, :, 1] > 75)
        fg_candidate = (non_white.astype(np.uint8)) * 255
    else:
        # On dark boards, detect bright colorful clothing blobs (excluding thin white chalk strokes)
        fg_candidate = ((hsv[:, :, 1] > 70) & (hsv[:, :, 2] > 70)).astype(np.uint8) * 255

    # Remove thin writing strokes using morphological opening so pen/chalk strokes are NOT treated as occlusion
    morph_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(15, w // 45), max(15, h // 30)))
    solid_blobs = cv2.morphologyEx(fg_candidate, cv2.MORPH_OPEN, morph_k)

    combined = cv2.bitwise_or(solid_blobs, cv2.morphologyEx(skin_mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))

    if reference_bgr is not None and reference_bgr.shape[:2] == current_bgr.shape[:2]:
        diff = cv2.cvtColor(cv2.absdiff(current_bgr, reference_bgr), cv2.COLOR_BGR2GRAY)
        diff_blobs = cv2.morphologyEx((diff > 28).astype(np.uint8) * 255, cv2.MORPH_OPEN, morph_k)
        # Only count as occlusion if blob occupies substantial connected area
        combined = cv2.bitwise_or(combined, diff_blobs)

    contours, _ = cv2.findContours(combined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    final_mask = np.zeros((h, w), dtype=np.uint8)
    occluded_bboxes: List[List[float]] = []
    min_blob_area = float(w * h) * 0.025

    for cnt in contours:
        if cv2.contourArea(cnt) >= min_blob_area:
            cv2.drawContours(final_mask, [cnt], -1, 255, thickness=-1)
            x, y, bw, bh = cv2.boundingRect(cnt)
            occluded_bboxes.append([round(x / w, 4), round(y / h, 4), round(bw / w, 4), round(bh / h, 4)])

    occ_ratio = round(float(np.count_nonzero(final_mask)) / float(h * w + 1e-6), 4)
    if mask_output_path and occ_ratio > 0.01:
        mask_output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(mask_output_path), final_mask)

    return OcclusionAnalysis(
        occlusion_ratio=occ_ratio,
        occlusion_mask=final_mask,
        occluded_bboxes=occluded_bboxes,
        mask_path=str(mask_output_path) if (mask_output_path and occ_ratio > 0.01) else None,
    )


def recover_occluded_regions(
    current_bgr: np.ndarray,
    occlusion_mask: np.ndarray,
    neighbor_frames: List[Tuple[np.ndarray, np.ndarray, float]],  # [(bgr, occ_mask, timestamp)]
) -> Tuple[np.ndarray, bool, List[float]]:
    """
    Merge verified unobstructed patches from neighboring frames into occluded areas of current_bgr.
    Returns (recovered_bgr, was_recovered, source_timestamps_used).
    Never invents content if all neighbors are also occluded.
    """
    if np.count_nonzero(occlusion_mask) == 0 or not neighbor_frames:
        return current_bgr, False, []

    recovered = current_bgr.copy()
    remaining_mask = occlusion_mask.copy()
    used_timestamps: List[float] = []
    any_recovered = False

    for nbr_bgr, nbr_mask, nbr_ts in neighbor_frames:
        if nbr_bgr.shape[:2] != current_bgr.shape[:2]:
            continue
        # Pixels that are occluded in current frame AND clear in neighbor frame
        recoverable = (remaining_mask > 0) & (nbr_mask == 0)
        if np.count_nonzero(recoverable) > (current_bgr.shape[0] * current_bgr.shape[1] * 0.005):
            recovered[recoverable] = nbr_bgr[recoverable]
            remaining_mask[recoverable] = 0
            used_timestamps.append(nbr_ts)
            any_recovered = True
        if np.count_nonzero(remaining_mask) == 0:
            break

    return recovered, any_recovered, used_timestamps
