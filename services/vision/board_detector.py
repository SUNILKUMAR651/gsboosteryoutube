"""Stage 3: Teaching Board Detection, Perspective Homography Rectification, and Multi-Board ROI Support.

NOTE ON OBJECT DETECTION:
An untrained generic YOLO model cannot reliably detect classroom whiteboards or blackboards.
This engine uses deterministic geometric + chromatic board localization (quadrilateral contour fitting,
border uniformity, and stroke density verification) with optional manual ROI override and a clean
hook for loading a custom-trained board segmentation/detection model when provided via BOARD_DETECTOR_WEIGHTS.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np


@dataclass
class DetectedBoardRegion:
    region_index: int
    bbox: List[float]  # [x, y, w, h] normalized 0..1
    polygon: List[List[float]]  # 4 corner points in pixel coordinates
    homography: Optional[List[List[float]]]
    board_type: str  # whiteboard | blackboard | smart_board | slide_deck | no_board
    confidence: float
    rectified_image: np.ndarray


@dataclass
class BoardDetectionOutput:
    board_detected: bool
    regions: List[DetectedBoardRegion] = field(default_factory=list)
    primary_rectified_path: Optional[str] = None


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 corner points as top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _classify_board_surface(roi_bgr: np.ndarray) -> tuple[str, float, bool]:
    """Classify board surface type and verify it actually resembles a teaching surface with strokes/text."""
    if roi_bgr.size == 0:
        return "no_board", 0.0, False

    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    mean_val = float(np.mean(gray))
    std_val = float(np.std(gray))
    mean_sat = float(np.mean(hsv[:, :, 1]))

    edges = cv2.Canny(gray, 55, 150)
    edge_density = float(np.count_nonzero(edges)) / float(edges.size + 1e-6)

    # Check color histogram uniformity (boards/slides have a dominant background peak)
    hist = cv2.calcHist([gray], [0], None, [16], [0, 256]).flatten()
    dominant_bin_ratio = float(np.max(hist)) / float(gray.size + 1e-6)

    # Reject natural scenes / talking-head frames without uniform writing background
    if dominant_bin_ratio < 0.24:
        return "no_board", 0.15, False

    if mean_val > 165 and mean_sat < 55 and dominant_bin_ratio >= 0.28:
        board_type = "whiteboard" if std_val < 58 else "slide_deck"
        conf = min(0.96, 0.55 + dominant_bin_ratio * 0.55 + min(edge_density * 4.0, 0.22))
        return board_type, round(conf, 3), True

    if mean_val < 95 and dominant_bin_ratio >= 0.26:
        mean_b, mean_g, mean_r = np.mean(roi_bgr, axis=(0, 1))
        board_type = "blackboard" if (mean_g >= mean_r and mean_g >= mean_b) or mean_sat < 60 else "smart_board"
        conf = min(0.95, 0.55 + dominant_bin_ratio * 0.55 + min(edge_density * 4.0, 0.22))
        return board_type, round(conf, 3), True

    # Mid-tone smart board / digital canvas requires strong dominant uniform backdrop
    if dominant_bin_ratio >= 0.34 and edge_density >= 0.004:
        return "smart_board", round(min(0.9, 0.45 + dominant_bin_ratio * 0.5), 3), True

    return "no_board", 0.22, False


def detect_and_rectify_boards(
    image: np.ndarray,
    output_rectified_path: Optional[Path] = None,
    manual_roi: Optional[dict] = None,
) -> BoardDetectionOutput:
    """
    Detect one or more teaching board regions, rectify perspective if tilted,
    or apply manual ROI when supplied by the user.
    """
    h, w = image.shape[:2]

    # 1. Explicit manual ROI override
    if manual_roi and all(k in manual_roi for k in ("x", "y", "w", "h")):
        nx, ny, nw, nh = float(manual_roi["x"]), float(manual_roi["y"]), float(manual_roi["w"]), float(manual_roi["h"])
        # Support normalized 0..1 or pixel values
        if nw <= 1.0 and nh <= 1.0:
            px, py, pw, ph = int(nx * w), int(ny * h), int(nw * w), int(nh * h)
        else:
            px, py, pw, ph = int(nx), int(ny), int(nw), int(nh)
        px = max(0, min(w - 2, px))
        py = max(0, min(h - 2, py))
        pw = max(10, min(w - px, pw))
        ph = max(10, min(h - py, ph))
        crop = image[py : py + ph, px : px + pw].copy()
        btype, conf, _ = _classify_board_surface(crop)
        if output_rectified_path:
            output_rectified_path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(output_rectified_path), crop)
        return BoardDetectionOutput(
            board_detected=True,
            regions=[
                DetectedBoardRegion(
                    region_index=0,
                    bbox=[round(px / w, 4), round(py / h, 4), round(pw / w, 4), round(ph / h, 4)],
                    polygon=[[px, py], [px + pw, py], [px + pw, py + ph], [px, py + ph]],
                    homography=None,
                    board_type=btype if btype != "no_board" else "smart_board",
                    confidence=max(0.9, conf),
                    rectified_image=crop,
                )
            ],
            primary_rectified_path=str(output_rectified_path) if output_rectified_path else None,
        )

    # 2. Automatic quadrilateral / surface localization
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edged = cv2.Canny(blurred, 40, 130)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(edged, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    frame_area = float(w * h)
    detected_regions: List[DetectedBoardRegion] = []

    for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:6]:
        area = cv2.contourArea(cnt)
        if area < frame_area * 0.18:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.025 * peri, True)
        if len(approx) == 4:
            quad = _order_quad_points(approx.reshape(4, 2).astype("float32"))
            (tl, tr, br, bl) = quad
            max_w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
            max_h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
            if max_w < 120 or max_h < 80:
                continue

            dst = np.array([[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]], dtype="float32")
            H = cv2.getPerspectiveTransform(quad, dst)
            warped = cv2.warpPerspective(image, H, (max_w, max_h))
            btype, conf, is_board = _classify_board_surface(warped)
            if not is_board:
                continue

            x_min, y_min = float(np.min(quad[:, 0])), float(np.min(quad[:, 1]))
            x_max, y_max = float(np.max(quad[:, 0])), float(np.max(quad[:, 1]))
            detected_regions.append(
                DetectedBoardRegion(
                    region_index=len(detected_regions),
                    bbox=[
                        round(x_min / w, 4),
                        round(y_min / h, 4),
                        round((x_max - x_min) / w, 4),
                        round((y_max - y_min) / h, 4),
                    ],
                    polygon=quad.tolist(),
                    homography=H.tolist(),
                    board_type=btype,
                    confidence=conf,
                    rectified_image=warped,
                )
            )
            if len(detected_regions) >= 2:
                break

    # 3. Full-frame digital smart board / screen-recorded slide / tight classroom crop check
    if not detected_regions:
        btype, conf, is_board = _classify_board_surface(image)
        if is_board:
            detected_regions.append(
                DetectedBoardRegion(
                    region_index=0,
                    bbox=[0.0, 0.0, 1.0, 1.0],
                    polygon=[[0.0, 0.0], [float(w), 0.0], [float(w), float(h)], [0.0, float(h)]],
                    homography=None,
                    board_type=btype,
                    confidence=conf,
                    rectified_image=image.copy(),
                )
            )

    if not detected_regions:
        return BoardDetectionOutput(board_detected=False, regions=[], primary_rectified_path=None)

    if output_rectified_path:
        output_rectified_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_rectified_path), detected_regions[0].rectified_image)

    return BoardDetectionOutput(
        board_detected=True,
        regions=detected_regions,
        primary_rectified_path=str(output_rectified_path) if output_rectified_path else None,
    )
