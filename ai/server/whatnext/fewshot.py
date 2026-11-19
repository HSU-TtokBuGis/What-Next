"""Step별 few-shot 참조 판정 — 전수자 영상의 '완료 장면'(양성)과 '시작 전 장면'(음성)을 참조 이미지로 쓴다.

근거 (docs/research.md 6절)
- Retrocausal Pathfinder: 시연 몇 개로 작업 Step 모델을 만든다.
- DINOv2 참조 유사도 조립 검사 (arXiv 2505.07256): 미리 분류한 참조 이미지와 코사인 유사도 → 재학습 없이 조건 변화에 대응.
- SAVA-X (CVPR 2026): 전수자(외부 시점) 시연과 수행자(1인칭) 실행을 비교해 Step 오류 판정.
- Vuforia Step Check / HITL 검사: 작업자의 합격·불합격 판정을 계속 학습 데이터로 → add_example().

판정: score = mean(top-k cos(완료 참조)) − mean(top-k cos(시작 전 참조)).
대상 crop: 검출기(GDINO)로 Step 대상(target_en)을 수행자 frame에서 직접 찾아 자른다
(E8은 전수자 화면 좌표로 잘라 시점 차이로 실패 — 여기서는 좌표를 옮기지 않는다).
"""

import io
import threading

import numpy as np
from PIL import Image, ImageOps


def open_rgb(src, max_edge=896):
    im = Image.open(io.BytesIO(src)) if isinstance(src, (bytes, bytearray)) else Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((max_edge, max_edge))
    return im


class DinoEmbedder:
    """DINOv2 이미지 임베딩 (CLS + 평균 patch, L2 정규화). 무료(Apache 2.0)."""

    def __init__(self, model_dir, device=None, fp16=True):
        import torch
        from transformers import AutoImageProcessor, AutoModel
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.proc = AutoImageProcessor.from_pretrained(str(model_dir))
        self.model = AutoModel.from_pretrained(str(model_dir)).to(self.device).eval()
        self.dtype = torch.float16 if (fp16 and self.device == "cuda") else torch.float32
        if self.dtype == torch.float16:
            self.model = self.model.half()
        self._lock = threading.Lock()

    def encode(self, images):
        with self._lock, self.torch.inference_mode():
            x = self.proc(images=list(images), return_tensors="pt")["pixel_values"].to(self.device, self.dtype)
            h = self.model(pixel_values=x).last_hidden_state
            e = self.torch.cat([h[:, 0], h[:, 1:].mean(1)], dim=-1).float()
            return self.torch.nn.functional.normalize(e, dim=-1).cpu().numpy()


def crop_target(img, detector, labels, *, margin=0.25, min_score=0.25):
    """수행자 frame에서 대상 상자를 찾아 여백을 붙여 자른다. 못 찾으면 (원본, None)."""
    if detector is None or not labels:
        return img, None
    dets, _ = detector.detect(img, list(labels))
    dets = [d for d in dets if d.score >= min_score]
    if not dets:
        return img, None
    d = max(dets, key=lambda d: d.score)
    x0, y0, x1, y1 = d.box
    w, h = x1 - x0, y1 - y0
    W, H = img.size
    box = (max(0, x0 - margin * w), max(0, y0 - margin * h), min(W, x1 + margin * w), min(H, y1 + margin * h))
    return img.crop(tuple(int(v) for v in box)), {"label": d.label, "score": round(d.score, 3), "box": [round(v) for v in box]}


class StepReferenceModel:
    """한 Step의 참조 집합. pos = 완료 상태, neg = 아직 안 한 상태."""

    def __init__(self, embedder, *, k=3):
        self.emb, self.k = embedder, k
        self.pos = np.zeros((0, 0), np.float32)
        self.neg = np.zeros((0, 0), np.float32)
        self.sources = {"pos": [], "neg": []}

    def add(self, images, positive, source="expert"):
        if not images:
            return
        e = self.emb.encode(images)
        key = "pos" if positive else "neg"
        cur = getattr(self, key)
        setattr(self, key, e if cur.size == 0 else np.vstack([cur, e]))
        self.sources[key] += [source] * len(images)

    def _topk(self, M, e):
        if M.size == 0:
            return 0.0
        s = np.sort(M @ e)[::-1]
        return float(s[: self.k].mean())

    def score_embedding(self, e):
        return self._topk(self.pos, e) - self._topk(self.neg, e)

    def score(self, image):
        return self.score_embedding(self.emb.encode([image])[0])
