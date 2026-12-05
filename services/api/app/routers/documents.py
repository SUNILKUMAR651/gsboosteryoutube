"""Document retrieval, TipTap editing with version audit trail, block verification, region re-extraction, and secure export."""

from __future__ import annotations

import hashlib
import secrets
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from services.api.app.core.config import get_settings
from services.api.app.core.database import get_db
from services.api.app.core.deps import ensure_owner_or_admin, get_current_user, record_audit
from services.api.app.core.security import sign_download_token, verify_download_token
from services.api.app.models import (
    Diagram,
    Document,
    DocumentVersion,
    Equation,
    ExtractedBlock,
    Lecture,
    PdfExport,
    User,
    VideoFrame,
)
from services.api.app.schemas.common import (
    DocumentPatchRequest,
    ExportDocumentRequest,
    ReextractRegionRequest,
    VerifyDocumentRequest,
)

router = APIRouter(tags=["Documents & Exports"])


def _serialize_document(db: Session, doc: Document, lecture: Optional[Lecture]) -> dict:
    blocks = (
        db.query(ExtractedBlock)
        .filter(ExtractedBlock.lecture_id == doc.lecture_id)
        .order_by(ExtractedBlock.reading_order.asc())
        .all()
    )
    equations = db.query(Equation).filter(Equation.lecture_id == doc.lecture_id).all()
    eq_by_block = {e.block_id: e for e in equations}
    diagrams = db.query(Diagram).filter(Diagram.lecture_id == doc.lecture_id).all()
    diag_by_block = {d.block_id: d for d in diagrams}

    versions = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version_number.desc())
        .limit(20)
        .all()
    )

    serialized_blocks = []
    for b in blocks:
        eq = eq_by_block.get(b.id)
        diag = diag_by_block.get(b.id)
        serialized_blocks.append(
            {
                "id": b.id,
                "block_id": b.block_id,
                "block_type": b.block_type,
                "original_text": b.original_text,
                "latex": b.latex,
                "language": b.language,
                "timestamp_start": b.timestamp_start,
                "timestamp_end": b.timestamp_end,
                "bounding_box": b.bbox_json,
                "reading_order": b.reading_order,
                "confidence": b.confidence,
                "source_frame_id": b.source_frame_id,
                "source_image_reference": (
                    f"/api/v1/media/frames/{b.source_frame_id}" if b.source_frame_id else b.source_image_reference
                ),
                "uncertain_regions": b.uncertain_regions_json,
                "previous_block_reference": b.previous_block_reference,
                "is_low_confidence": b.is_low_confidence,
                "needs_review": b.needs_review,
                "verification_status": b.verification_status,
                "verification_notes": b.verification_notes,
                "sympy_valid": eq.sympy_valid if eq else None,
                "sympy_warning": eq.sympy_warning if eq else None,
                "diagram_id": diag.id if diag else None,
                "diagram_svg": diag.svg_markup if diag else None,
                "diagram_crop_url": f"/api/v1/media/diagrams/{diag.id}" if diag else None,
            }
        )

    # Server-side lock enforcement: if locked, restrict full export content and flag preview mode
    return {
        "id": doc.id,
        "lecture_id": doc.lecture_id,
        "title": doc.title,
        "subject": lecture.subject if lecture else "General",
        "extraction_mode": doc.extraction_mode,
        "is_locked": doc.is_locked,
        "share_token": doc.share_token,
        "current_version": doc.current_version,
        "quality_metrics": doc.quality_metrics_json,
        "content_json": doc.content_json,
        "markdown_content": doc.markdown_content if not doc.is_locked else doc.markdown_content[:1200],
        "plain_text": doc.plain_text if not doc.is_locked else doc.plain_text[:1200],
        "blocks": serialized_blocks if not doc.is_locked else serialized_blocks[:4],
        "total_blocks_count": len(serialized_blocks),
        "versions": [
            {
                "version_number": v.version_number,
                "change_summary": v.change_summary,
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ],
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
    }


@router.get("/api/v1/documents/{document_id}")
def get_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ensure_owner_or_admin(doc.user_id, current_user)
    lec = db.query(Lecture).filter(Lecture.id == doc.lecture_id).first()
    return _serialize_document(db, doc, lec)


@router.patch("/api/v1/documents/{document_id}")
def patch_document(
    document_id: str,
    payload: DocumentPatchRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ensure_owner_or_admin(doc.user_id, current_user)
    if doc.is_locked:
        raise HTTPException(status_code=402, detail="Unlock document before editing full contents.")

    audit_diff: dict = {}
    if payload.title is not None and payload.title != doc.title:
        audit_diff["title"] = {"before": doc.title, "after": payload.title}
        doc.title = payload.title.strip()
    if payload.content_json is not None:
        audit_diff["content_updated"] = True
        doc.content_json = payload.content_json
    if payload.markdown_content is not None:
        doc.markdown_content = payload.markdown_content
    if payload.plain_text is not None:
        doc.plain_text = payload.plain_text

    doc.current_version += 1
    db.add(
        DocumentVersion(
            document_id=doc.id,
            version_number=doc.current_version,
            edited_by=current_user.id,
            content_json=doc.content_json,
            change_summary=payload.change_summary,
            audit_diff_json=audit_diff,
        )
    )
    record_audit(
        db,
        "document.edited",
        "document",
        doc.id,
        actor_user_id=current_user.id,
        request=request,
        details={"version": doc.current_version, "summary": payload.change_summary},
    )
    db.commit()
    return {"id": doc.id, "current_version": doc.current_version, "updated": True}


@router.post("/api/v1/documents/{document_id}/verify")
def verify_document_blocks(
    document_id: str,
    payload: VerifyDocumentRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ensure_owner_or_admin(doc.user_id, current_user)

    audit_changes = []
    for item in payload.blocks:
        block = (
            db.query(ExtractedBlock)
            .filter(
                ExtractedBlock.lecture_id == doc.lecture_id,
                (ExtractedBlock.id == item.block_id) | (ExtractedBlock.block_id == item.block_id),
            )
            .first()
        )
        if not block:
            continue
        before_text = block.original_text
        before_latex = block.latex
        if item.original_text is not None:
            block.original_text = item.original_text
        if item.latex is not None:
            block.latex = item.latex
        if item.block_type is not None:
            block.block_type = item.block_type
        block.verification_status = item.verification_status
        block.verification_notes = item.verification_notes
        block.needs_review = item.verification_status in {"flagged", "unclear"}
        if item.verification_status in {"verified", "edited"}:
            block.is_low_confidence = False

        audit_changes.append(
            {
                "block_id": block.block_id,
                "before_text": before_text,
                "after_text": block.original_text,
                "before_latex": before_latex,
                "after_latex": block.latex,
                "status": block.verification_status,
            }
        )

    # Rebuild markdown & plain text from updated blocks
    all_blocks = (
        db.query(ExtractedBlock)
        .filter(ExtractedBlock.lecture_id == doc.lecture_id)
        .order_by(ExtractedBlock.reading_order.asc())
        .all()
    )
    md_lines = [f"# {doc.title}", ""]
    txt_lines = [doc.title, ""]
    for b in all_blocks:
        if b.block_type == "heading":
            md_lines.append(f"## {b.original_text}")
        elif b.block_type in {"equation", "solution_step"} and b.latex:
            md_lines.append(f"$$\n{b.latex}\n$$")
        else:
            md_lines.append(b.original_text)
        md_lines.append("")
        txt_lines.append(b.original_text)

    doc.markdown_content = "\n".join(md_lines)
    doc.plain_text = "\n".join(txt_lines)
    doc.current_version += 1
    db.add(
        DocumentVersion(
            document_id=doc.id,
            version_number=doc.current_version,
            edited_by=current_user.id,
            content_json=doc.content_json,
            change_summary=f"Verified/edited {len(audit_changes)} block(s)",
            audit_diff_json={"verified_blocks": audit_changes},
        )
    )
    record_audit(
        db,
        "document.verified",
        "document",
        doc.id,
        actor_user_id=current_user.id,
        request=request,
        details={"changes": audit_changes},
    )
    db.commit()
    return {"id": doc.id, "updated_blocks": len(audit_changes), "current_version": doc.current_version}


@router.post("/api/v1/documents/{document_id}/reextract-region")
def reextract_region(
    document_id: str,
    payload: ReextractRegionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Re-run OCR/Vision on a single block's source frame crop without reprocessing the full lecture."""
    from services.ocr.engine import RecognitionOrchestrator

    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ensure_owner_or_admin(doc.user_id, current_user)

    block = (
        db.query(ExtractedBlock)
        .filter(
            ExtractedBlock.lecture_id == doc.lecture_id,
            (ExtractedBlock.id == payload.block_id) | (ExtractedBlock.block_id == payload.block_id),
        )
        .first()
    )
    if not block or not block.source_frame_id:
        raise HTTPException(status_code=404, detail="Block or linked source frame not found.")

    frame = db.query(VideoFrame).filter(VideoFrame.id == block.source_frame_id).first()
    if not frame:
        raise HTTPException(status_code=404, detail="Source frame record missing.")
    img_path = frame.enhanced_image_path or frame.rectified_image_path or frame.raw_image_path
    if not img_path or not Path(img_path).exists():
        raise HTTPException(status_code=404, detail="Source frame image missing on disk.")

    lec = db.query(Lecture).filter(Lecture.id == doc.lecture_id).first()
    orchestrator = RecognitionOrchestrator()
    bbox = payload.bbox or block.bbox_json
    result = orchestrator.recognize_region(
        image_path=img_path,
        bbox=bbox,
        timestamp_sec=block.timestamp_start,
        frame_id=frame.id,
        language_hint=lec.language if lec else "auto",
        extraction_mode=doc.extraction_mode,
        high_resolution=True,
    )
    if result.get("text"):
        block.original_text = result["text"]
    if result.get("latex"):
        block.latex = result["latex"]
    block.confidence = float(result.get("confidence", block.confidence))
    block.verification_status = "reextracted"
    block.needs_review = block.confidence < 0.72
    db.commit()

    return {
        "block_id": block.block_id,
        "original_text": block.original_text,
        "latex": block.latex,
        "confidence": block.confidence,
    }


@router.post("/api/v1/documents/{document_id}/share")
def create_share_link(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ensure_owner_or_admin(doc.user_id, current_user)
    if not doc.share_token:
        doc.share_token = secrets.token_urlsafe(18)
        db.commit()
    return {"share_token": doc.share_token, "share_url": f"/shared/{doc.share_token}"}


@router.post("/api/v1/documents/{document_id}/export")
def export_document(
    document_id: str,
    payload: ExportDocumentRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from services.pdf.renderer import DocumentExporter

    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ensure_owner_or_admin(doc.user_id, current_user)

    lec = db.query(Lecture).filter(Lecture.id == doc.lecture_id).first()
    blocks = (
        db.query(ExtractedBlock)
        .filter(ExtractedBlock.lecture_id == doc.lecture_id)
        .order_by(ExtractedBlock.reading_order.asc())
        .all()
    )
    frames = (
        db.query(VideoFrame)
        .filter(VideoFrame.lecture_id == doc.lecture_id)
        .order_by(VideoFrame.timestamp_sec.asc())
        .all()
    )
    diagrams = db.query(Diagram).filter(Diagram.lecture_id == doc.lecture_id).all()
    diag_by_block = {d.block_id: d for d in diagrams}

    # Server-side entitlement check: if document is locked, export preview-only capped pages
    preview_only = bool(doc.is_locked)
    blocks_for_export = blocks[:4] if preview_only else blocks

    settings = get_settings()
    export_dir = settings.storage_path / "exports" / doc.id
    export_dir.mkdir(parents=True, exist_ok=True)

    exporter = DocumentExporter()
    export_result = exporter.render(
        document=doc,
        lecture=lec,
        blocks=blocks_for_export,
        frames=frames[:4] if preview_only else frames,
        diagrams_by_block=diag_by_block,
        output_dir=export_dir,
        export_format=payload.export_format,
        template_name=payload.template_name,
        page_size=payload.page_size,
        layout_style=payload.layout_style,
        include_source_images=payload.include_source_images,
        include_timestamps=payload.include_timestamps,
        include_toc=payload.include_toc,
        preview_only=preview_only,
    )

    file_bytes = Path(export_result.file_path).read_bytes()
    sha256_hex = hashlib.sha256(file_bytes).hexdigest()

    pdf_export = PdfExport(
        document_id=doc.id,
        user_id=current_user.id,
        export_format=payload.export_format,
        template_name=payload.template_name,
        page_size=payload.page_size,
        file_path=export_result.file_path,
        file_size_bytes=len(file_bytes),
        page_count=export_result.page_count,
        sha256=sha256_hex,
        is_preview_only=preview_only,
    )
    db.add(pdf_export)
    record_audit(
        db,
        "document.exported",
        "pdf_export",
        pdf_export.id,
        actor_user_id=current_user.id,
        request=request,
        details={"format": payload.export_format, "preview_only": preview_only},
    )
    db.commit()
    db.refresh(pdf_export)

    sig, expires = sign_download_token(pdf_export.id, current_user.id)
    download_url = f"/api/v1/exports/{pdf_export.id}/download?uid={current_user.id}&expires={expires}&sig={sig}"

    return {
        "export_id": pdf_export.id,
        "export_format": pdf_export.export_format,
        "page_count": pdf_export.page_count,
        "file_size_bytes": pdf_export.file_size_bytes,
        "is_preview_only": pdf_export.is_preview_only,
        "download_url": download_url,
        "expires_at": expires,
    }


@router.get("/api/v1/exports/{export_id}/download")
def download_export(
    export_id: str,
    uid: Optional[str] = Query(default=None),
    expires: Optional[int] = Query(default=None),
    sig: Optional[str] = Query(default=None),
    request: Request = None,
    db: Session = Depends(get_db),
):
    """Serve an exported file after verifying either HMAC signed URL or Bearer ownership."""
    from services.api.app.core.security import decode_access_token

    export_row = db.query(PdfExport).filter(PdfExport.id == export_id).first()
    if not export_row:
        raise HTTPException(status_code=404, detail="Export not found.")

    authorized = False
    if uid and expires is not None and sig:
        if verify_download_token(export_id, uid, expires, sig):
            user = db.query(User).filter(User.id == uid).first()
            if user:
                ensure_owner_or_admin(export_row.user_id, user)
                authorized = True

    if not authorized and request:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            claims = decode_access_token(auth_header.replace("Bearer ", "").strip())
            user = db.query(User).filter(User.id == claims.get("sub")).first()
            if user:
                ensure_owner_or_admin(export_row.user_id, user)
                authorized = True

    if not authorized:
        raise HTTPException(status_code=403, detail="Unauthorized or expired download signature.")

    file_path = Path(export_row.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Exported file missing on storage.")

    export_row.download_count += 1
    db.commit()

    media_types = {
        "pdf": "application/pdf",
        "markdown": "text/markdown; charset=utf-8",
        "txt": "text/plain; charset=utf-8",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "json": "application/json",
    }
    return FileResponse(
        path=str(file_path),
        media_type=media_types.get(export_row.export_format, "application/octet-stream"),
        filename=file_path.name,
    )
