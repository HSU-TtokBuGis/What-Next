"""가짜 AI 부품 — 진짜 AI 서버(whatnext.app.WhatNextApp)에 GPU 모델 대신 끼운다.

화면 데이터, 통과 확정(confirmed), 잘못된 행동 안내(hint), 직접 확인 Step의 AI 참고 의견(assist), Q&A, 전수자 초안 검토·승인 등
나머지는 모두 진짜 서버 코드가 그대로 처리한다. 그래서 응답 형식(키·값 종류)은 진짜 AI 서버와 같다.
이 파일은 '모델이 무엇을 봤는가'만 정해진 시나리오대로 흉내 낸다.

시나리오 (MockConfig, 실행 중 POST /mock/config 로 바꿀 수 있다)
  check     normal : Step마다 자동 확인 1~2번째 = 아직(INCOMPLETE), 3번째 = 거의(1순위 완료·확신 부족), 4번째부터 완료(COMPLETE)
                     → 연속 2번 완료면 서버가 confirmed=true (약 2~4초 화면을 멈춰 비추면 자동 통과)
                     [다 했어요]를 너무 일찍(자동 확인 3번 전) 누르면 '아직' + 잘못된 행동 안내(NO_CHANGE, AI 확인 Step)
            pass   : 항상 완료        never : 항상 아직        error : 판정 오류(CHECK_ERROR)
  locate    box    : 전수자가 확인한 작업 위치 상자를 그대로 돌려준다 (조금씩 흔들림)        none : 못 찾음
  recognize auto   : 승인된 첫 Skill로 인식        none : 인식 실패        ambiguous : 후보 2개가 비슷        <skill_id> : 그 Skill
  analysis  normal : 전수자 영상 분석이 단계별로 진행되다 초안 완성 (analysis_seconds초)        fail : 중간에 실패
  clips     on     : Step마다 전수자 시연 영상(lesson_clip)        off : 영상 없음 → 앱은 '배우기 · 사진 대체'(시작 전/완료 사진 두 장)
  latency_ms       : 판정·위치·인식·질문 응답에 더하는 지연 (진짜 서버 p50 ≈ 150~400 ms). 2000으로 올리면 'AI 확인 중'·'AI 답변 생성 중' 화면을 보기 쉽다
"""

import random
import shutil
import threading
import time
from pathlib import Path

from whatnext.verifiers.router import CheckResult, SpecRegistry

STAGES = [("stt", "음성 인식 중"), ("activity", "화면 변화 분석 중"), ("observe", "영상 관찰 중 (구간별 전/후 상태)"),
          ("structure", "Step 초안 작성 중"), ("validate", "근거 검증 중"), ("references", "참고 장면 고르는 중"),
          ("recognition", "장비 인식용 여러 각도 장면 모으는 중"), ("refine", "완료 장면으로 기준 다듬는 중 (말하지 않은 조건)"),
          ("capability", "자동 확인 방식 정하는 중"), ("targets", "작업 위치 영역 제안 중")]


class MockConfig:
    KEYS = {"check": ("normal", "pass", "never", "error"), "locate": ("box", "none"),
            "analysis": ("normal", "fail"), "clips": ("on", "off")}

    def __init__(self, **kw):
        self.check, self.pass_after, self.locate = "normal", 4, "box"
        self.recognize, self.analysis, self.analysis_seconds, self.latency_ms = "auto", "normal", 20.0, 150
        self.clips = "on"
        self.update(kw)

    def update(self, d):
        for k, v in (d or {}).items():
            if v is None:
                continue
            if k in self.KEYS and v not in self.KEYS[k]:
                raise ValueError(f"{k}는 {'/'.join(self.KEYS[k])} 중 하나")
            if k in ("pass_after",):
                v = max(1, int(v))
            elif k in ("analysis_seconds",):
                v = max(1.0, float(v))
            elif k in ("latency_ms",):
                v = max(0, int(v))
            elif k not in ("check", "locate", "recognize", "analysis", "clips"):
                raise ValueError(f"모르는 설정: {k}")
            setattr(self, k, v)
        return self.as_dict()

    def as_dict(self):
        return {k: getattr(self, k) for k in ("check", "pass_after", "locate", "recognize", "analysis", "analysis_seconds", "latency_ms", "clips")}

    def sleep(self):
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000 * random.uniform(0.7, 1.3))


