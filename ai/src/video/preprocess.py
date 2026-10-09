"""FFmpeg preprocessing; no Python video dependencies."""

import json
import math
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path


def run_media(args):
    if not shutil.which(args[0]):
        raise RuntimeError(f"{args[0]} is missing. Install FFmpeg and add its bin directory to PATH.")
    result = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[-1500:]}")
    return result.stdout


def inspect_video(video_path):
    data = json.loads(run_media([
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(video_path),
    ]))
    stream = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if stream is None:
        raise ValueError("Input has no video stream.")
    duration = float(stream.get("duration") or data["format"].get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Could not determine a positive video duration.")
    try:
        fps = float(Fraction(stream.get("avg_frame_rate", "0/1")))
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duration_sec": duration, "fps": fps,
        "width": stream["width"], "height": stream["height"],
        "has_audio": any(s["codec_type"] == "audio" for s in data["streams"]),
    }


def extract_audio(video_path, audio_path, has_audio):
    if not has_audio:
        return None
    run_media([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video_path), "-map", "0:a:0", "-vn",
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio_path),
    ])
    return audio_path


def extract_keyframes(video_path, output_dir, duration_sec, interval_sec=2.0):
    """Sample at 0, 2, 4, ... seconds (seek times on the video timeline)."""
    if not math.isfinite(interval_sec) or interval_sec <= 0:
        raise ValueError("Frame interval must be positive.")
    output_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for index in range(math.ceil(duration_sec / interval_sec)):
        timestamp = index * interval_sec
        path = output_dir / f"frame_{timestamp:06.1f}.jpg"
        run_media([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(timestamp), "-i", str(video_path), "-map", "0:v:0",
            "-frames:v", "1", "-q:v", "3", str(path),
        ])
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"No decoded frame at {timestamp}s.")
        frames.append({"timestamp": timestamp, "image_path": str(path)})
    return frames
