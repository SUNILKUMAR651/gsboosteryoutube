"""Stateful Temporal Board Reconstruction Engine.

Tracks board states over time using perceptual hashing, SSIM similarity, spatial line matching,
and chronological board events so erased steps, corrections, and slide changes are preserved.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from skimage.metrics import structural_similarity as ssim

from services.ocr.engine import RecognizedLine
from services.ocr.math_engine import detect_math_content, text_to_latex


@dataclass
class FrameObservation:
    frame_id: str
    frame_index: int
    timestamp_sec: float
    image_path: str
    rectified_image: np.ndarray
    board_detected: bool
    occlusion_ratio: float
    overall_quality: float
    lines: List[RecognizedLine]
    diagrams: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ReconstructedEvent:
    event_index: int
    event_type: str
    timestamp_sec: float
    frame_id: str
    bbox: Optional[List[float]]
    confidence: float
    recognized_text: Optional[str] = None
    latex: Optional[str] = None
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ReconstructedBlock:
    block_id: str
    block_type: str
    original_text: str
    latex: Optional[str]
    language: str
    timestamp_start: float
    timestamp_end: float
    bounding_box: List[float]
    reading_order: int
    confidence: float
    source_frame_id: str
    source_image_reference: str
    uncertain_regions: List[Dict[str, Any]] = field(default_factory=list)
    previous_block_reference: Optional[str] = None
    diagram_payload: Optional[Dict[str, Any]] = None


@dataclass
class BoardStateSnapshot:
    state_index: int
    timestamp_start: float
    timestamp_end: float
    representative_frame_id: str
    ssim_to_prev: float
    state_hash: str
    active_block_ids: List[str]


@dataclass
class TemporalReconstructionResult:
    blocks: List[ReconstructedBlock]
    events: List[ReconstructedEvent]
    states: List[BoardStateSnapshot]
    deduplicated_count: int
    erasure_count: int
    correction_count: int


def compute_dhash(image_bgr: np.ndarray, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) for fast frame deduplication."""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = "".join("1" if b else "0" for b in diff.flatten())
    return f"{int(bits, 2):016x}"


