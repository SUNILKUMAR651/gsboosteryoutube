"""Authentication, user profile, verification, password reset, and account deletion endpoints."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from services.api.app.core.config import get_settings
from services.api.app.core.database import get_db
from services.api.app.core.deps import get_current_user, record_audit
from services.api.app.core.security import (
    create_access_token,
    hash_password,
    verify_firebase_id_token,
    verify_password,
)
from services.api.app.models import (
    CreditTransaction,
    Notification,
    User,
    UserProfile,
)
from services.api.app.schemas.common import (
    AuthTokenResponse,
    FirebaseAuthRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    profile = user.profile
    return UserResponse(
        id=user.id,
        email=user.email,
        role=user.role,
        credit_balance=user.credit_balance,
        is_verified=user.is_verified,
        full_name=profile.full_name if profile else user.email.split("@")[0],
        preferred_language=profile.preferred_language if profile else "auto",
        organization=profile.organization if profile else None,
        phone_number=profile.phone_number if profile else None,
        created_at=user.created_at,
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    verify_tok = secrets.token_urlsafe(24)
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role="free_user",
        credit_balance=60,
        is_active=True,
        is_verified=False,
        verification_token=verify_tok,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        full_name=payload.full_name.strip(),
        preferred_language=payload.preferred_language,
    )
    db.add(profile)
    db.add(
        CreditTransaction(
            user_id=user.id,
            delta_credits=60,
            balance_after=60,
            tx_type="welcome_grant",
            description="Free starter credits upon registration",
        )
    )
    db.add(
        Notification(
            user_id=user.id,
            title="Welcome to BoardVerse AI",
            body="Your workspace is ready with 60 starter processing credits.",
            kind="success",
        )
    )
    record_audit(db, "user.register", "user", user.id, actor_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.role)
    return AuthTokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email, User.deleted_at.is_(None)).first()
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account has been suspended.")

    record_audit(db, "user.login", "user", user.id, actor_user_id=user.id, request=request)
    db.commit()
    token = create_access_token(user.id, user.role)
    return AuthTokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/firebase", response_model=AuthTokenResponse)
def firebase_sign_in(payload: FirebaseAuthRequest, request: Request, db: Session = Depends(get_db)):
    claims = verify_firebase_id_token(payload.id_token)
    email = (claims.get("email") or "").lower().strip()
    uid = claims.get("uid") or claims.get("sub")
    if not email or not uid:
        raise HTTPException(status_code=400, detail="Firebase token missing email or uid.")

    user = db.query(User).filter((User.firebase_uid == uid) | (User.email == email)).first()
    if not user:
        user = User(
            email=email,
            firebase_uid=uid,
            role="free_user",
            credit_balance=60,
            is_active=True,
            is_verified=bool(claims.get("email_verified", False)),
        )
        db.add(user)
        db.flush()
        db.add(
            UserProfile(
                user_id=user.id,
                full_name=claims.get("name") or email.split("@")[0],
                avatar_url=claims.get("picture"),
            )
        )
    elif not user.firebase_uid:
        user.firebase_uid = uid

    record_audit(db, "user.firebase_login", "user", user.id, actor_user_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.role)
    return AuthTokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/verify-email")
def verify_email(token: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.verification_token == token).first()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid verification token.")
    user.is_verified = True
    user.verification_token = None
    db.commit()
    return {"verified": True}


@router.post("/password-reset/request")
def request_password_reset(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    settings = get_settings()
    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    response: dict[str, str | bool] = {
        "accepted": True,
        "message": "If an account exists for that email, a reset token has been generated.",
    }
    if user:
        tok = secrets.token_urlsafe(24)
        user.reset_token = tok
        db.commit()
        if settings.APP_ENV != "production" and settings.ALLOW_DEV_LOGIN_FIXTURES:
            response["dev_reset_token"] = tok
    return response


@router.post("/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirmRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.reset_token == payload.token).first()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
    user.password_hash = hash_password(payload.new_password)
    user.reset_token = None
    db.commit()
    return {"reset": True}


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _to_user_response(current_user)


@router.patch("/profile", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = current_user.profile
    if not profile:
        profile = UserProfile(user_id=current_user.id)
        db.add(profile)

    if payload.full_name is not None:
        profile.full_name = payload.full_name.strip()
    if payload.preferred_language is not None:
        profile.preferred_language = payload.preferred_language
    if payload.organization is not None:
        profile.organization = payload.organization.strip()
    if payload.phone_number is not None:
        profile.phone_number = payload.phone_number.strip()

    db.commit()
    db.refresh(current_user)
    return _to_user_response(current_user)


@router.delete("/account")
def delete_account(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.is_active = False
    current_user.deleted_at = datetime.now(timezone.utc)
    record_audit(db, "user.delete_account", "user", current_user.id, actor_user_id=current_user.id, request=request)
    db.commit()
    return {"deleted": True}
