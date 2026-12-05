"""Stage 1: Video Ingestion — FFprobe metadata inspection, orientation normalization, source hashing, and chunk manifests."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class VideoMetadata:
    duration_seconds: float
    width: int
    height: int
    fps: float
    codec: str
    rotation: int = 0
    has_audio: bool = False


@dataclass
class ProcessingManifest:
    lecture_id: str
    video_path: str
    source_hash: str
    metadata: VideoMetadata
    chunks: List[dict] = field(default_factory=list)


def compute_sha256(file_path: str) -> str:
    """Stream-compute SHA-256 hash without loading large videos into memory."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_video_ffprobe(video_path: str) -> VideoMetadata:
    """Inspect video metadata with FFprobe, falling back to OpenCV if needed."""
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            streams = data.get("streams", [])
            fmt = data.get("format", {})
            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

            duration = float(fmt.get("duration") or (v_stream.get("duration") if v_stream else 0.0) or 0.0)
            width = int(v_stream.get("width", 0)) if v_stream else 0
            height = int(v_stream.get("height", 0)) if v_stream else 0
            codec = str(v_stream.get("codec_name", "unknown")) if v_stream else "unknown"

            fps = 30.0
            if v_stream and v_stream.get("avg_frame_rate"):
                parts = str(v_stream["avg_frame_rate"]).split("/")
                if len(parts) == 2 and float(parts[1]) > 0:
                    fps = round(float(parts[0]) / float(parts[1]), 3)

            rotation = 0
            if v_stream:
                tags = v_stream.get("tags", {}) or {}
                if "rotate" in tags:
                    try:
                        rotation = int(tags["rotate"])
                    except ValueError:
                        rotation = 0
                for sd in v_stream.get("side_data_list", []) or []:
                    if "rotation" in sd:
                        try:
                            rotation = int(sd["rotation"])
                        except ValueError:
                            pass

            return VideoMetadata(
                duration_seconds=duration,
                width=width,
                height=height,
                fps=fps,
                codec=codec,
                rotation=rotation,
                has_audio=a_stream is not None,
            )
    except (subprocess.SubprocessError, ValueError, FileNotFoundError):
        pass

    # Fallback to OpenCV inspection
    import cv2

    cap = cv2.VideoCapture(str(path))
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        frame_count = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        duration = (frame_count / fps) if fps > 0 else 0.0
        return VideoMetadata(duration_seconds=duration, width=width, height=height, fps=fps, codec="opencv_fallback")
    finally:
        cap.release()


def normalize_orientation(image, rotation: int):
    """Apply lossless 90/180/270 orientation normalization from stream metadata."""
    import cv2

    rot = rotation % 360
    if rot == 90 or rot == -270:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    if rot == 180 or rot == -180:
        return cv2.rotate(image, cv2.ROTATE_180)
    if rot == 270 or rot == -90:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


def create_processing_manifest(
    video_path: str,
    lecture_id: str,
    chunk_seconds: float = 120.0,
) -> ProcessingManifest:
    """Build a chunked resumable processing manifest for a lecture video."""
    metadata = inspect_video_ffprobe(video_path)
    src_hash = compute_sha256(video_path)
    duration = max(1.0, metadata.duration_seconds)
    chunks: List[dict] = []
    idx = 0
    cursor = 0.0
    while cursor < duration:
        end_s = min(duration, cursor + chunk_seconds)
        chunks.append(
            {
                "chunk_index": idx,
                "start_sec": round(cursor, 3),
                "end_sec": round(end_s, 3),
            }
        )
        idx += 1
        cursor = end_s

    return ProcessingManifest(
        lecture_id=lecture_id,
        video_path=video_path,
        source_hash=src_hash,
        metadata=metadata,
        chunks=chunks,
    )
