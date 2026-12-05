"""Stage 2: Adaptive Frame Extraction based on content changes, motion, sharpness, and pre-erasure retention."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np

from services.vision.ingestion import normalize_orientation


@dataclass
class AdaptiveSamplingConfig:
    static_interval_sec: float = 1.5
    active_interval_sec: float = 0.4
    min_interval_sec: float = 0.35
    edge_change_threshold: float = 0.018
    erasure_drop_threshold: float = 0.22
    slide_jump_threshold: float = 0.32
    max_frames_per_chunk: int = 80


@dataclass
class ExtractedFrameCandidate:
    frame_index: int
    timestamp_sec: float
    raw_image_path: str
    reason: str
    sharpness: float
    motion_intensity: float
    edge_density: float


def _compute_metrics(gray: np.ndarray, prev_gray: Optional[np.ndarray]) -> tuple[float, float, float, float]:
    """Return (sharpness, edge_density, motion_intensity, diff_ratio)."""
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    edges = cv2.Canny(gray, 60, 160)
    edge_density = float(np.count_nonzero(edges)) / float(edges.size + 1e-6)

    if prev_gray is None:
        return lap_var, edge_density, 0.0, 1.0

    abs_diff = cv2.absdiff(gray, prev_gray)
    changed_mask = abs_diff > 18
    diff_ratio = float(np.count_nonzero(changed_mask)) / float(abs_diff.size + 1e-6)
    motion_intensity = float(np.mean(abs_diff)) / 255.0
    return lap_var, edge_density, motion_intensity, diff_ratio


def extract_adaptive_frames(
    video_path: str,
    output_dir: Path,
    start_sec: float = 0.0,
    end_sec: Optional[float] = None,
    rotation: int = 0,
    config: Optional[AdaptiveSamplingConfig] = None,
) -> List[ExtractedFrameCandidate]:
    """
    Adaptively sample lecture frames within [start_sec, end_sec] without loading full video into memory.
    Retains frames immediately prior to board erasure or slide transitions.
    """
    cfg = config or AdaptiveSamplingConfig()
    output_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video stream: {video_path}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = (total_frames / fps) if fps > 0 and total_frames > 0 else 0.0
    target_end = min(end_sec, duration) if end_sec and duration > 0 else (end_sec or duration)

    if start_sec > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, start_sec * 1000.0)

    candidates: List[ExtractedFrameCandidate] = []
    prev_small_gray: Optional[np.ndarray] = None
    last_saved_gray: Optional[np.ndarray] = None
    last_saved_t = -999.0
    last_saved_edge_density = 0.0

    # Keep the sharpest recent raw frame buffer so we can save it immediately before an erasure/slide jump
    pre_change_buffer: Optional[tuple[float, int, np.ndarray, float, float]] = None

    step_sec = cfg.active_interval_sec
    current_t = start_sec
    seq_idx = 0

    try:
        while True:
            if target_end > 0 and current_t > target_end + 0.05:
                break
            if len(candidates) >= cfg.max_frames_per_chunk:
                break

            cap.set(cv2.CAP_PROP_POS_MSEC, current_t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            if rotation:
                frame = normalize_orientation(frame, rotation)

            small = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
            small_gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            sharpness, edge_density, motion, diff_to_prev = _compute_metrics(small_gray, prev_small_gray)
            diff_to_saved = (
                float(np.count_nonzero(cv2.absdiff(small_gray, last_saved_gray) > 18)) / float(small_gray.size)
                if last_saved_gray is not None
                else 1.0
            )

            # Detect pre-erasure or pre-slide transition relative to last saved frame
            edge_drop = (last_saved_edge_density - edge_density) / max(last_saved_edge_density, 1e-4)
            is_slide_jump = diff_to_prev >= cfg.slide_jump_threshold and last_saved_gray is not None
            is_erasure = edge_drop >= cfg.erasure_drop_threshold and last_saved_gray is not None

            if (is_slide_jump or is_erasure) and pre_change_buffer is not None:
                buf_t, buf_idx, buf_frame, buf_sharp, buf_edge = pre_change_buffer
                if buf_t - last_saved_t >= cfg.min_interval_sec:
                    fname = f"frame_{buf_idx:05d}_{int(buf_t * 1000):08d}ms_pre.png"
                    fpath = output_dir / fname
                    cv2.imwrite(str(fpath), buf_frame)
                    candidates.append(
                        ExtractedFrameCandidate(
                            frame_index=buf_idx,
                            timestamp_sec=round(buf_t, 3),
                            raw_image_path=str(fpath),
                            reason="pre_erasure_or_slide",
                            sharpness=round(buf_sharp, 2),
                            motion_intensity=round(motion, 4),
                            edge_density=round(buf_edge, 5),
                        )
                    )
                    last_saved_t = buf_t
                    last_saved_gray = cv2.cvtColor(
                        cv2.resize(buf_frame, (320, 180), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_BGR2GRAY,
                    )
                    last_saved_edge_density = buf_edge
                    seq_idx += 1

            should_save = False
            reason = "periodic"
            if last_saved_gray is None:
                should_save = True
                reason = "initial"
            elif is_slide_jump:
                should_save = True
                reason = "slide_transition"
            elif diff_to_saved >= cfg.edge_change_threshold and (current_t - last_saved_t) >= cfg.min_interval_sec:
                should_save = True
                reason = "content_change"
            elif (current_t - last_saved_t) >= cfg.static_interval_sec * 2.5 and diff_to_saved >= 0.005:
                should_save = True
                reason = "heartbeat_change"

            if should_save:
                fname = f"frame_{seq_idx:05d}_{int(current_t * 1000):08d}ms.png"
                fpath = output_dir / fname
                cv2.imwrite(str(fpath), frame)
                candidates.append(
                    ExtractedFrameCandidate(
                        frame_index=seq_idx,
                        timestamp_sec=round(current_t, 3),
                        raw_image_path=str(fpath),
                        reason=reason,
                        sharpness=round(sharpness, 2),
                        motion_intensity=round(motion, 4),
                        edge_density=round(edge_density, 5),
                    )
                )
                last_saved_t = current_t
                last_saved_gray = small_gray.copy()
                last_saved_edge_density = edge_density
                seq_idx += 1

            # Update rolling pre-change buffer if frame is relatively sharp
            if pre_change_buffer is None or sharpness >= pre_change_buffer[3] * 0.9 or diff_to_prev < 0.08:
                pre_change_buffer = (current_t, seq_idx, frame.copy(), sharpness, edge_density)

            # Adaptive sampling cadence: faster during active writing/motion, slower when static
            if diff_to_prev > 0.015 or motion > 0.025:
                step_sec = cfg.active_interval_sec
            else:
                step_sec = cfg.static_interval_sec

            prev_small_gray = small_gray
            current_t += step_sec
    finally:
        cap.release()

    # Always capture the final frame of a short video if nothing changed recently
    if not candidates:
        cap2 = cv2.VideoCapture(video_path)
        ok, frame = cap2.read()
        cap2.release()
        if ok and frame is not None:
            fpath = output_dir / "frame_00000_00000000ms.png"
            cv2.imwrite(str(fpath), frame)
            candidates.append(
                ExtractedFrameCandidate(
                    frame_index=0,
                    timestamp_sec=round(start_sec, 3),
                    raw_image_path=str(fpath),
                    reason="fallback_single",
                    sharpness=100.0,
                    motion_intensity=0.0,
                    edge_density=0.05,
                )
            )

    return candidates