class _Counter:
    """(세션, Step)별 자동 확인 횟수. 판정 부품과 자기 보정 부품이 같은 값을 본다."""

    def __init__(self):
        self.n, self.lock = {}, threading.Lock()

    def bump(self, key):
        with self.lock:
            self.n[key] = self.n.get(key, 0) + 1
            return self.n[key]

    def get(self, key):
        return self.n.get(key, 0)


class ScriptedCheck:
    """진짜 판정 서비스(StepCheckService) 자리. CheckResult의 evidence를 실제 d1 판정과 같은 모양으로 만든다."""

    def __init__(self, cfg, counter):
        self.cfg, self.counter = cfg, counter
        self.registry, self._verifiers, self.detector = SpecRegistry([]), {}, None

    def request_check(self, procedure_id, step, sample, *, spec_id=None):
        self.cfg.sleep()
        sid = str(sample.sample_id).split(":", 1)[0]
        n = self.counter.bump((sid, step.step_id))
        mode = self.cfg.check
        if mode == "error":
            raise TimeoutError("가짜 AI: 판정 오류 시나리오 (check=error)")
        window = isinstance(sample.image, (list, tuple))          # 시간 상태 Step (frames 묶음)
        if mode == "pass" or (mode == "normal" and n >= self.cfg.pass_after):
            label, rule, top, p, ws = "COMPLETE_EVIDENCE", "complete_choice", "complete", 0.91, "STILL"
        elif mode == "normal" and n == self.cfg.pass_after - 1:
            label, rule, top, p, ws = "UNKNOWN", "complete_low_probability", "complete", 0.58, "STILL"
        elif mode == "normal" and n == self.cfg.pass_after - 2 and n > 1:
            label, rule, top, p, ws = "INCOMPLETE_EVIDENCE", "incomplete_choice", "in_progress", 0.66, "ACTIVE"
        else:
            label, rule, top, p, ws = "INCOMPLETE_EVIDENCE", "incomplete_choice", "incomplete", 0.83, "ACTIVE" if n > 1 else "STILL"
        ev = {"rule": rule, "verifier_type": "criteria_choice", "decision": {"top1": top, "p_top1": p},
              "latency_ms": {"model": round(self.cfg.latency_ms * 0.8, 1), "total": float(self.cfg.latency_ms)}}
        if window:
            ev.update(verifier_type="temporal_roi", window_state=ws, max_shift_px=1.5)
        return CheckResult(procedure_id, step.step_id, ev["verifier_type"], label, "check_" + label.lower(), ev)


class FakeSelfCal:
    """자기 보정(진짜: DINOv2로 전수자 완료 장면과 비교) 자리. AI 확인 Step의 [다 했어요]·직접 확인 Step의 AI 참고 의견에 쓰인다."""

    def __init__(self, cfg):
        self.cfg = cfg

    def refs(self, step):
        return None

    def set_baseline(self, state, step, frame):
        state["baseline"] = True
        return True

    def update(self, state, step, frame, *, claim=False):
        # state = 이 세션·이 Step 진입 1회분 (진짜 서버와 같다). 확인할 때마다 1씩 → 판정 부품의 횟수와 같은 흐름
        n = state["mock_n"] = state.get("mock_n", 0) + 1
        # AI 확인 Step: 진짜 서버는 '거의 완료'(complete_low)라도 자기 보정이 '완료 장면과 같음'이면 COMPLETE로 올린다.
        # 판정 부품의 '거의' 회차(pass_after-1)에 여기서도 완료라고 하면 '거의 됐어요' 화면이 가짜 서버에서 절대 안 나온다 → 한 회차 늦게.
        # 직접 확인 Step(AI 참고 의견)은 그대로 pass_after-1번째부터 '비슷해요'.
        at = self.cfg.pass_after - 1 if getattr(step, "capability", None) == "ASSISTED_MANUAL" else self.cfg.pass_after
        done = self.cfg.check == "pass" or (self.cfg.check == "normal" and n >= at)
        d = {"sim_complete": 0.82 if done else 0.41, "sim_before_max": 0.55 if done else 0.93,
             "change_from_start": 0.31 if done else (0.0 if n < 2 else 0.12), "stability": 0.95,
             "baseline": bool(state.get("baseline")), "claim": bool(claim)}
        if done:
            return True, {**d, "rule": "selfcal_reference"}
        return False, {**d, "rule": "selfcal_no_change" if d["change_from_start"] <= 0.02 else "selfcal_not_closer_to_complete"}

    def region_delta(self, *a, **k):
        return 0.1


