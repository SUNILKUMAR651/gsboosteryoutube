"""Workspace projects, subject folders, usage analytics, notifications, and support tickets."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from services.api.app.core.database import get_db
from services.api.app.core.deps import get_current_user
from services.api.app.models import (
    CreditTransaction,
    Folder,
    Lecture,
    Notification,
    PdfExport,
    ProcessingJob,
    Project,
    SupportTicket,
    UsageRecord,
    User,
)
from services.api.app.schemas.common import FolderCreateRequest, ProjectCreateRequest, SupportTicketRequest

router = APIRouter(tags=["Workspace & Usage"])


@router.get("/api/v1/users/me/usage")
def get_my_usage(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    totals = (
        db.query(
            func.coalesce(func.sum(UsageRecord.video_minutes), 0.0),
            func.coalesce(func.sum(UsageRecord.frames_processed), 0),
            func.coalesce(func.sum(UsageRecord.ocr_calls), 0),
            func.coalesce(func.sum(UsageRecord.vision_calls), 0),
            func.coalesce(func.sum(UsageRecord.total_cost_usd), 0.0),
        )
        .filter(UsageRecord.user_id == current_user.id)
        .one()
    )
    lecture_count = db.query(Lecture).filter(Lecture.user_id == current_user.id, Lecture.is_trashed.is_(False)).count()
    export_count = db.query(PdfExport).filter(PdfExport.user_id == current_user.id).count()
    recent_tx = (
        db.query(CreditTransaction)
        .filter(CreditTransaction.user_id == current_user.id)
        .order_by(CreditTransaction.created_at.desc())
        .limit(15)
        .all()
    )
    return {
        "credit_balance": current_user.credit_balance,
        "role": current_user.role,
        "lecture_count": lecture_count,
        "export_count": export_count,
        "video_minutes_processed": round(float(totals[0]), 2),
        "frames_processed": int(totals[1]),
        "ocr_calls": int(totals[2]),
        "vision_calls": int(totals[3]),
        "total_ai_cost_usd": round(float(totals[4]), 4),
        "recent_transactions": [
            {
                "id": t.id,
                "delta_credits": t.delta_credits,
                "balance_after": t.balance_after,
                "tx_type": t.tx_type,
                "description": t.description,
                "created_at": t.created_at.isoformat(),
            }
            for t in recent_tx
        ],
    }


@router.get("/api/v1/workspace/projects")
def list_projects(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = db.query(Project).filter(Project.user_id == current_user.id).order_by(Project.created_at.desc()).all()
    return [{"id": p.id, "name": p.name, "description": p.description, "color": p.color} for p in items]


@router.post("/api/v1/workspace/projects", status_code=201)
def create_project(
    payload: ProjectCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = Project(
        user_id=current_user.id,
        name=payload.name.strip(),
        description=payload.description,
        color=payload.color,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return {"id": project.id, "name": project.name, "description": project.description, "color": project.color}


@router.get("/api/v1/workspace/folders")
def list_folders(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = db.query(Folder).filter(Folder.user_id == current_user.id).order_by(Folder.name.asc()).all()
    return [
        {
            "id": f.id,
            "name": f.name,
            "subject": f.subject,
            "project_id": f.project_id,
            "parent_id": f.parent_id,
        }
        for f in items
    ]


@router.post("/api/v1/workspace/folders", status_code=201)
def create_folder(
    payload: FolderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    folder = Folder(
        user_id=current_user.id,
        name=payload.name.strip(),
        subject=payload.subject,
        project_id=payload.project_id,
        parent_id=payload.parent_id,
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return {"id": folder.id, "name": folder.name, "subject": folder.subject, "project_id": folder.project_id}


@router.get("/api/v1/workspace/notifications")
def list_notifications(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(30)
        .all()
    )
    return [
        {
            "id": n.id,
            "title": n.title,
            "body": n.body,
            "kind": n.kind,
            "is_read": n.is_read,
            "link_url": n.link_url,
            "created_at": n.created_at.isoformat(),
        }
        for n in items
    ]


@router.post("/api/v1/workspace/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == current_user.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Notification not found.")
    item.is_read = True
    db.commit()
    return {"ok": True}


@router.get("/api/v1/workspace/tickets")
def list_my_tickets(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = (
        db.query(SupportTicket)
        .filter(SupportTicket.user_id == current_user.id)
        .order_by(SupportTicket.created_at.desc())
        .all()
    )
    return [
        {
            "id": t.id,
            "subject": t.subject,
            "message": t.message,
            "status": t.status,
            "priority": t.priority,
            "created_at": t.created_at.isoformat(),
        }
        for t in items
    ]


@router.post("/api/v1/workspace/tickets", status_code=201)
def create_ticket(
    payload: SupportTicketRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticket = SupportTicket(
        user_id=current_user.id,
        subject=payload.subject.strip(),
        message=payload.message.strip(),
        priority=payload.priority,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return {"id": ticket.id, "subject": ticket.subject, "status": ticket.status, "priority": ticket.priority}


@router.get("/api/v1/workspace/exports")
def list_my_exports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = (
        db.query(PdfExport)
        .filter(PdfExport.user_id == current_user.id)
        .order_by(PdfExport.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": e.id,
            "document_id": e.document_id,
            "export_format": e.export_format,
            "template_name": e.template_name,
            "page_size": e.page_size,
            "file_size_bytes": e.file_size_bytes,
            "page_count": e.page_count,
            "is_preview_only": e.is_preview_only,
            "download_count": e.download_count,
            "created_at": e.created_at.isoformat(),
        }
        for e in items
    ]
