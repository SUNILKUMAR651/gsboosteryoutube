# BoardVerse AI

**Every Lecture. Every Step. Perfectly Preserved.**

BoardVerse AI is an end-to-end visual lecture extraction SaaS platform that converts digital smart board, blackboard, whiteboard, tablet-handwritten, and slide-based lecture videos into accurate, chronological, verifiable PDF notes.

Unlike transcript summarizers, BoardVerse AI focuses on **visual board extraction**:
- Preserves every visible mathematical step in the teacher's exact chronological order
- Recovers erased board states and handles temporary teacher occlusion across frames
- Supports Hindi, English, Devanagari, Hinglish, and mixed-language content
- Reconstructs LaTeX math, tables, and diagrams while linking every block back to its source frame and timestamp
- Offers 4 extraction modes: **Board Exact** (default), **Smart Board Notes**, **Complete Lecture**, and **Original Board Snapshots**
- Provides a TipTap-powered split-screen verification editor and real Playwright/Chromium + KaTeX PDF generation

---

## Monorepo Structure

```text
boardverse-ai/
├── apps/
│   └── web/                  # Next.js (TypeScript, Tailwind CSS, TipTap, KaTeX, Framer Motion)
├── services/
│   ├── api/                  # FastAPI REST API, SQLAlchemy, Alembic, Auth, Razorpay, SSE
│   ├── worker/               # Celery + Redis distributed queues + local async fallback runner
│   ├── vision/               # FFmpeg/FFprobe ingestion, adaptive frame extraction, board ROI, enhancement, quality scoring
│   ├── ocr/                  # Multi-provider OCR + BoardVerse Vision multimodal AI + caching + SymPy math checks
│   ├── reconstruction/       # Stateful temporal board reconstruction engine + second-pass verifier
│   └── pdf/                  # HTML + KaTeX + Chromium/Playwright PDF + DOCX/MD/TXT/JSON exporter
├── packages/
│   ├── ui/                   # Shared design tokens and reusable UI primitives
│   └── contracts/            # Shared TypeScript & JSON API contracts and BoardVerse Vision schemas
├── infrastructure/           # Dockerfiles, Nginx config, deployment manifests
├── tests/                    # Pytest backend/CV/pipeline tests + Playwright E2E tests + synthetic benchmark generator
└── docs/                     # Architecture, implementation plan, API, AI pipeline, security, testing, deployment docs
```

---

## Quick Start (Local Development)

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and **npm**
- **FFmpeg & FFprobe** available on `PATH`
- Optional for production scale: **PostgreSQL 16**, **Redis 7**, **Tesseract OCR**, **Google Chrome / Playwright**

### 1. Configure Environment
```bash
cp .env.example .env
```
In local development, BoardVerse AI runs out of the box with SQLite (`sqlite:///./boardverse_dev.db`), local filesystem object storage (`./storage`), and an in-process background worker when Redis/Postgres are not running. Configure `DATABASE_URL`, `REDIS_URL`, `GEMINI_API_KEY`, `YOUTUBE_API_KEY`, `FIREBASE_*`, and `RAZORPAY_*` in `.env` for external services.

### 2. Backend Setup
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r services/api/requirements.txt
alembic -c services/api/alembic.ini upgrade head
uvicorn services.api.app.main:app --reload --port 8000
```

### 3. Frontend Setup
```bash
cd apps/web
npm install
npm run dev
```

Open `http://localhost:3000` in your browser and `http://localhost:8000/docs` for OpenAPI documentation.

### 4. Docker Compose (PostgreSQL + Redis + API + Worker + Web)
```bash
docker compose up --build
```

---

## Documentation
- [Architecture](docs/ARCHITECTURE.md)
- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [AI & CV Pipeline](docs/AI_PIPELINE.md)
- [Security & Compliance](docs/SECURITY.md)
- [Testing & Benchmarks](docs/TESTING.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
