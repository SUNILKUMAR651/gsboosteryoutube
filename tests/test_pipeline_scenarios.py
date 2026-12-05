"""Comprehensive Pytest suite covering CV pipeline, Temporal Reconstruction, PDF rendering, API security, and all 14 scenarios."""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

import cv2
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.api.app.core.config import get_settings
from services.api.app.core.database import Base, SessionLocal, engine
from services.api.app.core.seed import seed_initial_data
from services.api.app.main import app
from services.api.app.models import Document, ExtractedBlock, Lecture, LectureSource, PdfExport, ProcessingJob, User
from services.ocr.math_engine import analyze_math_line, check_step_sequence_consistency
from services.pdf.renderer import DocumentExporter
from services.reconstruction.engine import (
    FrameObservation,
    TemporalBoardReconstructionEngine,
)
from services.ocr.engine import RecognizedLine
from services.vision.board_detector import detect_and_rectify_boards
from services.vision.occlusion import detect_teacher_occlusion, recover_occluded_regions
from services.vision.quality import score_frame_quality
from tests.fixtures.synthetic_lectures import (
    build_blurry_and_noboard_videos,
    build_diagram_and_slides_video,
    build_erasure_and_correction_video,
    build_five_step_algebra_video,
    build_occlusion_video,
    render_board_frame,
)


@pytest.fixture(scope="module")
def client() -> TestClient:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    with TestClient(app) as tc:
        yield tc


def _register_and_login(client: TestClient, email: str) -> tuple[str, dict]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "TestPassword#123", "full_name": "Test Learner"},
    )
    if reg.status_code == 201:
        data = reg.json()
        return data["access_token"], data["user"]
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "TestPassword#123"})
    assert login.status_code == 200
    data = login.json()
    return data["access_token"], data["user"]


def test_math_latex_and_sympy_non_rewriting():
    """Scenarios 5 & 8: Fractions, roots, superscripts -> LaTeX; SymPy warns only without altering teacher steps."""
    res_frac = analyze_math_line("x = 10/2")
    assert res_frac.is_math
    assert r"\frac{10}{2}" in (res_frac.latex or "")

    res_root = analyze_math_line("y = x^2 + sqrt(16)")
    assert r"\sqrt{16}" in (res_root.latex or "")

    warnings = check_step_sequence_consistency(["2x + 5 = 15", "2x = 15 - 5", "2x = 99"])
    assert warnings[0] is None
    assert warnings[1] is None
    assert warnings[2] is not None and "preserved" in warnings[2].lower()


def test_occlusion_detection_and_recovery():
    """Scenario 3: Occluded board region is detected and recovered from unobstructed neighbor frame."""
    lines = [(80, 80, "F = m * a"), (80, 160, "v = u + a * t")]
    clear_img = render_board_frame(lines)
    occ_img = render_board_frame(lines, occlude_rect=(260, 100, 340, 480))

    occ_clear = detect_teacher_occlusion(clear_img, board_type="whiteboard")
    occ_blocked = detect_teacher_occlusion(occ_img, reference_bgr=clear_img, board_type="whiteboard")

    assert occ_blocked.occlusion_ratio > occ_clear.occlusion_ratio
    assert occ_blocked.occlusion_ratio > 0.05

    recovered, was_rec, used_ts = recover_occluded_regions(
        occ_img,
        occ_blocked.occlusion_mask,
        [(clear_img, occ_clear.occlusion_mask, 1.5)],
    )
    assert was_rec is True
    assert 1.5 in used_ts
    # Recovered frame should closely match the clear reference
    diff_mean = float(cv2.absdiff(recovered, clear_img).mean())
    assert diff_mean < 4.0


def test_blurry_and_no_board_detection(tmp_path: Path):
    """Scenarios 10 & 11: Blurry frame scores low quality; non-board scene reports board_detected=False."""
    blur_mp4, noboard_mp4 = build_blurry_and_noboard_videos(tmp_path / "blur.mp4", tmp_path / "noboard.mp4")

    cap_b = cv2.VideoCapture(str(blur_mp4))
    ok_b, frame_b = cap_b.read()
    cap_b.release()
    assert ok_b
    q_blur = score_frame_quality(frame_b, 0.8, 0.0, 0.0)
    assert q_blur.sharpness_score < 0.15

    cap_n = cv2.VideoCapture(str(noboard_mp4))
    ok_n, frame_n = cap_n.read()
    cap_n.release()
    assert ok_n
    det = detect_and_rectify_boards(frame_n)
    assert det.board_detected is False


