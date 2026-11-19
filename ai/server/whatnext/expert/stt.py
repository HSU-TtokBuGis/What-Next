"""STT — 전수자 발화를 단어 단위 타임스탬프로 기록한다 (영상 시간축 = 발화 시간축).

  Transcript.to_dict() = {"language", "model", "segments": [{"id", "start", "end", "text", "words": [{"w", "s", "e", "p"}]}]}

- FasterWhisperSTT: 로컬 (오디오가 서버 밖으로 나가지 않는다). word_timestamps + VAD.
  ShowHowTo(CVPR 2025) 등 narrated video 연구에서 문장 경계·타임스탬프 품질이 Step 분할 품질을 좌우했다 → 단어 시각까지 남긴다.
- Gemini Stage A도 발화를 듣지만 그 시각은 모델 출력이다. STT 시각을 독립 근거로 두고 교차 검증한다(validate.py).
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Word:
    w: str
    s: float
    e: float
    p: float | None = None


@dataclass
class Segment:
    id: int
    start: float
    end: float
    text: str
    words: list = field(default_factory=list)


@dataclass
class Transcript:
    language: str
    model: str
    segments: list

    def to_dict(self):
        return {"language": self.language, "model": self.model, "segments": [asdict(s) for s in self.segments]}

    @classmethod
    def from_dict(cls, d):
        segs = [Segment(s["id"], s["start"], s["end"], s["text"], [Word(**w) for w in s.get("words", [])])
                for s in d["segments"]]
        return cls(d.get("language", "ko"), d.get("model", "unknown"), segs)

    def text_between(self, t0, t1):
        """[t0, t1]과 겹치는 단어를 이어 붙인다 (단어가 없으면 segment 단위)."""
        out = []
        for s in self.segments:
            if s.end < t0 or s.start > t1:
                continue
            if s.words:
                out += [w.w for w in s.words if w.e >= t0 and w.s <= t1]
            else:
                out.append(s.text)
        return "".join(out).strip() if any(o.startswith(" ") for o in out) else " ".join(o.strip() for o in out).strip()

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


class FasterWhisperSTT:
    name = "faster-whisper"

    def __init__(self, model="medium", device="auto", compute_type=None, language="ko"):
        self.model_name, self.device, self.language = model, device, language
        self.compute_type = compute_type
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            errors = []
            for dev, ct in ((("cuda", self.compute_type or "float16"), ("cpu", "int8")) if self.device == "auto"
                            else ((self.device, self.compute_type or "int8"),)):
                try:
                    self._model = WhisperModel(self.model_name, device=dev, compute_type=ct)
                    self.device_used = dev
                    break
                except Exception as e:  # CUDA/cuDNN 없음 → CPU
                    errors.append(f"{dev}: {e}")
            if self._model is None:
                raise RuntimeError("Whisper 로드 실패: " + " | ".join(errors))
        return self._model

    def transcribe(self, wav_path, *, initial_prompt=None):
        model = self._load()
        try:
            stream, info = model.transcribe(str(wav_path), language=self.language, word_timestamps=True,
                                            vad_filter=True, beam_size=5, initial_prompt=initial_prompt)
            segs = list(stream)
        except RuntimeError as e:      # GPU 런타임 라이브러리 누락은 첫 추론에서 드러난다 → CPU로 한 번 더
            if getattr(self, "device_used", "cpu") == "cpu":
                raise
            self._model, self.device = None, "cpu"
            self.compute_type = "int8"
            model = self._load()
            stream, info = model.transcribe(str(wav_path), language=self.language, word_timestamps=True,
                                            vad_filter=True, beam_size=5, initial_prompt=initial_prompt)
            segs = list(stream)
            self._gpu_error = str(e)
        out = []
        for i, s in enumerate(segs):
            words = [Word(w.word, round(w.start, 2), round(w.end, 2), round(w.probability, 3)) for w in (s.words or [])]
            out.append(Segment(i, round(s.start, 2), round(s.end, 2), s.text.strip(), words))
        return Transcript(info.language, f"faster-whisper-{self.model_name}@{getattr(self, 'device_used', '?')}", out)
