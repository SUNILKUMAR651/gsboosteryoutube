"""Database-driven pricing plans and Razorpay billing endpoints with idempotent webhook handling."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from services.api.app.core.config import get_settings
from services.api.app.core.database import get_db
from services.api.app.core.deps import get_current_user, record_audit
from services.api.app.models import (
    CreditTransaction,
    Document,
    Notification,
    Payment,
    Plan,
    Subscription,
    User,
)
from services.api.app.schemas.common import CreatePaymentOrderRequest, VerifyPaymentRequest

try:
    import razorpay
except ImportError:  # pragma: no cover
    razorpay = None

router = APIRouter(tags=["Plans & Payments"])


@router.get("/api/v1/plans")
def list_plans(db: Session = Depends(get_db)):
    plans = db.query(Plan).filter(Plan.is_active.is_(True)).order_by(Plan.sort_order.asc()).all()
    return [
        {
            "id": p.id,
            "code": p.code,
            "name": p.name,
            "description": p.description,
            "price_inr": p.price_inr,
            "price_usd": p.price_usd,
            "billing_cycle": p.billing_cycle,
            "monthly_credits": p.monthly_credits,
            "max_video_minutes": p.max_video_minutes,
            "features": p.features_json,
            "is_active": p.is_active,
        }
        for p in plans
    ]


@router.get("/api/v1/payments/history")
def list_payment_history(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = (
        db.query(Payment)
        .filter(Payment.user_id == current_user.id)
        .order_by(Payment.created_at.desc())
        .all()
    )
    return [
        {
            "id": p.id,
            "razorpay_order_id": p.razorpay_order_id,
            "razorpay_payment_id": p.razorpay_payment_id,
            "amount_paise": p.amount_paise,
            "currency": p.currency,
            "status": p.status,
            "invoice_number": p.invoice_number,
            "created_at": p.created_at.isoformat(),
        }
        for p in items
    ]


@router.post("/api/v1/payments/orders")
def create_payment_order(
    payload: CreatePaymentOrderRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()

    # Check idempotency key first
    existing = (
        db.query(Payment)
        .filter(Payment.idempotency_key == payload.idempotency_key, Payment.user_id == current_user.id)
        .first()
    )
    if existing:
        return {
            "payment_id": existing.id,
            "razorpay_order_id": existing.razorpay_order_id,
            "amount_paise": existing.amount_paise,
            "currency": existing.currency,
            "key_id": settings.RAZORPAY_KEY_ID or "rzp_test_unconfigured",
            "mode": settings.RAZORPAY_MODE,
            "status": existing.status,
        }

    plan = None
    if payload.plan_code:
        plan = db.query(Plan).filter(Plan.code == payload.plan_code, Plan.is_active.is_(True)).first()
    if not plan:
        plan = db.query(Plan).filter(Plan.code == "single_pdf").first()
    if not plan or plan.price_inr <= 0:
        raise HTTPException(status_code=400, detail="Select a valid paid plan to create an order.")

    if payload.document_id:
        doc = db.query(Document).filter(Document.id == payload.document_id, Document.user_id == current_user.id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Target document not found.")

    amount_paise = int(plan.price_inr * 100)
    receipt = f"bv_{secrets.token_hex(8)}"

    if settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET and razorpay is not None:
        if settings.APP_ENV == "production" and settings.RAZORPAY_MODE != "live":
            raise HTTPException(status_code=503, detail="Live Razorpay mode is not explicitly enabled.")
        client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
        order = client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": receipt,
                "notes": {"user_id": current_user.id, "plan_code": plan.code},
            }
        )
        rp_order_id = order["id"]
    else:
        if settings.APP_ENV == "production":
            raise HTTPException(status_code=503, detail="Razorpay credentials are not configured.")
        # Explicit development test-mode order identifier
        rp_order_id = f"order_test_{secrets.token_hex(8)}"

    payment = Payment(
        user_id=current_user.id,
        plan_id=plan.id,
        document_id=payload.document_id,
        provider="razorpay",
        razorpay_order_id=rp_order_id,
        idempotency_key=payload.idempotency_key,
        amount_paise=amount_paise,
        currency="INR",
        status="created",
    )
    db.add(payment)
    record_audit(
        db,
        "payment.order_created",
        "payment",
        rp_order_id,
        actor_user_id=current_user.id,
        request=request,
        details={"plan_code": plan.code, "amount_paise": amount_paise},
    )
    db.commit()
    db.refresh(payment)

    return {
        "payment_id": payment.id,
        "razorpay_order_id": payment.razorpay_order_id,
        "amount_paise": payment.amount_paise,
        "currency": payment.currency,
        "key_id": settings.RAZORPAY_KEY_ID or "rzp_test_dev_fixture",
        "mode": settings.RAZORPAY_MODE,
        "status": payment.status,
    }


def _apply_paid_payment(db: Session, payment: Payment, rp_payment_id: str, rp_signature: str, payload: dict) -> bool:
    """Idempotently settle a verified payment, allocate credits, activate subscription, and unlock document."""
    if payment.status == "paid":
        return False

    payment.status = "paid"
    payment.razorpay_payment_id = rp_payment_id
    payment.razorpay_signature = rp_signature
    payment.webhook_payload_json = payload
    if not payment.invoice_number:
        payment.invoice_number = f"INV-BV-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{payment.id[:6].upper()}"

    user = db.query(User).filter(User.id == payment.user_id).first()
    plan = db.query(Plan).filter(Plan.id == payment.plan_id).first() if payment.plan_id else None

    if user and plan:
        user.credit_balance += plan.monthly_credits
        if user.role in {"guest", "free_user"}:
            user.role = "paid_user"
        db.add(
            CreditTransaction(
                user_id=user.id,
                payment_id=payment.id,
                delta_credits=plan.monthly_credits,
                balance_after=user.credit_balance,
                tx_type="purchase",
                description=f"Purchased {plan.name} plan ({payment.invoice_number})",
            )
        )
        if plan.billing_cycle == "monthly":
            db.add(
                Subscription(
                    user_id=user.id,
                    plan_id=plan.id,
                    status="active",
                    starts_at=datetime.now(timezone.utc),
                    expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                )
            )
        db.add(
            Notification(
                user_id=user.id,
                title=f"Payment Confirmed — {plan.name}",
                body=f"Added {plan.monthly_credits} credits. Invoice: {payment.invoice_number}",
                kind="success",
            )
        )

    if payment.document_id:
        doc = db.query(Document).filter(Document.id == payment.document_id).first()
        if doc:
            doc.is_locked = False

    db.flush()
    return True


@router.post("/api/v1/payments/verify")
def verify_payment_signature(
    payload: VerifyPaymentRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    payment = (
        db.query(Payment)
        .filter(
            Payment.razorpay_order_id == payload.razorpay_order_id,
            Payment.user_id == current_user.id,
        )
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Payment order not found.")

    if settings.RAZORPAY_KEY_SECRET:
        msg = f"{payload.razorpay_order_id}|{payload.razorpay_payment_id}".encode("utf-8")
        expected_sig = hmac.new(settings.RAZORPAY_KEY_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, payload.razorpay_signature):
            raise HTTPException(status_code=400, detail="Invalid Razorpay payment signature.")
    else:
        # In test mode without live Razorpay secret, require explicit HMAC using SIGNED_URL_SECRET or test prefix
        if settings.APP_ENV == "production":
            raise HTTPException(status_code=503, detail="Razorpay secret is not configured.")
        expected_dev = hmac.new(
            settings.SIGNED_URL_SECRET.encode("utf-8"),
            f"{payload.razorpay_order_id}|{payload.razorpay_payment_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected_dev, payload.razorpay_signature):
            raise HTTPException(status_code=400, detail="Invalid test-mode payment signature.")

    newly_applied = _apply_paid_payment(
        db,
        payment,
        payload.razorpay_payment_id,
        payload.razorpay_signature,
        {"verified_via": "checkout_callback"},
    )
    record_audit(
        db,
        "payment.verified",
        "payment",
        payment.id,
        actor_user_id=current_user.id,
        request=request,
        details={"newly_applied": newly_applied},
    )
    db.commit()
    return {
        "status": payment.status,
        "invoice_number": payment.invoice_number,
        "idempotent_replay": not newly_applied,
    }


@router.post("/api/v1/payments/webhook")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Idempotent Razorpay webhook endpoint with mandatory HMAC-SHA256 signature verification."""
    settings = get_settings()
    raw_body = await request.body()

    webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET or (
        settings.SIGNED_URL_SECRET if settings.APP_ENV != "production" else ""
    )
    if not webhook_secret:
        raise HTTPException(status_code=503, detail="Webhook secret is not configured.")
    if not x_razorpay_signature:
        raise HTTPException(status_code=400, detail="Missing X-Razorpay-Signature header.")

    expected_sig = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_sig, x_razorpay_signature):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")

    try:
        data = json.loads(raw_body.decode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Malformed webhook JSON.") from exc

    event_type = data.get("event", "")
    entity = data.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = entity.get("order_id")
    rp_payment_id = entity.get("id")

    if not order_id:
        return {"received": True, "ignored": True}

    payment = db.query(Payment).filter(Payment.razorpay_order_id == order_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Referenced payment order not found.")

    if event_type in {"payment.captured", "order.paid"} and rp_payment_id:
        newly_applied = _apply_paid_payment(db, payment, rp_payment_id, x_razorpay_signature, data)
        record_audit(
            db,
            "payment.webhook_captured",
            "payment",
            payment.id,
            actor_user_id=payment.user_id,
            request=request,
            details={"newly_applied": newly_applied, "razorpay_payment_id": rp_payment_id},
        )
        db.commit()
        return {"received": True, "processed": newly_applied, "idempotent_duplicate": not newly_applied}

    if event_type == "payment.failed":
        if payment.status == "created":
            payment.status = "failed"
            payment.webhook_payload_json = data
            db.commit()
        return {"received": True, "status": payment.status}

    if event_type == "refund.processed":
        payment.status = "refunded"
        payment.webhook_payload_json = data
        db.commit()
        return {"received": True, "status": "refunded"}

    return {"received": True, "event": event_type}