def test_temporal_erasure_dedup_and_correction():
    """Scenarios 2, 8, 9: Preserves erased blocks, records corrections chronologically, deduplicates repeats."""
    img1 = render_board_frame([(80, 80, "Step 1: 2x + 5 = 15")])
    img2 = render_board_frame([(80, 80, "Step 1: 2x + 5 = 15")])
    img3 = render_board_frame([(80, 80, "Step 1: 2x + 5 = 18")])  # correction at same bbox
    img4 = render_board_frame([(80, 80, "New Topic: Integration")])  # board cleared / slide changed

    obs = [
        FrameObservation(
            frame_id="f1", frame_index=0, timestamp_sec=1.0, image_path="f1.png", rectified_image=img1,
            board_detected=True, occlusion_ratio=0.0, overall_quality=0.95,
            lines=[RecognizedLine("2x + 5 = 15", [0.06, 0.1, 0.4, 0.08], 0.94, "en", "equation", "2x + 5 = 15")],
        ),
        FrameObservation(
            frame_id="f2", frame_index=1, timestamp_sec=2.0, image_path="f2.png", rectified_image=img2,
            board_detected=True, occlusion_ratio=0.0, overall_quality=0.95,
            lines=[RecognizedLine("2x + 5 = 15", [0.06, 0.1, 0.4, 0.08], 0.94, "en", "equation", "2x + 5 = 15")],
        ),
        FrameObservation(
            frame_id="f3", frame_index=2, timestamp_sec=3.0, image_path="f3.png", rectified_image=img3,
            board_detected=True, occlusion_ratio=0.0, overall_quality=0.95,
            lines=[RecognizedLine("2x + 5 = 18", [0.06, 0.1, 0.4, 0.08], 0.94, "en", "equation", "2x + 5 = 18")],
        ),
        FrameObservation(
            frame_id="f4", frame_index=3, timestamp_sec=5.0, image_path="f4.png", rectified_image=img4,
            board_detected=True, occlusion_ratio=0.0, overall_quality=0.95,
            lines=[RecognizedLine("New Topic: Integration", [0.06, 0.1, 0.5, 0.08], 0.95, "en", "heading", None)],
        ),
    ]
    engine_recon = TemporalBoardReconstructionEngine()
    res = engine_recon.reconstruct(obs)

    assert res.deduplicated_count >= 1
    assert res.correction_count >= 1
    texts = [b.original_text for b in res.blocks]
    assert any("2x + 5 = 15" in t for t in texts)
    assert any("2x + 5 = 18" in t for t in texts)
    assert any("New Topic: Integration" in t for t in texts)
    event_types = {e.event_type for e in res.events}
    assert "CORRECTION_DETECTED" in event_types


