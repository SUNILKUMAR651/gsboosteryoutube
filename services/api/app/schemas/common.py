"""Pydantic schemas for BoardVerse AI API endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, EmailStr, Field


ExtractionModeLiteral = Literal[
    "board_exact",
    "smart_board_notes",
    "complete_lecture",
    "original_board_snapshots",
]

QualityPresetLiteral = Literal["fast", "balanced", "high_fidelity"]
ExportFormatLiteral = Literal["pdf", "markdown", "txt", "docx", "json"]
PageSizeLiteral = Literal["A4", "A4_landscape", "Letter"]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=160)
    preferred_language: str = "auto"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class FirebaseAuthRequest(BaseModel):
    id_token: str = Field(min_length=10)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=160)
    preferred_language: Optional[str] = Field(default=None, max_length=32)
    organization: Optional[str] = Field(default=None, max_length=200)
    phone_number: Optional[str] = Field(default=None, max_length=32)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: str
    email: str
    role: str
    credit_balance: int
    is_verified: bool
    full_name: str
    preferred_language: str
    organization: Optional[str] = None
    phone_number: Optional[str] = None
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ValidateLectureRequest(BaseModel):
    source_type: Literal["youtube_video", "youtube_short", "youtube_playlist", "local_upload", "cloud_url"]
    url: Optional[str] = None
    file_name: Optional[str] = None
    file_size_bytes: Optional[int] = None
    duration_seconds: Optional[float] = None
    rights_confirmed: bool = False


class ValidateLectureResponse(BaseModel):
    valid: bool
    source_type: str
    external_video_id: Optional[str] = None
    title: Optional[str] = None
    channel_name: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_seconds: float = 0.0
    estimated_credits: int = 1
    estimated_cost_usd: float = 0.0
    direct_processing_available: bool = True
    availability_message: str
    requires_upload_fallback: bool = False


class CreateLectureRequest(BaseModel):
    source_type: Literal["youtube_video", "youtube_short", "youtube_playlist", "local_upload", "cloud_url"]
    source_id: Optional[str] = None
    source_url: Optional[str] = None
    title: str = Field(min_length=1, max_length=300)
    subject: str = Field(default="General", max_length=120)
    language: str = Field(default="auto", max_length=32)
    extraction_mode: ExtractionModeLiteral = "board_exact"
    pdf_template: str = Field(default="academic_notes", max_length=48)
    quality_preset: QualityPresetLiteral = "balanced"
    project_id: Optional[str] = None
    folder_id: Optional[str] = None
    rights_confirmed: bool = False
    manual_roi: Optional[dict[str, Any]] = None


class UpdateLectureRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    subject: Optional[str] = Field(default=None, max_length=120)
    language: Optional[str] = Field(default=None, max_length=32)
    extraction_mode: Optional[ExtractionModeLiteral] = None
    pdf_template: Optional[str] = Field(default=None, max_length=48)
    quality_preset: Optional[QualityPresetLiteral] = None
    project_id: Optional[str] = None
    folder_id: Optional[str] = None
    is_favorite: Optional[bool] = None
    is_trashed: Optional[bool] = None
    manual_roi: Optional[dict[str, Any]] = None


class ProcessLectureRequest(BaseModel):
    extraction_mode: Optional[ExtractionModeLiteral] = None
    quality_preset: Optional[QualityPresetLiteral] = None
    pdf_template: Optional[str] = None
    manual_roi: Optional[dict[str, Any]] = None
    cost_ceiling_usd: Optional[float] = Field(default=None, gt=0.0, le=25.0)
    enable_audio_transcription: Optional[bool] = None


class DocumentPatchRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    content_json: Optional[dict[str, Any]] = None
    markdown_content: Optional[str] = None
    plain_text: Optional[str] = None
    change_summary: str = Field(default="Manual edit", max_length=300)


class VerifyBlockItem(BaseModel):
    block_id: str
    original_text: Optional[str] = None
    latex: Optional[str] = None
    block_type: Optional[str] = None
    verification_status: Literal["verified", "edited", "flagged", "unclear"] = "verified"
    verification_notes: Optional[str] = None


class VerifyDocumentRequest(BaseModel):
    blocks: list[VerifyBlockItem] = Field(default_factory=list)


class ReextractRegionRequest(BaseModel):
    block_id: str
    bbox: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)
    hint: Optional[str] = Field(default=None, max_length=300)


class ExportDocumentRequest(BaseModel):
    export_format: ExportFormatLiteral = "pdf"
    template_name: str = Field(default="academic_notes", max_length=48)
    page_size: PageSizeLiteral = "A4"
    layout_style: str = Field(default="single_column", max_length=48)
    include_source_images: bool = False
    include_timestamps: bool = True
    include_toc: bool = True


class CreatePaymentOrderRequest(BaseModel):
    plan_code: Optional[str] = None
    document_id: Optional[str] = None
    idempotency_key: str = Field(min_length=6, max_length=128)


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: Optional[str] = None
    color: str = "#0F5132"


class FolderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    subject: Optional[str] = None
    project_id: Optional[str] = None
    parent_id: Optional[str] = None


class SupportTicketRequest(BaseModel):
    subject: str = Field(min_length=3, max_length=240)
    message: str = Field(min_length=5, max_length=4000)
    priority: Literal["low", "normal", "high"] = "normal"


class AdminPlanUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price_inr: Optional[int] = Field(default=None, ge=0)
    price_usd: Optional[float] = Field(default=None, ge=0)
    monthly_credits: Optional[int] = Field(default=None, ge=0)
    max_video_minutes: Optional[int] = Field(default=None, ge=1)
    is_active: Optional[bool] = None
    features_json: Optional[list[str]] = None


class AdminFlagUpdateRequest(BaseModel):
    enabled: bool
    config_json: Optional[dict[str, Any]] = None


class AdminUserRoleUpdateRequest(BaseModel):
    role: Literal[
        "free_user",
        "paid_user",
        "institute_member",
        "support_agent",
        "administrator",
        "super_administrator",
    ]
    is_active: Optional[bool] = None
    credit_adjustment: Optional[int] = None
