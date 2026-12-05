"""Database seeding for pricing plans, feature flags, and development-only auth fixtures."""

from __future__ import annotations

from sqlalchemy.orm import Session

from services.api.app.core.config import get_settings
from services.api.app.core.security import hash_password
from services.api.app.models import CreditTransaction, FeatureFlag, Plan, User, UserProfile


DEFAULT_PLANS = [
    {
        "code": "free",
        "name": "Free",
        "description": "Try BoardVerse AI on short lectures with full Board Exact preview.",
        "price_inr": 0,
        "price_usd": 0.0,
        "billing_cycle": "monthly",
        "monthly_credits": 60,
        "max_video_minutes": 15,
        "sort_order": 1,
        "features_json": [
            "60 processing credits / month",
            "Board Exact & Snapshot modes",
            "Up to 15 min video duration",
            "Split-screen verification editor",
            "Preview PDF export",
        ],
    },
    {
        "code": "single_pdf",
        "name": "Single PDF Pass",
        "description": "Pay-per-document pass to unlock full HD PDF export for one lecture.",
        "price_inr": 49,
        "price_usd": 0.99,
        "billing_cycle": "one_time",
        "monthly_credits": 30,
        "max_video_minutes": 90,
        "sort_order": 2,
        "features_json": [
            "Unlock full PDF + DOCX + Markdown export",
            "30 bonus processing credits",
            "Up to 90 min single lecture",
            "Hindi + English + LaTeX math rendering",
        ],
    },
    {
        "code": "student",
        "name": "Student",
        "description": "Built for JEE, NEET, GATE, UPSC, and university students.",
        "price_inr": 299,
        "price_usd": 4.99,
        "billing_cycle": "monthly",
        "monthly_credits": 500,
        "max_video_minutes": 180,
        "sort_order": 3,
        "features_json": [
            "500 processing credits / month",
            "All 4 extraction modes including Complete Lecture",
            "Up to 3 hour multi-chunk lectures",
            "Unlimited PDF, DOCX, Markdown & JSON exports",
            "LaTeX + Hindi + Diagram SVG extraction",
        ],
    },
    {
        "code": "pro",
        "name": "Pro",
        "description": "High-capacity visual board extraction for power learners and educators.",
        "price_inr": 799,
        "price_usd": 12.99,
        "billing_cycle": "monthly",
        "monthly_credits": 1800,
        "max_video_minutes": 360,
        "sort_order": 4,
        "features_json": [
            "1,800 processing credits / month",
            "Priority multimodal vision routing",
            "Region re-extraction without reprocessing",
            "Version history & batch playlist queue",
            "Hybrid source verification PDF templates",
        ],
    },
    {
        "code": "institute",
        "name": "Institute",
        "description": "Bulk lecture processing, team workspaces, and dedicated capacity for coaching institutes.",
        "price_inr": 2999,
        "price_usd": 49.00,
        "billing_cycle": "monthly",
        "monthly_credits": 10000,
        "max_video_minutes": 600,
        "sort_order": 5,
        "features_json": [
            "10,000 processing credits / month",
            "Multi-seat institute workspaces & shared folders",
            "Batch upload & playlist automation",
            "Audit logs & priority support SLA",
            "Custom PDF branding & templates",
        ],
    },
]

DEFAULT_FLAGS = [
    ("enable_youtube_metadata", True, "Allow YouTube metadata validation via official API/oEmbed."),
    ("enable_whisper_audio", True, "Allow Mode C Complete Lecture audio transcription when Whisper is configured."),
    ("enable_gemini_vision", True, "Enable Gemini multimodal vision escalation for complex handwriting/math."),
    ("enable_sympy_verification", True, "Run optional SymPy consistency warnings on extracted equations."),
    ("enable_razorpay_checkout", True, "Enable Razorpay billing checkout flows."),
]


def seed_initial_data(db: Session) -> None:
    """Seed database-driven plans, feature flags, and explicit dev-only fixtures."""
    settings = get_settings()

    for plan_data in DEFAULT_PLANS:
        existing = db.query(Plan).filter(Plan.code == plan_data["code"]).first()
        if not existing:
            db.add(Plan(**plan_data))

    for key, enabled, desc in DEFAULT_FLAGS:
        existing_flag = db.query(FeatureFlag).filter(FeatureFlag.key == key).first()
        if not existing_flag:
            db.add(FeatureFlag(key=key, enabled=enabled, description=desc))

    db.flush()

    # Development-only user fixtures — strictly guarded behind APP_ENV != production and ALLOW_DEV_LOGIN_FIXTURES
    if settings.APP_ENV != "production" and settings.ALLOW_DEV_LOGIN_FIXTURES:
        dev_accounts = [
            ("student@boardverse.ai", "BoardVerseDev#2026", "free_user", "Aarav Sharma (Dev Student)", 240),
            ("admin@boardverse.ai", "BoardVerseAdmin#2026", "super_administrator", "BoardVerse Admin (Dev)", 5000),
        ]
        for email, password, role, full_name, credits in dev_accounts:
            user = db.query(User).filter(User.email == email).first()
            if not user:
                user = User(
                    email=email,
                    password_hash=hash_password(password),
                    role=role,
                    credit_balance=credits,
                    is_active=True,
                    is_verified=True,
                )
                db.add(user)
                db.flush()
                db.add(UserProfile(user_id=user.id, full_name=full_name, preferred_language="auto"))
                db.add(
                    CreditTransaction(
                        user_id=user.id,
                        delta_credits=credits,
                        balance_after=credits,
                        tx_type="dev_seed",
                        description="Development fixture initial credit balance",
                    )
                )

    db.commit()
