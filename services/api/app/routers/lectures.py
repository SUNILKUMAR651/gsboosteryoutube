"""Lecture validation, upload, CRUD, processing dispatch, SSE job telemetry, and secure media routes."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from services.api.app.core.config import get_settings
from services.api.app.core.database import SessionLocal, get_db
from services.api.app.core.deps import ensure_owner_or_admin, get_current_user, record_audit
from services.api.app.core.security import validate_safe_external_url
from services.api.app.models import (
    BoardEvent,
    CreditTransaction,
    Diagram,
    Document,
    ExtractedBlock,
    Lecture,
    LectureSource,
    ProcessingChunk,
    ProcessingJob,
    User,
    VideoFrame,
)
from services.api.app.schemas.common import (
    CreateLectureRequest,
    ProcessLectureRequest,
    UpdateLectureRequest,
    ValidateLectureRequest,
    ValidateLectureResponse,
)
from services.api.app.services.youtube_service import inspect_youtube_source
from services.vision.ingestion import inspect_video_ffprobe

router = APIRouter(tags=["Lectures & Processing"])


def _estimate_credits_and_cost(duration_seconds: float, quality_preset: str = "balanced") -> tuple[int, float]:
    minutes = max(1.0, duration_seconds / 60.0) if duration_seconds > 0 else 5.0
    mult = {"fast": 1, "balanced": 2, "high_fidelity": 4}.get(quality_preset, 2)
    credits = max(1, int(round(minutes * mult)))
    est_cost = round(minutes * 0.008 * mult, 4)
    return credits, est_cost


def _check_video_magic_bytes(header: bytes, ext: str) -> bool:
    """Verify container magic bytes for MP4, MOV, MKV, and WebM."""
    if len(header) < 12:
        return False
    # MP4 / MOV: 'ftyp' at byte offset 4
    if ext in {".mp4", ".mov"}:
        if header[4:8] == b"ftyp" or header[4:8] in {b"moov", b"mdat", b"wide", b"free"}:
            return True
    # MKV / WebM: EBML header 0x1A 0x45 0xDF 0xA3
    if ext in {".mkv", ".webm"}:
        if header[:4] == b"\x1a\x45\xdf\xa3":
            return True
    return False


@router.post("/api/v1/lectures/validate", response_model=ValidateLectureResponse)
async def validate_lecture_source(
    payload: ValidateLectureRequest,
    _user: User = Depends(get_current_user),
):
    settings = get_settings()
    if payload.source_type in {"youtube_video", "youtube_short", "youtube_playlist"}:
        if not payload.url:
            raise HTTPException(status_code=400, detail="YouTube URL is required.")
        yt = await inspect_youtube_source(payload.url)
        credits, est_cost = _estimate_credits_and_cost(yt.duration_seconds)
        return ValidateLectureResponse(
            valid=yt.valid,
            source_type=yt.source_type,
            external_video_id=yt.video_id or yt.playlist_id,
            title=yt.title,
            channel_name=yt.channel_name,
            thumbnail_url=yt.thumbnail_url,
            duration_seconds=yt.duration_seconds,
            estimated_credits=credits,
            estimated_cost_usd=est_cost,
            direct_processing_available=yt.direct_processing_available,
            availability_message=yt.message,
            requires_upload_fallback=yt.requires_upload_fallback,
        )

    if payload.source_type == "cloud_url":
        if not payload.url:
            raise HTTPException(status_code=400, detail="Authorized cloud video URL is required.")
        cleaned = validate_safe_external_url(payload.url)
        credits, est_cost = _estimate_credits_and_cost(payload.duration_seconds or 600.0)
        return ValidateLectureResponse(
            valid=True,
            source_type="cloud_url",
            title=Path(cleaned.split("?")[0]).name or "Cloud Lecture Video",
            duration_seconds=payload.duration_seconds or 0.0,
            estimated_credits=credits,
            estimated_cost_usd=est_cost,
            direct_processing_available=True,
            availability_message="Authorized cloud URL validated against SSRF policies.",
            requires_upload_fallback=False,
        )

    # Local upload validation
    if payload.file_name:
        ext = Path(payload.file_name).suffix.lower()
        if ext not in settings.allowed_extensions_list:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file extension '{ext}'. Allowed: {', '.join(settings.allowed_extensions_list)}",
            )
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if payload.file_size_bytes and payload.file_size_bytes > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds upload limit of {settings.MAX_UPLOAD_MB} MB.")

    credits, est_cost = _estimate_credits_and_cost(payload.duration_seconds or 300.0)
    return ValidateLectureResponse(
        valid=True,
        source_type="local_upload",
        title=Path(payload.file_name or "lecture.mp4").stem,
        duration_seconds=payload.duration_seconds or 0.0,
        estimated_credits=credits,
        estimated_cost_usd=est_cost,
        direct_processing_available=True,
        availability_message="Local lecture file ready for authorized upload.",
        requires_upload_fallback=False,
    )


@router.post("/api/v1/uploads", status_code=status.HTTP_201_CREATED)
async def upload_lecture_video(
    request: Request,
    file: UploadFile = File(...),
    rights_confirmed: bool = Form(default=False),
    title: Optional[str] = Form(default=None),
    subject: str = Form(default="General"),
    language: str = Form(default="auto"),
    extraction_mode: str = Form(default="board_exact"),
    pdf_template: str = Form(default="academic_notes"),
    quality_preset: str = Form(default="balanced"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not rights_confirmed:
        raise HTTPException(
            status_code=400,
            detail="You must confirm that you own or have permission to process this lecture video.",
        )

    settings = get_settings()
    orig_name = file.filename or "lecture.mp4"
    ext = Path(orig_name).suffix.lower()
    if ext not in settings.allowed_extensions_list:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format '{ext}'. Allowed: {', '.join(settings.allowed_extensions_list)}",
        )

    upload_dir = settings.storage_path / "uploads" / current_user.id
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid.uuid4())
    dest_path = upload_dir / f"{file_id}{ext}"

    hasher = hashlib.sha256()
    total_bytes = 0
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    first_chunk = True

    try:
        with open(dest_path, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                if first_chunk:
                    first_chunk = False
                    if not _check_video_magic_bytes(chunk[:32], ext):
                        raise HTTPException(
                            status_code=400,
                            detail=f"File content does not match valid {ext} video container headers.",
                        )
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(status_code=413, detail="Uploaded file exceeds size limit.")
                hasher.update(chunk)
                out.write(chunk)
    except Exception:
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        raise

    if total_bytes == 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    source_hash = hasher.hexdigest()
    probe = inspect_video_ffprobe(str(dest_path))

    source = LectureSource(
        source_type="local_upload",
        file_path=str(dest_path),
        file_size_bytes=total_bytes,
        mime_type=file.content_type or f"video/{ext.lstrip('.')}",
        duration_seconds=probe.duration_seconds,
        source_hash=source_hash,
        rights_confirmed=True,
        metadata_json={
            "original_filename": Path(orig_name).name,
            "width": probe.width,
            "height": probe.height,
            "fps": probe.fps,
            "codec": probe.codec,
            "rotation": probe.rotation,
        },
    )
    db.add(source)
    db.flush()

    lecture = Lecture(
        user_id=current_user.id,
        source_id=source.id,
        title=(title or Path(orig_name).stem)[:300],
        subject=subject,
        language=language,
        extraction_mode=extraction_mode,
        pdf_template=pdf_template,
        quality_preset=quality_preset,
        status="uploaded",
        metadata_json={"source_metadata": source.metadata_json},
    )
    db.add(lecture)
    record_audit(
        db,
        "lecture.uploaded",
        "lecture",
        lecture.id,
        actor_user_id=current_user.id,
        request=request,
        details={"file_size_bytes": total_bytes, "duration_seconds": probe.duration_seconds},
    )
    db.commit()
    db.refresh(lecture)

    est_credits, est_cost = _estimate_credits_and_cost(probe.duration_seconds, quality_preset)
    return {
        "source_id": source.id,
        "lecture_id": lecture.id,
        "title": lecture.title,
        "duration_seconds": probe.duration_seconds,
        "width": probe.width,
        "height": probe.height,
        "fps": probe.fps,
        "source_hash": source_hash,
        "estimated_credits": est_credits,
        "estimated_cost_usd": est_cost,
    }


@router.post("/api/v1/lectures", status_code=status.HTTP_201_CREATED)
async def create_lecture(
    payload: CreateLectureRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not payload.rights_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Please confirm that you have permission to process this lecture content.",
        )

    if payload.source_id:
        source = db.query(LectureSource).filter(LectureSource.id == payload.source_id).first()
        if not source:
            raise HTTPException(status_code=404, detail="Referenced source not found.")
    else:
        meta: dict = {}
        ext_id = None
        thumb = None
        channel = None
        duration = 0.0
        cleaned_url = None
        if payload.source_type in {"youtube_video", "youtube_short", "youtube_playlist"} and payload.source_url:
            yt = await inspect_youtube_source(payload.source_url)
            cleaned_url = payload.source_url.strip()
            ext_id = yt.video_id or yt.playlist_id
            thumb = yt.thumbnail_url
            channel = yt.channel_name
            duration = yt.duration_seconds
            meta = {"youtube_availability": yt.message}
        elif payload.source_type == "cloud_url" and payload.source_url:
            cleaned_url = validate_safe_external_url(payload.source_url)

        source = LectureSource(
            source_type=payload.source_type,
            source_url=cleaned_url,
            external_video_id=ext_id,
            channel_name=channel,
            thumbnail_url=thumb,
            duration_seconds=duration,
            rights_confirmed=True,
            metadata_json=meta,
        )
        db.add(source)
        db.flush()

    lecture = Lecture(
        user_id=current_user.id,
        project_id=payload.project_id,
        folder_id=payload.folder_id,
        source_id=source.id,
        title=payload.title.strip(),
        subject=payload.subject,
        language=payload.language,
        extraction_mode=payload.extraction_mode,
        pdf_template=payload.pdf_template,
        quality_preset=payload.quality_preset,
        manual_roi_json=payload.manual_roi,
        status="ready" if source.file_path else "awaiting_media",
    )
    db.add(lecture)
    record_audit(db, "lecture.created", "lecture", lecture.id, actor_user_id=current_user.id, request=request)
    db.commit()
    db.refresh(lecture)

    return {
        "id": lecture.id,
        "title": lecture.title,
        "subject": lecture.subject,
        "extraction_mode": lecture.extraction_mode,
        "status": lecture.status,
        "source_id": lecture.source_id,
        "created_at": lecture.created_at.isoformat(),
    }


@router.get("/api/v1/lectures")
def list_lectures(
    q: Optional[str] = Query(default=None),
    subject: Optional[str] = Query(default=None),
    favorite: Optional[bool] = Query(default=None),
    trashed: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Lecture).filter(Lecture.user_id == current_user.id, Lecture.is_trashed == trashed)
    if q:
        query = query.filter(Lecture.title.ilike(f"%{q.strip()}%"))
    if subject:
        query = query.filter(Lecture.subject == subject)
    if favorite is not None:
        query = query.filter(Lecture.is_favorite == favorite)

    total = query.count()
    items = query.order_by(Lecture.updated_at.desc()).offset(offset).limit(limit).all()

    results = []
    for lec in items:
        latest_job = (
            db.query(ProcessingJob)
            .filter(ProcessingJob.lecture_id == lec.id)
            .order_by(ProcessingJob.created_at.desc())
            .first()
        )
        doc = (
            db.query(Document)
            .filter(Document.lecture_id == lec.id)
            .order_by(Document.created_at.desc())
            .first()
        )
        results.append(
            {
                "id": lec.id,
                "title": lec.title,
                "subject": lec.subject,
                "language": lec.language,
                "extraction_mode": lec.extraction_mode,
                "pdf_template": lec.pdf_template,
                "quality_preset": lec.quality_preset,
                "status": lec.status,
                "is_favorite": lec.is_favorite,
                "is_trashed": lec.is_trashed,
                "duration_seconds": lec.source.duration_seconds if lec.source else 0.0,
                "source_type": lec.source.source_type if lec.source else "local_upload",
                "thumbnail_url": lec.source.thumbnail_url if lec.source else None,
                "latest_job_id": latest_job.id if latest_job else None,
                "latest_job_status": latest_job.status if latest_job else None,
                "document_id": doc.id if doc else None,
                "created_at": lec.created_at.isoformat(),
                "updated_at": lec.updated_at.isoformat(),
            }
        )

    return {"total": total, "items": results}


@router.get("/api/v1/lectures/{lecture_id}")
def get_lecture(
    lecture_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lec = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lec:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    ensure_owner_or_admin(lec.user_id, current_user)

    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.lecture_id == lec.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    doc = db.query(Document).filter(Document.lecture_id == lec.id).order_by(Document.created_at.desc()).first()
    events = (
        db.query(BoardEvent)
        .filter(BoardEvent.lecture_id == lec.id)
        .order_by(BoardEvent.event_index.asc())
        .limit(200)
        .all()
    )
    frames = (
        db.query(VideoFrame)
        .filter(VideoFrame.lecture_id == lec.id)
        .order_by(VideoFrame.timestamp_sec.asc())
        .limit(200)
        .all()
    )

    return {
        "id": lec.id,
        "title": lec.title,
        "subject": lec.subject,
        "language": lec.language,
        "extraction_mode": lec.extraction_mode,
        "pdf_template": lec.pdf_template,
        "quality_preset": lec.quality_preset,
        "status": lec.status,
        "is_favorite": lec.is_favorite,
        "is_trashed": lec.is_trashed,
        "manual_roi": lec.manual_roi_json,
        "source": {
            "id": lec.source.id,
            "source_type": lec.source.source_type,
            "source_url": lec.source.source_url,
            "external_video_id": lec.source.external_video_id,
            "channel_name": lec.source.channel_name,
            "thumbnail_url": lec.source.thumbnail_url,
            "duration_seconds": lec.source.duration_seconds,
            "has_local_media": bool(lec.source.file_path and Path(lec.source.file_path).exists()),
            "metadata": lec.source.metadata_json,
        },
        "latest_job": (
            {
                "id": latest_job.id,
                "status": latest_job.status,
                "current_stage": latest_job.current_stage,
                "progress_percent": latest_job.progress_percent,
                "extracted_frame_count": latest_job.extracted_frame_count,
                "detected_block_count": latest_job.detected_block_count,
                "detected_equation_count": latest_job.detected_equation_count,
                "completed_chunks": latest_job.completed_chunks,
                "total_chunks": latest_job.total_chunks,
                "error_message": latest_job.error_message,
            }
            if latest_job
            else None
        ),
        "document_id": doc.id if doc else None,
        "frames": [
            {
                "id": f.id,
                "frame_index": f.frame_index,
                "timestamp_sec": f.timestamp_sec,
                "overall_quality_score": f.overall_quality_score,
                "occlusion_ratio": f.occlusion_ratio,
                "board_detected": f.board_detected,
                "image_url": f"/api/v1/media/frames/{f.id}",
            }
            for f in frames
        ],
        "events": [
            {
                "id": e.id,
                "event_index": e.event_index,
                "event_type": e.event_type,
                "timestamp_sec": e.timestamp_sec,
                "frame_id": e.frame_id,
                "confidence": e.confidence,
                "recognized_text": e.recognized_text,
                "latex": e.latex,
            }
            for e in events
        ],
    }


@router.patch("/api/v1/lectures/{lecture_id}")
def update_lecture(
    lecture_id: str,
    payload: UpdateLectureRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lec = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lec:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    ensure_owner_or_admin(lec.user_id, current_user)

    for field in ("title", "subject", "language", "extraction_mode", "pdf_template", "quality_preset", "project_id", "folder_id", "is_favorite"):
        val = getattr(payload, field)
        if val is not None:
            setattr(lec, field, val)
    if payload.manual_roi is not None:
        lec.manual_roi_json = payload.manual_roi
    if payload.is_trashed is not None:
        lec.is_trashed = payload.is_trashed
        lec.trashed_at = datetime.now(timezone.utc) if payload.is_trashed else None

    db.commit()
    return {"id": lec.id, "updated": True}


@router.delete("/api/v1/lectures/{lecture_id}")
def delete_lecture(
    lecture_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lec = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lec:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    ensure_owner_or_admin(lec.user_id, current_user)

    # Clean up stored files owned by this lecture
    settings = get_settings()
    job_artifacts_dir = settings.storage_path / "lectures" / lec.id
    if job_artifacts_dir.exists():
        shutil.rmtree(job_artifacts_dir, ignore_errors=True)
    if lec.source and lec.source.file_path:
        Path(lec.source.file_path).unlink(missing_ok=True)

    record_audit(db, "lecture.deleted", "lecture", lec.id, actor_user_id=current_user.id, request=request)
    db.delete(lec)
    db.commit()
    return {"deleted": True}


@router.post("/api/v1/lectures/{lecture_id}/process", status_code=status.HTTP_202_ACCEPTED)
def start_lecture_processing(
    lecture_id: str,
    payload: ProcessLectureRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from services.worker.runner import dispatch_processing_job

    settings = get_settings()
    lec = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lec:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    ensure_owner_or_admin(lec.user_id, current_user)

    if not lec.source or not lec.source.rights_confirmed:
        raise HTTPException(status_code=400, detail="Rights confirmation is required before processing.")
    if not lec.source.file_path or not Path(lec.source.file_path).exists():
        if lec.source.source_type in {"youtube_video", "youtube_short", "youtube_playlist"}:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Direct YouTube stream downloading is unavailable under platform compliance. "
                    "Please upload an authorized lecture video file to process this lecture."
                ),
            )
        raise HTTPException(status_code=400, detail="Lecture media file is missing. Please upload a valid video.")

    if payload.extraction_mode:
        lec.extraction_mode = payload.extraction_mode
    if payload.quality_preset:
        lec.quality_preset = payload.quality_preset
    if payload.pdf_template:
        lec.pdf_template = payload.pdf_template
    if payload.manual_roi is not None:
        lec.manual_roi_json = payload.manual_roi

    est_credits, est_cost = _estimate_credits_and_cost(lec.source.duration_seconds, lec.quality_preset)
    if current_user.credit_balance < est_credits and current_user.role not in {"administrator", "super_administrator"}:
        raise HTTPException(
            status_code=402,
            detail=f"Insufficient credits: requires {est_credits}, available {current_user.credit_balance}.",
        )

    # Reserve credits transactionally
    current_user.credit_balance = max(0, current_user.credit_balance - est_credits)
    chunk_seconds = 120.0
    duration = max(1.0, lec.source.duration_seconds)
    total_chunks = max(1, int((duration + chunk_seconds - 1) // chunk_seconds))

    job = ProcessingJob(
        lecture_id=lec.id,
        user_id=current_user.id,
        status="queued",
        current_stage="Validating lecture.",
        progress_percent=2.0,
        total_chunks=total_chunks,
        estimated_credits=est_credits,
        estimated_cost_usd=est_cost,
        cost_ceiling_usd=payload.cost_ceiling_usd or settings.AI_MAX_COST_USD_PER_LECTURE,
        checkpoint_json={"enable_audio_transcription": bool(payload.enable_audio_transcription)},
    )
    db.add(job)
    db.flush()

    for idx in range(total_chunks):
        start_s = idx * chunk_seconds
        end_s = min(duration, (idx + 1) * chunk_seconds)
        db.add(ProcessingChunk(job_id=job.id, chunk_index=idx, start_sec=start_s, end_sec=end_s, status="pending"))

    db.add(
        CreditTransaction(
            user_id=current_user.id,
            job_id=job.id,
            delta_credits=-est_credits,
            balance_after=current_user.credit_balance,
            tx_type="job_reserve",
            description=f"Reserved {est_credits} credits for lecture '{lec.title[:80]}'",
        )
    )
    lec.status = "processing"
    record_audit(db, "job.started", "processing_job", job.id, actor_user_id=current_user.id, request=request)
    db.commit()
    db.refresh(job)

    dispatch_processing_job(job.id)
    return {
        "job_id": job.id,
        "lecture_id": lec.id,
        "status": job.status,
        "current_stage": job.current_stage,
        "estimated_credits": est_credits,
        "remaining_credits": current_user.credit_balance,
    }


@router.get("/api/v1/jobs/{job_id}")
def get_job_status(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    ensure_owner_or_admin(job.user_id, current_user)

    doc = db.query(Document).filter(Document.lecture_id == job.lecture_id).order_by(Document.created_at.desc()).first()
    partial_blocks = (
        db.query(ExtractedBlock)
        .filter(ExtractedBlock.lecture_id == job.lecture_id)
        .order_by(ExtractedBlock.reading_order.asc())
        .limit(20)
        .all()
    )

    elapsed = 0.0
    if job.started_at:
        end_t = job.completed_at or datetime.now(timezone.utc)
        start_t = job.started_at if job.started_at.tzinfo else job.started_at.replace(tzinfo=timezone.utc)
        end_t = end_t if end_t.tzinfo else end_t.replace(tzinfo=timezone.utc)
        elapsed = max(0.0, (end_t - start_t).total_seconds())

    return {
        "id": job.id,
        "lecture_id": job.lecture_id,
        "document_id": doc.id if doc else None,
        "status": job.status,
        "current_stage": job.current_stage,
        "progress_percent": job.progress_percent,
        "processed_duration_seconds": job.processed_duration_seconds,
        "extracted_frame_count": job.extracted_frame_count,
        "detected_block_count": job.detected_block_count,
        "detected_equation_count": job.detected_equation_count,
        "completed_chunks": job.completed_chunks,
        "total_chunks": job.total_chunks,
        "estimated_credits": job.estimated_credits,
        "actual_credits": job.actual_credits,
        "estimated_cost_usd": job.estimated_cost_usd,
        "actual_cost_usd": job.actual_cost_usd,
        "elapsed_seconds": round(elapsed, 1),
        "error_message": job.error_message,
        "partial_blocks": [
            {
                "id": b.id,
                "block_type": b.block_type,
                "original_text": b.original_text,
                "latex": b.latex,
                "timestamp_start": b.timestamp_start,
                "confidence": b.confidence,
            }
            for b in partial_blocks
        ],
    }


@router.get("/api/v1/jobs/{job_id}/events")
async def stream_job_events(
    job_id: str,
    token: Optional[str] = Query(default=None),
):
    """Server-Sent Events stream reporting genuine database progress for a job."""
    from services.api.app.core.security import decode_access_token

    if not token:
        raise HTTPException(status_code=401, detail="Query token required for SSE connection.")
    payload = decode_access_token(token)

    with SessionLocal() as db:
        user = db.query(User).filter(User.id == payload.get("sub")).first()
        if not user:
            raise HTTPException(status_code=401, detail="Invalid user.")
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found.")
        ensure_owner_or_admin(job.user_id, user)

    async def event_generator():
        last_sig = None
        while True:
            session = SessionLocal()
            try:
                j = session.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
                if not j:
                    yield {"event": "error", "data": json.dumps({"detail": "Job removed"})}
                    break
                doc = session.query(Document).filter(Document.lecture_id == j.lecture_id).order_by(Document.created_at.desc()).first()
                elapsed = 0.0
                if j.started_at:
                    end_t = j.completed_at or datetime.now(timezone.utc)
                    start_t = j.started_at if j.started_at.tzinfo else j.started_at.replace(tzinfo=timezone.utc)
                    end_t = end_t if end_t.tzinfo else end_t.replace(tzinfo=timezone.utc)
                    elapsed = max(0.0, (end_t - start_t).total_seconds())

                state = {
                    "id": j.id,
                    "status": j.status,
                    "current_stage": j.current_stage,
                    "progress_percent": j.progress_percent,
                    "processed_duration_seconds": j.processed_duration_seconds,
                    "extracted_frame_count": j.extracted_frame_count,
                    "detected_block_count": j.detected_block_count,
                    "detected_equation_count": j.detected_equation_count,
                    "completed_chunks": j.completed_chunks,
                    "total_chunks": j.total_chunks,
                    "elapsed_seconds": round(elapsed, 1),
                    "document_id": doc.id if doc else None,
                    "error_message": j.error_message,
                }
                sig = json.dumps(state, sort_keys=True)
                if sig != last_sig:
                    last_sig = sig
                    yield {"event": "progress", "data": sig}
                if j.status in {"completed", "failed", "cancelled"}:
                    yield {"event": "done", "data": sig}
                    break
            finally:
                session.close()
            await asyncio.sleep(0.7)

    return EventSourceResponse(event_generator())


@router.post("/api/v1/jobs/{job_id}/cancel")
def cancel_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    ensure_owner_or_admin(job.user_id, current_user)
    if job.status in {"completed", "cancelled"}:
        return {"id": job.id, "status": job.status}
    job.status = "cancelled"
    job.current_stage = "Cancelled by user."
    db.commit()
    return {"id": job.id, "status": job.status}


@router.post("/api/v1/jobs/{job_id}/retry")
def retry_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from services.worker.runner import dispatch_processing_job

    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    ensure_owner_or_admin(job.user_id, current_user)

    job.status = "queued"
    job.error_message = None
    job.current_stage = "Retrying processing job."
    job.progress_percent = 0.0
    job.checkpoint_json = {**(job.checkpoint_json or {}), "resumed": False}
    db.commit()
    dispatch_processing_job(job.id)
    return {"id": job.id, "status": job.status}


@router.post("/api/v1/jobs/{job_id}/resume")
def resume_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from services.worker.runner import dispatch_processing_job

    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    ensure_owner_or_admin(job.user_id, current_user)
    if job.status == "completed":
        return {"id": job.id, "status": "completed"}

    job.status = "queued"
    job.error_message = None
    job.current_stage = "Resuming from checkpoint."
    job.checkpoint_json = {**(job.checkpoint_json or {}), "resumed": True}
    db.commit()
    dispatch_processing_job(job.id)
    return {"id": job.id, "status": job.status}


@router.get("/api/v1/media/frames/{frame_id}")
def get_frame_image(
    frame_id: str,
    variant: str = Query(default="raw"),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Serve a frame image after validating resource ownership via Bearer header or token query."""
    from services.api.app.core.security import decode_access_token

    auth_header = request.headers.get("Authorization", "") if request else ""
    jwt_tok = auth_header.replace("Bearer ", "").strip() if auth_header.startswith("Bearer ") else token
    if not jwt_tok:
        raise HTTPException(status_code=401, detail="Authentication required.")
    claims = decode_access_token(jwt_tok)
    user = db.query(User).filter(User.id == claims.get("sub")).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")

    frame = db.query(VideoFrame).filter(VideoFrame.id == frame_id).first()
    if not frame:
        raise HTTPException(status_code=404, detail="Frame not found.")
    lec = db.query(Lecture).filter(Lecture.id == frame.lecture_id).first()
    if not lec:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    ensure_owner_or_admin(lec.user_id, user)

    path_str = frame.raw_image_path
    if variant == "enhanced" and frame.enhanced_image_path:
        path_str = frame.enhanced_image_path
    elif variant == "rectified" and frame.rectified_image_path:
        path_str = frame.rectified_image_path

    if not path_str or not Path(path_str).exists():
        raise HTTPException(status_code=404, detail="Frame image file missing on disk.")
    return FileResponse(path_str, media_type="image/png")


@router.get("/api/v1/media/diagrams/{diagram_id}")
def get_diagram_image(
    diagram_id: str,
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    request: Request = None,
):
    from services.api.app.core.security import decode_access_token

    auth_header = request.headers.get("Authorization", "") if request else ""
    jwt_tok = auth_header.replace("Bearer ", "").strip() if auth_header.startswith("Bearer ") else token
    if not jwt_tok:
        raise HTTPException(status_code=401, detail="Authentication required.")
    claims = decode_access_token(jwt_tok)
    user = db.query(User).filter(User.id == claims.get("sub")).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")

    diagram = db.query(Diagram).filter(Diagram.id == diagram_id).first()
    if not diagram:
        raise HTTPException(status_code=404, detail="Diagram not found.")
    lec = db.query(Lecture).filter(Lecture.id == diagram.lecture_id).first()
    if not lec:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    ensure_owner_or_admin(lec.user_id, user)

    if not diagram.crop_image_path or not Path(diagram.crop_image_path).exists():
        raise HTTPException(status_code=404, detail="Diagram crop missing.")
    return FileResponse(diagram.crop_image_path, media_type="image/png")
