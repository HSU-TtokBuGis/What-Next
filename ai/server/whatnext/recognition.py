"""장비 인식 — 수행자가 카메라로 물체를 비추면 어떤 승인 Skill인지 찾는다.

  범주: open-vocabulary 검출(GDINO)로 Skill의 장비 이름(equipment_en, 전수자 파이프라인이 추출)을 찾는다
  개체: 검출 box의 색 분포(HSV hue-sat histogram)를 전수자 참고 장면의 같은 box와 비교 (histogram intersection)
  → sim ≥ min_similarity 이고 detector score ≥ min_score인 Skill 중 최고. 두 Skill이 비슷하면 후보 목록만 돌려준다.

E5 근거 (runs/exp_e5_recognition)
- SIFT+RANSAC instance matching: 재현율 0.11 — 매끈한 단색 가전은 특징점이 거의 없다 (폐기).
- GDINO score 단독: 관계없는 이미지에도 0.4–0.5 → 판별력 없음.
- GDINO box + 색 분포: 양성 43/44, 쉬운 음성 0/11 오인식. 같은 모델·같은 색 장비 2대는 구분 못 한다(한계) →
  그런 현장은 QR/NFC 태그나 목록 선택으로 보완한다. 인식은 편의 기능이고 critical path가 아니다.
E11 (다물체 4개): 장비 이름마다 따로 검출하면 'hair dryer'가 버즈 케이스에도 상자를 낸다 → 버즈 8/10을 다이슨으로 오인식.
  → 등록된 모든 장비 이름을 한 번에 넣어 라벨끼리 경쟁시킨다(같은 상자는 가장 맞는 이름 하나). equipment_en이
  목록("earbuds case, usb-c charger")이면 첫 이름만 쓴다 (버즈는 등록 이미지 0장이었다).
"""

import io
import re
import time

import numpy as np


def _open(src, max_edge=640):
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(src)) if isinstance(src, (bytes, bytearray)) else Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((max_edge, max_edge))
    return im


def hs_histogram(img, box, bins=(18, 8)):
    c = img.crop(tuple(int(v) for v in box)).convert("HSV")
    a = np.asarray(c).reshape(-1, 3)[:, :2].astype(float)
    h, _ = np.histogramdd(a, bins=bins, range=((0, 256), (0, 256)))
    h = h.ravel()
    return h / (h.sum() + 1e-9)


def primary_label(label):
    """검출기에 넣을 장비 이름 하나 ('earbuds case, usb-c charger' → 'earbuds case')."""
    return re.split(r"[,/;]| and ", (label or "").strip())[0].strip().lower()


class SkillRecognizer:
    def __init__(self, detector, *, min_score=0.25, min_similarity=0.30, ambiguous_margin=0.05, max_edge=640, embedder=None,
                 w_dino=0.5):
        self.det, self.min_score, self.min_sim, self.margin, self.max_edge = detector, min_score, min_similarity, ambiguous_margin, max_edge
        self.embedder, self.w_dino = embedder, w_dino     # DINOv2 crop 특징 (6라운드, NVIDIA retail 방식) — 없으면 색 분포만
        self.skills = {}      # skill_id -> {"title", "label", "hists": [...]}

    def _box(self, img, label):
        dets, _ = self.det.detect(img, [label])
        dets = [d for d in dets if d.label == label]
        return max(dets, key=lambda d: d.score) if dets else None

    def add_skill(self, skill_id, title, label, image_paths, crop_paths=()):
        """image_paths: 전체 장면(검출해서 자름), crop_paths: 이미 자른 다각도 등록 crop (recognition/vNN.jpg)."""
        label = primary_label(label)
        hists, crops = [], []
        for p in crop_paths:
            c = _open(str(p), self.max_edge)
            hists.append(hs_histogram(c, (0, 0, c.size[0], c.size[1])))
            crops.append(c)
        for p in image_paths:
            img = _open(str(p), self.max_edge)
            d = self._box(img, label)
            if d is not None and d.score >= self.min_score:
                hists.append(hs_histogram(img, d.box))
                crops.append(img.crop(tuple(int(v) for v in d.box)))
        embs = self.embedder.encode(crops) if (self.embedder is not None and crops) else None
        self.skills[skill_id] = {"title": title, "label": label, "hists": hists, "embs": embs}
        return len(hists)

    def recognize(self, frame, *, top=3):
        t0 = time.perf_counter()
        img = _open(frame, self.max_edge)
        cands, boxes, crop_emb = [], {}, {}
        labels = sorted({s["label"] for s in self.skills.values() if s["hists"]})
        if labels:                                   # 모든 이름을 한 번에 → 라벨 경쟁 (E11)
            dets, _ = self.det.detect(img, labels)
            for lb in labels:
                ds = [d for d in dets if d.label == lb]
                boxes[lb] = max(ds, key=lambda d: d.score) if ds else None
        for sid, s in self.skills.items():
            if not s["hists"]:
                continue
            d = boxes.get(s["label"])
            sim = max(float(np.minimum(hs_histogram(img, d.box), h).sum()) for h in s["hists"]) if d is not None else 0.0
            dino = None
            if d is not None and s.get("embs") is not None:
                if s["label"] not in crop_emb:
                    crop_emb[s["label"]] = self.embedder.encode([img.crop(tuple(int(v) for v in d.box))])[0]
                dino = float(np.max(s["embs"] @ crop_emb[s["label"]]))
            score = sim if dino is None else (1 - self.w_dino) * sim + self.w_dino * dino
            cands.append({"skill_id": sid, "title": s["title"], "label": s["label"], "detector_score": round(d.score, 3) if d else 0.0,
                          "similarity": round(score, 3), "color_similarity": round(sim, 3),
                          "dino_similarity": round(dino, 3) if dino is not None else None, "box": [round(v) for v in d.box] if d else None})
        cands.sort(key=lambda c: -c["similarity"])
        ok = [c for c in cands if c["detector_score"] >= self.min_score and c["similarity"] >= self.min_sim]
        ambiguous = len(ok) >= 2 and ok[0]["similarity"] - ok[1]["similarity"] < self.margin
        hit = ok[0] if ok and not ambiguous else None
        return {"contract": "skill_recognition/1", "recognized": hit is not None, "ambiguous": ambiguous,
                "skill_id": hit["skill_id"] if hit else None, "title": hit["title"] if hit else None,
                "candidates": cands[:top], "image_size": list(img.size),
                "thresholds": {"min_score": self.min_score, "min_similarity": self.min_sim},
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
