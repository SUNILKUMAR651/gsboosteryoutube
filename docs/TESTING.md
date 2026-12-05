# BoardVerse AI — Testing & Benchmark Suite

## Test Architecture (`tests/`)
- `tests/fixtures/synthetic_lectures.py`: Deterministic OpenCV + Pillow + FFmpeg benchmark video generator producing real MP4 lecture clips for all 14 acceptance scenarios.
- `tests/test_pipeline_scenarios.py`: Pytest suite verifying end-to-end API, CV pipeline, temporal reconstruction, Hindi + English Devanagari + LaTeX math PDF generation, checkpoint resumption, idempotent Razorpay webhooks, and unauthorized PDF access denial.
- `apps/web/tests/e2e.spec.ts`: Playwright browser end-to-end tests covering Landing page, Auth, Workspace, and Document Verification UI.

## Benchmark Scenarios Covered
1. Five-step algebra solution (`2x + 5 = 15` -> `2x = 15 - 5` -> `2x = 10` -> `x = 10/2` -> `x = 5`) preserved in exact order.
2. Teacher erases earlier steps before continuing — earlier steps retained in ledger.
3. Teacher temporarily blocks the board — occlusion detected and recovered from unobstructed neighbors.
4. Hindi (Devanagari) and English appearing together — preserved and embedded cleanly in generated PDF.
5. Fractions, roots, and superscripts converted to valid LaTeX.
6. Geometry diagram (triangle/axes) extracted as high-res crop and optional SVG.
7. Multiple slide transitions captured cleanly with `SLIDE_CHANGED` events.
8. Equation correction preserved chronologically as `CORRECTION_DETECTED`.
9. Repeated unchanged frames deduplicated without inflating block count.
10. Blurry/unreadable frame flagged `[UNCLEAR]` with low confidence rather than hallucinated.
11. Video with no teaching board reports `board_detected=False` without fabricating notes.
12. Interrupted job checkpoint resumption finishes cleanly without losing earlier chunks.
13. Duplicate Razorpay webhook delivery credits user exactly once.
14. Unauthorized user attempting to download another user's private PDF receives `403 Forbidden`.

## Running Tests
```bash
# Backend & Pipeline Suite
pytest tests/ -v

# Frontend E2E Suite
cd apps/web && npx playwright test
```