class FakeMatcher:
    """'여기' 영역 매칭(진짜: SIFT → DINOv2 → 물체 단위) 자리. 전수자가 확인한 상자를 돌려준다."""

    def __init__(self, cfg):
        self.cfg, self.object_stage = cfg, None

    def locate(self, ref_path, box, frame, *, obj=None, same_scene=False):
        self.cfg.sleep()
        if self.cfg.locate == "none":
            return None, {"method": None, "sift": {"inliers": 3}}
        j = lambda: random.uniform(-0.01, 0.01)  # noqa: E731
        b = [min(max(box[0] + j(), 0.0), 1.0), min(max(box[1] + j(), 0.0), 1.0),
             min(max(box[2] + j(), 0.0), 1.0), min(max(box[3] + j(), 0.0), 1.0)]
        return b, {"method": "sift_homography", "inliers": 42, "on_target": 18}


class FakeRecognizer:
    """장비 인식(진짜: GroundingDINO + 색·DINOv2 닮음) 자리. 응답 형식은 skill_recognition/1."""

    def __init__(self, cfg, skills_fn):
        self.cfg, self.skills_fn, self.skills = cfg, skills_fn, {}

    def add_skill(self, *a, **k):
        return 1

    def recognize(self, frame, *, top=3):
        self.cfg.sleep()
        t0 = time.perf_counter()
        skills = [s for s in self.skills_fn() if s.status == "approved"]
        mode = self.cfg.recognize
        cands = []
        for i, s in enumerate(skills):
            label = s.meta.get("equipment_en") or s.procedure.source.get("equipment_en") or s.meta.get("equipment") or ""
            sim = {0: 0.86, 1: 0.52}.get(i, 0.3)
            if mode == "ambiguous" and i < 2:
                sim = 0.81 - 0.01 * i
            if mode not in ("auto", "none", "ambiguous"):          # 특정 skill_id로 인식
                sim = 0.9 if s.skill_id == mode else min(sim, 0.4)
            cands.append({"skill_id": s.skill_id, "title": s.title, "label": label, "detector_score": 0.71 if sim > 0.5 else 0.12,
                          "similarity": sim if mode != "none" else 0.2, "color_similarity": round(sim * 0.9, 3),
                          "dino_similarity": sim, "box": [120, 160, 520, 600]})
        cands.sort(key=lambda c: -c["similarity"])
        ok = [c for c in cands if c["detector_score"] >= 0.3 and c["similarity"] >= 0.6]
        ambiguous = len(ok) >= 2 and ok[0]["similarity"] - ok[1]["similarity"] < 0.05
        hit = ok[0] if ok and not ambiguous else None
        return {"contract": "skill_recognition/1", "recognized": hit is not None, "ambiguous": ambiguous,
                "skill_id": hit["skill_id"] if hit else None, "title": hit["title"] if hit else None,
                "candidates": cands[:top], "image_size": [720, 1280],
                "thresholds": {"min_score": 0.3, "min_similarity": 0.6},
                "latency_ms": round((time.perf_counter() - t0) * 1000 + self.cfg.latency_ms, 1)}


