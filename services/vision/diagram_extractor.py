"""Diagram, Geometry, Graph, and Table Extraction with high-res board crops and conservative SVG reconstruction."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np


@dataclass
class ExtractedDiagramRegion:
    diagram_type: str  # triangle | circle | coordinate_graph | flowchart | table | diagram
    bbox: List[float]  # normalized [x, y, w, h]
    crop_image_path: str
    svg_markup: Optional[str]
    labels: List[str] = field(default_factory=list)
    confidence: float = 0.78


def _classify_and_build_svg(crop_bgr: np.ndarray) -> tuple[str, Optional[str], float]:
    """
    Detect clean geometric primitives (triangles, rectangles, circles, coordinate axes)
    and optionally reconstruct simple shapes into SVG. Complex diagrams preserve the
    original board crop without inventing missing components.
    """
    h, w = crop_bgr.shape[:2]
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    if float(np.mean(gray)) < 110:
        gray = cv2.bitwise_not(gray)

    edges = cv2.Canny(gray, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return "diagram", None, 0.65

    largest = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(largest)
    if area < (w * h * 0.04):
        return "diagram", None, 0.65

    peri = cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, 0.03 * peri, True)

    # Check coordinate axes via Hough lines
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=max(40, min(w, h) // 4), minLineLength=min(w, h) // 3, maxLineGap=10)
    has_horiz = False
    has_vert = False
    line_count = 0
    if lines is not None:
        reshaped_lines = lines.reshape(-1, 4)
        line_count = len(reshaped_lines)
        for x1, y1, x2, y2 in reshaped_lines:
            dx, dy = abs(int(x2) - int(x1)), abs(int(y2) - int(y1))
            if dx > dy * 4:
                has_horiz = True
            elif dy > dx * 4:
                has_vert = True

    if len(approx) == 3:
        pts = approx.reshape(3, 2)
        pts_str = " ".join(f"{int(p[0])},{int(p[1])}" for p in pts)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" class="bv-diagram-svg">'
            f'<polygon points="{pts_str}" fill="none" stroke="#0F5132" stroke-width="2.5" stroke-linejoin="round" />'
            f"</svg>"
        )
        return "geometry_triangle", svg, 0.86

    # Circle detection
    circularity = (4.0 * np.pi * area) / (peri * peri + 1e-6)
    if circularity > 0.76 and len(approx) >= 7:
        (cx, cy), radius = cv2.minEnclosingCircle(largest)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" class="bv-diagram-svg">'
            f'<circle cx="{int(cx)}" cy="{int(cy)}" r="{int(radius)}" fill="none" stroke="#0F5132" stroke-width="2.5" />'
            f"</svg>"
        )
        return "geometry_circle", svg, 0.84

    if has_horiz and has_vert and len(approx) >= 4:
        # Either table or coordinate graph
        if line_count >= 6:
            return "table", None, 0.80
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" class="bv-diagram-svg">'
            f'<line x1="{int(w*0.12)}" y1="{int(h*0.85)}" x2="{int(w*0.92)}" y2="{int(h*0.85)}" stroke="#0F5132" stroke-width="2" />'
            f'<line x1="{int(w*0.12)}" y1="{int(h*0.85)}" x2="{int(w*0.12)}" y2="{int(h*0.1)}" stroke="#0F5132" stroke-width="2" />'
            f"</svg>"
        )
        return "coordinate_graph", svg, 0.78

    return "diagram", None, 0.75


def extract_diagram_regions(
    image: np.ndarray,
    output_dir: Path,
    frame_tag: str,
    text_bboxes: Optional[List[List[float]]] = None,
) -> List[ExtractedDiagramRegion]:
    """
    Detect non-text geometric/graphical figure regions on the board, save crisp crops,
    and attach conservative SVG representations for simple geometry.
    """
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if float(np.mean(gray)) < 110:
        inv = gray
    else:
        inv = cv2.bitwise_not(gray)

    # Threshold strokes
    _, thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Dilate slightly to connect diagram edges into candidate regions
    dil_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, w // 90), max(9, h // 70)))
    connected = cv2.dilate(thresh, dil_k, iterations=2)

    contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    output_dir.mkdir(parents=True, exist_ok=True)
    results: List[ExtractedDiagramRegion] = []

    min_area = float(w * h) * 0.025
    max_area = float(w * h) * 0.72

    for idx, cnt in enumerate(sorted(contours, key=cv2.contourArea, reverse=True)):
        x, y, bw, bh = cv2.boundingRect(cnt)
        box_area = float(bw * bh)
        aspect = bw / float(bh + 1e-6)
        # Diagrams tend to have substantial height (unlike single horizontal lines of text)
        if box_area < min_area or box_area > max_area or bh < int(h * 0.14) or aspect > 5.5:
            continue

        # Check overlap with known text-only lines
        norm_box = [round(x / w, 4), round(y / h, 4), round(bw / w, 4), round(bh / h, 4)]
        if text_bboxes:
            overlaps_many_small = False
            for tb in text_bboxes:
                ix = max(norm_box[0], tb[0])
                iy = max(norm_box[1], tb[1])
                ax = min(norm_box[0] + norm_box[2], tb[0] + tb[2])
                ay = min(norm_box[1] + norm_box[3], tb[1] + tb[3])
                if ax > ix and ay > iy:
                    inter = (ax - ix) * (ay - iy)
                    if inter / max(norm_box[2] * norm_box[3], 1e-6) > 0.78 and tb[3] < 0.08:
                        overlaps_many_small = True
                        break
            if overlaps_many_small:
                continue

        # Verify actual geometric structure inside crop (not a dense paragraph)
        pad = 12
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(w, x + bw + pad), min(h, y + bh + pad)
        crop = image[y0:y1, x0:x1]
        diag_type, svg_markup, conf = _classify_and_build_svg(crop)
        if svg_markup is None and diag_type == "diagram" and bh < int(h * 0.22):
            continue

        crop_path = output_dir / f"{frame_tag}_diag_{idx}.png"
        cv2.imwrite(str(crop_path), crop)
        results.append(
            ExtractedDiagramRegion(
                diagram_type=diag_type,
                bbox=norm_box,
                crop_image_path=str(crop_path),
                svg_markup=svg_markup,
                confidence=conf,
            )
        )
        if len(results) >= 3:
            break

    return results
