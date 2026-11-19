"""ActorProvider — safety gate에 actor(예: 손·도구) 관측을 공급하는 범용 interface.

gate는 provider 종류를 모른다. Actor(label, score, box, keypoints)만 받는다.
  DetectorActorProvider : open-vocabulary detector의 box (keypoints 없음)
  HandLandmarkActorProvider (whatnext/mediapipe_hands.py) : hand landmark model의 21 keypoints + 그 외곽 box
provider는 COMPLETE/INCOMPLETE를 판단하지 않는다. 관측만 돌려준다.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    label: str
    score: float
    box: tuple                    # (x0, y0, x1, y1) pixel
    keypoints: tuple | None = None  # ((x, y), ...) pixel, provider 고유 순서 (gate spec이 index로 참조)
    provider: str = ""


class ActorProvider:
    name = "base"

    def observe(self, image, labels):
        """→ (actors, latency_ms)."""
        raise NotImplementedError


class DetectorActorProvider(ActorProvider):
    """detector.detect(image, labels) 결과를 Actor로 감싼다."""

    def __init__(self, detector, name=None):
        self.detector = detector
        self.name = name or f"detector:{getattr(detector, 'name', 'detector')}"

    def observe(self, image, labels):
        dets, ms = self.detector.detect(image, labels)
        return [Actor(d.label, d.score, d.box, None, self.name) for d in dets], ms
