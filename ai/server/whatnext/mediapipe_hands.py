"""HandLandmarkActorProvider — MediaPipe Hand Landmarker (CPU) 기반 ActorProvider.

mediapipe는 provider를 만들 때만 import한다. 손마다 21 keypoints(pixel)와 그 외곽 box, handedness score를 돌려준다.
label은 호출자가 요청한 actor label을 그대로 붙인다 (모델은 손만 찾으므로 label 해석이 없다).
model: ai/models/mediapipe-hand-landmarker/hand_landmarker.task (float16/1, sha256 fbc2a300…)
"""

import time

from .verifiers.actors import Actor, ActorProvider


class HandLandmarkActorProvider(ActorProvider):
    name = "mediapipe-hand-landmarker"

    def __init__(self, model_path, *, num_hands=2, min_detection_confidence=0.5, min_presence_confidence=0.5,
                 min_tracking_confidence=0.5):
        import mediapipe as mp
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        import numpy as np
        self.mp, self.np = mp, np
        self.config = {"num_hands": num_hands, "min_hand_detection_confidence": min_detection_confidence,
                       "min_hand_presence_confidence": min_presence_confidence,
                       "min_tracking_confidence": min_tracking_confidence}
        self.landmarker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=mpt.BaseOptions(model_asset_path=str(model_path)), running_mode=vision.RunningMode.IMAGE,
            **self.config))

    def observe(self, image, labels):
        label = labels[0] if labels else "actor"
        t0 = time.perf_counter()
        res = self.landmarker.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=self.np.asarray(image)))
        w, h = image.size
        actors = []
        for i, hand in enumerate(res.hand_landmarks):
            pts = tuple((round(p.x * w, 1), round(p.y * h, 1)) for p in hand)
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            score = float(res.handedness[i][0].score) if res.handedness and res.handedness[i] else 0.0
            actors.append(Actor(label, score, (min(xs), min(ys), max(xs), max(ys)), pts, self.name))
        return actors, round((time.perf_counter() - t0) * 1000, 1)
