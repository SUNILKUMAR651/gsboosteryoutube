"""Second-Pass Verification & Measured Quality Control Engine.

Compares extracted blocks against source metrics and runs SymPy consistency checks
without altering the teacher's original content or fabricating accuracy guarantees.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from services.ocr.math_engine import check_step_sequence_consistency
from services.reconstruction.engine import ReconstructedBlock


@dataclass
class VerificationReport:
    avg_confidence: float
    low_confidence_block_ids: List[str]
    duplicate_candidate_ids: List[str]
    sympy_warnings: Dict[str, str]
    warnings: List[str]
    quality_metrics: Dict[str, Any]


def verify_reconstructed_blocks(
    blocks: List[ReconstructedBlock],
    total_frames: int,
    board_detected_frames: int,
    deduplicated_count: int,
    erasure_count: int,
) -> VerificationReport:
    """Audit reconstructed blocks for low confidence, duplicates, math jumps, and board visibility."""
    if not blocks:
        return VerificationReport(
            avg_confidence=0.0,
            low_confidence_block_ids=[],
            duplicate_candidate_ids=[],
            sympy_warnings={},
            warnings=["No readable board content was extracted from this video."],
            quality_metrics={
                "avg_confidence": 0.0,
                "low_confidence_count": 0,
                "sympy_warning_count": 0,
                "total_frames": total_frames,
                "board_detected_frames": board_detected_frames,
                "deduplicated_frames": deduplicated_count,
                "erasure_events_preserved": erasure_count,
            },
        )

    low_conf_ids: List[str] = []
    seen_texts: set[str] = set()
    duplicate_ids: List[str] = []
    eq_blocks: List[ReconstructedBlock] = []

    conf_sum = 0.0
    for b in blocks:
        conf_sum += b.confidence
        if b.confidence < 0.72 or "[UNCLEAR" in b.original_text or b.uncertain_regions:
            low_conf_ids.append(b.block_id)
        norm = b.original_text.strip().lower()
        if norm in seen_texts and b.block_type not in {"diagram", "correction"}:
            duplicate_ids.append(b.block_id)
        else:
            seen_texts.add(norm)
        if b.block_type in {"equation", "solution_step"} and "=" in b.original_text:
            eq_blocks.append(b)

    sympy_warnings: Dict[str, str] = {}
    if eq_blocks:
        seq_warnings = check_step_sequence_consistency([b.original_text for b in eq_blocks])
        for blk, warn in zip(eq_blocks, seq_warnings):
            if warn:
                sympy_warnings[blk.block_id] = warn

    avg_conf = round(conf_sum / len(blocks), 4)
    warnings: List[str] = []
    if low_conf_ids:
        warnings.append(f"{len(low_conf_ids)} block(s) have low OCR confidence or unclear segments and should be reviewed side-by-side.")
    if sympy_warnings:
        warnings.append(f"{len(sympy_warnings)} equation step(s) triggered an optional SymPy consistency notice. Teacher steps were preserved untouched.")
    if total_frames > 0 and board_detected_frames == 0:
        warnings.append("No teaching board surface was detected in the sampled frames.")

    metrics = {
        "avg_confidence": avg_conf,
        "low_confidence_count": len(low_conf_ids),
        "duplicate_candidate_count": len(duplicate_ids),
        "sympy_warning_count": len(sympy_warnings),
        "total_frames": total_frames,
        "board_detected_frames": board_detected_frames,
        "deduplicated_frames": deduplicated_count,
        "erasure_events_preserved": erasure_count,
        "total_blocks": len(blocks),
    }

    return VerificationReport(
        avg_confidence=avg_conf,
        low_confidence_block_ids=low_conf_ids,
        duplicate_candidate_ids=duplicate_ids,
        sympy_warnings=sympy_warnings,
        warnings=warnings,
        quality_metrics=metrics,
    )
