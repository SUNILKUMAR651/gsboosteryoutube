"""SQLAlchemy ORM model exports for Alembic and application services."""

from services.api.app.models.users import User, UserProfile, Project, Folder
from services.api.app.models.lectures import LectureSource, Lecture, ProcessingJob, ProcessingChunk
from services.api.app.models.pipeline import (
    VideoFrame,
    BoardRegion,
    BoardState,
    BoardEvent,
    ExtractedBlock,
    Equation,
    Diagram,
)
from services.api.app.models.documents import Document, DocumentVersion, PdfExport
from services.api.app.models.billing import (
    Plan,
    Subscription,
    Payment,
    CreditTransaction,
    UsageRecord,
    AIProviderRequest,
    SupportTicket,
    Notification,
    AuditLog,
    FeatureFlag,
)

__all__ = [
    "User",
    "UserProfile",
    "Project",
    "Folder",
    "LectureSource",
    "Lecture",
    "ProcessingJob",
    "ProcessingChunk",
    "VideoFrame",
    "BoardRegion",
    "BoardState",
    "BoardEvent",
    "ExtractedBlock",
    "Equation",
    "Diagram",
    "Document",
    "DocumentVersion",
    "PdfExport",
    "Plan",
    "Subscription",
    "Payment",
    "CreditTransaction",
    "UsageRecord",
    "AIProviderRequest",
    "SupportTicket",
    "Notification",
    "AuditLog",
    "FeatureFlag",
]
