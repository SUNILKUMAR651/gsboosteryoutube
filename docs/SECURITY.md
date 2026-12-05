# BoardVerse AI — Security, Privacy & Compliance

## Threat Controls Implemented
1. **Authentication & RBAC**: Bcrypt password hashing (cost 12), signed HS256 JWTs, optional Firebase Admin ID token verification, hierarchical roles (`guest`, `free_user`, `paid_user`, `institute_member`, `support_agent`, `administrator`, `super_administrator`), and backend ownership enforcement on every lecture, frame, diagram, document, and export route.
2. **Untrusted Input & XSS / PDF Injection Isolation**: Extracted OCR/VLM text and external video metadata are treated as untrusted data. All HTML passed to Playwright/Chromium PDF rendering is escaped (`html.escape`) and SVG/rich fragments are sanitized with `nh3` (`sanitize_html`).
3. **SSRF Protection (`validate_safe_external_url`)**: External cloud URLs and YouTube URLs restrict schemes to `http`/`https`, verify allowlisted hosts when applicable, and resolve hostnames to reject loopback, RFC1918 private, link-local, multicast, and cloud metadata IP addresses.
4. **File Upload Safety**: Enforces allowed extensions (`.mp4`, `.mkv`, `.webm`, `.mov`), container magic-byte verification (`ftyp` / EBML), streaming size limit (`MAX_UPLOAD_MB`), and randomized UUID storage paths outside web roots.
5. **Document Entitlement & Signed Downloads**: Locked documents restrict serialized blocks and preview PDFs server-side (never merely hiding full PDFs with CSS blur). Full file downloads use short-lived HMAC-SHA256 signed URLs (`uid`, `expires`, `sig`) verified with constant-time `hmac.compare_digest`.
6. **Payment Integrity**: Razorpay checkout verification and webhook settlement enforce HMAC-SHA256 signatures and database-level idempotency (`idempotency_key`, unique `razorpay_payment_id`).
7. **Copyright & Platform Policy Compliance**: Requires explicit `rights_confirmed=true` prior to upload/processing, never bypasses DRM/private YouTube access controls, and supports full user-initiated deletion of lectures and accounts.
8. **HTTP Security Headers & Rate Limiting**: SlowAPI per-IP throttling plus `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `X-Request-ID`.
