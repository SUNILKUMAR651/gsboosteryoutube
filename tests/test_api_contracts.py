"""API contract, security enforcement, locked preview, region re-extract, and RBAC tests."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.api.app.core.database import Base, SessionLocal, engine
from services.api.app.core.seed import seed_initial_data
from services.api.app.main import app
from services.api.app.models import Document, ExtractedBlock, Lecture, LectureSource, User, VideoFrame
from tests.fixtures.synthetic_lectures import render_board_frame


@pytest.fixture(scope="module")
def api_client() -> TestClient:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    with TestClient(app) as tc:
        yield tc


def test_upload_rejects_bad_magic_bytes_and_missing_rights(api_client: TestClient):
    email = f"uploadsec_{int(time.time()*1000)}@boardverse.ai"
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword#1", "full_name": "Sec Tester"},
    )
    assert reg.status_code == 201
    tok = reg.json()["access_token"]

    # Missing rights confirmation -> 400
    r1 = api_client.post(
        "/api/v1/uploads",
        headers={"Authorization": f"Bearer {tok}"},
        data={"rights_confirmed": "false"},
        files={"file": ("fake.mp4", b"\x00\x00\x00\x20ftypisom1234", "video/mp4")},
    )
    assert r1.status_code == 400

    # Fake text payload disguised as .mp4 -> magic-byte rejection 400
    r2 = api_client.post(
        "/api/v1/uploads",
        headers={"Authorization": f"Bearer {tok}"},
        data={"rights_confirmed": "true"},
        files={"file": ("evil.mp4", b"<html><script>alert(1)</script></html>", "video/mp4")},
    )
    assert r2.status_code == 400


def test_rbac_admin_and_locked_document_server_enforcement(api_client: TestClient, tmp_path: Path):
    email = f"rbac_{int(time.time()*1000)}@boardverse.ai"
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword#1", "full_name": "Normal User"},
    )
    tok = reg.json()["access_token"]
    user_id = reg.json()["user"]["id"]

    # Free user cannot access admin dashboard -> 403
    adm = api_client.get("/api/v1/admin/overview", headers={"Authorization": f"Bearer {tok}"})
    assert adm.status_code == 403

    # Locked document must restrict serialized blocks to preview cap on server
    db = SessionLocal()
    try:
        frame_img = tmp_path / "lock_frame.png"
        import cv2
        cv2.imwrite(str(frame_img), render_board_frame([(80, 80, "2x + 5 = 15")]))

        src = LectureSource(source_type="local_upload", rights_confirmed=True)
        db.add(src)
        db.flush()
        lec = Lecture(user_id=user_id, source_id=src.id, title="Locked Lecture", status="completed")
        db.add(lec)
        db.flush()
        vf = VideoFrame(lecture_id=lec.id, job_id=src.id, frame_index=0, timestamp_sec=1.0, raw_image_path=str(frame_img))
        # Use valid job fk or nullable: processing_jobs FK exists on VideoFrame, so skip vf if needed or create job
        from services.api.app.models import ProcessingJob
        job = ProcessingJob(lecture_id=lec.id, user_id=user_id, status="completed")
        db.add(job)
        db.flush()
        vf.job_id = job.id
        db.add(vf)
        db.flush()

        doc = Document(
            lecture_id=lec.id,
            user_id=user_id,
            title="Locked Notes",
            extraction_mode="board_exact",
            is_locked=True,
            markdown_content="# Locked Notes",
            plain_text="Locked Notes",
        )
        db.add(doc)
        db.flush()
        for idx in range(8):
            db.add(
                ExtractedBlock(
                    lecture_id=lec.id,
                    document_id=doc.id,
                    block_id=f"blk_{idx:04d}",
                    block_type="solution_step",
                    original_text=f"Step {idx + 1}: x = {idx + 1}",
                    timestamp_start=float(idx),
                    timestamp_end=float(idx + 1),
                    bbox_json=[0.05, 0.1, 0.8, 0.08],
                    reading_order=idx,
                    confidence=0.9,
                    source_frame_id=vf.id,
                )
            )
        db.commit()
        doc_id = doc.id
    finally:
        db.close()

    res = api_client.get(f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 200
    body = res.json()
    assert body["is_locked"] is True
    assert body["total_blocks_count"] == 8
    assert len(body["blocks"]) == 4  # Strictly server-capped

    # Exporting PDF of locked doc marks preview_only=True
    exp = api_client.post(
        f"/api/v1/documents/{doc_id}/export",
        headers={"Authorization": f"Bearer {tok}"},
        json={"export_format": "pdf"},
    )
    assert exp.status_code == 200
    assert exp.json()["is_preview_only"] is True
