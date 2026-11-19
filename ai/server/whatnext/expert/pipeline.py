"""전수자 영상 → Skill 초안 (offline job, 수 분 허용). 결과는 Store의 skills/<skill_id>/ (status=draft).

  pipe = ExpertPipeline(store, stt=..., observer_factory=..., structurer=..., detector=..., hand_counter=...)
  report = pipe.run(video, skill_id="microwave_01", title_hint="전자레인지 데우기", progress=print)

단계                         산출물
 0 probe/audio               report.media
 1 STT (Whisper medium)      knowledge/transcript.json      단어 시각 = 발화 시간축
 2 activity curve            (report)                       말 없는 대기 구간·정지 장면 판단
 3 관찰 (Stage A)             knowledge/observations.json    발화 문장·대기 구간별 전/후 상태 (로컬 VLM 또는 Gemini)
 4 구조화 (Stage B)           procedure.json                 Step 초안 (LLM 또는 규칙)
 5 코드 검증 (Stage C)        report.validation              승인 차단 error / 검토 warning
 6 참고 장면 (Stage D)        reference_frames/sNN.jpg       손 없고 멈춘 완료 장면 + 시작 전 장면
 7 capability·spec (Stage E) specs/*.json, skill.json       범용 AI 확인 / 시간 변화 self-calibration / 수동
전수자 검토·승인은 review.approve_skill (API: POST /api/expert/skills/{id}/approve).
"""

import json
import time
import traceback
from pathlib import Path

from . import capability, media
from ..recognition import primary_label
from .observe import speech_units
from .references import ReferencePicker, pick_step_references
from .structure import to_procedure
from .validate import criteria_grounding, validate_draft


