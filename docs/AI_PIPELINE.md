# BoardVerse AI — Computer Vision & AI Pipeline

## 6-Stage Computer Vision Pipeline (`services/vision/`)

1. **Video Ingestion (`ingestion.py`)**: Inspects containers with FFprobe (`duration`, `width`, `height`, `fps`, `codec`, `rotation`), computes streaming SHA-256 hashes, normalizes stream orientation, and creates chunked manifests (`chunk_seconds=120`).
2. **Adaptive Frame Extraction (`adaptive_extractor.py`)**: Never relies solely on fixed intervals. Adapts cadence between `0.35s` (active writing/motion) and `1.5s` (static board), while retaining a rolling sharpest pre-change buffer immediately before board erasure or slide jumps.
3. **Teaching Board Detection (`board_detector.py`)**: Uses deterministic edge contour quadrilateral localization, chromatic surface classification (`whiteboard`, `blackboard`, `smart_board`, `slide_deck`, `no_board`), perspective homography (`cv2.getPerspectiveTransform` + `cv2.warpPerspective`), and manual ROI overrides. Does **not** claim an untrained generic YOLO model detects classroom boards; custom detector weights can be integrated cleanly at the region proposal hook.
4. **Image Enhancement (`enhancer.py`)**: Non-generative preprocessing preserving raw frames alongside enhanced outputs—bilateral denoising, CLAHE contrast normalization, whiteboard illumination division, blackboard chalk boosting, glare ratio detection, and gentle unsharp masking.
5. **Teacher Occlusion Handling (`occlusion.py`)**: Detects skin-tone and solid foreground silhouettes (excluding thin ink/chalk strokes) and recovers occluded regions from adjacent clear frames without hallucinating permanently obscured writing.
6. **9-Factor Frame Quality Scoring (`quality.py`)**: Scores Laplacian sharpness, Sobel motion blur, board visibility, occlusion ratio, stroke readability, RMS contrast, glare, resolution, and completeness.

## Recognition & Cost Optimization (`services/ocr/`)
- Deduplicates unchanged frames via 64-bit `dHash` before running OCR.
- Caches OCR/VLM outputs by SHA-256 of image bytes + mode + language + model version.
- Runs local OCR (`RapidOCR` ONNX / `Tesseract` `hin+eng`) first, escalating to `Gemini` or `OpenAI` Vision using the `BoardVerse Vision` structured JSON prompt only when confidence is low or high-fidelity mode is selected.
- Converts mathematical steps into KaTeX-compatible LaTeX and runs optional SymPy consistency checks without rewriting teacher steps.
- Halts processing cleanly (`status="paused"`) if `AI_MAX_COST_USD_PER_LECTURE` is exceeded.

## Temporal Reconstruction (`services/reconstruction/`)
- Compares frames via `SSIM` + spatial bounding box alignment + normalized text similarity.
- Archives blocks on `TEXT_ERASED`, `BOARD_CLEARED`, and `SLIDE_CHANGED` instead of deleting earlier steps.
- Records `CORRECTION_DETECTED` chronologically when an existing equation is overwritten.
- Marks genuinely unreadable or blurry regions as `[UNCLEAR]` for human verification.