def compute_ssim_score(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """Compute structural similarity (SSIM) on normalized grayscale thumbnails."""
    ga = cv2.cvtColor(cv2.resize(img_a, (320, 180), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(cv2.resize(img_b, (320, 180), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    score, _ = ssim(ga, gb, full=True)
    return float(max(0.0, min(1.0, score)))


def _normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\u0900-\u097F=+\-*/^().,]", "", text.lower())).strip()


def _bbox_iou_vertical(b1: List[float], b2: List[float]) -> float:
    """Check vertical band overlap and horizontal overlap between two [x, y, w, h] boxes."""
    y1_top, y1_bot = b1[1], b1[1] + b1[3]
    y2_top, y2_bot = b2[1], b2[1] + b2[3]
    inter_y = max(0.0, min(y1_bot, y2_bot) - max(y1_top, y2_top))
    union_y = max(y1_bot, y2_bot) - min(y1_top, y2_top)
    y_overlap = inter_y / max(union_y, 1e-4)

    x1_l, x1_r = b1[0], b1[0] + b1[2]
    x2_l, x2_r = b2[0], b2[0] + b2[2]
    inter_x = max(0.0, min(x1_r, x2_r) - max(x1_l, x2_l))
    min_w = min(b1[2], b2[2])
    x_overlap = inter_x / max(min_w, 1e-4)
    return 0.65 * y_overlap + 0.35 * x_overlap


class TemporalBoardReconstructionEngine:
    """Reconstructs complete chronological board writing history from ordered frame observations."""

    def reconstruct(
        self,
        observations: List[FrameObservation],
        extraction_mode: str = "board_exact",
        spoken_segments: Optional[List[Dict[str, Any]]] = None,
    ) -> TemporalReconstructionResult:
        if not observations:
            return TemporalReconstructionResult([], [], [], 0, 0, 0)

        ledger_blocks: List[ReconstructedBlock] = []
        active_board_blocks: List[ReconstructedBlock] = []
        events: List[ReconstructedEvent] = []
        states: List[BoardStateSnapshot] = []

        prev_img: Optional[np.ndarray] = None
        dedup_count = 0
        erasure_count = 0
        correction_count = 0
        block_seq = 0
        event_seq = 0
        state_seq = 0

        for obs in observations:
            if obs.occlusion_ratio > 0.08:
                events.append(
                    ReconstructedEvent(
                        event_index=event_seq,
                        event_type="OCCLUSION_DETECTED",
                        timestamp_sec=obs.timestamp_sec,
                        frame_id=obs.frame_id,
                        bbox=None,
                        confidence=round(1.0 - obs.occlusion_ratio, 3),
                        payload={"occlusion_ratio": obs.occlusion_ratio},
                    )
                )
                event_seq += 1

            if not obs.board_detected:
                continue

            ssim_val = compute_ssim_score(prev_img, obs.rectified_image) if prev_img is not None else 0.0
            dhash = compute_dhash(obs.rectified_image)

            # Frame-level deduplication ONLY when both visually identical AND recognized lines match active state
            obs_norm_lines = [_normalize_for_match(ln.text) for ln in obs.lines if _normalize_for_match(ln.text)]
            active_norm_lines = [_normalize_for_match(ab.original_text) for ab in active_board_blocks if ab.block_type != "diagram"]
            lines_unchanged = obs_norm_lines == active_norm_lines and len(obs_norm_lines) > 0

            if prev_img is not None and ssim_val >= 0.985 and lines_unchanged and states:
                dedup_count += 1
                states[-1].timestamp_end = obs.timestamp_sec
                for ab in active_board_blocks:
                    ab.timestamp_end = obs.timestamp_sec
                prev_img = obs.rectified_image
                continue

            # Detect slide transition or full board clearing
            is_slide_or_clear = prev_img is not None and ssim_val < 0.62
            if is_slide_or_clear and active_board_blocks:
                # Determine whether board became mostly empty (BOARD_CLEARED) or jumped to new slide (SLIDE_CHANGED)
                if len(obs.lines) <= 1 and len(active_board_blocks) >= 2:
                    ev_type = "BOARD_CLEARED"
                    erasure_count += 1
                else:
                    ev_type = "SLIDE_CHANGED"
                events.append(
                    ReconstructedEvent(
                        event_index=event_seq,
                        event_type=ev_type,
                        timestamp_sec=obs.timestamp_sec,
                        frame_id=obs.frame_id,
                        bbox=None,
                        confidence=round(1.0 - ssim_val, 3),
                        payload={"archived_blocks": len(active_board_blocks)},
                    )
                )
                event_seq += 1
                # Archive current active blocks; DO NOT remove them from ledger_blocks!
                active_board_blocks = []

            # Match newly observed lines against currently active blocks
            matched_active_indices: set[int] = set()
            new_active_for_this_frame: List[ReconstructedBlock] = list(active_board_blocks)

            for line in obs.lines:
                norm_new = _normalize_for_match(line.text)
                if not norm_new and "[UNCLEAR" not in line.text:
                    continue

                best_idx = -1
                best_spatial = 0.0
                best_text_sim = 0.0

                for idx, ab in enumerate(active_board_blocks):
                    spatial = _bbox_iou_vertical(ab.bounding_box, line.bbox)
                    norm_old = _normalize_for_match(ab.original_text)
                    text_sim = difflib.SequenceMatcher(None, norm_old, norm_new).ratio() if norm_old and norm_new else 0.0
                    has_digits_or_eq = any(ch.isdigit() or ch == "=" for ch in (norm_old + norm_new))
                    dup_threshold = 0.99 if has_digits_or_eq else 0.90

                    # Exact or near-exact duplicate on active board
                    if text_sim >= dup_threshold and (spatial >= 0.25 or len(active_board_blocks) <= 8):
                        best_idx = idx
                        best_spatial = spatial
                        best_text_sim = text_sim
                        break
                    # Same spatial position with modified text (incremental write or teacher correction)
                    if spatial >= 0.48 and text_sim >= 0.25 and spatial > best_spatial:
                        best_idx = idx
                        best_spatial = spatial
                        best_text_sim = text_sim

                if best_idx >= 0:
                    matched_active_indices.add(best_idx)
                    target = active_board_blocks[best_idx]
                    target.timestamp_end = obs.timestamp_sec
                    dup_threshold_target = 0.99 if any(ch.isdigit() or ch == "=" for ch in (_normalize_for_match(target.original_text) + norm_new)) else 0.90

                    if best_text_sim >= dup_threshold_target:
                        # Deduplicate repeated observation; keep higher-confidence recognition
                        dedup_count += 1
                        if line.confidence > target.confidence and "[UNCLEAR" not in line.text:
                            target.original_text = line.text
                            target.latex = line.latex or target.latex
                            target.confidence = line.confidence
                            target.source_frame_id = obs.frame_id
                            target.source_image_reference = obs.image_path
                    else:
                        # Incremental extension vs correction
                        norm_old = _normalize_for_match(target.original_text)
                        if norm_new.startswith(norm_old) and len(norm_new) > len(norm_old):
                            # Teacher finished writing the rest of the line
                            target.original_text = line.text
                            target.latex = line.latex or target.latex
                            target.confidence = max(target.confidence, line.confidence)
                            target.source_frame_id = obs.frame_id
                            target.source_image_reference = obs.image_path
                            events.append(
                                ReconstructedEvent(
                                    event_index=event_seq,
                                    event_type="TEXT_UPDATED",
                                    timestamp_sec=obs.timestamp_sec,
                                    frame_id=obs.frame_id,
                                    bbox=line.bbox,
                                    confidence=line.confidence,
                                    recognized_text=line.text,
                                    latex=line.latex,
                                )
                            )
                            event_seq += 1
                        else:
                            # Teacher corrected an earlier expression on the board: preserve chronologically!
                            correction_count += 1
                            bid = f"blk_{block_seq:04d}"
                            corr_block = ReconstructedBlock(
                                block_id=bid,
                                block_type="correction",
                                original_text=f"[Correction] {line.text}",
                                latex=line.latex,
                                language=line.language,
                                timestamp_start=obs.timestamp_sec,
                                timestamp_end=obs.timestamp_sec,
                                bounding_box=line.bbox,
                                reading_order=block_seq,
                                confidence=line.confidence,
                                source_frame_id=obs.frame_id,
                                source_image_reference=obs.image_path,
                                uncertain_regions=line.uncertain_regions,
                                previous_block_reference=target.block_id,
                            )
                            block_seq += 1
                            ledger_blocks.append(corr_block)
                            new_active_for_this_frame[best_idx] = corr_block
                            events.append(
                                ReconstructedEvent(
                                    event_index=event_seq,
                                    event_type="CORRECTION_DETECTED",
                                    timestamp_sec=obs.timestamp_sec,
                                    frame_id=obs.frame_id,
                                    bbox=line.bbox,
                                    confidence=line.confidence,
                                    recognized_text=line.text,
                                    latex=line.latex,
                                    payload={"previous_text": target.original_text, "previous_block_id": target.block_id},
                                )
                            )
                            event_seq += 1
                else:
                    # Brand-new content written on board
                    bid = f"blk_{block_seq:04d}"
                    prev_ref = ledger_blocks[-1].block_id if ledger_blocks else None
                    blk = ReconstructedBlock(
                        block_id=bid,
                        block_type=line.block_type,
                        original_text=line.text,
                        latex=line.latex,
                        language=line.language,
                        timestamp_start=obs.timestamp_sec,
                        timestamp_end=obs.timestamp_sec,
                        bounding_box=line.bbox,
                        reading_order=block_seq,
                        confidence=line.confidence,
                        source_frame_id=obs.frame_id,
                        source_image_reference=obs.image_path,
                        uncertain_regions=line.uncertain_regions,
                        previous_block_reference=prev_ref,
                    )
                    block_seq += 1
                    ledger_blocks.append(blk)
                    new_active_for_this_frame.append(blk)

                    ev_type = "EQUATION_ADDED" if (line.block_type in {"equation", "solution_step"} or detect_math_content(line.text)) else "TEXT_ADDED"
                    events.append(
                        ReconstructedEvent(
                            event_index=event_seq,
                            event_type=ev_type,
                            timestamp_sec=obs.timestamp_sec,
                            frame_id=obs.frame_id,
                            bbox=line.bbox,
                            confidence=line.confidence,
                            recognized_text=line.text,
                            latex=line.latex,
                        )
                    )
                    event_seq += 1

            # Check for erased lines on partial erasure without full board clear
            if not is_slide_or_clear and active_board_blocks and obs.occlusion_ratio < 0.12:
                surviving: List[ReconstructedBlock] = []
                for idx, ab in enumerate(active_board_blocks):
                    if idx in matched_active_indices:
                        surviving.append(ab)
                    else:
                        # Line disappeared from board -> emit TEXT_ERASED but keep in ledger_blocks!
                        erasure_count += 1
                        events.append(
                            ReconstructedEvent(
                                event_index=event_seq,
                                event_type="TEXT_ERASED",
                                timestamp_sec=obs.timestamp_sec,
                                frame_id=obs.frame_id,
                                bbox=ab.bounding_box,
                                confidence=0.82,
                                recognized_text=ab.original_text,
                                latex=ab.latex,
                            )
                        )
                        event_seq += 1
                # Include newly appended blocks from this frame
                extra_new = [b for b in new_active_for_this_frame if b not in active_board_blocks]
                active_board_blocks = surviving + extra_new
            else:
                active_board_blocks = new_active_for_this_frame

            # Add any newly detected diagrams from this frame
            for diag in obs.diagrams:
                # Deduplicate if a diagram with overlapping bbox was recently added in same board state
                already = any(
                    b.block_type == "diagram"
                    and b in active_board_blocks
                    and _bbox_iou_vertical(b.bounding_box, diag["bbox"]) > 0.55
                    for b in ledger_blocks
                )
                if not already:
                    bid = f"blk_{block_seq:04d}"
                    d_blk = ReconstructedBlock(
                        block_id=bid,
                        block_type="diagram",
                        original_text=f"Diagram ({diag.get('diagram_type', 'figure')})",
                        latex=None,
                        language="en",
                        timestamp_start=obs.timestamp_sec,
                        timestamp_end=obs.timestamp_sec,
                        bounding_box=diag["bbox"],
                        reading_order=block_seq,
                        confidence=float(diag.get("confidence", 0.78)),
                        source_frame_id=obs.frame_id,
                        source_image_reference=obs.image_path,
                        diagram_payload=diag,
                    )
                    block_seq += 1
                    ledger_blocks.append(d_blk)
                    active_board_blocks.append(d_blk)
                    events.append(
                        ReconstructedEvent(
                            event_index=event_seq,
                            event_type="DIAGRAM_ADDED",
                            timestamp_sec=obs.timestamp_sec,
                            frame_id=obs.frame_id,
                            bbox=diag["bbox"],
                            confidence=d_blk.confidence,
                            recognized_text=d_blk.original_text,
                        )
                    )
                    event_seq += 1

            states.append(
                BoardStateSnapshot(
                    state_index=state_seq,
                    timestamp_start=obs.timestamp_sec,
                    timestamp_end=obs.timestamp_sec,
                    representative_frame_id=obs.frame_id,
                    ssim_to_prev=round(ssim_val, 4),
                    state_hash=dhash,
                    active_block_ids=[b.block_id for b in active_board_blocks],
                )
            )
            state_seq += 1
            prev_img = obs.rectified_image

        # Mode C: Complete Lecture — interleave clearly separated spoken explanation segments
        if extraction_mode == "complete_lecture" and spoken_segments:
            for seg in spoken_segments:
                txt = str(seg.get("text", "")).strip()
                if not txt:
                    continue
                bid = f"blk_{block_seq:04d}"
                ledger_blocks.append(
                    ReconstructedBlock(
                        block_id=bid,
                        block_type="annotation",
                        original_text=f"[Spoken Explanation] {txt}",
                        latex=None,
                        language="en",
                        timestamp_start=float(seg.get("start", 0.0)),
                        timestamp_end=float(seg.get("end", 0.0)),
                        bounding_box=[0.0, 0.0, 1.0, 0.1],
                        reading_order=block_seq,
                        confidence=0.85,
                        source_frame_id=observations[0].frame_id,
                        source_image_reference=observations[0].image_path,
                    )
                )
                block_seq += 1
            ledger_blocks.sort(key=lambda b: (b.timestamp_start, b.reading_order))
            for i, b in enumerate(ledger_blocks):
                b.reading_order = i

        # Mode B: Smart Board Notes — enhance organization with clean section dividers without deleting any step
        if extraction_mode == "smart_board_notes" and ledger_blocks:
            for b in ledger_blocks:
                if b.block_type in {"equation", "solution_step"} and not b.latex:
                    b.latex = text_to_latex(b.original_text)

        return TemporalReconstructionResult(
            blocks=ledger_blocks,
            events=events,
            states=states,
            deduplicated_count=dedup_count,
            erasure_count=erasure_count,
            correction_count=correction_count,
        )
