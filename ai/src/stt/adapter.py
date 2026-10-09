"""Replace transcribe_audio to connect a different timestamped STT provider."""

import math


def validate_segments(segments, duration_sec):
    if not isinstance(segments, list):
        raise ValueError("STT must return a list.")
    cleaned = []
    for segment in segments:
        start, end = float(segment["start"]), float(segment["end"])
        text = segment["text"]
        if not (math.isfinite(start) and math.isfinite(end)
                and 0 <= start < min(end, duration_sec) and end <= duration_sec + 0.5):
            raise ValueError("STT timestamp is outside the video timeline.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("STT text must be nonempty.")
        cleaned.append({"start": start, "end": min(end, duration_sec), "text": text.strip()})
    return sorted(cleaned, key=lambda item: item["start"])


def transcribe_audio(audio_path, *, provider="mock", duration_sec, client=None):
    if audio_path is None:
        return []
    if provider == "mock":
        # Deliberately not the seven example coffee steps: this is plumbing only.
        return [{
            "start": 0.0, "end": min(2.0, duration_sec),
            "text": "[MOCK] 음성 인식 연결 확인용 문장입니다. 실제 영상의 발화가 아닙니다.",
        }]
    if audio_path.stat().st_size >= 25_000_000:
        raise ValueError("Audio is too large for this simple STT adapter; use a shorter video (<25 MB WAV).")
    with audio_path.open("rb") as audio:
        response = client.audio.transcriptions.create(
            model="whisper-1", file=audio, response_format="verbose_json",
            timestamp_granularities=["segment"],
        )
    return validate_segments([
        {"start": s.start, "end": s.end, "text": s.text} for s in (response.segments or [])
    ], duration_sec)


def nearby_transcript(segments, timestamp, radius_sec=1.0):
    """Use interval overlap, including speech that spans the whole frame window."""
    return [dict(segment_id=i, **s) for i, s in enumerate(segments)
            if s["end"] >= max(0, timestamp - radius_sec)
            and s["start"] <= timestamp + radius_sec]
