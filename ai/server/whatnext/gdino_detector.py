"""Grounding DINO (open-vocabulary) detector — 사전학습 가중치만 사용, 학습 없음.

범용 wrapper: 찾을 object 이름 목록을 생성자(기본값) 또는 호출마다 받는다. 특정 장비·Step 이름을 갖지 않는다.
torch / transformers는 이 detector를 실제로 만들 때만 import한다 (offline test와 다른 verifier에 영향 없음).
model: ai/models/grounding-dino-tiny (IDEA-Research/grounding-dino-tiny @ a2bb814d, Apache-2.0)
"""

import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    label: str          # 요청한 object 이름 중 하나
    score: float
    box: tuple          # (x0, y0, x1, y1) pixel, 입력 이미지(전처리 후) 기준


def match_label(text_label, labels):
    """모델이 돌려준 phrase를 요청 label 중 하나로 맞춘다 (긴 이름 우선: 'ethernet port' ⊃ 'port')."""
    t = (text_label or "").strip().lower()
    for q in sorted(labels, key=len, reverse=True):
        if q.lower() in t:
            return q
    return t or "?"


class GroundingDinoDetector:
    """detect(image, labels=None) -> (detections, latency_ms). candidate_threshold 이상의 후보를 전부 반환한다."""

    name = "grounding-dino-tiny"

    def __init__(self, model_dir, *, queries=(), candidate_threshold=0.2, text_threshold=0.2, device=None,
                 fp16=True, shortest_edge=640):
        """fp16·shortest_edge(전처리 해상도): E10 실측 RTX 3050 — 기본(fp32, 800) 404 ms → fp16 305 ms → fp16+640 205 ms.
        점수 변화: cup 0.773 → 0.764. 512는 0.65로 떨어져 쓰지 않는다. shortest_edge=None이면 모델 기본(800)."""
        import torch
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.processor = AutoProcessor.from_pretrained(str(model_dir))
        self.model = AutoModelForZeroShotObjectDetection.from_pretrained(str(model_dir)).to(self.device).eval()
        self.queries = tuple(queries)
        self.fp16 = bool(fp16) and self.device == "cuda"
        self.size_kw = {"size": {"shortest_edge": int(shortest_edge), "longest_edge": 1333}} if shortest_edge else {}
        self.candidate_threshold, self.text_threshold = candidate_threshold, text_threshold

    def detect(self, image, labels=None):
        labels = tuple(labels) if labels else self.queries
        if not labels:
            raise ValueError("detect()에는 찾을 object label이 1개 이상 필요하다")
        t0 = time.perf_counter()
        text = ". ".join(labels) + "."
        inputs = self.processor(images=image, text=text, return_tensors="pt", **self.size_kw).to(self.device)
        with self.torch.inference_mode(), self.torch.autocast("cuda", dtype=self.torch.float16, enabled=self.fp16):
            outputs = self.model(**inputs)
        res = self.processor.post_process_grounded_object_detection(
            outputs, inputs["input_ids"], threshold=self.candidate_threshold, text_threshold=self.text_threshold,
            target_sizes=[(image.height, image.width)])[0]
        if self.device == "cuda":
            self.torch.cuda.synchronize()
        raw = res.get("text_labels", res.get("labels"))
        dets = [Detection(match_label(lb, labels), float(s), tuple(round(float(v), 1) for v in b))
                for lb, s, b in zip(raw, res["scores"].tolist(), res["boxes"].tolist())]
        return dets, round((time.perf_counter() - t0) * 1000, 1)
