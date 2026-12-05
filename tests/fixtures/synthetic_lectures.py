"""Synthetic real MP4 lecture video generator for testing all computer vision, OCR, and temporal reconstruction scenarios."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int = 34) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\Nirmala.ttc",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def render_board_frame(
    lines: List[Tuple[int, int, str]],
    bg_color: Tuple[int, int, int] = (248, 248, 245),
    text_color: Tuple[int, int, int] = (18, 25, 22),
    width: int = 1280,
    height: int = 720,
    occlude_rect: Optional[Tuple[int, int, int, int]] = None,
    draw_triangle: bool = False,
    blur_sigma: float = 0.0,
) -> np.ndarray:
    """Render a crisp whiteboard or blackboard frame using Pillow (supporting Unicode & Devanagari)."""
    pil_img = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(pil_img)
    font = _load_font(36)

    # Subtle board frame border
    draw.rectangle([18, 18, width - 18, height - 18], outline=(180, 188, 182), width=3)

    for x, y, text in lines:
        draw.text((x, y), text, fill=text_color, font=font)

    if draw_triangle:
        # Draw a clean right-angle geometry triangle on the right half of the board
        pts = [(780, 480), (1120, 480), (780, 200)]
        draw.polygon(pts, outline=(15, 81, 50), width=5)
        draw.text((920, 495), "Base = 4", fill=text_color, font=_load_font(26))
        draw.text((680, 325), "H = 3", fill=text_color, font=_load_font(26))

    bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    if occlude_rect:
        ox, oy, ow, oh = occlude_rect
        # Simulate teacher torso/arm blocking that board region
        cv2.rectangle(bgr, (ox, oy), (ox + ow, oy + oh), (38, 62, 118), thickness=-1)
        cv2.circle(bgr, (ox + ow // 2, max(60, oy - 35)), 38, (140, 175, 215), thickness=-1)

    if blur_sigma > 0:
        bgr = cv2.GaussianBlur(bgr, (35, 35), blur_sigma)

    return bgr


def write_mp4_from_frames(frames_with_durations_sec: List[Tuple[np.ndarray, float]], output_path: Path, fps: int = 10) -> Path:
    """Write a valid MP4 video file from timed BGR frames."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames_with_durations_sec[0][0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(output_path), fourcc, float(fps), (w, h))
    try:
        for frame, sec in frames_with_durations_sec:
            repeat = max(1, int(round(sec * fps)))
            for _ in range(repeat):
                writer.write(frame)
    finally:
        writer.release()
    return output_path


def build_five_step_algebra_video(output_path: Path) -> Path:
    """Scenario 1 & 9: Progressive 5-step algebra solution with repeated unchanged frames."""
    steps = [
        [(80, 70, "2x + 5 = 15")],
        [(80, 70, "2x + 5 = 15"), (80, 145, "2x = 15 - 5")],
        [(80, 70, "2x + 5 = 15"), (80, 145, "2x = 15 - 5"), (80, 220, "2x = 10")],
        [(80, 70, "2x + 5 = 15"), (80, 145, "2x = 15 - 5"), (80, 220, "2x = 10"), (80, 295, "x = 10/2")],
        [(80, 70, "2x + 5 = 15"), (80, 145, "2x = 15 - 5"), (80, 220, "2x = 10"), (80, 295, "x = 10/2"), (80, 370, "x = 5")],
    ]
    seq = [(render_board_frame(s), 1.5) for s in steps]
    # Add static repeated tail to test frame deduplication (Scenario 9)
    seq.append((render_board_frame(steps[-1]), 3.0))
    return write_mp4_from_frames(seq, output_path)


def build_erasure_and_correction_video(output_path: Path) -> Path:
    """Scenario 2 & 8: Teacher writes steps, corrects an equation, erases board, and writes new steps."""
    f1 = render_board_frame([(80, 80, "Step 1: 3x = 12"), (80, 160, "Step 2: x = 4")])
    f2 = render_board_frame([(80, 80, "Step 1: 3x = 15"), (80, 160, "Step 2: x = 5")])  # Correction
    f3 = render_board_frame([])  # Board cleared
    f4 = render_board_frame([(80, 80, "Part B: y = x^2 + sqrt(16)"), (80, 160, "Ratio = 3/4")])
    return write_mp4_from_frames([(f1, 1.5), (f2, 1.5), (f3, 1.2), (f4, 2.0)], output_path)


def build_occlusion_video(output_path: Path) -> Path:
    """Scenario 3: Clear board -> teacher blocks middle -> teacher steps away."""
    lines = [(80, 80, "Force = Mass x Acceleration"), (80, 160, "F = m * a")]
    f_clear = render_board_frame(lines)
    f_occ = render_board_frame(lines, occlude_rect=(260, 120, 320, 480))
    return write_mp4_from_frames([(f_clear, 1.5), (f_occ, 1.5), (f_clear, 1.5)], output_path)


def build_diagram_and_slides_video(output_path: Path) -> Path:
    """Scenario 6 & 7: Geometry diagram + slide transition."""
    f1 = render_board_frame([(80, 80, "Right Triangle Area")], draw_triangle=True)
    f2 = render_board_frame(
        [(80, 80, "Slide 2: Pythagorean Theorem"), (80, 170, "a^2 + b^2 = c^2")],
        bg_color=(28, 52, 42),
        text_color=(245, 250, 245),
    )
    return write_mp4_from_frames([(f1, 2.0), (f2, 2.0)], output_path)


def build_blurry_and_noboard_videos(blur_path: Path, noboard_path: Path) -> Tuple[Path, Path]:
    """Scenario 10 & 11: Blurry writing video + non-board natural texture video."""
    f_blur = render_board_frame([(80, 120, "Unreadable blurry line")], blur_sigma=14.0)
    write_mp4_from_frames([(f_blur, 2.5)], blur_path)

    # Non-board textured natural scene (multi-hue gradient + soft shapes across full tonal range)
    y_grad = np.linspace(20, 235, 720, dtype=np.float32)[:, None]
    x_grad = np.linspace(20, 235, 1280, dtype=np.float32)[None, :]
    scene = np.zeros((720, 1280, 3), dtype=np.uint8)
    scene[:, :, 0] = np.clip((x_grad * 0.7 + y_grad * 0.3), 0, 255).astype(np.uint8)
    scene[:, :, 1] = np.clip((y_grad * 0.85 + 25), 0, 255).astype(np.uint8)
    scene[:, :, 2] = np.clip((255 - x_grad * 0.6), 0, 255).astype(np.uint8)
    cv2.circle(scene, (640, 340), 190, (70, 95, 155), thickness=-1)
    cv2.ellipse(scene, (320, 520), (260, 140), 18, 0, 360, (45, 120, 65), thickness=-1)
    scene = cv2.GaussianBlur(scene, (11, 11), 3.0)
    write_mp4_from_frames([(scene, 2.5)], noboard_path)
    return blur_path, noboard_path