class FakePipeline:
    """전수자 영상 분석(진짜: Whisper + Qwen3-VL-8B 등, 수 분) 자리.
    단계별 진행 기록을 남기고, 끝나면 견본 Skill(template)을 새 skill_id·제목의 '검토 대기' 초안으로 만든다."""

    def __init__(self, cfg, store, template_dir):
        self.cfg, self.store, self.template_dir = cfg, store, Path(template_dir)

    def run(self, video_path, skill_id, *, title_hint=None, equipment_hint=None, progress=None, **_):
        say = progress or (lambda *_: None)
        per = self.cfg.analysis_seconds / (len(STAGES) + 1)
        for i, (stage, msg) in enumerate(STAGES):
            say(stage, msg)
            time.sleep(per)
            if self.cfg.analysis == "fail" and i == 3:
                raise RuntimeError("가짜 AI: 분석 실패 시나리오 (analysis=fail) — 영상에서 작업 Step을 찾지 못했다")
        tmp = Path(self.store.root) / "_mock_tmp" / skill_id
        if tmp.exists():
            shutil.rmtree(tmp)
        shutil.copytree(self.template_dir, tmp)
        dst = self.store.skill_path(skill_id)
        if dst.exists():                                  # 실패한 분석이 남긴 반쯤 만든 폴더
            shutil.rmtree(dst)
        self.store.import_skill_dir(tmp, skill_id)
        shutil.rmtree(tmp, ignore_errors=True)
        ensure_placeholder_frames(self.store.skill_dir(skill_id))      # 실제 장면이 없으면 대체 이미지 (팀원 PC)
        sk = self.store.read_json(skill_id, "skill.json")
        sk.update(skill_id=skill_id, status="draft")
        if title_hint:
            sk["title"] = title_hint
        if equipment_hint:
            sk.setdefault("meta", {})["equipment"] = equipment_hint
        self.store.write_json(skill_id, "skill.json", sk)
        proc = self.store.read_json(skill_id, "procedure.json")
        if proc is not None:
            if title_hint:
                proc["title"] = title_hint
            self.store.write_json(skill_id, "procedure.json", proc)
        n = len((proc or {}).get("steps", []))
        say("done", f"초안 완성: Step {n}개")
        return {"mock": True, "template": self.template_dir.name, "n_steps": n}


# ---------- 대체 이미지·영상 ----------
# 시연 레슨의 실제 사진·영상(전수자 영상에서 뽑은 장면·조각)은 git에 올리지 않는다(AI 담당 PC에만).
# 팀원 PC에서는 같은 이름의 회색 대체 이미지와 대체 영상(placeholder_clip.mp4)을 쓴다.
# 가짜 판정은 화면 내용과 상관없이 시나리오대로라 기능·화면 흐름은 똑같다.
PLACEHOLDER_CLIP = Path(__file__).resolve().parent / "placeholder_clip.mp4"
_jpeg_cache = {}


def placeholder_jpeg(label="CAMERA", size=(720, 1280)):
    """내용 없는 대체 JPEG (회색 바탕 + 글자). label마다 한 번 만든다."""
    key = (label, size)
    if key not in _jpeg_cache:
        import io
        from PIL import Image, ImageDraw
        w, h = size
        im = Image.new("RGB", size, (138, 143, 152))
        d = ImageDraw.Draw(im)
        d.rectangle([w // 8, h // 3, w * 7 // 8, h * 2 // 3], fill=(223, 227, 232))
        for i, line in enumerate(["PLACEHOLDER", label]):
            d.text((w // 8 + 24, h // 3 + 30 + i * 30), line, fill=(48, 52, 58))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        _jpeg_cache[key] = buf.getvalue()
    return _jpeg_cache[key]


def ensure_placeholder_frames(skill_dir):
    """레슨 폴더에 단계별 완료·시작 전 장면이 없으면 대체 이미지를 만든다 (가짜 서버 저장소 .state 안에서만)."""
    import json
    skill_dir = Path(skill_dir)
    proc = skill_dir / "procedure.json"
    if not proc.is_file():
        return 0
    rf = skill_dir / "reference_frames"
    made = 0
    for st in json.loads(proc.read_text(encoding="utf-8")).get("steps", []):
        for name, what in ((f"{st['step_id']}.jpg", "complete"), (f"{st['step_id']}_before.jpg", "before")):
            p = rf / name
            if not p.is_file():
                rf.mkdir(parents=True, exist_ok=True)
                p.write_bytes(placeholder_jpeg(f"{skill_dir.name} {st['step_id']} {what}"))
                made += 1
    return made
