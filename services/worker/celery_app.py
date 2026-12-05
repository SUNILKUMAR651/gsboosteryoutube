"""Celery application configuration with dedicated pipeline queues."""

from __future__ import annotations

from celery import Celery
from kombu import Queue

from services.api.app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "boardverse_worker",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=3600,
    task_soft_time_limit=3300,
    task_queues=(
        Queue("ingestion"),
        Queue("frames"),
        Queue("vision"),
        Queue("ocr"),
        Queue("reconstruction"),
        Queue("verification"),
        Queue("pdf"),
        Queue("cleanup"),
    ),
    task_default_queue="vision",
)


@celery_app.task(name="boardverse.process_lecture_job", bind=True, max_retries=2)
def process_lecture_job_task(self, job_id: str) -> dict:
    from services.worker.pipeline import run_lecture_pipeline

    return run_lecture_pipeline(job_id)
