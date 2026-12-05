# BoardVerse AI — Implementation Plan

## Execution Phases & Milestones

### Phase 1: Architecture, Repository Setup, Database, Auth, and Premium UI
- Scaffold monorepo directories (`apps/web`, `services/*`, `packages/*`, `infrastructure`, `tests`, `docs`).
- Define PostgreSQL/SQLAlchemy normalized schema (28 tables) and Alembic initial migration.
- Implement JWT + Firebase-compatible authentication, RBAC roles, user registration/login/verification/reset flows, and ownership guards.
- Implement core FastAPI application (`/api/v1`), structured request logging, request IDs, standardized errors, and OpenAPI schema.
- Build Next.js App Router frontend with deep emerald / warm off-white design system, dark mode, landing page, auth modal/pages, and 3-panel workspace shell.

### Phase 2: Authorized Video Upload, Ingestion, FFmpeg, and Adaptive Frame Extraction
- Implement YouTube URL validator, video ID extractor, official YouTube Data API v3 metadata fetcher (plus safe error messaging when API key is missing or video is private/DRM-restricted), and authorized cloud URL SSRF guard.
- Implement chunked local upload (`MP4`, `MKV`, `WebM`, `MOV`) with extension, MIME/magic-byte validation, size limits, and SHA-256 content hashing.
- Build `services/vision/ingestion.py` using FFprobe for metadata inspection, orientation normalization, manifest creation, and chunk planning.
- Build `services/vision/adaptive_extractor.py` using FFmpeg + OpenCV adaptive frame sampling (scene deltas, edge/writing activity, pre-erasure/pre-slide retention, sharpness gating).

### Phase 3: Board Detection, Frame Quality Scoring, Image Enhancement, and OCR
- Build `services/vision/board_detector.py` (contour & edge-based board localization, perspective homography rectification, manual ROI override, multi-board region support, custom training interface note).
- Build `services/vision/enhancer.py` (CLAHE, denoising, glare detection, whiteboard/blackboard normalization, sharpening, adaptive thresholding while preserving original frames).
- Build `services/vision/occlusion.py` and `services/vision/quality.py` (teacher occlusion masking, cross-frame recovery, 9-factor frame quality scoring).
- Build `services/ocr` provider architecture (RapidOCR/Tesseract/PaddleOCR + Gemini Vision + retry/backoff + hash cache + token/cost tracking + Hindi/Devanagari/English/Math routing).

### Phase 4: Temporal Board Reconstruction, Math Recognition, and Diagram Extraction
- Build `services/reconstruction/engine.py` with perceptual hashing, SSIM diffing, region alignment, spatial matching, erasure/correction/slide-change detection, and persistent chronological event ledger.
- Build `services/ocr/math_engine.py` for LaTeX preservation and optional SymPy consistency verification warnings (never modifying teacher steps).
- Build `services/vision/diagram_extractor.py` for high-quality diagram crops, optional SVG geometry/graph reconstruction, and original/reconstructed toggling.

### Phase 5: AI Verification, Editable Notes, Source Comparison, and PDF Generation
- Build `services/reconstruction/verifier.py` (second-pass verification, missing step/symbol flags, low-confidence block review items).
- Build TipTap-based advanced notes editor in `apps/web` with KaTeX math editing, block drag/reorder, version history, split-screen source frame/video verification, timestamp jump, and region re-extraction.
- Build `services/pdf` HTML+CSS+KaTeX+Chromium headless PDF engine supporting all page sizes, templates (Board Exact, Smart Notes, Complete Lecture, Snapshots, Hybrid, Two-Column, Revision), Hindi fonts, TOC, headers/footers, plus DOCX/MD/TXT/JSON exports.

### Phase 6: Job Progress, Caching, Credits, Payment System, and Admin Dashboard
- Wire real-time Server-Sent Events (`/api/v1/jobs/{id}/events`) reflecting genuine DB/worker checkpoints, partial results, cancel, retry, and resume.
- Build Celery + Redis queues and local async fallback with worker heartbeats and cost ceiling enforcement.
- Implement database-driven pricing plans, transactional credit ledger, Razorpay order creation, signature check, idempotent webhook handler, and invoice numbers.
- Build signed download URLs, locked preview enforcement, and full Admin Dashboard (metrics, jobs, retry, plans, pricing, flags, tickets, audit logs).

### Phase 7: Security Hardening, Automated Testing, Optimization, and Deployment
- Harden HTML sanitization, SSRF, rate limiting, security headers, upload limits, and copyright confirmation.
- Build synthetic benchmark lecture generator (covering all 14 required test scenarios) and execute Pytest + Playwright end-to-end tests including real PDF inspection for Hindi and LaTeX math.
- Finalize `infrastructure/` Dockerfiles, `docker-compose.yml`, and complete documentation.