class ExpertPipeline:
    def __init__(self, store, *, stt, observer_factory, structurer, detector=None, hand_counter=None,
                 frame_fn_factory=None, calibrate_temporal=True, refiner_client=None, target_client=None):
        """observer_factory(video) → observer with .observe(units, transcript) (또는 GeminiObserver: observe(video, transcript))."""
        self.store, self.stt, self.observer_factory, self.structurer = store, stt, observer_factory, structurer
        self.detector, self.hand_counter = detector, hand_counter
        self.frame_fn_factory = frame_fn_factory or (lambda video: (lambda t: media.frame_at(video, t, 1280)))
        self.calibrate_temporal = calibrate_temporal
        self.refiner_client = refiner_client          # Stage D2: 완료 장면으로 기준 정제 (VLM). None이면 생략
        self.target_client = target_client            # E26 작업 위치 영역 제안 (VLM grounding). None이면 관찰 VLM → 검출기

    def run(self, video, skill_id, *, title_hint=None, equipment_hint=None, progress=None, transcript=None):
        say = progress or (lambda *_: None)
        video = Path(video)
        rep = {"skill_id": skill_id, "video": self.store.rel(video), "started_at": time.time(), "timings": {}, "models": {}}
        T = rep["timings"]

        def tick(name, t0):
            T[name] = round(time.perf_counter() - t0, 2)

        sd = self.store.skill_dir(skill_id)
        sd.mkdir(parents=True, exist_ok=True)
        t = time.perf_counter()
        info = media.probe(video)
        rep["media"] = info
        tick("probe", t)

        say("stt", "음성 인식 중")
        t = time.perf_counter()
        if transcript is None:
            wav = media.extract_audio(video, sd / "work" / "audio.wav")
            transcript = self.stt.transcribe(wav)
        (sd / "knowledge").mkdir(parents=True, exist_ok=True)
        transcript.save(sd / "knowledge" / "transcript.json")
        rep["models"]["stt"] = transcript.model
        tick("stt", t)

        say("activity", "화면 변화 분석 중")
        t = time.perf_counter()
        activity = media.activity_curve(video, fps=4.0)
        tick("activity", t)

        say("observe", "영상 관찰 중 (구간별 전/후 상태)")
        t = time.perf_counter()
        units = speech_units(transcript, info["duration"], activity)
        observer = self.observer_factory(video)
        rep["models"]["observer"] = getattr(observer, "name", "?") + ":" + getattr(getattr(observer, "client", None), "name", "-")
        obs = observer.observe(video, transcript) if getattr(observer, "name", "") == "gemini_video" else observer.observe(units, transcript)
        self.store.write_json(skill_id, "knowledge/observations.json", obs)
        rep["n_units"], rep["n_observations"] = len(units), len(obs)
        rep["observation_errors"] = [o["error"] for o in obs if o.get("error")]
        tick("observe", t)

        say("structure", "Step 초안 작성 중")
        t = time.perf_counter()
        meta = {"skill_id": skill_id, "title": title_hint, "video_ref": self.store.rel(video), "duration": info["duration"],
                "equipment": equipment_hint or "", "equipment_en": "",
                "pipeline": {"stt": transcript.model, "observer": rep["models"]["observer"]}}
        try:
            draft = self.structurer.structure(obs, transcript, meta)
        except Exception as e:  # LLM 구조화 실패 → 규칙 기반으로라도 초안을 만든다 (전수자 검토 필수 표시)
            from .structure import RuleStructurer
            rep["structure_fallback"] = f"{type(e).__name__}: {e}"[:300]
            draft = RuleStructurer().structure(obs, transcript, meta)
        rep["models"]["structurer"] = draft.get("structurer")
        rep["skeleton_skipped"] = draft.get("skipped")          # 해설로 판단해 Step으로 만들지 않은 발화 (검토 화면에 표시)
        rep["skeleton_llm_missing"] = draft.get("llm_missing")
        if title_hint:
            draft["title"] = draft.get("title") or title_hint
        proc, problems = to_procedure(draft, obs, meta)
        if equipment_hint and not proc["source"].get("equipment"):
            proc["source"]["equipment"] = equipment_hint
        rep["structure_problems"] = problems
        tick("structure", t)

        say("validate", "근거 검증 중")
        rep["validation"] = validate_draft(proc, obs, transcript, info["duration"])

        say("references", "참고 장면 고르는 중")
        t = time.perf_counter()
        frame_fn = self.frame_fn_factory(video)
        picker = ReferencePicker(frame_fn, hand_fn=self.hand_counter, activity=activity)
        refs = pick_step_references(proc, obs, picker, info["duration"])
        ref_meta = {"video": self.store.rel(video), "t": {}, "before_t": {}, "hands_in_complete": {}}
        for s in proc["steps"]:
            r = refs[s["step_id"]]
            self.store.write_bytes(skill_id, f"reference_frames/{s['step_id']}.jpg", r["complete"]["image"])
            self.store.write_bytes(skill_id, f"reference_frames/{s['step_id']}_before.jpg", r["before"]["image"])
            s["references"] = [{"kind": "frame", "video": self.store.rel(video), "t": r["before"]["t"], "shows": "before"},
                               {"kind": "frame", "video": self.store.rel(video), "t": r["complete"]["t"], "shows": "complete"}]
            ref_meta["t"][s["step_id"]] = r["complete"]["t"]
            ref_meta["before_t"][s["step_id"]] = r["before"]["t"]
            ref_meta["hands_in_complete"][s["step_id"]] = r["complete"]["hands"]
        tick("references", t)
        if self.detector is not None and proc["source"].get("equipment_en"):   # 장비 인식용 다각도 등록 (E20)
            say("recognition", "장비 인식용 여러 각도 장면 모으는 중")
            t = time.perf_counter()
            from .recog_enroll import enroll_views, save_views
            label = primary_label(proc["source"]["equipment_en"])
            rep["recognition_views"] = save_views(self.store.skill_dir(skill_id),
                                                  enroll_views(video, label, self.detector, frame_fn, info["duration"]), label)
            tick("recognition", t)

        if self.refiner_client is not None:
            say("refine", "완료 장면으로 기준 다듬는 중 (말하지 않은 조건)")
            t = time.perf_counter()
            from .refine import refine_criteria
            rr = {}
            for s in proc["steps"]:
                if s["verification"]["type"] in ("static_state", "spatial_relation", "procedural_action"):
                    r = refs[s["step_id"]]
                    try:
                        new, rinfo = refine_criteria(self.refiner_client, s, r["before"]["image"], r["complete"]["image"])
                    except Exception as e:
                        new, rinfo = s["criteria"]["complete"], {"applied": False, "why": f"{type(e).__name__}: {e}"[:160]}
                    if rinfo.get("applied"):
                        s["evidence"]["criteria_draft"] = s["criteria"]["complete"]
                        s["criteria"]["complete"] = new
                    rr[s["step_id"]] = rinfo
            rep["criteria_refinement"] = rr
            tick("refine", t)
            rep["validation"] = validate_draft(proc, obs, transcript, rep["media"]["duration"])   # 정제 후 다시 검증

        say("capability", "자동 확인 방식 정하는 중")
        t = time.perf_counter()
        cals = {}
        if self.calibrate_temporal and self.detector is not None:
            for s in proc["steps"]:
                if s["verification"]["type"] == "temporal_state" and capability.signal_kind(s) == "motion":
                    try:
                        cals[s["step_id"]] = calibrate_step(video, s, proc, self.detector, info["duration"])
                    except Exception as e:
                        cals[s["step_id"]] = (False, None, {"reason": f"{type(e).__name__}: {e}"[:200]}, None)
        bindings, specs = capability.assign(proc, temporal_calibrations=cals)
        # 기준 근거율(criteria_grounding)은 거부권으로 쓰지 않는다 (E11: 예시 복사 0.357 = 정상 바꿔쓰기 0.357, 구분 불가) → 검증 경고만
        rep["criteria_grounding"] = {s["step_id"]: criteria_grounding(s, obs) for s in proc["steps"]}
        rep["temporal_calibration"] = {k: v[2] for k, v in cals.items()}
        for sp in specs:
            self.store.write_json(skill_id, f"specs/{sp['step_id']}.{sp['verifier_type']}.json", sp)
        tick("capability", t)

        self.store.write_json(skill_id, "procedure.json", proc)
        skill = {"schema_version": "approved_skill/1", "capability_schema": "step_capability/2", "skill_id": skill_id,
                 "status": "draft", "title": proc["title"], "equipment": proc["source"].get("equipment"),
                 "equipment_en": primary_label(proc["source"].get("equipment_en")),
                 "procedure": self.store.rel(sd / "procedure.json"),
                 "verification_spec_dir": self.store.rel(sd / "specs"), "reference_dir": self.store.rel(sd / "reference_frames"),
                 "knowledge_dir": self.store.rel(sd / "knowledge"), "targets": {}, "steps": bindings,
                 "reference_frames": ref_meta, "created_at": time.time(), "review": {"status": "pending", "history": []}}
        say("targets", "작업 위치 영역 제안 중")
        t = time.perf_counter()
        try:
            from .targets import apply_proposals, propose_targets
            cl = self.target_client or self.refiner_client or getattr(observer, "client", None)
            if cl is not None and not hasattr(cl, "complete"):
                cl = None
            props = propose_targets(proc, sd / "reference_frames", client=cl, detector=self.detector)
            apply_proposals(skill, proc, props, lambda s: self.store.rel(sd / "reference_frames" / f"{s}.jpg"))
            rep["target_proposals"] = {k: {kk: v.get(kk) for kk in ("proposed_by", "visible")} for k, v in props.items()}
        except Exception as e:  # noqa: BLE001 — 영역 제안 실패는 초안을 막지 않는다 (글자 안내만)
            rep["target_proposals"] = {"error": f"{type(e).__name__}: {e}"[:200]}
        tick("targets", t)
        self.store.write_json(skill_id, "skill.json", skill)
        rep["finished_at"] = time.time()
        rep["total_sec"] = round(rep["finished_at"] - rep["started_at"], 1)
        rep["capabilities"] = {sid: b["capability"] for sid, b in bindings.items()}
        self.store.write_json(skill_id, "report.json", rep)
        say("done", f"초안 완성: Step {len(proc['steps'])}개")
        return rep


