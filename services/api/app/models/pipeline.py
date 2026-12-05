"""Computer vision frame, board region, state, event, extracted block, equation, and diagram models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from services.api.app.core.database import Base
from services.api.app.models.users import new_uuid, utcnow


class VideoFrame(Base):
    __tablename__ = "video_frames"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    lecture_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    raw_image_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    enhanced_image_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    rectified_image_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    perceptual_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    sharpness_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    blur_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    visibility_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    occlusion_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    contrast_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    glare_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    readability_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    overall_quality_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_keyframe: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    board_detected: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BoardRegion(Base):
    __tablename__ = "board_regions"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    frame_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("video_frames.id", ondelete="CASCADE"), nullable=False, index=True)
    region_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bbox_json: Mapped[list[float]] = mapped_column(JSON, nullable=False)
    polygon_json: Mapped[list[list[float]]] = mapped_column(JSON, default=list, nullable=False)
    homography_json: Mapped[Optional[list[list[float]]]] = mapped_column(JSON, nullable=True)
    board_type: Mapped[str] = mapped_column(String(48), default="unknown", nullable=False)
    occlusion_mask_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class BoardState(Base):
    __tablename__ = "board_states"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    lecture_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True)
    state_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_start: Mapped[float] = mapped_column(Float, nullable=False)
    timestamp_end: Mapped[float] = mapped_column(Float, nullable=False)
    representative_frame_id: Mapped[Optional[str]] = mapped_column(Uuid(as_uuid=False), ForeignKey("video_frames.id", ondelete="SET NULL"), nullable=True)
    ssim_to_prev: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    active_blocks_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BoardEvent(Base):
    __tablename__ = "board_events"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    lecture_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    event_index: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False)
    frame_id: Mapped[Optional[str]] = mapped_column(Uuid(as_uuid=False), ForeignKey("video_frames.id", ondelete="SET NULL"), nullable=True)
    bbox_json: Mapped[Optional[list[float]]] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    recognized_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    latex: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExtractedBlock(Base):
    __tablename__ = "extracted_blocks"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    lecture_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[Optional[str]] = mapped_column(Uuid(as_uuid=False), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    block_id: Mapped[str] = mapped_column(String(64), nullable=False)
    block_type: Mapped[str] = mapped_column(String(32), default="paragraph", nullable=False, index=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    latex: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(String(32), default="en", nullable=False)
    timestamp_start: Mapped[float] = mapped_column(Float, nullable=False)
    timestamp_end: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_json: Mapped[list[float]] = mapped_column(JSON, default=list, nullable=False)
    reading_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    source_frame_id: Mapped[Optional[str]] = mapped_column(Uuid(as_uuid=False), ForeignKey("video_frames.id", ondelete="SET NULL"), nullable=True)
    source_image_reference: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    uncertain_regions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    previous_block_reference: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_low_confidence: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_extracted_blocks_lecture_order", "lecture_id", "reading_order"),
    )


class Equation(Base):
    __tablename__ = "equations"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    lecture_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True)
    block_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("extracted_blocks.id", ondelete="CASCADE"), nullable=False, index=True)
    latex: Mapped[str] = mapped_column(Text, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    sympy_valid: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    sympy_warning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    step_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    method_group: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    timestamp_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)


class Diagram(Base):
    __tablename__ = "diagrams"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid)
    lecture_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True)
    block_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), ForeignKey("extracted_blocks.id", ondelete="CASCADE"), nullable=False, index=True)
    diagram_type: Mapped[str] = mapped_column(String(64), default="diagram", nullable=False)
    crop_image_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    svg_markup: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    labels_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    timestamp_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
