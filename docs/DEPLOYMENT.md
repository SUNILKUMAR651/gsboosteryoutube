# BoardVerse AI — Deployment Guide

## Production Topology
- **Web (`apps/web`)**: Next.js standalone production server on port 3000 behind TLS/Nginx.
- **API (`services/api`)**: Gunicorn/Uvicorn FastAPI service on port 8000 connected to PostgreSQL 16 and Redis 7.
- **Workers (`services/worker`)**: Celery workers consuming dedicated queues (`ingestion`, `frames`, `vision`, `ocr`, `reconstruction`, `verification`, `pdf`, `cleanup`) with Chromium + FFmpeg + Noto Sans Devanagari fonts installed.

## Docker Compose Deployment
1. Copy `.env.example` to `.env` and populate production secrets (`JWT_SECRET_KEY`, `SIGNED_URL_SECRET`, `POSTGRES_*`, `GEMINI_API_KEY`, `YOUTUBE_API_KEY`, `RAZORPAY_*`, `ALLOW_DEV_LOGIN_FIXTURES=false`, `APP_ENV=production`).
2. Run database migrations:
   ```bash
   docker compose run --rm api alembic -c services/api/alembic.ini upgrade head
   ```
3. Launch all services:
   ```bash
   docker compose up -d --build
   ```

## Credential Configuration
- **Gemini Vision**: Set `GEMINI_API_KEY` and `GEMINI_VISION_MODEL=gemini-2.5-flash`.
- **YouTube Official Metadata**: Set `YOUTUBE_API_KEY` (YouTube Data API v3 enabled in Google Cloud).
- **Razorpay Live Billing**: Set `RAZORPAY_MODE=live`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`.
- **Firebase Auth**: Set `FIREBASE_PROJECT_ID` and `FIREBASE_CREDENTIALS_JSON`.