def calibrate_step(video, step, proc, detector, duration, *, fps=4, win=3.0):
    """전수자 영상에서 이 Step의 '진행 중' window와 '끝난 뒤' window ROI 움직임 → 임계값 (사람 개입 없음).
    ROI: 완료 장면에서 Step 대상(target_en)을 검출하고, 그 box 위쪽 띠(흐름이 들어오는 곳)를 대상 기준 상대 좌표로 둔다."""
    import io

    import numpy as np
    from PIL import Image

    from ..temporal import estimate_shifts, motion_features, stabilized_crops, to_gray
    from ..verifiers.object_presence import roi_to_pixels
    roi_rel = {"x": [0.3, 0.7], "y": [-1.25, -0.6]}     # 받는 그릇 box 기준: 가운데 40% 폭, 윗변 위쪽 띠 (흐름이 들어오는 곳)
    t0, t1 = step["evidence"]["observation_range"]
    # 흐름 대기 Step의 구조 = "흐르다가 멈춘다". 전수자 영상에서 이 Step 구간(+끝난 뒤 최대 8 s, 다음 발화 전까지)을
    # 2 s 간격 window로 훑고, '진행 중 → 멈춤' 변화점을 찾아 앞을 ACTIVE, 뒤를 STILL로 둔다 (사람이 구간을 지정하지 않음).
    later_speech = [s["evidence"]["observation_range"][0] for s in proc["steps"]
                    if s["order"] > step["order"] and s["evidence"].get("source_speech")]
    t_end = min(duration - 0.1, t1 + 8.0, max((min(later_speech) if later_speech else duration), t1))
    # 흐름을 받는 대상: LLM이 준 이름 → 일반적인 '받는 그릇' 이름 순서로 시도 (흐름 Step의 일반 구조)
    labels = [x for x in (step["visual_target"].get("name_en"), "cup", "container") if x]

    def detect(img):
        for lb in labels:
            dets, _ = detector.detect(img, [lb])
            d = max((x for x in dets if x.label == lb), key=lambda x: x.score, default=None)
            if d is not None and d.score >= 0.25:
                return lb, d
        return None, None

    feats, used = [], None
    t = t0 + 2.0
    while t + win <= t_end:
        frames = [Image.open(io.BytesIO(media.frame_at(video, t + k / fps, 640))).convert("RGB") for k in range(int(win * fps))]
        small = frames[0].copy()
        small.thumbnail((480, 480))
        lb, d = detect(small)
        if d is not None:
            used = used or lb
            grays = [to_gray(f, 480) for f in frames]
            h, w = grays[0].shape
            roi, _ = roi_to_pixels(roi_rel, "reference", d.box, (w, h))
            roi = (max(0, roi[0]), max(0, roi[1]), min(w, roi[2]), min(h, roi[3]))
            f = motion_features(stabilized_crops(grays, roi, estimate_shifts(grays)))
            if f:
                feats.append((round(t, 2), f))
        t += 2.0
    k = change_point([f["energy"] for _, f in feats])
    rep_extra = {"labels_tried": labels, "label": used, "windows": len(feats), "range": [t0, t_end],
                 "energies": [[t, f["energy"]] for t, f in feats]}
    if k is None:
        return False, None, {"reason": "흐름→멈춤 변화점을 찾지 못함", **rep_extra}, None
    ok, thr, rep = capability.calibrate_motion([f for _, f in feats[:k]], [f for _, f in feats[k:]])
    rep.update(rep_extra, split_t=feats[k][0])
    return ok, thr, rep, {"label": used, "box": roi_rel, "description": "흐름이 들어오는 영역"}


