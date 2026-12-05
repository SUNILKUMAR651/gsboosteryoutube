"""Admin dashboard endpoints: telemetry, job retry, pricing CRUD, feature flags, tickets, and audit logs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from services.api.app.core.database import get_db
from services.api.app.core.deps import record_audit, require_roles
from services.api.app.models import (
    AIProviderRequest,
    AuditLog,
    CreditTransaction,
    FeatureFlag,
    Payment,
    PdfExport,
    Plan,
    ProcessingJob,
    SupportTicket,
    UsageRecord,
    User,
)
from services.api.app.schemas.common import (
    AdminFlagUpdateRequest,
    AdminPlanUpdateRequest,
    AdminUserRoleUpdateRequest,
)

router = APIRouter(prefix="/api/v1/admin", tags=["Admin Console"])

require_admin = require_roles("administrator", "super_administrator")


@router.get("/overview")
def get_admin_overview(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total_users = db.query(User).filter(User.deleted_at.is_(None)).count()
    active_users = db.query(User).filter(User.is_active.is_(True), User.deleted_at.is_(None)).count()
    paid_users = db.query(User).filter(User.role.in_(["paid_user", "institute_member"])).count()

    total_jobs = db.query(ProcessingJob).count()
    successful_jobs = db.query(ProcessingJob).filter(ProcessingJob.status == "completed").count()
    failed_jobs = db.query(ProcessingJob).filter(ProcessingJob.status == "failed").count()
    running_jobs = db.query(ProcessingJob).filter(ProcessingJob.status.in_(["queued", "running"])).count()

    pdf_exports = db.query(PdfExport).filter(PdfExport.export_format == "pdf").count()
    revenue_paise = db.query(func.coalesce(func.sum(Payment.amount_paise), 0)).filter(Payment.status == "paid").scalar() or 0
    ai_expense_usd = db.query(func.coalesce(func.sum(AIProviderRequest.cost_usd), 0.0)).scalar() or 0.0
    usage_agg = db.query(
        func.coalesce(func.sum(UsageRecord.gpu_seconds), 0.0),
        func.coalesce(func.sum(UsageRecord.storage_bytes), 0),
        func.coalesce(func.sum(UsageRecord.video_minutes), 0.0),
    ).one()

    credits_consumed = (
        db.query(func.coalesce(func.sum(CreditTransaction.delta_credits), 0))
        .filter(CreditTransaction.delta_credits < 0)
        .scalar()
        or 0
    )

    avg_cost_per_lecture = (float(ai_expense_usd) / total_jobs) if total_jobs > 0 else 0.0

    return {
        "total_users": total_users,
        "active_users": active_users,
        "paid_users": paid_users,
        "total_jobs": total_jobs,
        "successful_jobs": successful_jobs,
        "failed_jobs": failed_jobs,
        "running_jobs": running_jobs,
        "pdf_exports": pdf_exports,
        "revenue_inr": round(float(revenue_paise) / 100.0, 2),
        "api_expenses_usd": round(float(ai_expense_usd), 4),
        "gpu_seconds_total": round(float(usage_agg[0]), 2),
        "storage_mb": round(float(usage_agg[1]) / (1024 * 1024), 2),
        "video_minutes_processed": round(float(usage_agg[2]), 2),
        "cost_per_lecture_usd": round(avg_cost_per_lecture, 4),
        "credits_consumed": abs(int(credits_consumed)),
    }


@router.get("/users")
def list_users(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).filter(User.deleted_at.is_(None)).order_by(User.created_at.desc()).limit(100).all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "role": u.role,
            "credit_balance": u.credit_balance,
            "is_active": u.is_active,
            "is_verified": u.is_verified,
            "full_name": u.profile.full_name if u.profile else "",
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@router.patch("/users/{user_id}")
def update_user_admin(
    user_id: str,
    payload: AdminUserRoleUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.credit_adjustment:
        user.credit_balance = max(0, user.credit_balance + payload.credit_adjustment)
        db.add(
            CreditTransaction(
                user_id=user.id,
                delta_credits=payload.credit_adjustment,
                balance_after=user.credit_balance,
                tx_type="admin_adjustment",
                description=f"Admin adjustment by {admin.email}",
            )
        )
    record_audit(
        db,
        "admin.user_updated",
        "user",
        user.id,
        actor_user_id=admin.id,
        request=request,
        details={"role": user.role, "is_active": user.is_active, "credit_adjustment": payload.credit_adjustment},
    )
    db.commit()
    return {"id": user.id, "role": user.role, "is_active": user.is_active, "credit_balance": user.credit_balance}


@router.get("/jobs")
def list_admin_jobs(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    jobs = db.query(ProcessingJob).order_by(ProcessingJob.created_at.desc()).limit(100).all()
    return [
        {
            "id": j.id,
            "lecture_id": j.lecture_id,
            "status": j.status,
            "current_stage": j.current_stage,
            "progress_percent": j.progress_percent,
            "extracted_frame_count": j.extracted_frame_count,
            "detected_block_count": j.detected_block_count,
            "actual_cost_usd": round(j.actual_cost_usd, 4),
            "error_summary": (j.error_message or "")[:240] if j.error_message else None,
            "created_at": j.created_at.isoformat(),
        }
        for j in jobs
    ]


@router.patch("/plans/{plan_code}")
def update_plan_admin(
    plan_code: str,
    payload: AdminPlanUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    plan = db.query(Plan).filter(Plan.code == plan_code).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found.")
    for field in ("name", "description", "price_inr", "price_usd", "monthly_credits", "max_video_minutes", "is_active", "features_json"):
        val = getattr(payload, field)
        if val is not None:
            setattr(plan, field, val)
    record_audit(db, "admin.plan_updated", "plan", plan.id, actor_user_id=admin.id, request=request)
    db.commit()
    return {"code": plan.code, "name": plan.name, "price_inr": plan.price_inr, "monthly_credits": plan.monthly_credits}


@router.get("/flags")
def list_flags(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    flags = db.query(FeatureFlag).order_by(FeatureFlag.key.asc()).all()
    return [
        {"key": f.key, "enabled": f.enabled, "description": f.description, "config_json": f.config_json}
        for f in flags
    ]


@router.patch("/flags/{key}")
def update_flag(
    key: str,
    payload: AdminFlagUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    flag = db.query(FeatureFlag).filter(FeatureFlag.key == key).first()
    if not flag:
        raise HTTPException(status_code=404, detail="Feature flag not found.")
    flag.enabled = payload.enabled
    if payload.config_json is not None:
        flag.config_json = payload.config_json
    record_audit(db, "admin.flag_updated", "feature_flag", key, actor_user_id=admin.id, request=request)
    db.commit()
    return {"key": flag.key, "enabled": flag.enabled}


@router.get("/payments")
def list_admin_payments(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    items = db.query(Payment).order_by(Payment.created_at.desc()).limit(100).all()
    return [
        {
            "id": p.id,
            "user_id": p.user_id,
            "razorpay_order_id": p.razorpay_order_id,
            "razorpay_payment_id": p.razorpay_payment_id,
            "amount_paise": p.amount_paise,
            "status": p.status,
            "invoice_number": p.invoice_number,
            "created_at": p.created_at.isoformat(),
        }
        for p in items
    ]


@router.get("/tickets")
def list_admin_tickets(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    items = db.query(SupportTicket).order_by(SupportTicket.created_at.desc()).limit(100).all()
    return [
        {
            "id": t.id,
            "user_id": t.user_id,
            "subject": t.subject,
            "status": t.status,
            "priority": t.priority,
            "created_at": t.created_at.isoformat(),
        }
        for t in items
    ]


@router.get("/audit-logs")
def list_audit_logs(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(150).all()
    return [
        {
            "id": l.id,
            "actor_user_id": l.actor_user_id,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "ip_address": l.ip_address,
            "details_json": l.details_json,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]
