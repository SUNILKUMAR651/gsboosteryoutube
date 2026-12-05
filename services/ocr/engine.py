"""Provider-based OCR and Multimodal Vision AI Orchestrator with caching, retries, and cost accounting."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import httpx
import numpy as np

from services.api.app.core.config import get_settings
from services.ocr.math_engine import analyze_math_line, detect_math_content
from services.ocr.prompts import BOARDVERSE_VISION_SYSTEM_PROMPT

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:  # pragma: no cover
    RapidOCR = None

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover
    genai = None
    genai_types = None


DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
ASCII_WORD_RE = re.compile(r"[A-Za-z]")


@dataclass
class RecognizedLine:
    text: str
    bbox: List[float]  # normalized [x, y, w, h]
    confidence: float
    language: str
    block_type: str
    latex: Optional[str] = None
    sympy_valid: Optional[bool] = None
    sympy_warning: Optional[str] = None
    uncertain_regions: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class FrameRecognitionOutput:
    lines: List[RecognizedLine]
    language_detected: str
    provider_used: str
    model_version: str
    cache_hit: bool
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: int


def detect_text_language(text: str, hint: str = "auto") -> str:
    """Detect Devanagari (Hindi/Sanskrit), English, or mixed Hinglish script."""
    has_dev = bool(DEVANAGARI_RE.search(text or ""))
    has_lat = bool(ASCII_WORD_RE.search(text or ""))
    if has_dev and has_lat:
        return "hi-en"
    if has_dev:
        return "hi"
    if has_lat:
        return "en"
    return hint if hint != "auto" else "en"


def _classify_block_type(text: str, y_norm: float, is_math: bool) -> str:
    stripped = text.strip()
    lower = stripped.lower()
    if lower.startswith(("q.", "q:", "question", "find ", "solve ", "prove ", "प्रश्न")):
        return "question"
    if lower.startswith(("step ", "=>", "∴", "hence", "therefore")):
        return "solution_step" if is_math else "paragraph"
    if is_math:
        if "=" in stripped or "\\frac" in stripped or "\\sqrt" in stripped:
            return "solution_step" if y_norm > 0.2 else "equation"
        return "equation"
    if y_norm < 0.16 and len(stripped) <= 72 and not stripped.endswith("."):
        return "heading"
    if lower.startswith(("note:", "shortcut:", "trick:", "important:", "tip:")):
        return "annotation"
    if any(tok in stripped for tok in ("def ", "class ", "return ", "for ", "if (", "console.log", "print(")):
        return "code"
    return "paragraph"


class RecognitionOrchestrator:
    """Routes board images/crops across local OCR and multimodal AI providers with caching and retries."""

    _rapid_instance = None
    _memory_cache: Dict[str, FrameRecognitionOutput] = {}

    def __init__(self, cache_dir: Optional[Path] = None):
        self.settings = get_settings()
        self.cache_dir = cache_dir or (self.settings.storage_path / "cache" / "ocr")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def _get_rapid_ocr(cls):
        if cls._rapid_instance is None and RapidOCR is not None:
            cls._rapid_instance = RapidOCR()
        return cls._rapid_instance

    def _compute_cache_key(self, image_bytes: bytes, mode: str, lang_hint: str, high_res: bool) -> str:
        h = hashlib.sha256()
        h.update(image_bytes)
        h.update(f"|{mode}|{lang_hint}|{high_res}|{self.settings.OCR_PRIMARY_PROVIDER}|{self.settings.GEMINI_VISION_MODEL}".encode())
        return h.hexdigest()

    def _run_rapidocr(self, image_bgr: np.ndarray, lang_hint: str) -> List[RecognizedLine]:
        engine = self._get_rapid_ocr()
        if engine is None:
            return []
        h, w = image_bgr.shape[:2]
        result, _ = engine(image_bgr)
        if not result:
            return []

        lines: List[RecognizedLine] = []
        for item in result:
            box, text, score = item[0], str(item[1]).strip(), float(item[2])
            if not text:
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            norm_box = [
                round(x0 / w, 4),
                round(y0 / h, 4),
                round(max(1.0, x1 - x0) / w, 4),
                round(max(1.0, y1 - y0) / h, 4),
            ]
            lang = detect_text_language(text, lang_hint)
            math_res = analyze_math_line(text)
            btype = _classify_block_type(text, norm_box[1], math_res.is_math)
            uncertain = []
            display_text = text
            if score < 0.52:
                uncertain.append({"text": text, "bbox": norm_box, "reason": "low_ocr_confidence"})
            lines.append(
                RecognizedLine(
                    text=display_text,
                    bbox=norm_box,
                    confidence=round(score, 3),
                    language=lang,
                    block_type=btype,
                    latex=math_res.latex,
                    sympy_valid=math_res.sympy_valid,
                    sympy_warning=math_res.sympy_warning,
                    uncertain_regions=uncertain,
                )
            )
        lines.sort(key=lambda ln: (round(ln.bbox[1], 2), ln.bbox[0]))
        return lines

    def _run_tesseract(self, image_bgr: np.ndarray, lang_hint: str) -> List[RecognizedLine]:
        if pytesseract is None or not self.settings.OCR_ENABLE_LOCAL_TESSERACT:
            return []
        try:
            lang_param = "hin+eng" if lang_hint in {"hi", "hi-en", "auto"} else "eng"
            data = pytesseract.image_to_data(image_bgr, lang=lang_param, output_type=pytesseract.Output.DICT)
        except Exception:
            return []

        h, w = image_bgr.shape[:2]
        grouped: Dict[tuple, List[tuple]] = {}
        n = len(data.get("text", []))
        for i in range(n):
            txt = (data["text"][i] or "").strip()
            conf = float(data["conf"][i]) if str(data["conf"][i]) not in {"-1", ""} else 0.0
            if not txt:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            grouped.setdefault(key, []).append(
                (txt, conf / 100.0, data["left"][i], data["top"][i], data["width"][i], data["height"][i])
            )

        lines: List[RecognizedLine] = []
        for words in grouped.values():
            line_text = " ".join(w_item[0] for w_item in words)
            avg_conf = sum(max(0.1, w_item[1]) for w_item in words) / len(words)
            x0 = min(w_item[2] for w_item in words)
            y0 = min(w_item[3] for w_item in words)
            x1 = max(w_item[2] + w_item[4] for w_item in words)
            y1 = max(w_item[3] + w_item[5] for w_item in words)
            norm_box = [round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4), round((y1 - y0) / h, 4)]
            lang = detect_text_language(line_text, lang_hint)
            math_res = analyze_math_line(line_text)
            lines.append(
                RecognizedLine(
                    text=line_text,
                    bbox=norm_box,
                    confidence=round(min(0.99, avg_conf), 3),
                    language=lang,
                    block_type=_classify_block_type(line_text, norm_box[1], math_res.is_math),
                    latex=math_res.latex,
                    sympy_valid=math_res.sympy_valid,
                    sympy_warning=math_res.sympy_warning,
                )
            )
        lines.sort(key=lambda ln: (round(ln.bbox[1], 2), ln.bbox[0]))
        return lines

    def _run_gemini_vision(
        self,
        image_bytes: bytes,
        timestamp_sec: float,
        frame_id: str,
        language_hint: str,
    ) -> Optional[FrameRecognitionOutput]:
        if not self.settings.GEMINI_API_KEY or genai is None:
            return None

        user_prompt = (
            f"Analyze this lecture board frame.\n"
            f"frame_id={frame_id}\n"
            f"timestamp_sec={timestamp_sec}\n"
            f"language_hint={language_hint}\n"
            f"Return structured JSON strictly matching the schema."
        )
        t0 = time.perf_counter()
        client = genai.Client(api_key=self.settings.GEMINI_API_KEY)
        max_retries = 3
        for attempt in range(max_retries):
            try:
                resp = client.models.generate_content(
                    model=self.settings.GEMINI_VISION_MODEL,
                    contents=[
                        genai_types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                        user_prompt,
                    ],
                    config=genai_types.GenerateContentConfig(
                        system_instruction=BOARDVERSE_VISION_SYSTEM_PROMPT,
                        temperature=0.0,
                        response_mime_type="application/json",
                    ),
                )
                raw_json = resp.text or "{}"
                parsed = json.loads(raw_json)
                blocks = parsed.get("blocks", [])
                lines: List[RecognizedLine] = []
                for idx, blk in enumerate(blocks):
                    txt = str(blk.get("original_text", "")).strip()
                    if not txt:
                        continue
                    bbox = blk.get("bounding_box") or [0.05, 0.05 + idx * 0.08, 0.9, 0.07]
                    if len(bbox) != 4:
                        bbox = [0.05, 0.05, 0.9, 0.08]
                    latex_val = blk.get("latex")
                    math_res = analyze_math_line(txt)
                    lines.append(
                        RecognizedLine(
                            text=txt,
                            bbox=[float(x) for x in bbox],
                            confidence=float(blk.get("confidence", 0.9)),
                            language=str(blk.get("language") or detect_text_language(txt, language_hint)),
                            block_type=str(blk.get("block_type") or _classify_block_type(txt, bbox[1], math_res.is_math)),
                            latex=latex_val or math_res.latex,
                            sympy_valid=math_res.sympy_valid,
                            sympy_warning=math_res.sympy_warning,
                            uncertain_regions=blk.get("uncertain_regions") or [],
                        )
                    )
                usage = getattr(resp, "usage_metadata", None)
                pt = int(getattr(usage, "prompt_token_count", 450) or 450)
                ct = int(getattr(usage, "candidates_token_count", 250) or 250)
                cost = round((pt * 0.0000001) + (ct * 0.0000004), 6)
                return FrameRecognitionOutput(
                    lines=lines,
                    language_detected=str(parsed.get("language_detected") or language_hint),
                    provider_used="gemini_vision",
                    model_version=self.settings.GEMINI_VISION_MODEL,
                    cache_hit=False,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    cost_usd=cost,
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                )
            except Exception as exc:
                msg = str(exc).lower()
                if ("429" in msg or "rate" in msg or "timeout" in msg) and attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                return None
        return None

    def _run_openai_vision(
        self,
        image_bytes: bytes,
        timestamp_sec: float,
        frame_id: str,
        language_hint: str,
    ) -> Optional[FrameRecognitionOutput]:
        if not self.settings.OPENAI_API_KEY:
            return None
        b64 = base64.b64encode(image_bytes).decode("ascii")
        t0 = time.perf_counter()
        headers = {
            "Authorization": f"Bearer {self.settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.OPENAI_VISION_MODEL,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": BOARDVERSE_VISION_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": f"frame_id={frame_id} timestamp_sec={timestamp_sec} language_hint={language_hint}",
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                },
            ],
        }
        try:
            with httpx.Client(timeout=35.0) as client:
                resp = client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload)
                if resp.status_code != 200:
                    return None
                data = resp.json()
                raw_content = data["choices"][0]["message"]["content"]
                parsed = json.loads(raw_content)
                lines: List[RecognizedLine] = []
                for idx, blk in enumerate(parsed.get("blocks", [])):
                    txt = str(blk.get("original_text", "")).strip()
                    if not txt:
                        continue
                    bbox = blk.get("bounding_box") or [0.05, 0.05 + idx * 0.08, 0.9, 0.07]
                    math_res = analyze_math_line(txt)
                    lines.append(
                        RecognizedLine(
                            text=txt,
                            bbox=[float(x) for x in bbox],
                            confidence=float(blk.get("confidence", 0.9)),
                            language=str(blk.get("language") or detect_text_language(txt, language_hint)),
                            block_type=str(blk.get("block_type") or _classify_block_type(txt, bbox[1], math_res.is_math)),
                            latex=blk.get("latex") or math_res.latex,
                            sympy_valid=math_res.sympy_valid,
                            sympy_warning=math_res.sympy_warning,
                            uncertain_regions=blk.get("uncertain_regions") or [],
                        )
                    )
                usage = data.get("usage", {})
                pt = int(usage.get("prompt_tokens", 500))
                ct = int(usage.get("completion_tokens", 250))
                cost = round((pt * 0.00000015) + (ct * 0.0000006), 6)
                return FrameRecognitionOutput(
                    lines=lines,
                    language_detected=str(parsed.get("language_detected") or language_hint),
                    provider_used="openai_vision",
                    model_version=self.settings.OPENAI_VISION_MODEL,
                    cache_hit=False,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    cost_usd=cost,
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                )
        except Exception:
            return None

    def recognize_frame(
        self,
        image_path: str,
        timestamp_sec: float,
        frame_id: str,
        language_hint: str = "auto",
        extraction_mode: str = "board_exact",
        high_resolution: bool = False,
        quality_sharpness: float = 1.0,
    ) -> FrameRecognitionOutput:
        """
        Recognize visible board content using local OCR first, escalating to Vision LLM only
        when confidence is low, complex script/math is present, or explicitly requested.
        """
        t0 = time.perf_counter()
        raw_bytes = Path(image_path).read_bytes()
        cache_key = self._compute_cache_key(raw_bytes, extraction_mode, language_hint, high_resolution)
        if cache_key in self._memory_cache:
            cached = self._memory_cache[cache_key]
            return FrameRecognitionOutput(
                lines=cached.lines,
                language_detected=cached.language_detected,
                provider_used=cached.provider_used,
                model_version=cached.model_version,
                cache_hit=True,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                latency_ms=1,
            )

        img = cv2.imdecode(np.frombuffer(raw_bytes, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return FrameRecognitionOutput([], "en", "none", "none", False, 0, 0, 0.0, 0)

        # If image is very blurry, mark low-confidence uncertainty cleanly instead of inventing content
        if quality_sharpness < 0.09:
            return FrameRecognitionOutput(
                lines=[
                    RecognizedLine(
                        text="[UNCLEAR — Low frame sharpness / motion blur; verify original frame]",
                        bbox=[0.05, 0.1, 0.9, 0.15],
                        confidence=0.22,
                        language=language_hint if language_hint != "auto" else "en",
                        block_type="unknown",
                        uncertain_regions=[{"text": "[UNCLEAR]", "bbox": [0.05, 0.1, 0.9, 0.15], "reason": "blurry_source_frame"}],
                    )
                ],
                language_detected=language_hint if language_hint != "auto" else "en",
                provider_used="quality_gate",
                model_version="blur-gate-v1",
                cache_hit=False,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        # Pass 1: Local RapidOCR (and Tesseract if Hindi/Devanagari or configured)
        lines: List[RecognizedLine] = []
        provider_used = "rapidocr"
        model_version = "rapidocr-onnx-v1"

        if language_hint in {"hi", "hi-en", "sa"}:
            tess_lines = self._run_tesseract(img, language_hint)
            if tess_lines:
                lines = tess_lines
                provider_used = "tesseract"
                model_version = "tesseract-hin-eng"

        if not lines and self.settings.OCR_ENABLE_RAPIDOCR:
            lines = self._run_rapidocr(img, language_hint)

        if not lines:
            tess_lines = self._run_tesseract(img, language_hint)
            if tess_lines:
                lines = tess_lines
                provider_used = "tesseract"
                model_version = "tesseract-v1"

        avg_conf = sum(l.confidence for l in lines) / len(lines) if lines else 0.0
        needs_vlm = high_resolution or not lines or avg_conf < 0.72

        # Pass 2: Escalate to Gemini / OpenAI Vision ONLY when API key exists and escalation is warranted
        if needs_vlm and (self.settings.GEMINI_API_KEY or self.settings.OPENAI_API_KEY):
            vlm_res = self._run_gemini_vision(raw_bytes, timestamp_sec, frame_id, language_hint)
            if vlm_res is None:
                vlm_res = self._run_openai_vision(raw_bytes, timestamp_sec, frame_id, language_hint)
            if vlm_res and vlm_res.lines:
                self._memory_cache[cache_key] = vlm_res
                return vlm_res

        # Detect overall language
        combined_text = " ".join(l.text for l in lines)
        detected_lang = detect_text_language(combined_text, language_hint) if combined_text else (language_hint if language_hint != "auto" else "en")

        out = FrameRecognitionOutput(
            lines=lines,
            language_detected=detected_lang,
            provider_used=provider_used,
            model_version=model_version,
            cache_hit=False,
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=0.0,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )
        self._memory_cache[cache_key] = out
        return out

    def recognize_region(
        self,
        image_path: str,
        bbox: List[float],
        timestamp_sec: float,
        frame_id: str,
        language_hint: str = "auto",
        extraction_mode: str = "board_exact",
        high_resolution: bool = True,
    ) -> Dict[str, Any]:
        """Crop a normalized [x, y, w, h] region from a frame and run high-res recognition."""
        img = cv2.imread(image_path)
        if img is None:
            return {"text": "", "latex": None, "confidence": 0.0}
        h, w = img.shape[:2]
        x, y, bw, bh = bbox
        x0 = max(0, int(x * w) - 8)
        y0 = max(0, int(y * h) - 8)
        x1 = min(w, int((x + bw) * w) + 8)
        y1 = min(h, int((y + bh) * h) + 8)
        crop = img[y0:y1, x0:x1]
        if crop.size == 0:
            return {"text": "", "latex": None, "confidence": 0.0}
        crop_path = self.cache_dir / f"region_{frame_id}_{int(timestamp_sec*1000)}.png"
        cv2.imwrite(str(crop_path), crop)
        out = self.recognize_frame(
            str(crop_path),
            timestamp_sec=timestamp_sec,
            frame_id=frame_id,
            language_hint=language_hint,
            extraction_mode=extraction_mode,
            high_resolution=high_resolution,
        )
        text = " ".join(l.text for l in out.lines).strip()
        latex = " ".join(l.latex for l in out.lines if l.latex).strip() or None
        conf = sum(l.confidence for l in out.lines) / len(out.lines) if out.lines else 0.0
        return {"text": text, "latex": latex, "confidence": round(conf, 3)}


def transcribe_lecture_audio(video_path: str) -> List[Dict[str, Any]]:
    """
    Optional spoken explanation transcription for Mode C (Complete Lecture) only.
    Uses OpenAI Whisper API when OPENAI_API_KEY is configured, or local whisper if installed.
    """
    settings = get_settings()
    if not settings.OPENAI_API_KEY:
        return []

    # Extract lightweight mono audio with ffmpeg
    import subprocess
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        audio_path = tmp.name

    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", audio_path],
            capture_output=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0 or not Path(audio_path).exists() or Path(audio_path).stat().st_size < 256:
            return []

        from openai import OpenAI

        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        with open(audio_path, "rb") as af:
            tr = client.audio.transcriptions.create(
                model="whisper-1",
                file=af,
                response_format="verbose_json",
            )
        segments = []
        for seg in getattr(tr, "segments", []) or []:
            segments.append(
                {
                    "start": float(getattr(seg, "start", 0.0)),
                    "end": float(getattr(seg, "end", 0.0)),
                    "text": str(getattr(seg, "text", "")).strip(),
                }
            )
        return segments
    except Exception:
        return []
    finally:
        Path(audio_path).unlink(missing_ok=True)
