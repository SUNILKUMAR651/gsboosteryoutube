"""End-to-end 10-stage asynchronous visual lecture processing pipeline with checkpoint resumption and cost control."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import cv2

from services.api.app.core.config import get_settings
from services.api.app.core.database import SessionLocal
from services.api.app.models import (
    AIProviderRequest,
    BoardEvent,
    BoardRegion,
    BoardState,
    CreditTransaction,
    Diagram,
    Document,
    DocumentVersion,
    Equation,
    ExtractedBlock,
    Lecture,
    Notification,
    PdfExport,
    ProcessingChunk,
    ProcessingJob,
    UsageRecord,
    User,
    VideoFrame,
)
from services.ocr.engine import RecognitionOrchestrator, transcribe_lecture_audio
from services.pdf.renderer import DocumentExporter
from services.reconstruction.engine import (
    FrameObservation,
    TemporalBoardReconstructionEngine,
    compute_dhash,
)
from services.reconstruction.verifier import verify_reconstructed_blocks
from services.vision.adaptive_extractor import AdaptiveSamplingConfig, extract_adaptive_frames
from services.vision.board_detector import detect_and_rectify_boards
from services.vision.diagram_extractor import extract_diagram_regions
from services.vision.enhancer import enhance_board_image
from services.vision.ingestion import inspect_video_ffprobe
from services.vision.occlusion import detect_teacher_occlusion, recover_occluded_regions
from services.vision.quality import score_frame_quality

logger = logging.getLogger("boardverse.pipeline")


def _update_stage(db, job: ProcessingJob, stage: str, progress: float) -> None:
    job.current_stage = stage
    job.progress_percent = round(min(100.0, max(0.0, progress)), 1)
    job.heartbeat_at = datetime.now(timezone.utc)
    db.commit()


def _is_cancelled(db, job_id: str) -> bool:
    db.expire_all()
    row = db.query(ProcessingJob.status).filter(ProcessingJob.id == job_id).first()
    return bool(row and row[0] == "cancelled")


def _build_tiptap_doc(title: str, blocks: List[Any], diagrams_by_block: Dict[str, Any]) -> Dict[str, Any]:
    """Build valid TipTap ProseMirror JSON representing extracted lecture notes."""
    content: List[Dict[str, Any]] = [
        {"type": "heading", "attrs": {"level": 1}, "content": [{"type": "text", "text": title}]}
    ]
    for b in blocks:
        if b.block_type == "heading":
            content.append(
                {
                    "type": "heading",
                    "attrs": {"level": 2},
                    "content": [{"type": "text", "text": b.original_text}],
                }
            )
        elif b.block_type in {"equation", "solution_step"} and b.latex:
            content.append(
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "marks": [{"type": "code"}], "text": f"$${b.latex}$$"}],
                }
            )
        elif b.block_type == "correction":
            content.append(
                {
                    "type": "blockquote",
                    "content": [{"type": "paragraph", "content": [{"type": "text", "text": b.original_text}]}],
                }
            )
        else:
            content.append(
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": b.original_text}],
                }
            )
    return {"type": "doc", "content": content}


def run_lecture_pipeline(job_id: str) -> dict:
    """Execute the full visual board extraction pipeline for a ProcessingJob."""
    settings = get_settings()
    db = SessionLocal()

    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if not job:
            return {"status": "missing", "job_id": job_id}

        lecture = db.query(Lecture).filter(Lecture.id == job.lecture_id).first()
        if not lecture or not lecture.source or not lecture.source.file_path:
            job.status = "failed"
            job.error_message = "Lecture source video file is missing."
            db.commit()
            return {"status": "failed"}

        resumed = bool((job.checkpoint_json or {}).get("resumed", False))
        job.status = "running"
        if not job.started_at:
            job.started_at = datetime.now(timezone.utc)
        _update_stage(db, job, "Validating lecture.", 4.0)

        video_path = lecture.source.file_path
        meta = inspect_video_ffprobe(video_path)
        if lecture.source.duration_seconds <= 0 and meta.duration_seconds > 0:
            lecture.source.duration_seconds = meta.duration_seconds
            db.commit()

        if _is_cancelled(db, job_id):
            return {"status": "cancelled"}

        _update_stage(db, job, "Preparing video.", 10.0)
        work_root = settings.storage_path / "lectures" / lecture.id
        frames_dir = work_root / "frames"
        enhanced_dir = work_root / "enhanced"
        rectified_dir = work_root / "rectified"
        masks_dir = work_root / "masks"
        diagrams_dir = work_root / "diagrams"
        for d in (frames_dir, enhanced_dir, rectified_dir, masks_dir, diagrams_dir):
            d.mkdir(parents=True, exist_ok=True)

        # Sampling config based on quality preset
        preset = lecture.quality_preset
        if preset == "fast":
            samp_cfg = AdaptiveSamplingConfig(static_interval_sec=2.0, active_interval_sec=0.8, max_frames_per_chunk=45)
        elif preset == "high_fidelity":
            samp_cfg = AdaptiveSamplingConfig(static_interval_sec=0.9, active_interval_sec=0.3, max_frames_per_chunk=140)
        else:
            samp_cfg = AdaptiveSamplingConfig(static_interval_sec=1.2, active_interval_sec=0.45, max_frames_per_chunk=90)

        chunks = (
            db.query(ProcessingChunk)
            .filter(ProcessingChunk.job_id == job.id)
            .order_by(ProcessingChunk.chunk_index.asc())
            .all()
        )
        if not chunks:
            chunks = [ProcessingChunk(job_id=job.id, chunk_index=0, start_sec=0.0, end_sec=max(1.0, meta.duration_seconds))]
            db.add(chunks[0])
            db.commit()

        # Clear prior outputs only when NOT resuming from checkpoint
        if not resumed:
            db.query(BoardEvent).filter(BoardEvent.lecture_id == lecture.id).delete()
            db.query(BoardState).filter(BoardState.lecture_id == lecture.id).delete()
            db.query(Equation).filter(Equation.lecture_id == lecture.id).delete()
            db.query(Diagram).filter(Diagram.lecture_id == lecture.id).delete()
            db.query(ExtractedBlock).filter(ExtractedBlock.lecture_id == lecture.id).delete()
            db.query(VideoFrame).filter(VideoFrame.lecture_id == lecture.id).delete()
            job.extracted_frame_count = 0
            job.completed_chunks = 0
            db.commit()

        # Stage 2 & 3 & 4: Adaptive Frame Extraction, Board Detection, Enhancement, Occlusion, Quality
        _update_stage(db, job, "Detecting teaching board.", 16.0)
        raw_candidates = []
        total_chunks = max(1, len(chunks))
        for idx, ch in enumerate(chunks):
            if _is_cancelled(db, job_id):
                return {"status": "cancelled"}
            if resumed and ch.status == "completed":
                continue
            ch.status = "running"
            ch.started_at = datetime.now(timezone.utc)
            db.commit()

            cands = extract_adaptive_frames(
                video_path=video_path,
                output_dir=frames_dir / f"chunk_{ch.chunk_index}",
                start_sec=ch.start_sec,
                end_sec=ch.end_sec,
                rotation=meta.rotation,
                config=samp_cfg,
            )
            raw_candidates.extend(cands)
            ch.frames_extracted = len(cands)
            ch.status = "completed"
            ch.completed_at = datetime.now(timezone.utc)
            job.completed_chunks = idx + 1
            job.processed_duration_seconds = round(ch.end_sec, 2)
            _update_stage(db, job, "Extracting important frames.", 20.0 + (22.0 * (idx + 1) / total_chunks))

        # When resuming and frames were already persisted in DB, reload them if raw_candidates was empty
        if resumed and not raw_candidates:
            existing_frames = (
                db.query(VideoFrame)
                .filter(VideoFrame.lecture_id == lecture.id)
                .order_by(VideoFrame.timestamp_sec.asc())
                .all()
            )
            for ef in existing_frames:
                raw_candidates.append(
                    type("Cand", (), {
                        "frame_index": ef.frame_index,
                        "timestamp_sec": ef.timestamp_sec,
                        "raw_image_path": ef.raw_image_path,
                        "sharpness": ef.sharpness_score * 320.0,
                    })()
                )

        # Deduplicate raw candidates across chunk boundaries and analyze board/occlusion/quality
        processed_records: List[Dict[str, Any]] = []
        reference_clear_bgr = None

        for idx, cand in enumerate(raw_candidates):
            img = cv2.imread(cand.raw_image_path)
            if img is None:
                continue

            rect_path = rectified_dir / f"rect_{idx:05d}.png"
            det = detect_and_rectify_boards(img, output_rectified_path=rect_path, manual_roi=lecture.manual_roi_json)
            primary_img = det.regions[0].rectified_image if det.regions else img
            board_type = det.regions[0].board_type if det.regions else "no_board"
            board_conf = det.regions[0].confidence if det.regions else 0.0

            mask_path = masks_dir / f"mask_{idx:05d}.png"
            occ = detect_teacher_occlusion(
                primary_img,
                reference_bgr=reference_clear_bgr,
                board_type=board_type,
                mask_output_path=mask_path,
            )
            if occ.occlusion_ratio < 0.05 and det.board_detected:
                reference_clear_bgr = primary_img.copy()

            enh_path = enhanced_dir / f"enh_{idx:05d}.png"
            enh = enhance_board_image(primary_img, board_type=board_type, output_path=enh_path)
            q_scores = score_frame_quality(primary_img, board_conf, occ.occlusion_ratio, enh.glare_ratio)
            dhash = compute_dhash(primary_img)

            vf = VideoFrame(
                lecture_id=lecture.id,
                job_id=job.id,
                frame_index=idx,
                timestamp_sec=cand.timestamp_sec,
                raw_image_path=cand.raw_image_path,
                enhanced_image_path=enh.enhanced_path,
                rectified_image_path=det.primary_rectified_path,
                perceptual_hash=dhash,
                sharpness_score=q_scores.sharpness_score,
                blur_score=q_scores.blur_score,
                visibility_score=q_scores.visibility_score,
                occlusion_ratio=q_scores.occlusion_ratio,
                contrast_score=q_scores.contrast_score,
                glare_score=q_scores.glare_score,
                readability_score=q_scores.text_readability,
                overall_quality_score=q_scores.overall_quality_score,
                is_keyframe=True,
                board_detected=det.board_detected,
            )
            db.add(vf)
            db.flush()

            for reg in det.regions:
                db.add(
                    BoardRegion(
                        frame_id=vf.id,
                        region_index=reg.region_index,
                        bbox_json=reg.bbox,
                        polygon_json=reg.polygon,
                        homography_json=reg.homography,
                        board_type=reg.board_type,
                        occlusion_mask_path=occ.mask_path,
                        confidence=reg.confidence,
                    )
                )

            processed_records.append(
                {
                    "vf": vf,
                    "primary_img": primary_img,
                    "enhanced_img": enh.enhanced_image,
                    "occ": occ,
                    "det": det,
                    "q_scores": q_scores,
                }
            )

        job.extracted_frame_count = len(processed_records)
        db.commit()

        # Cross-frame occlusion recovery pass
        for idx, rec in enumerate(processed_records):
            if rec["occ"].occlusion_ratio > 0.08:
                neighbors = []
                for n_idx in (idx - 1, idx + 1, idx - 2, idx + 2):
                    if 0 <= n_idx < len(processed_records):
                        n_rec = processed_records[n_idx]
                        neighbors.append((n_rec["primary_img"], n_rec["occ"].occlusion_mask, n_rec["vf"].timestamp_sec))
                recovered_bgr, was_rec, _used_ts = recover_occluded_regions(
                    rec["primary_img"], rec["occ"].occlusion_mask, neighbors
                )
                if was_rec and rec["vf"].rectified_image_path:
                    cv2.imwrite(rec["vf"].rectified_image_path, recovered_bgr)
                    enh_rec = enhance_board_image(
                        recovered_bgr,
                        board_type=rec["det"].regions[0].board_type if rec["det"].regions else "whiteboard",
                        output_path=Path(rec["vf"].enhanced_image_path) if rec["vf"].enhanced_image_path else None,
                    )
                    rec["primary_img"] = recovered_bgr
                    rec["enhanced_img"] = enh_rec.enhanced_image

        # Stage 5: OCR & Multimodal Vision Recognition
        _update_stage(db, job, "Recognizing handwritten content.", 52.0)
        orchestrator = RecognitionOrchestrator()
        observations: List[FrameObservation] = []
        ocr_calls = 0
        vision_calls = 0
        total_ai_cost = 0.0
        last_dhash = None

        for idx, rec in enumerate(processed_records):
            if _is_cancelled(db, job_id):
                return {"status": "cancelled"}

            vf: VideoFrame = rec["vf"]
            if not vf.board_detected:
                observations.append(
                    FrameObservation(
                        frame_id=vf.id,
                        frame_index=vf.frame_index,
                        timestamp_sec=vf.timestamp_sec,
                        image_path=vf.raw_image_path,
                        rectified_image=rec["primary_img"],
                        board_detected=False,
                        occlusion_ratio=vf.occlusion_ratio,
                        overall_quality=vf.overall_quality_score,
                        lines=[],
                    )
                )
                continue

            # Skip OCR API calls when perceptual hash is identical to immediately preceding frame
            if last_dhash is not None and vf.perceptual_hash == last_dhash and observations:
                observations.append(
                    FrameObservation(
                        frame_id=vf.id,
                        frame_index=vf.frame_index,
                        timestamp_sec=vf.timestamp_sec,
                        image_path=vf.rectified_image_path or vf.raw_image_path,
                        rectified_image=rec["primary_img"],
                        board_detected=True,
                        occlusion_ratio=vf.occlusion_ratio,
                        overall_quality=vf.overall_quality_score,
                        lines=observations[-1].lines,
                    )
                )
                continue

            # Enforce configurable AI cost ceiling before cloud VLM calls
            if total_ai_cost >= job.cost_ceiling_usd:
                job.status = "paused"
                job.current_stage = "Paused: AI cost ceiling reached."
                job.actual_cost_usd = round(total_ai_cost, 4)
                db.commit()
                return {"status": "paused", "cost_usd": total_ai_cost}

            img_for_ocr = vf.enhanced_image_path or vf.rectified_image_path or vf.raw_image_path
            recog = orchestrator.recognize_frame(
                image_path=img_for_ocr,
                timestamp_sec=vf.timestamp_sec,
                frame_id=vf.id,
                language_hint=lecture.language,
                extraction_mode=lecture.extraction_mode,
                high_resolution=(lecture.quality_preset == "high_fidelity"),
                quality_sharpness=vf.sharpness_score,
            )
            last_dhash = vf.perceptual_hash
            if recog.provider_used in {"gemini_vision", "openai_vision"}:
                vision_calls += 1
            else:
                ocr_calls += 1
            total_ai_cost += recog.cost_usd

            db.add(
                AIProviderRequest(
                    job_id=job.id,
                    provider=recog.provider_used,
                    model_version=recog.model_version,
                    cache_key=hashlib.sha256(f"{vf.perceptual_hash}:{lecture.extraction_mode}".encode()).hexdigest(),
                    cache_hit=recog.cache_hit,
                    prompt_tokens=recog.prompt_tokens,
                    completion_tokens=recog.completion_tokens,
                    cost_usd=recog.cost_usd,
                    latency_ms=recog.latency_ms,
                    status="success",
                )
            )

            # Stage 7: Diagram extraction on unique board states
            text_boxes = [ln.bbox for ln in recog.lines]
            diags = extract_diagram_regions(
                rec["primary_img"],
                output_dir=diagrams_dir,
                frame_tag=f"f_{vf.frame_index:04d}",
                text_bboxes=text_boxes,
            )
            diag_dicts = [
                {
                    "diagram_type": d.diagram_type,
                    "bbox": d.bbox,
                    "crop_image_path": d.crop_image_path,
                    "svg_markup": d.svg_markup,
                    "labels": d.labels,
                    "confidence": d.confidence,
                }
                for d in diags
            ]

            observations.append(
                FrameObservation(
                    frame_id=vf.id,
                    frame_index=vf.frame_index,
                    timestamp_sec=vf.timestamp_sec,
                    image_path=vf.rectified_image_path or vf.raw_image_path,
                    rectified_image=rec["primary_img"],
                    board_detected=True,
                    occlusion_ratio=vf.occlusion_ratio,
                    overall_quality=vf.overall_quality_score,
                    lines=recog.lines,
                    diagrams=diag_dicts,
                )
            )

            if len(processed_records) > 0:
                _update_stage(db, job, "Recognizing handwritten content.", 52.0 + 18.0 * (idx + 1) / len(processed_records))

        # Optional audio transcription ONLY for Mode C (Complete Lecture)
        spoken_segments = []
        if lecture.extraction_mode == "complete_lecture" and (job.checkpoint_json or {}).get("enable_audio_transcription", True):
            spoken_segments = transcribe_lecture_audio(video_path)

        # Stage 6: Temporal Board Reconstruction
        _update_stage(db, job, "Reconstructing mathematical steps.", 74.0)
        recon_engine = TemporalBoardReconstructionEngine()
        recon = recon_engine.reconstruct(
            observations=observations,
            extraction_mode=lecture.extraction_mode,
            spoken_segments=spoken_segments,
        )

        # Persist board states & events
        for st in recon.states:
            db.add(
                BoardState(
                    lecture_id=lecture.id,
                    state_index=st.state_index,
                    timestamp_start=st.timestamp_start,
                    timestamp_end=st.timestamp_end,
                    representative_frame_id=st.representative_frame_id,
                    ssim_to_prev=st.ssim_to_prev,
                    state_hash=st.state_hash,
                    active_blocks_json=st.active_block_ids,
                )
            )
        for ev in recon.events:
            db.add(
                BoardEvent(
                    lecture_id=lecture.id,
                    job_id=job.id,
                    event_index=ev.event_index,
                    event_type=ev.event_type,
                    timestamp_sec=ev.timestamp_sec,
                    frame_id=ev.frame_id,
                    bbox_json=ev.bbox,
                    confidence=ev.confidence,
                    recognized_text=ev.recognized_text,
                    latex=ev.latex,
                    payload_json=ev.payload,
                )
            )

        _update_stage(db, job, "Extracting diagrams.", 82.0)

        # Stage 8: Second-Pass Verification
        _update_stage(db, job, "Verifying source content.", 87.0)
        board_detected_frames = sum(1 for o in observations if o.board_detected)
        verif = verify_reconstructed_blocks(
            blocks=recon.blocks,
            total_frames=len(observations),
            board_detected_frames=board_detected_frames,
            deduplicated_count=recon.deduplicated_count,
            erasure_count=recon.erasure_count,
        )

        # Stage 9: Persist Extracted Blocks, Equations, Diagrams, and Document
        _update_stage(db, job, "Organizing notes.", 91.0)
        doc = db.query(Document).filter(Document.lecture_id == lecture.id).first()
        if not doc:
            doc = Document(
                lecture_id=lecture.id,
                user_id=lecture.user_id,
                title=lecture.title,
                extraction_mode=lecture.extraction_mode,
                quality_metrics_json=verif.quality_metrics,
                is_locked=False,
            )
            db.add(doc)
            db.flush()
        else:
            doc.extraction_mode = lecture.extraction_mode
            doc.quality_metrics_json = verif.quality_metrics
            doc.current_version += 1

        eq_count = 0
        persisted_blocks: List[ExtractedBlock] = []
        diagrams_by_block: Dict[str, Diagram] = {}

        for blk in recon.blocks:
            is_low = blk.block_id in verif.low_confidence_block_ids
            eb = ExtractedBlock(
                lecture_id=lecture.id,
                document_id=doc.id,
                block_id=blk.block_id,
                block_type=blk.block_type,
                original_text=blk.original_text,
                latex=blk.latex,
                language=blk.language,
                timestamp_start=blk.timestamp_start,
                timestamp_end=blk.timestamp_end,
                bbox_json=blk.bounding_box,
                reading_order=blk.reading_order,
                confidence=blk.confidence,
                source_frame_id=blk.source_frame_id,
                source_image_reference=blk.source_image_reference,
                uncertain_regions_json=blk.uncertain_regions,
                previous_block_reference=blk.previous_block_reference,
                is_low_confidence=is_low,
                needs_review=is_low,
                verification_status="unclear" if "[UNCLEAR" in blk.original_text else ("flagged" if is_low else "verified"),
                verification_notes=verif.sympy_warnings.get(blk.block_id),
            )
            db.add(eb)
            db.flush()
            persisted_blocks.append(eb)

            if blk.block_type in {"equation", "solution_step"} or blk.latex:
                eq_count += 1
                db.add(
                    Equation(
                        lecture_id=lecture.id,
                        block_id=eb.id,
                        latex=blk.latex or blk.original_text,
                        raw_text=blk.original_text,
                        sympy_valid=(blk.block_id not in verif.sympy_warnings),
                        sympy_warning=verif.sympy_warnings.get(blk.block_id),
                        step_order=blk.reading_order,
                        timestamp_sec=blk.timestamp_start,
                        confidence=blk.confidence,
                    )
                )

            if blk.diagram_payload:
                diag_row = Diagram(
                    lecture_id=lecture.id,
                    block_id=eb.id,
                    diagram_type=blk.diagram_payload.get("diagram_type", "diagram"),
                    crop_image_path=blk.diagram_payload["crop_image_path"],
                    svg_markup=blk.diagram_payload.get("svg_markup"),
                    labels_json=blk.diagram_payload.get("labels", []),
                    timestamp_sec=blk.timestamp_start,
                    confidence=float(blk.diagram_payload.get("confidence", 0.78)),
                )
                db.add(diag_row)
                db.flush()
                diagrams_by_block[eb.id] = diag_row

        doc.content_json = _build_tiptap_doc(doc.title, persisted_blocks, diagrams_by_block)
        exporter = DocumentExporter()
        doc.markdown_content = exporter._build_markdown(doc, lecture, persisted_blocks, True, False)
        doc.plain_text = exporter._build_plain_text(doc, lecture, persisted_blocks, True, False)
        db.add(
            DocumentVersion(
                document_id=doc.id,
                version_number=doc.current_version,
                edited_by=lecture.user_id,
                content_json=doc.content_json,
                change_summary="Automated visual board extraction",
                audit_diff_json={"blocks_extracted": len(persisted_blocks)},
            )
        )

        # Stage 10: Generate default PDF automatically
        _update_stage(db, job, "Generating PDF.", 95.0)
        export_dir = settings.storage_path / "exports" / doc.id
        frames_list = [r["vf"] for r in processed_records]
        export_res = exporter.render(
            document=doc,
            lecture=lecture,
            blocks=persisted_blocks,
            frames=frames_list,
            diagrams_by_block=diagrams_by_block,
            output_dir=export_dir,
            export_format="pdf",
            template_name=lecture.pdf_template or "academic_notes",
            page_size="A4",
            preview_only=doc.is_locked,
        )
        pdf_bytes = Path(export_res.file_path).read_bytes()
        db.add(
            PdfExport(
                document_id=doc.id,
                user_id=lecture.user_id,
                export_format="pdf",
                template_name=lecture.pdf_template or "academic_notes",
                page_size="A4",
                file_path=export_res.file_path,
                file_size_bytes=len(pdf_bytes),
                page_count=export_res.page_count,
                sha256=hashlib.sha256(pdf_bytes).hexdigest(),
                is_preview_only=doc.is_locked,
            )
        )

        # Record Usage & Finalize Job
        duration_min = max(0.05, meta.duration_seconds / 60.0)
        db.add(
            UsageRecord(
                user_id=lecture.user_id,
                job_id=job.id,
                video_minutes=round(duration_min, 3),
                frames_processed=len(processed_records),
                ocr_calls=ocr_calls,
                vision_calls=vision_calls,
                gpu_seconds=0.0,
                storage_bytes=len(pdf_bytes) + (lecture.source.file_size_bytes or 0),
                total_cost_usd=round(total_ai_cost, 6),
            )
        )

        job.detected_block_count = len(persisted_blocks)
        job.detected_equation_count = eq_count
        job.actual_credits = job.estimated_credits
        job.actual_cost_usd = round(total_ai_cost, 4)
        job.status = "completed"
        job.current_stage = "Completed."
        job.progress_percent = 100.0
        job.completed_at = datetime.now(timezone.utc)
        lecture.status = "completed"

        db.add(
            Notification(
                user_id=lecture.user_id,
                title=f"Notes Ready: {lecture.title[:80]}",
                body=f"Extracted {len(persisted_blocks)} board blocks ({eq_count} equations) and generated your PDF.",
                kind="success",
                link_url=f"/workspace/documents/{doc.id}",
            )
        )
        db.commit()

        return {
            "status": "completed",
            "job_id": job.id,
            "document_id": doc.id,
            "blocks": len(persisted_blocks),
            "equations": eq_count,
        }

    except Exception as exc:
        logger.exception("Pipeline error for job_id=%s", job_id)
        try:
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if job:
                job.status = "failed"
                job.current_stage = "Failed."
                job.error_message = str(exc)[:1000]
                lec = db.query(Lecture).filter(Lecture.id == job.lecture_id).first()
                if lec:
                    lec.status = "failed"
                # Refund reserved credits on unexpected processing failure
                if job.estimated_credits > 0 and job.actual_credits == 0:
                    user = db.query(User).filter(User.id == job.user_id).first()
                    if user:
                        user.credit_balance += job.estimated_credits
                        db.add(
                            CreditTransaction(
                                user_id=user.id,
                                job_id=job.id,
                                delta_credits=job.estimated_credits,
                                balance_after=user.credit_balance,
                                tx_type="job_refund",
                                description="Automatic credit refund after job failure",
                            )
                        )
                db.commit()
        except Exception:
            pass
        return {"status": "failed", "error": str(exc)}
    finally:
        db.close()