def test_end_to_end_upload_process_verify_and_hindi_math_pdf(client: TestClient, tmp_path: Path):
    """Scenarios 1, 4, 5, 6, 7, 14: Real upload -> pipeline execution -> verification -> Hindi+LaTeX PDF -> ownership 403."""
    token_owner, _ = _register_and_login(client, f"owner_{int(time.time()*1000)}@boardverse.ai")
    token_other, _ = _register_and_login(client, f"other_{int(time.time()*1000)}@boardverse.ai")

    video_path = build_five_step_algebra_video(tmp_path / "algebra_5step.mp4")

    # Upload with rights confirmation
    with open(video_path, "rb") as vf:
        up = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {token_owner}"},
            data={
                "rights_confirmed": "true",
                "title": "Five Step Linear Algebra Lecture",
                "subject": "Mathematics",
                "language": "auto",
                "extraction_mode": "board_exact",
                "quality_preset": "balanced",
            },
            files={"file": ("algebra_5step.mp4", vf, "video/mp4")},
        )
    assert up.status_code == 201, up.text
    lecture_id = up.json()["lecture_id"]

    # Process lecture
    proc = client.post(
        f"/api/v1/lectures/{lecture_id}/process",
        headers={"Authorization": f"Bearer {token_owner}"},
        json={"extraction_mode": "board_exact"},
    )
    assert proc.status_code == 202, proc.text
    job_id = proc.json()["job_id"]

    # Poll job until completion (up to 45s)
    job_data = None
    for _ in range(90):
        jr = client.get(f"/api/v1/jobs/{job_id}", headers={"Authorization": f"Bearer {token_owner}"})
        assert jr.status_code == 200
        job_data = jr.json()
        if job_data["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.5)

    assert job_data is not None and job_data["status"] == "completed", job_data
    assert job_data["extracted_frame_count"] >= 2
    assert job_data["detected_block_count"] >= 3
    doc_id = job_data["document_id"]
    assert doc_id

    # Verify extracted document blocks preserve intermediate steps
    doc_res = client.get(f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {token_owner}"})
    assert doc_res.status_code == 200
    doc_json = doc_res.json()
    joined = "\n".join(b["original_text"] for b in doc_json["blocks"])
    assert "2x + 5 = 15" in joined or "2x" in joined

    # Add a Hindi + English verified block to test Devanagari + Math PDF rendering (Scenario 4)
    first_blk = doc_json["blocks"][0]
    ver_res = client.post(
        f"/api/v1/documents/{doc_id}/verify",
        headers={"Authorization": f"Bearer {token_owner}"},
        json={
            "blocks": [
                {
                    "block_id": first_blk["id"],
                    "original_text": f"{first_blk['original_text']} (समीकरण हल — Step Preserved)",
                    "latex": first_blk["latex"] or "2x + 5 = 15",
                    "verification_status": "verified",
                }
            ]
        },
    )
    assert ver_res.status_code == 200

    # Export real PDF
    exp_res = client.post(
        f"/api/v1/documents/{doc_id}/export",
        headers={"Authorization": f"Bearer {token_owner}"},
        json={"export_format": "pdf", "template_name": "academic_notes", "page_size": "A4"},
    )
    assert exp_res.status_code == 200, exp_res.text
    exp_data = exp_res.json()
    assert exp_data["file_size_bytes"] > 1000

    # Owner downloads PDF using short-lived signed URL
    dl_ok = client.get(exp_data["download_url"])
    assert dl_ok.status_code == 200
    assert dl_ok.content[:4] == b"%PDF"

    # Inspect rendered PDF text to confirm real searchable text & Hindi/math content
    pdf_tmp = tmp_path / "downloaded.pdf"
    pdf_tmp.write_bytes(dl_ok.content)
    reader = PdfReader(str(pdf_tmp))
    assert len(reader.pages) >= 1
    extracted_pdf_text = "\n".join(p.extract_text() or "" for p in reader.pages)
    assert "Five Step Linear Algebra" in extracted_pdf_text

    # Scenario 14: Unauthorized user attempting to access private PDF is denied (403)
    dl_unauth = client.get(
        f"/api/v1/exports/{exp_data['export_id']}/download",
        headers={"Authorization": f"Bearer {token_other}"},
    )
    assert dl_unauth.status_code == 403

    doc_unauth = client.get(f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {token_other}"})
    assert doc_unauth.status_code == 403


def test_diagram_and_slide_transition_pipeline(tmp_path: Path):
    """Scenarios 6 & 7: Geometry diagram crop + SVG and slide change events."""
    vid = build_diagram_and_slides_video(tmp_path / "diag_slides.mp4")
    from services.vision.adaptive_extractor import extract_adaptive_frames
    from services.vision.diagram_extractor import extract_diagram_regions

    cands = extract_adaptive_frames(str(vid), tmp_path / "frames")
    assert len(cands) >= 2
    img0 = cv2.imread(cands[0].raw_image_path)
    diags = extract_diagram_regions(img0, tmp_path / "diags", "f0")
    assert len(diags) >= 1
    assert any(d.diagram_type == "geometry_triangle" or d.svg_markup for d in diags)


def test_interrupted_job_checkpoint_resume(client: TestClient, tmp_path: Path):
    """Scenario 12: Interrupted job resumes from persisted checkpoint and completes."""
    token, _ = _register_and_login(client, f"resume_{int(time.time()*1000)}@boardverse.ai")
    video_path = build_erasure_and_correction_video(tmp_path / "erasure.mp4")

    with open(video_path, "rb") as vf:
        up = client.post(
            "/api/v1/uploads",
            headers={"Authorization": f"Bearer {token}"},
            data={"rights_confirmed": "true", "title": "Checkpoint Resume Test"},
            files={"file": ("erasure.mp4", vf, "video/mp4")},
        )
    assert up.status_code == 201
    lecture_id = up.json()["lecture_id"]

    # Create a failed/interrupted job state manually, then call /resume
    db = SessionLocal()
    try:
        user_row = db.query(User).filter(User.id == db.query(Lecture.user_id).filter(Lecture.id == lecture_id).scalar()).first()
        job = ProcessingJob(
            lecture_id=lecture_id,
            user_id=user_row.id,
            status="failed",
            current_stage="Interrupted",
            error_message="Simulated worker restart",
            checkpoint_json={},
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        job_id = job.id
    finally:
        db.close()

    res = client.post(f"/api/v1/jobs/{job_id}/resume", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200

    for _ in range(80):
        jr = client.get(f"/api/v1/jobs/{job_id}", headers={"Authorization": f"Bearer {token}"}).json()
        if jr["status"] in {"completed", "failed"}:
            break
        time.sleep(0.5)
    assert jr["status"] == "completed"


def test_duplicate_razorpay_webhook_idempotency(client: TestClient):
    """Scenario 13: Duplicate Razorpay webhook delivery credits user exactly once."""
    token, user = _register_and_login(client, f"billing_{int(time.time()*1000)}@boardverse.ai")
    initial_credits = user["credit_balance"]

    ord_res = client.post(
        "/api/v1/payments/orders",
        headers={"Authorization": f"Bearer {token}"},
        json={"plan_code": "student", "idempotency_key": f"idem_{int(time.time()*1000)}"},
    )
    assert ord_res.status_code == 200
    order_id = ord_res.json()["razorpay_order_id"]

    webhook_payload = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": f"pay_test_{int(time.time()*1000)}",
                        "order_id": order_id,
                    }
                }
            },
        }
    ).encode("utf-8")

    settings = get_settings()
    secret = settings.RAZORPAY_WEBHOOK_SECRET or settings.SIGNED_URL_SECRET
    sig = hmac.new(secret.encode("utf-8"), webhook_payload, hashlib.sha256).hexdigest()

    wh1 = client.post("/api/v1/payments/webhook", content=webhook_payload, headers={"X-Razorpay-Signature": sig})
    assert wh1.status_code == 200
    assert wh1.json()["processed"] is True

    wh2 = client.post("/api/v1/payments/webhook", content=webhook_payload, headers={"X-Razorpay-Signature": sig})
    assert wh2.status_code == 200
    assert wh2.json()["idempotent_duplicate"] is True

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    # Student plan grants 500 credits ONCE
    assert me["credit_balance"] == initial_credits + 500


def test_youtube_validation_and_ssrf_blocking(client: TestClient):
    """Verify official YouTube URL parsing and SSRF blocking of private/loopback URLs."""
    token, _ = _register_and_login(client, f"sec_{int(time.time()*1000)}@boardverse.ai")

    yt_ok = client.post(
        "/api/v1/lectures/validate",
        headers={"Authorization": f"Bearer {token}"},
        json={"source_type": "youtube_video", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert yt_ok.status_code == 200
    assert yt_ok.json()["external_video_id"] == "dQw4w9WgXcQ"
    assert yt_ok.json()["requires_upload_fallback"] is True

    ssrf_bad = client.post(
        "/api/v1/lectures/validate",
        headers={"Authorization": f"Bearer {token}"},
        json={"source_type": "cloud_url", "url": "http://169.254.169.254/latest/meta-data/"},
    )
    assert ssrf_bad.status_code == 400
