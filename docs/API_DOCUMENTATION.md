# BoardVerse AI — REST API Documentation

Base URL: `/api/v1` (OpenAPI interactive docs at `/docs` and `/redoc`)

## Authentication
- `POST /api/v1/auth/register` — Register user, grant 60 starter credits, return JWT.
- `POST /api/v1/auth/login` — Authenticate with email/password.
- `POST /api/v1/auth/firebase` — Verify Firebase ID token and issue workspace JWT.
- `POST /api/v1/auth/verify-email` — Confirm email verification token.
- `POST /api/v1/auth/password-reset/request` & `/confirm` — Password reset flow.
- `GET /api/v1/auth/me`, `PATCH /api/v1/auth/profile`, `DELETE /api/v1/auth/account` — Profile & account deletion.

## Lecture Ingestion & Processing
- `POST /api/v1/lectures/validate` — Validate YouTube URL/Shorts/Playlist via official API/oEmbed, validate cloud URL against SSRF, or inspect local file size/extension and estimate credits.
- `POST /api/v1/uploads` — Chunked streaming upload (`.mp4`, `.mkv`, `.webm`, `.mov`), container magic-byte validation, SHA-256 hash, FFprobe inspection, mandatory `rights_confirmed=true`.
- `POST /api/v1/lectures`, `GET /api/v1/lectures`, `GET /api/v1/lectures/{id}`, `PATCH /api/v1/lectures/{id}`, `DELETE /api/v1/lectures/{id}` — Lecture management, favorite/trash, and permanent disk cleanup.
- `POST /api/v1/lectures/{id}/process` — Reserve credits transactionally and enqueue 10-stage pipeline job.
- `GET /api/v1/jobs/{id}` — Current job telemetry, chunks, and partial block previews.
- `GET /api/v1/jobs/{id}/events` — Server-Sent Events (`text/event-stream`) emitting real DB progress updates.
- `POST /api/v1/jobs/{id}/cancel`, `/retry`, `/resume` — Job lifecycle controls with checkpoint resumption.
- `GET /api/v1/media/frames/{frame_id}` & `/api/v1/media/diagrams/{diagram_id}` — Ownership-verified source frame and diagram crop streaming.

## Documents, Verification & Export
- `GET /api/v1/documents/{id}` — Document JSON, blocks, versions, quality metrics (preview-capped if `is_locked=true`).
- `PATCH /api/v1/documents/{id}` — Save TipTap editor changes with version audit entry.
- `POST /api/v1/documents/{id}/verify` — Save verified/edited blocks with before/after diff audit log.
- `POST /api/v1/documents/{id}/reextract-region` — High-res OCR/Vision re-extraction of a single block bounding box.
- `POST /api/v1/documents/{id}/export` — Render PDF (`A4`, `A4_landscape`, `Letter`), `docx`, `markdown`, `txt`, or `json`; returns short-lived HMAC-signed download URL.
- `GET /api/v1/exports/{id}/download` — Verify signed download token (`uid`, `expires`, `sig`) or Bearer ownership before streaming file.

## Plans, Payments & Usage
- `GET /api/v1/plans` — Database-driven active plans.
- `POST /api/v1/payments/orders` — Idempotent Razorpay order creation (`test` mode in development).
- `POST /api/v1/payments/verify` — Server-side HMAC signature verification.
- `POST /api/v1/payments/webhook` — Idempotent webhook settlement (`payment.captured`, `order.paid`, `payment.failed`, `refund.processed`).
- `GET /api/v1/users/me/usage` — Credit balance, processed minutes, OCR/Vision call counts, and credit ledger.

## Admin Console (`/api/v1/admin/*`, requires `administrator` or `super_administrator`)
- `GET /api/v1/admin/overview`, `/users`, `/jobs`, `/payments`, `/tickets`, `/flags`, `/audit-logs`
- `PATCH /api/v1/admin/users/{id}`, `/plans/{code}`, `/flags/{key}`
