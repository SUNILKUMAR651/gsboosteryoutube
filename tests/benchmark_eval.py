"""Benchmark evaluation script measuring CER, WER, step recall, duplicate rate, ordering accuracy, and speed."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import cv2
from services.ocr.engine import RecognitionOrchestrator
from services.reconstruction.engine import FrameObservation, TemporalBoardReconstructionEngine
from services.vision.adaptive_extractor import extract_adaptive_frames
from services.vision.board_detector import detect_and_rectify_boards
from services.vision.enhancer import enhance_board_image
from services.vision.quality import score_frame_quality
from tests.fixtures.synthetic_lectures import build_five_step_algebra_video


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        return _levenshtein(b, a)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (ca != cb)))
        prev = curr
    return prev[-1]


def run_benchmark() -> dict:
    expected_steps = ["2x + 5 = 15", "2x = 15 - 5", "2x = 10", "x = 10/2", "x = 5"]
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        vid = build_five_step_algebra_video(tmp / "bench_5step.mp4")

        t0 = time.perf_counter()
        cands = extract_adaptive_frames(str(vid), tmp / "frames")
        orch = RecognitionOrchestrator(cache_dir=tmp / "cache")
        observations = []
        for idx, c in enumerate(cands):
            img = cv2.imread(c.raw_image_path)
            det = detect_and_rectify_boards(img)
            primary = det.regions[0].rectified_image if det.regions else img
            enh = enhance_board_image(primary, board_type="whiteboard", output_path=tmp / f"enh_{idx}.png")
            q = score_frame_quality(primary, 0.95, 0.0, enh.glare_ratio)
            rec = orch.recognize_frame(enh.enhanced_path, c.timestamp_sec, f"f_{idx}")
            observations.append(
                FrameObservation(
                    frame_id=f"f_{idx}",
                    frame_index=idx,
                    timestamp_sec=c.timestamp_sec,
                    image_path=enh.enhanced_path,
                    rectified_image=primary,
                    board_detected=det.board_detected,
                    occlusion_ratio=0.0,
                    overall_quality=q.overall_quality_score,
                    lines=rec.lines,
                )
            )
        recon = TemporalBoardReconstructionEngine().reconstruct(observations)
        elapsed = time.perf_counter() - t0

        extracted_texts = [b.original_text for b in recon.blocks]
        norm_extracted = [t.replace(" ", "").lower() for t in extracted_texts]
        recalled = sum(1 for s in expected_steps if any(s.replace(" ", "").lower() in ex for ex in norm_extracted))
        step_recall = recalled / len(expected_steps)

        ref_str = " | ".join(expected_steps)
        hyp_str = " | ".join(extracted_texts)
        cer = _levenshtein(ref_str, hyp_str) / max(1, len(ref_str))
        ref_words = ref_str.split()
        hyp_words = hyp_str.split()
        wer = _levenshtein(" ".join(ref_words), " ".join(hyp_words)) / max(1, len(" ".join(ref_words)))

        unique_norm = len(set(norm_extracted))
        dup_rate = (len(norm_extracted) - unique_norm) / max(1, len(norm_extracted))

        # Verify chronological ordering of the matched expected steps
        matched_positions = []
        for s in expected_steps:
            pos = next((i for i, ex in enumerate(norm_extracted) if s.replace(" ", "").lower() in ex), None)
            if pos is not None:
                matched_positions.append(pos)
        ordering_ok = matched_positions == sorted(matched_positions)

        report = {
            "frames_sampled": len(cands),
            "blocks_reconstructed": len(extracted_texts),
            "deduplicated_observations": recon.deduplicated_count,
            "visible_step_recall": round(step_recall, 4),
            "character_error_rate": round(cer, 4),
            "word_error_rate": round(wer, 4),
            "duplicate_block_rate": round(dup_rate, 4),
            "chronological_ordering_accurate": ordering_ok,
            "elapsed_seconds": round(elapsed, 3),
            "extracted_texts": extracted_texts,
        }
        return report


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
