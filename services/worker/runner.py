"""Worker dispatch helper supporting Celery + Redis in production and isolated subprocess workers in local dev."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from services.api.app.core.config import BASE_DIR, get_settings

logger = logging.getLogger("boardverse.runner")


def dispatch_processing_job(job_id: str) -> None:
    """Enqueue a lecture processing job to Celery if enabled, else spawn an isolated worker process."""
    settings = get_settings()
    if settings.USE_CELERY:
        try:
            from services.worker.celery_app import process_lecture_job_task

            process_lecture_job_task.apply_async(args=[job_id], queue="vision")
            return
        except Exception as exc:
            logger.warning("Celery dispatch failed (%s); falling back to local worker process.", exc)

    log_dir = settings.storage_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / f"job_{job_id}.log", "w", encoding="utf-8")
    subprocess.Popen(
        [sys.executable, "-m", "services.worker.cli", job_id],
        cwd=str(BASE_DIR),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        close_fds=(sys.platform != "win32"),
    )
