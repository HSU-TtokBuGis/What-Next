"""세션 자기 보정 참고 장면 판정 (E25) — 실시간 스트림에서 '전수자 완료 장면'과 수행자 화면을 같은 시점 기준으로 비교한다.

문제 (E14·E25): DINOv2로 전수자 완료/시작 전 장면과 비교하면 완료/미완료를 잘 가르지만(AUC 0.995),
전수자 영상으로 정한 기준값이 수행자 시점으로 옮겨지지 않아 잘못 진행이 많다 (스트림 60개 중 9~11).
d1 criteria_choice(p ≥ 0.8)는 안전하지만 거의 확신하지 못한다 (자동 진행 3/20).

해법: Step에 들어온 직후 수행자 화면 k장 = **수행자 시점의 '시작 전' 예시**. 기준을 세션 안에서 다시 잡는다.
  (시작 화면은 참고 장면 중 하나와 cos ≥ on_target_min일 때만 = 장비가 화면에 있을 때만 기준으로 삼는다)
  완료 = cos(현재, 전수자 완료) − max cos(현재, {전수자 시작 전, 세션 시작 화면}) > margin
         and 세션 시작 화면과 충분히 다름 (1 − max cos > min_change)
         and 직전 판정 화면과 거의 같음 (cos ≥ stable_min, 손·카메라가 움직이는 중이 아님)
E25 (Step 20개 × 시점 3): d1 단독 3/3/3 → d1 OR 자기 보정 10/9/6, 잘못 진행 0.
이 판정은 COMPLETE를 '추가'할 뿐이며, 앱 정책(연속 COMPLETE 2회)과 수행자 확인을 그대로 거친다.
한계: 기준값은 이 20개 Step에서 고른 값이다 → 독립 스트림으로 계속 검증 (docs/realtime_round8.md).
"""

import io
import threading

from PIL import Image


class SelfCalibratedReference:
    def __init__(self, embedder, *, margin=0.04, claim_margin=0.02, min_change=0.02, stable_min=0.96, k=2, on_target_min=0.7,
                 max_edge=896):
        """claim_margin (E28): 수행자가 [다 했어요]를 누른 1장(작업 전 화면 등록 후)에만 쓰는 기준.
        E27b 원시값 훑기(AI 확인 Step, 시점 4종): 0.04 → 완료 36/88·동작 중 32/136, 0.02 → 46/88·34/136, '아직 안 함' 0/68 그대로.
        연속 자동 확인은 0.04 + 안정성 + 연속 2회를 유지한다."""
        self.emb, self.margin, self.min_change, self.stable_min, self.k = embedder, margin, min_change, stable_min, k
        self.claim_margin = claim_margin
        self.on_target_min = on_target_min
        self.max_edge = max_edge
        self._refs = {}
        self._lock = threading.Lock()

    def _encode(self, src):
        im = Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src).convert("RGB")
        im.thumbnail((self.max_edge, self.max_edge))
        return self.emb.encode([im])[0]

    def refs(self, step):
        """전수자 완료(필수)·시작 전(선택) 장면 임베딩. 파일 경로로 캐시."""
        key = (step.reference_image, step.reference_before)
        with self._lock:
            if key not in self._refs:
                r = {}
                if step.reference_image:
                    r["complete"] = self._encode(step.reference_image)
                if step.reference_before:
                    r["before"] = self._encode(step.reference_before)
                self._refs[key] = r
            return self._refs[key]

    def set_baseline(self, state, step, frame):
        """튜토리얼 '해볼게요' 순간의 수행자 화면 = 이 수행자 시점의 '작업 전' (E27).
        Step 진입 직후 k장을 자동으로 모으는 대신 이 1장을 기준으로 쓴다 (수행자가 대상을 비춘 뒤 누르므로 on_target 검사 생략).
        E27b: 이 기준 + 기존 규칙 → 완료 직후 70/152, '아직 안 함' 잘못 통과 0/108."""
        if "complete" not in self.refs(step):
            return False
        e = self._encode(frame)
        state.update(negs=[e] * self.k, prev=e, baseline=True)
        return True

    def update(self, state, step, frame, *, claim=False):
        """state: 이 세션·이 Step 진입 1회분의 dict (Step이 바뀌면 새 dict). 반환 (complete, detail).
        claim=True: 수행자가 '다 했어요'를 누른 1장 → 연속 화면 안정성(stable_min) 조건을 쓰지 않는다."""
        refs = self.refs(step)
        if "complete" not in refs:
            return False, {"rule": "selfcal_no_reference"}
        e = self._encode(frame)
        negs = state.setdefault("negs", [])
        prev = e if claim else state.get("prev")
        state["prev"] = e
        if len(negs) < self.k:                         # Step 진입 직후 화면 = 수행자 시점 '시작 전'
            on = max(float(r @ e) for r in refs.values())
            if on < self.on_target_min:                # 장비가 화면에 없음 (E25: 다이슨 소개 구간 0.57) → 기준으로 삼지 않고 기다린다
                return False, {"rule": "selfcal_target_not_in_view", "on_target": round(on, 4)}
            negs.append(e)
            return False, {"rule": "selfcal_collecting", "n_start_frames": len(negs)}
        sc = float(refs["complete"] @ e)
        pool = negs + ([refs["before"]] if "before" in refs else [])
        sn = max(float(n @ e) for n in pool)
        ss = max(float(n @ e) for n in negs)
        stab = float(prev @ e) if prev is not None else 0.0
        d = {"sim_complete": round(sc, 4), "sim_before_max": round(sn, 4), "change_from_start": round(1 - ss, 4),
             "stability": round(stab, 4), "baseline": bool(state.get("baseline")), "claim": claim}
        if stab < self.stable_min:
            return False, {**d, "rule": "selfcal_unstable"}
        if 1 - ss <= self.min_change:
            return False, {**d, "rule": "selfcal_no_change"}
        if sc - sn <= (self.claim_margin if claim and state.get("baseline") else self.margin):
            return False, {**d, "rule": "selfcal_not_closer_to_complete"}
        return True, {**d, "rule": "selfcal_reference"}

    # ---------- 작업 위치 영역 이중 확인 (E30, [다 했어요] 전용) ----------
    @staticmethod
    def _crop(src, box, expand=1.6, min_side=0.3):
        im = Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src).convert("RGB")
        w, h = im.size
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        bw, bh = max((box[2] - box[0]) * expand, min_side), max((box[3] - box[1]) * expand, min_side)
        x0, y0, x1, y1 = max(0, cx - bw / 2), max(0, cy - bh / 2), min(1, cx + bw / 2), min(1, cy + bh / 2)
        return im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))

    def region_delta(self, step, box_c, box_b, u_frame, box_u, f_frame, box_f):
        """영역만 잘라 [cos(F,C) − cos(U,C)] − [cos(F,B) − cos(U,B)]. 전체 화면은 완료와 비슷해도
        작은 부분(케이블·캡슐·컵)이 아직이면 작업 위치는 완료 쪽으로 움직이지 않는다 (E30: 동작 중 통과 34 → 31, 완료 46 그대로)."""
        key = ("roi", step.reference_image, step.reference_before, tuple(box_c), tuple(box_b))
        with self._lock:
            if key not in self._refs:
                self._refs[key] = self.emb.encode([self._crop(step.reference_image, box_c), self._crop(step.reference_before, box_b)])
            rc, rb = self._refs[key]
        ru, rf = self.emb.encode([self._crop(u_frame, box_u), self._crop(f_frame, box_f)])
        return (float(rf @ rc) - float(ru @ rc)) - (float(rf @ rb) - float(ru @ rb))

