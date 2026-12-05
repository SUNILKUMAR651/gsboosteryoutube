# BoardVerse AI — System Architecture

## 1. Design Philosophy

BoardVerse AI is engineered around **source fidelity**. Rather than summarizing audio transcripts or hallucinating solutions, the pipeline treats video frames as primary evidence:

1. **Local Computer Vision First**: Adaptive frame extraction, board boundary localization, occlusion masking, perceptual hashing, and SSIM region diffing run locally before any paid AI vision API is invoked.
2. **Temporal State Preservation**: Writing on a classroom board is incremental and non-monotonic (teachers write, pause, erase, overwrite, block the board, or switch slides). A stateful temporal ledger tracks `TEXT_ADDED`, `TEXT_UPDATED`, `TEXT_ERASED`, `EQUATION_ADDED`, `DIAGRAM_ADDED`, `SLIDE_CHANGED`, `BOARD_CLEARED`, `OCCLUSION_DETECTED`, and `CORRECTION_DETECTED`.
3. **Provider-Routed Multimodal Recognition**: Standard printed text routes through local OCR (PaddleOCR / RapidOCR / Tesseract), while complex handwritten math, mixed Hindi-English script, and diagrams route by region crop to configured Vision LLMs (`Gemini` / `OpenAI` / local VLM) with response validation and request caching.
4. **Human-in-the-Loop Verification**: Every extracted block carries `source_frame_id`, `source_image_reference`, `timestamp_start`, `timestamp_end`, `bounding_box`, `confidence`, and optional `uncertain_regions`. Users inspect and edit blocks side-by-side against the source frame before generating final exports.

---

## 2. High-Level Component Diagram

```mermaid
flowchart LR
    U[Next.js Web App<br/>Workspace, TipTap Editor, PDF Preview] -->|REST + SSE| API[FastAPI Backend<br/>Auth, Billing, Jobs, Contracts]
    API --> DB[(PostgreSQL / SQLAlchemy)]
    API --> OBJ[(Private Storage<br/>Frames, Crops, PDFs)]
    API -->|Enqueue / Heartbeat| Q[(Redis + Celery Queues)]
    Q --> W[Pipeline Workers]
    W --> V[services/vision<br/>FFprobe, Adaptive Frames, Board ROI, Enhancement, Occlusion, Quality]
    V --> R[services/reconstruction<br/>pHash, SSIM, Board Events, Temporal Ledger]
    W --> OCR[services/ocr<br/>Paddle/RapidOCR/Tesseract + Gemini Vision + Cache + SymPy Check]
    OCR --> R
    R --> VER[Second-Pass Verifier<br/>Cross-frame & Consistency Check]
    VER --> PDF[services/pdf<br/>Sanitized HTML + KaTeX + Chromium PDF / DOCX / MD]
    PDF --> OBJ
```

---

## 3. Service Boundaries

| Service / Package | Responsibility |
| --- | --- |
| `apps/web` | Next.js 15 App Router UI: Landing page, Auth, 3-panel Workspace, Real-time SSE Processing Console, TipTap Split-Screen Verification Editor, PDF Preview & Monetization, Admin Console. |
| `services/api` | Versioned FastAPI REST API (`/api/v1`), RBAC & ownership middleware, Firebase/JWT auth, Razorpay checkout/webhook verification, transactional credit accounting, SSE stream. |
| `services/worker` | Celery task queues (`ingestion`, `frames`, `vision`, `ocr`, `reconstruction`, `verification`, `pdf`, `cleanup`) plus checkpointing and local threaded/async worker parity. |
| `services/vision` | Video validation & FFprobe inspection, adaptive sampling, board detection & homography, CLAHE/denoising/glare preprocessing, occlusion detection/recovery, quality scoring. |
| `services/ocr` | Provider registry (`rapidocr`, `tesseract`, `paddleocr`, `gemini`, `openai_vision`, `heuristic_dev`), rate limiting, retries, hash caching, structured BoardVerse Vision JSON parser, SymPy warning checker. |
| `services/reconstruction` | Perceptual hashing, SSIM diffing, board state alignment, chronological event emission, multi-frame merging, erasure preservation, second-pass verification. |
| `services/pdf` | HTML sanitizer, KaTeX server/headless math rendering, Noto Sans Devanagari + Inter font embedding, Chromium headless PDF rendering, DOCX/Markdown/Text/JSON exporters. |
| `packages/contracts` | Shared schemas for `BoardVisionResponse`, `ExtractedBlock`, `BoardEvent`, `ProcessingJob`, and API DTOs. |
| `packages/ui` | Shared color tokens (deep emerald `#0F5132`, mint `#10B981`, warm off-white `#FAF9F5`, forest dark `#0B1410`), typography, and layout primitives. |

---

## 4. Security & Data Flow Guarantees

- **Untrusted Input Isolation**: All remote metadata, OCR strings, and VLM outputs are parsed into strict Pydantic schemas and sanitized with allowlisted HTML sanitization before reaching the browser or headless PDF renderer.
- **SSRF Protection**: Cloud URLs and YouTube URLs are strictly validated against scheme, hostname, DNS resolution (blocking loopback, link-local, RFC1918 private ranges, and cloud metadata IPs), and platform rules.
- **Authorization & Entitlements**: Every lecture, frame, document, and export checks resource ownership (`user_id`) or admin role. Locked PDFs return only explicitly permitted preview pages; full exports require verified entitlements and short-lived HMAC-signed URLs.
- **Transactional Billing & Idempotency**: Razorpay payments verify HMAC-SHA256 signatures and deduplicate webhook deliveries via `idempotency_key` and unique `razorpay_payment_id` constraints inside database transactions.