def change_point(xs, min_left=3, min_right=2):
    """'높다가 낮아지는' 1개 변화점 k (xs[:k] 진행 중, xs[k:] 멈춤). 오른쪽이 끝까지 낮게 유지되는 분할 중 평균 차가 가장 큰 것."""
    best, bk = 0.0, None
    for k in range(min_left, len(xs) - min_right + 1):
        left, right = xs[:k], xs[k:]
        gap = sum(left) / len(left) - sum(right) / len(right)
        if gap > best and max(right) < sorted(left)[len(left) // 2]:
            best, bk = gap, k
    return bk


def _timing(job, rep=None):
    """분석 측정값: 업로드 뒤 대기, 단계별 시간, 분석 전체, 영상 길이 대비 배수."""
    prog = job.get("progress") or []
    end = time.time()
    starts = [p for p in prog if p.get("stage") not in ("queued", "done")]
    t_start = starts[0]["t"] if starts else job.get("created_at", end)
    stages = {}
    for a, b in zip(starts, starts[1:] + [{"t": end}]):
        stages[a["stage"]] = round(stages.get(a["stage"], 0) + b["t"] - a["t"], 1)
    video_s = ((rep or {}).get("media") or {}).get("duration")
    out = {"queue_seconds": round(t_start - job.get("created_at", t_start), 1), "analysis_seconds": round(end - t_start, 1),
           "stages": stages, "video_seconds": video_s}
    if video_s:
        out["analysis_per_video_second"] = round((end - t_start) / video_s, 2)
    return out


def _scrub(text):
    """응답(작업 기록)에 AI 담당 PC의 폴더 경로·사용자 이름이 보이지 않게 바꾼다."""
    from ..paths import AI_ROOT
    for root, label in ((str(AI_ROOT.resolve()), "<ai>"), (str(Path.home()), "<home>")):
        for v in {root, root.replace("\\", "/"), root.replace("\\", "\\\\")}:
            text = text.replace(v, label)
    return text


def run_job(store, job_id, pipeline_factory):
    """API에서 thread로 실행. job 상태를 store에 기록한다."""
    job = store.job(job_id)
    job["status"] = "running"
    store.save_job(job)

    def progress(stage, msg):
        job["progress"].append({"t": time.time(), "stage": stage, "message": msg})
        job["stage"] = stage
        store.save_job(job)
    try:
        p = job["payload"]
        video = Path(p["video_path"])
        if not video.is_absolute():                       # 저장은 ai/ 기준 상대 경로 (응답에 PC 경로가 보이지 않게)
            from ..paths import AI_ROOT
            video = AI_ROOT / video
        rep = pipeline_factory().run(str(video), p["skill_id"], title_hint=p.get("title"),
                                     equipment_hint=p.get("equipment"), progress=progress)
        job.update(status="done", result={"skill_id": p["skill_id"], "report": rep})
        job["timing"] = _timing(job, rep)
    except Exception as e:
        traceback.print_exc()                             # 원인 추적은 AI 서버 창에 (전체 경로 포함)
        job.update(status="failed", error=_scrub(f"{type(e).__name__}: {e}")[:500], traceback=_scrub(traceback.format_exc())[-2000:])
    store.save_job(job)
    return job
