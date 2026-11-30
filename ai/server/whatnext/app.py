"""What-Next AI 서버 앱 — 전수자(영상 → Skill 초안 → 검토·승인 → 질문 답변)와 수행자(인식 → Step 안내 → 확인 → 질문)를 묶는다.

  app = WhatNextApp(store, check_service=..., qa_llm=..., detector=..., pipeline_factory=...)
  httpd = app.serve(host, port)

수행자 API (기존 performer_api + 추가)
  POST /api/recognize {image_base64}                → skill_recognition/1 (어떤 장비인지)
  POST /api/sessions/{sid}/ask {question}           → qa_answer/1 (ANSWERED | NEEDS_EXPERT)
  GET  /api/sessions/{sid}/answers                  → 이 세션 질문에 전수자가 단 답변
  POST /api/sessions/{sid}/check {frames:[...]}     → 시간 상태 Step (frame 묶음)
전수자 API
  POST /api/expert/videos?skill_id=&title=&equipment=   (본문 = 영상 bytes) → job
  POST /api/expert/uploads {skill_id, title, equipment}  → 나눠 올리기 시작 (큰 영상: 무료 터널은 요청 하나에 약 500 MB까지)
  POST /api/expert/uploads/{upload_id}/parts/{n}       (본문 = 조각 bytes, 최대 100 MB, n = 0,1,2…) → 받은 조각 목록
  GET  /api/expert/uploads/{upload_id}                  → 받은 조각 목록 (끊겼을 때 이어 올리기)
  POST /api/expert/uploads/{upload_id}/complete {parts} → 조각을 붙여 분석 시작 → job (videos와 같은 응답)
  POST /api/expert/jobs {video_path, skill_id, title}   (서버에 있는 영상, 데모용) → job
  GET  /api/expert/jobs/{job_id}                        → 진행 상태
  GET  /api/expert/skills                               → 전체 (draft 포함)
  GET  /api/expert/skills/{id}/review                   → 검토 화면 데이터
  POST /api/expert/skills/{id}/edits {steps:{...}}      → 수정
  POST /api/expert/skills/{id}/approve                  → 승인 → 수행자에게 공개
  GET  /api/expert/requests?status=open                 → 수행자 질문 요청함
  POST /api/expert/requests/{rid}/answer {skill_id, answer}
  POST /api/expert/skills/{id}/qna {step_id, question, answer}   → 전수자가 먼저 달아 두는 QnA
  GET  /api/expert/skills/{id}/steps/{step}/reference.jpg
"""

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from .expert.pipeline import run_job
from .expert.review import ReviewError, apply_edits, approve_skill, review_view
from .paths import AI_ROOT
from .performer import ApprovedSkill, PerformerService
from .performer_api import ApiError, _b64, read_body, serve
from .qa import QAService
from .verifiers.router import SpecRegistry

UPLOAD_PART_SIZE = 50 * 2**20  # 나눠 올리기 권장 조각 크기
UPLOAD_PART_MAX = 100 * 2**20  # 조각 하나 최대
MAX_VIDEO = 2 * 2**30          # 전수자 영상 최대 2 GB (휴대폰 1080p ≈ 100~150 MB/분, 4K ≈ 300~400 MB/분)
VIDEO_INPUT_ROOTS = ("test/inputs", "server/data/uploads")


def approve_manual(store, sid, indices=None, *, force_conflict=False):
    """설명서 제안 승인 (서버 API·store 준비 스크립트·가짜 서버가 같이 쓴다). indices=None이면 전부.
    caution → 해당 Step 주의사항(초안일 때만, origin=manual), fact/missing_step → 승인된 설명서 사실(Q&A 근거).
    충돌 경고(conflict_warning)는 force_conflict 없이는 승인하지 않는다. 반환: 승인한 제안 번호 목록."""
    ext = store.read_json(sid, "knowledge/external.json") or {}
    sug = ext.get("suggestions", [])
    proc = store.read_json(sid, "procedure.json")
    draft = (store.read_json(sid, "skill.json") or {}).get("status") != "approved"
    done = []
    for i in (range(len(sug)) if indices is None else [int(x) for x in indices]):
        if not 0 <= i < len(sug) or sug[i].get("status") == "approved":
            continue
        if sug[i].get("status") == "conflict_warning" and not force_conflict:
            continue
        s = sug[i]
        if s["kind"] == "caution" and draft and 1 <= int(s.get("step_order") or 0) <= len(proc["steps"]):
            st = proc["steps"][int(s["step_order"]) - 1]
            st["criteria"]["mistakes"].append({"id": f"{st['step_id']}.manual{i}", "description": s["text"], "correction": "",
                                               "severity": "minor", "origin": "manual"})
        else:
            ext.setdefault("approved", []).append({"text": s["text"], "kind": s["kind"], "step_order": int(s.get("step_order") or 0)})
        s["status"] = "approved"
        done.append(i)
    if done:
        if draft:
            store.write_json(sid, "procedure.json", proc)
        store.write_json(sid, "knowledge/external.json", ext)
    return done


class WhatNextApp:
    def __init__(self, store, *, check_service, qa_llm=None, detector=None, pipeline_factory=None,
                 legacy_skill_files=(), experiment_log=None, recognizer_factory=None, qa_verifier=None, qa_embedder=None,
                 collect_examples=False, qa_glossary=False, qa_manual_reference=False, selfcal=None, target_matcher=None):
        self.store, self.detector, self.pipeline_factory = store, detector, pipeline_factory
        self.legacy = [Path(p) for p in legacy_skill_files]
        from .examples import ExampleStore
        self.examples = ExampleStore(Path(store.root) / "examples") if collect_examples else None   # HITL (opt-in)
        self.performer = PerformerService({}, check_service, experiment_log=experiment_log, example_store=self.examples,
                                          selfcal=selfcal, target_matcher=target_matcher)
        self.qa = QAService(store, self._knowledge, llm=qa_llm, verifier=qa_verifier, embedder=qa_embedder, use_glossary=qa_glossary,
                            manual_reference=qa_manual_reference)
        self.recognizer_factory = recognizer_factory
        self.recognizer = None
        self.aligner = None
        self._lock = threading.RLock()
        self._rec_lock = threading.Lock()
        self._rec_dirty = set()            # 다시 등록할 skill (승인으로 내용이 바뀜)
        self.reload_skills()

    # ---------- skills ----------
    def reload_skills(self):
        with self._lock:
            skills, specs = {}, []
            for p in self.legacy:
                s = ApprovedSkill.load(p)
                skills[s.skill_id] = s
            for sid in self.store.skill_ids(status="approved"):
                s = ApprovedSkill.load(self.store.skill_path(sid))
                skills[s.skill_id] = s
            for s in skills.values():
                specs += list(s.registry.specs.values())
            self.performer.skills = skills
            cs = self.performer.check_service
            if hasattr(cs, "registry"):
                seen = {}
                for sp in specs:                 # 여러 skill의 spec을 하나의 router registry로
                    seen[(sp.procedure_id, sp.step_id)] = sp
                cs.registry = SpecRegistry(list(seen.values()))
                cs._verifiers = {}
            # 인식기는 버리지 않는다: 다음 사용 때 바뀐 skill만 추가·제거 (E24: 승인마다 전체 재등록 → 첫 인식 10~19 s)
            return list(skills)

    def prepare(self, background=False):
        """첫 요청 지연 제거 (E24: 승인 직후 첫 인식 10~19 s, 첫 질문 3 s): 인식기·Q&A 색인·자기 보정 참고 장면 임베딩을 미리 만든다.
        서버 시작(warmup)과 Skill 승인 직후(백그라운드)에 부른다. 실패해도 요청 처리는 원래대로 느리게 동작할 뿐이다."""
        def run():
            out = {}
            t = time.perf_counter()
            try:
                self._get_recognizer()
                out["recognizer_ms"] = round((time.perf_counter() - t) * 1000, 1)
            except Exception as e:  # noqa: BLE001
                out["recognizer_error"] = str(e)[:120]
            t = time.perf_counter()
            for sid in list(self.performer.skills):
                try:
                    self.qa.index(sid)
                except Exception as e:  # noqa: BLE001
                    out.setdefault("qa_index_errors", []).append(f"{sid}: {e}"[:120])
            out["qa_index_ms"] = round((time.perf_counter() - t) * 1000, 1)
            sc = getattr(self.performer, "selfcal", None)
            if sc is not None:
                t = time.perf_counter()
                for s in list(self.performer.skills.values()):
                    for st in s.steps:
                        if st.capability == "AI_ASSIST" and st.reference_image:
                            try:
                                sc.refs(st)
                            except Exception:  # noqa: BLE001
                                pass
                out["selfcal_refs_ms"] = round((time.perf_counter() - t) * 1000, 1)
            ostage = getattr(getattr(self.performer, "target_matcher", None), "object_stage", None)
            if ostage is not None:               # E32: 물체 단위 "여기"의 대상 모습 모음 (첫 요청 2.7 s → 미리)
                t = time.perf_counter()
                for s in list(self.performer.skills.values()):
                    try:
                        sess = self.performer.start_session(s.skill_id)
                        for st in s.steps:
                            h, tg = sess._object_hint(st), st.target or {}
                            if h and h["bank"] and tg.get("image") and tg.get("box"):
                                with ostage._lock:
                                    ref = str(AI_ROOT / tg["image"])
                                    if ostage.whole(ref, tg["box"], h["name"]) >= ostage.whole_min:
                                        ostage.bank(h["name"], [(p, b) for p, b in h["bank"]
                                                                if ostage.whole(str(p), b, h["name"]) >= ostage.whole_min] or [(ref, tg["box"])])
                        self.performer.sessions.pop(sess.session_id, None)
                    except Exception:  # noqa: BLE001
                        pass
                out["object_bank_ms"] = round((time.perf_counter() - t) * 1000, 1)
            # 튜토리얼 '배우기' 클립은 ffmpeg로 Step당 1~2 s → 따로 백그라운드에서 미리 만든다 (첫 Step 대기 없음)
            threading.Thread(target=self._prebuild_clips, daemon=True, name="wn-clips").start()
            return out
        if background:
            threading.Thread(target=run, daemon=True, name="wn-prepare").start()
            return None
        return run()

    def _get_recognizer(self):
        with self._rec_lock:
            return self._build_recognizer()

    def _build_recognizer(self):
        if self.recognizer_factory is None:
            return self.recognizer
        skills = dict(self.performer.skills)
        if self.recognizer is None:
            rec, todo = self.recognizer_factory(), list(skills)
        else:
            rec = self.recognizer
            for sid in [k for k in rec.skills if k not in skills]:
                del rec.skills[sid]
            todo = [k for k in skills if k not in rec.skills or k in self._rec_dirty]
        for sid in todo:
            s = skills[sid]
            rec.skills.pop(sid, None)
            label = s.meta.get("equipment_en") or s.procedure.source.get("equipment_en")
            if s.reference_dir and label:
                vdir = Path(AI_ROOT / s.source.get("skill_file", "")).parent / "recognition" if s.source.get("skill_file") else None
                views = sorted(vdir.glob("v*.jpg")) if vdir and vdir.is_dir() else []   # 다각도 등록 (E20)
                rec.add_skill(s.skill_id, s.title, label, sorted(s.reference_dir.glob("*.jpg")), crop_paths=views)
        self._rec_dirty.clear()
        self.recognizer = rec
        return self.recognizer

    def _knowledge(self, skill_id):
        """Q&A 근거: Procedure + (있으면) 전수자 발화·영상 관찰."""
        if skill_id in self.performer.skills:
            s = self.performer.skills[skill_id]
            proc = json.loads(Path(AI_ROOT / s.source["procedure"]).read_text(encoding="utf-8"))
            kd = s.meta.get("knowledge_dir")
        else:
            proc = self.store.read_json(skill_id, "procedure.json")
            if proc is None:
                raise KeyError(f"skill 없음: {skill_id}")
            kd = self.store.rel(self.store.skill_dir(skill_id) / "knowledge")
        tr = obs = gl = None
        if kd:
            d = AI_ROOT / kd
            if (d / "transcript.json").is_file():
                tr = json.loads((d / "transcript.json").read_text(encoding="utf-8"))
            if (d / "observations.json").is_file():
                obs = json.loads((d / "observations.json").read_text(encoding="utf-8"))
            if (d / "glossary.json").is_file():
                gl = json.loads((d / "glossary.json").read_text(encoding="utf-8"))
        ext = None
        if kd and (AI_ROOT / kd / "external.json").is_file():          # 설명서·일반 지식 (7라운드)
            ext = json.loads((AI_ROOT / kd / "external.json").read_text(encoding="utf-8"))
        return proc, tr, obs, gl, ext

    def warmup(self):
        """서버 시작 직후 모델을 한 번씩 돌려 첫 요청 지연을 없앤다 (E7: 첫 확인 1224 ms → 이후 350 ms).
        GPU kernel·CUDA graph·llama.cpp prompt cache가 첫 호출에 만들어지기 때문이다. 실패해도 서버는 뜬다."""
        import io

        from PIL import Image
        out, buf = {}, io.BytesIO()
        Image.new("RGB", (640, 480), (128, 128, 128)).save(buf, format="JPEG")
        jpeg = buf.getvalue()
        det = getattr(self.performer.check_service, "detector", None)
        t = time.perf_counter()
        try:
            if det is not None:
                det.detect(Image.open(io.BytesIO(jpeg)).convert("RGB"), ["object"])
                out["detector_ms"] = round((time.perf_counter() - t) * 1000, 1)
        except Exception as e:
            out["detector_error"] = str(e)[:120]
        for name, cm in (getattr(self.performer.check_service, "choice_models", None) or {}).items():
            t = time.perf_counter()
            try:
                cm.decide(Image.open(io.BytesIO(jpeg)).convert("RGB"), "예열", "하나를 고른다.", {"a": "예", "b": "아니오"})
                out[f"{name}_ms"] = round((time.perf_counter() - t) * 1000, 1)
            except Exception as e:
                out[f"{name}_error"] = str(e)[:120]
        if self.qa.llm is not None:
            t = time.perf_counter()
            try:
                self.qa.llm.complete([{"role": "user", "content": "안녕"}], max_tokens=4)
                out["qa_llm_ms"] = round((time.perf_counter() - t) * 1000, 1)
            except Exception as e:
                out["qa_llm_error"] = str(e)[:120]
        out.update(self.prepare())
        return out

    # ---------- performer ----------
    def recognize(self, body):
        rec = self._get_recognizer()
        if rec is None:
            raise ApiError(503, "장비 인식기를 사용할 수 없다 (목록에서 선택)")
        return rec.recognize(_b64(_need(body, "image_base64")))

    def align(self, sid, body):
        """view_align/1: 현재 frame이 전수자 '시작 전' 장면과 얼마나 다른 시점인지 + 맞추는 방법. 판정과 무관한 안내."""
        det = self.detector or getattr(self.performer.check_service, "detector", None)
        if det is None:
            raise ApiError(503, "검출기 없음 — 시점 안내 불가")
        if self.aligner is None:
            from .alignment import ViewAligner
            self.aligner = ViewAligner(det)
        sess = self.performer.session(sid)
        st, sk = sess.current_step, sess.skill
        ref = st.reference_before or st.reference_image
        label = sk.meta.get("equipment_en") or sk.procedure.source.get("equipment_en") or (st.visual_target or {}).get("name_en")
        lock = self.performer.engine_lock
        if not lock.acquire(timeout=0.8):            # 판정이 GPU를 쓰는 중이면 안내는 건너뛴다 (판정 우선)
            return {"contract": "view_align/1", "available": False, "reason": "busy", "step_id": st.step_id}
        try:
            r = self.aligner.align(_b64(_need(body, "image_base64")), key=f"{sk.skill_id}/{st.step_id}", ref_path=ref, label=label)
        finally:
            lock.release()
        return {**r, "step_id": st.step_id, "reference": "before" if st.reference_before else "complete"}

    def ask(self, sid, body):
        sess = self.performer.session(sid)
        return self.qa.ask(sess.skill.skill_id, sess.current_step.step_id, _need(body, "question"), session_id=sid)

    def escalate(self, sid, body):
        """수행자가 AI 답을 보고도 [도움 요청]을 누름 → 같은 질문은 묶어 전수자 요청으로 (qa_answer/1, NEEDS_EXPERT)."""
        sess = self.performer.session(sid)
        q = str(_need(body, "question")).strip()
        st = sess.current_step.step_id
        req = self.qa._escalate(sess.skill.skill_id, st, q, sid, [])
        return {"contract": "qa_answer/1", "skill_id": sess.skill.skill_id, "step_id": st, "question": q,
                "status": "NEEDS_EXPERT", "source": "escalated", "request_id": req["request_id"], "user_requested": True,
                "answer": "전수자에게 질문을 전달했어요. 답변이 오면 알려 드릴게요."}

    def bundle(self, skill_id):
        """온디바이스 번들 (skill_bundle/1): 앱이 작업 시작 시 한 번 받아 캐시한다.
        서버·네트워크 없이도 Step 안내, 이동, 진행 질문(fast path), 이미 답이 있는 전수자 QnA가 즉시 동작한다.
        AI 판정(상태 확인, 근거 Q&A)만 서버를 쓴다. version이 같으면 다시 받지 않는다."""
        s = self.performer.get_skill(skill_id)
        qna = self.store.qna(skill_id)["entries"]
        steps = [st.to_dict() for st in s.steps]
        import hashlib
        ver = hashlib.sha256(json.dumps([steps, qna], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]
        return {"contract": "skill_bundle/1", "skill_id": skill_id, "title": s.title, "version": ver,
                "equipment": s.meta.get("equipment"), "steps": steps,
                "qna": [{"step_id": e.get("step_id"), "question": e["question"], "answer": e["answer"]} for e in qna],
                "fast_path_intents": [{"intent": n, "keywords": list(ws)} for n, ws in __import__("whatnext.qa", fromlist=["x"]).FAST_INTENTS],
                "offline_capable": ["step_guide", "navigation", "fast_path_qa", "expert_qna_lookup", "reference_images(cached)"],
                "server_required": ["state_check", "grounded_qa", "expert_request", "recognition"]}

    def answers(self, sid):
        sess = self.performer.session(sid)
        return {"answers": self.qa.session_updates(sess.skill.skill_id, sid)}

    # ---------- expert ----------
    def start_job(self, video_path, skill_id, title=None, equipment=None, *, retry=False, upload=None):
        if self.pipeline_factory is None:
            raise ApiError(503, "전수자 분석 파이프라인이 설정되지 않았다")
        partial = retry and not (self.store.skill_path(skill_id) / "skill.json").is_file()   # 실패한 분석이 남긴 반쯤 만든 폴더
        if skill_id in self.performer.skills or (self.store.skill_path(skill_id).exists() and not partial):
            raise ApiError(409, f"이미 있는 skill_id: {skill_id}")
        payload = {"video_path": self.store.rel(video_path), "skill_id": skill_id, "title": title, "equipment": equipment}
        if upload:
            payload["upload"] = upload                      # 업로드 측정 (크기·시간·속도) — 실제 휴대폰 업로드 속도 확인용
        job = self.store.new_job("expert_video", payload)
        threading.Thread(target=run_job, args=(self.store, job["job_id"], self.pipeline_factory), daemon=True).start()
        return job

    def upload_dir(self):
        return AI_ROOT / "server/data/uploads"

    def upload_video(self, m, handler):
        """본문 = 영상 bytes. Content-Length·chunked 모두 받는다. 끊긴 업로드는 지우고 400."""
        from urllib.parse import unquote_plus                 # '+'도 공백 (Java URLEncoder·URLSearchParams)
        q = dict(p.split("=", 1) for p in (handler.path.split("?", 1)[1].split("&") if "?" in handler.path else []) if "=" in p)
        q = {k: unquote_plus(v) for k, v in q.items()}
        sid = _valid_id(q.get("skill_id"))
        ext = {"video/quicktime": ".mov", "video/webm": ".webm"}.get((handler.headers.get("Content-Type") or "").split(";")[0].strip(), ".mp4")
        dst = Path(self.upload_dir()) / f"{sid}_{int(time.time())}{ext}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        total, t0 = 0, time.perf_counter()
        try:
            with open(dst, "wb") as f:
                for chunk in read_body(handler, MAX_VIDEO, "영상이 너무 큽니다 (최대 2 GB). 1080p 이하로 찍거나 앱에서 줄여 올려 주세요"):
                    f.write(chunk)
                    total += len(chunk)
        except BaseException:
            dst.unlink(missing_ok=True)
            raise
        if not total:
            dst.unlink(missing_ok=True)
            raise ApiError(400, "영상이 비어 있습니다 (본문 = 영상 bytes, Content-Type: video/mp4)")
        return self.start_job(dst, sid, q.get("title"), q.get("equipment"), upload=_upload_stats("single", total, time.perf_counter() - t0))

    # ---------- 큰 영상 나눠 올리기 ----------
    def _upload_parts_dir(self, upload_id):
        d = Path(self.upload_dir()) / "parts" / str(upload_id)
        if not re.fullmatch(r"u-[0-9a-f]{12}", str(upload_id)) or not (d / "meta.json").is_file():
            raise KeyError(f"업로드 없음: {upload_id}")
        return d

    def upload_start(self, body):
        sid = _valid_id(body.get("skill_id"))
        if sid in self.performer.skills or self.store.skill_path(sid).exists():
            raise ApiError(409, f"이미 있는 skill_id: {sid}")
        uid = "u-" + uuid.uuid4().hex[:12]
        d = Path(self.upload_dir()) / "parts" / uid
        d.mkdir(parents=True)
        meta = {"upload_id": uid, "skill_id": sid, "title": body.get("title"), "equipment": body.get("equipment"),
                "content_type": body.get("content_type") or "video/mp4", "created_at": time.time()}
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        return {"upload_id": uid, "part_size": UPLOAD_PART_SIZE, "max_part_size": UPLOAD_PART_MAX, "max_total": MAX_VIDEO}

    def upload_status(self, upload_id):
        d = self._upload_parts_dir(upload_id)
        parts = sorted(int(x.name[5:]) for x in d.glob("part_[0-9][0-9][0-9][0-9][0-9]"))
        return {"upload_id": upload_id, "received": parts, "bytes": sum((d / f"part_{i:05d}").stat().st_size for i in parts)}

    def upload_part(self, m, handler):
        """조각 하나 (같은 번호를 다시 보내면 덮어쓴다 → 실패한 조각만 다시 보내면 된다)."""
        d, n = self._upload_parts_dir(m[1]), int(m[2])
        if n > 9999:
            raise ApiError(400, "조각 번호는 0~9999")
        tmp, total, t0 = d / f"part_{n:05d}.{uuid.uuid4().hex[:6]}.tmp", 0, time.perf_counter()
        try:
            with open(tmp, "wb") as f:
                for chunk in read_body(handler, UPLOAD_PART_MAX, "조각이 너무 큽니다 (최대 100 MB)"):
                    f.write(chunk)
                    total += len(chunk)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        if not total:
            tmp.unlink(missing_ok=True)
            raise ApiError(400, "조각이 비어 있습니다")
        tmp.replace(d / f"part_{n:05d}")
        with open(d / "timing.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"part": n, "bytes": total, "seconds": round(time.perf_counter() - t0, 3), "at": time.time()}) + "\n")
        return self.upload_status(m[1])

    def upload_complete(self, upload_id, body):
        d = self._upload_parts_dir(upload_id)
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        st = self.upload_status(upload_id)
        n = int(body.get("parts") or len(st["received"]))
        missing = [i for i in range(n) if i not in st["received"]]
        if not n or missing:
            raise ApiError(400, f"빠진 조각이 있습니다: {missing[:20]}" if missing else "받은 조각이 없습니다")
        if st["bytes"] > MAX_VIDEO:
            raise ApiError(413, "영상이 너무 큽니다 (최대 2 GB)")
        ext = {"video/quicktime": ".mov", "video/webm": ".webm"}.get(meta.get("content_type"), ".mp4")
        dst = Path(self.upload_dir()) / f"{meta['skill_id']}_{int(time.time())}{ext}"
        with open(dst, "wb") as out:
            for i in range(n):
                with open(d / f"part_{i:05d}", "rb") as f:
                    shutil.copyfileobj(f, out, 1 << 20)
        parts_t = [json.loads(x) for x in (d / "timing.jsonl").read_text(encoding="utf-8").splitlines()] if (d / "timing.jsonl").is_file() else []
        wall = (max(p["at"] for p in parts_t) - meta["created_at"]) if parts_t else 0.0
        up = _upload_stats("split", st["bytes"], wall, parts=n, receive_seconds=sum(p["seconds"] for p in parts_t))
        try:
            job = self.start_job(dst, meta["skill_id"], meta.get("title"), meta.get("equipment"), upload=up)
        except BaseException:
            dst.unlink(missing_ok=True)
            raise
        shutil.rmtree(d, ignore_errors=True)
        return job

    def retry_job(self, job_id):
        """실패한 분석 다시 하기 (앱 '내 작업'의 [다시 분석]): 같은 영상·이름으로 새 job."""
        old = self.store.job(job_id)
        if old.get("status") != "failed":
            raise ApiError(409, "실패한 분석만 다시 할 수 있다")
        p = old["payload"]
        return self.start_job(p["video_path"], p["skill_id"], p.get("title"), p.get("equipment"), retry=True)

    def job_from_path(self, body):
        rel = _need(body, "video_path").replace("\\", "/")
        p = (AI_ROOT / rel).resolve()
        if not any((AI_ROOT / r).resolve() in p.parents for r in VIDEO_INPUT_ROOTS) or not p.is_file():
            raise ApiError(400, f"video_path는 {VIDEO_INPUT_ROOTS} 안의 파일만")
        return self.start_job(p, _valid_id(_need(body, "skill_id")), body.get("title"), body.get("equipment"))

    def expert_skills(self):
        out = []
        for sid in self.store.skill_ids():
            d = self.store.read_json(sid, "skill.json")
            out.append({"skill_id": sid, "title": d.get("title"), "status": d.get("status"), "n_steps": len(d.get("steps", {})),
                        "open_requests": len(self.store.requests(sid, status="open")), "legacy": False})
        for s in self.performer.skills.values():
            if not any(o["skill_id"] == s.skill_id for o in out):
                out.append({"skill_id": s.skill_id, "title": s.title, "status": s.status, "n_steps": len(s.steps),
                            "open_requests": len(self.store.requests(s.skill_id, status="open")), "legacy": True})
        return out

    def selftest(self, sid, apply=True):
        """승인 전 자체 검사 (expert/selftest.py): AI 확인 Step의 규칙을 전수자 영상 '시작 전' 장면에 돌려 '완료'라 하면 거부."""
        from .expert.selftest import selftest_skill
        cs = self.performer.check_service
        if cs is None or getattr(cs, "registry", None) is None:
            raise ApiError(503, "판정 모델이 없어 자체 검사를 할 수 없다")
        skill = self.store.read_json(sid, "skill.json")
        if skill is None:
            raise ApiError(404, f"skill 없음: {sid}")
        draft = ApprovedSkill.load(self.store.skill_path(sid))
        with self.performer.engine_lock:
            old_reg, old_v = cs.registry, getattr(cs, "_verifiers", {})
            merged = {(sp.procedure_id, sp.step_id): sp for sp in old_reg.specs.values()}
            merged.update({(sp.procedure_id, sp.step_id): sp for sp in draft.registry.specs.values()})   # draft spec도 판정 가능하게
            cs.registry, cs._verifiers = SpecRegistry(list(merged.values())), {}
            try:
                return selftest_skill(self.store, sid, cs, apply=apply)
            finally:
                cs.registry, cs._verifiers = old_reg, old_v

    def approve(self, sid, body):
        rep = None
        skill = self.store.read_json(sid, "skill.json") or {}
        if body.get("selftest", True) and "selftest" not in (skill.get("review") or {}) and skill.get("status") != "approved":
            try:
                rep = self.selftest(sid)                        # 승인 직전 자동 실행 (판정 모델이 없으면 건너뛴다)
            except ApiError:
                rep = {"skipped": "판정 모델 없음"}
        try:
            r = approve_skill(self.store, sid, body.get("approver", "expert"), criteria_confirmed=bool(body.get("criteria_confirmed")))
        except ReviewError as e:
            raise ApiError(400, str(e)) from None
        self._rec_dirty.add(sid)
        self.reload_skills()
        self.prepare(background=True)                          # 승인 직후 첫 인식·질문이 느리지 않게
        return {**r, "selftest": rep}

    def edits(self, sid, body):
        try:
            return apply_edits(self.store, sid, body, body.get("editor", "expert"))
        except ReviewError as e:
            raise ApiError(400, str(e)) from None

    def answer_request(self, rid, body):
        return self.qa.answer_request(_need(body, "skill_id"), rid, _need(body, "answer"), answered_by=body.get("expert", "expert"))

    def add_qna(self, sid, body):
        return self.store.add_entry(sid, body.get("step_id"), _need(body, "question"), _need(body, "answer"),
                                    body.get("expert", "expert"))

    # ---------- 작업 위치 영역 (E26): 자동 제안 → 전수자 확인·다시 그리기 ----------
    def targets_view(self, sid):
        skill = self.store.read_json(sid, "skill.json")
        proc = self.store.read_json(sid, "procedure.json")
        if skill is None or proc is None:
            raise KeyError(f"skill 없음: {sid}")
        rows = []
        for s in proc["steps"]:
            t = (skill.get("targets") or {}).get(f"t_{s['step_id']}")
            has_img = (self.store.skill_dir(sid) / "reference_frames" / f"{s['step_id']}.jpg").is_file()
            rows.append({"step_id": s["step_id"], "order": s["order"], "instruction": s["instruction"],
                         "target_name": (s.get("visual_target") or {}).get("name"),
                         "image_url": f"/api/expert/skills/{sid}/steps/{s['step_id']}/reference.jpg" if has_img else None,
                         "box": t.get("box") if t else None, "status": t.get("status") if t else None,
                         "proposed_by": t.get("proposed_by") if t else None})
        return {"skill_id": sid, "steps": rows,
                "note": "확인된 영역만 수행자 화면에 그립니다. 수행자 화면에서 영역을 찾지 못하면 그리지 않고 글자로 안내합니다."}

    def set_target(self, sid, body):
        from .expert.targets import set_target
        skill = self.store.read_json(sid, "skill.json")
        if skill is None:
            raise KeyError(f"skill 없음: {sid}")
        step = _need(body, "step_id")
        if not re.fullmatch(r"[A-Za-z0-9_]+", step):
            raise ApiError(400, "step_id 형식")
        img = self.store.skill_dir(sid) / "reference_frames" / f"{step}.jpg"
        try:
            t = set_target(skill, step, _need(body, "action"), box=body.get("box"), image_rel=self.store.rel(img),
                           editor=body.get("editor", "expert"))
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        self.store.write_json(sid, "skill.json", skill)
        if skill.get("status") == "approved":
            self.reload_skills()
        return {"step_id": step, "target": t}

    def propose_targets(self, sid):
        """검출기로 다시 제안 (VLM 제안은 전수자 분석 파이프라인에서). 이미 확인된 영역은 건드리지 않는다."""
        from .expert.targets import apply_proposals, propose_targets
        skill, proc = self.store.read_json(sid, "skill.json"), self.store.read_json(sid, "procedure.json")
        if skill is None or proc is None:
            raise KeyError(f"skill 없음: {sid}")
        det = self.detector or getattr(self.performer.check_service, "detector", None)
        rd = self.store.skill_dir(sid) / "reference_frames"
        props = propose_targets(proc, rd, detector=det)
        keep = {k for k, t in (skill.get("targets") or {}).items() if t.get("status") == "confirmed"}
        props = {k: v for k, v in props.items() if f"t_{k}" not in keep}
        apply_proposals(skill, proc, props, lambda s: self.store.rel(rd / f"{s}.jpg"))
        self.store.write_json(sid, "skill.json", skill)
        return self.targets_view(sid)

    def draft_reference(self, m, _h):
        p = self.store.skill_dir(m[1]) / "reference_frames" / f"{m[2]}.jpg"
        if not p.is_file() or not re.fullmatch(r"[A-Za-z0-9_]+", m[2]):
            raise KeyError("참고 장면 없음")
        return p.read_bytes(), "image/jpeg"

    # ---------- server ----------
    def routes(self):
        return [
            ("POST", r"/api/expert/uploads", lambda m, b: self.upload_start(b)),
            ("GET", r"/api/expert/uploads/([^/]+)", lambda m, b: self.upload_status(m[1])),
            ("POST", r"/api/expert/uploads/([^/]+)/complete", lambda m, b: self.upload_complete(m[1], b)),
            ("POST", r"/api/recognize", lambda m, b: self.recognize(b)),
            ("GET", r"/api/skills/([^/]+)/bundle", lambda m, b: self.bundle(m[1])),
            ("POST", r"/api/sessions/([^/]+)/ask", lambda m, b: self.ask(m[1], b)),
            ("POST", r"/api/sessions/([^/]+)/align", lambda m, b: self.align(m[1], b)),
            ("POST", r"/api/sessions/([^/]+)/escalate", lambda m, b: self.escalate(m[1], b)),
            ("POST", r"/api/expert/skills/([^/]+)/selftest", lambda m, b: self.selftest(m[1], apply=bool(b.get("apply", True)))),
            ("GET", r"/api/sessions/([^/]+)/answers", lambda m, b: self.answers(m[1])),
            ("GET", r"/api/expert/skills/([^/]+)/examples", lambda m, b: self.example_status(m[1])),
            ("GET", r"/api/expert/skills/([^/]+)/faq", lambda m, b: self.faq_drafts(m[1])),
            ("GET", r"/api/expert/skills/([^/]+)/external", lambda m, b: self.external_view(m[1])),
            ("POST", r"/api/expert/skills/([^/]+)/external/approve", lambda m, b: self.approve_external(m[1], b)),
            ("POST", r"/api/expert/skills/([^/]+)/faq/approve", lambda m, b: self.approve_faq(m[1], b)),
            ("POST", r"/api/expert/jobs", lambda m, b: self.job_from_path(b)),
            ("GET", r"/api/expert/jobs/([^/]+)", lambda m, b: self.store.job(m[1])),
            ("POST", r"/api/expert/jobs/([^/]+)/retry", lambda m, b: self.retry_job(m[1])),
            ("GET", r"/api/expert/skills", lambda m, b: self.expert_skills()),
            ("GET", r"/api/expert/skills/([^/]+)/review", lambda m, b: review_view(self.store, m[1])),
            ("GET", r"/api/expert/skills/([^/]+)/targets", lambda m, b: self.targets_view(m[1])),
            ("POST", r"/api/expert/skills/([^/]+)/targets", lambda m, b: self.set_target(m[1], b)),
            ("POST", r"/api/expert/skills/([^/]+)/targets/propose", lambda m, b: self.propose_targets(m[1])),
            ("POST", r"/api/expert/skills/([^/]+)/edits", lambda m, b: self.edits(m[1], b)),
            ("POST", r"/api/expert/skills/([^/]+)/approve", lambda m, b: self.approve(m[1], b)),
            ("POST", r"/api/expert/skills/([^/]+)/qna", lambda m, b: self.add_qna(m[1], b)),
            ("GET", r"/api/expert/requests", lambda m, b: self.store.requests(status="open")),
            ("GET", r"/api/expert/requests/all", lambda m, b: self.store.requests()),
            ("POST", r"/api/expert/requests/([^/]+)/answer", lambda m, b: self.answer_request(m[1], b)),
        ]

    def ingest_manual(self, sid, pdf_bytes, model, product=None):
        """설명서 PDF → 모델 확인(불일치면 거절) → 문단 저장 (external.json). 제안 생성은 별도 (LLM 필요)."""
        from .expert.manual import check_model, chunk_pages, pdf_pages
        pages = pdf_pages(pdf_bytes)
        ok, found, title = check_model(pages, model)
        if not ok:
            raise ApiError(400, f"설명서 모델 불일치: {model} 표기를 문서 앞부분에서 찾지 못함 (문서 표기: {title or '없음'})")
        ext = {"source": "manual", "model": model, "product": product, "title": title, "found": found,
               "chunks": chunk_pages(pages), "suggestions": [], "approved": []}
        self.store.write_json(sid, "knowledge/external.json", ext)
        self.qa._index = {k: v for k, v in self.qa._index.items() if k[0] != sid}
        return {"skill_id": sid, "model_ok": True, "found": found, "n_chunks": len(ext["chunks"]), "pages": len(pages)}

    def external_view(self, sid):
        ext = self.store.read_json(sid, "knowledge/external.json") or {}
        out = {k: ext.get(k) for k in ("source", "model", "product", "title", "suggestions", "approved")}
        out["n_chunks"] = len(ext.get("chunks", []))
        return out

    def approve_external(self, sid, body):
        """설명서 제안 승인: caution → 해당 Step 주의사항(초안일 때), fact/missing_step → 승인된 설명서 사실(Q&A 근거).
        충돌 경고(conflict_warning)는 force_conflict 없이는 승인하지 않는다 (현장 방식이 설명서와 다를 수 있음)."""
        done = approve_manual(self.store, sid, body.get("indices", []), force_conflict=bool(body.get("force_conflict")))
        self.qa._index = {k: v for k, v in self.qa._index.items() if k[0] != sid}
        return {"approved": done}

    def faq_drafts(self, sid):
        d = self.store.read_json(sid, "knowledge/faq_draft.json") or {"faqs": []}
        return {"skill_id": sid, "faqs": d.get("faqs", []), "glossary": self.store.read_json(sid, "knowledge/glossary.json")}

    def approve_faq(self, sid, body):
        """FAQ 초안 승인 → 전수자 QnA로 저장 (승인한 것만 Q&A 근거). body: {indices: [..]} 또는 {all: true}, 수정 시 {edits: {i: answer}}."""
        d = self.store.read_json(sid, "knowledge/faq_draft.json") or {"faqs": []}
        faqs = d.get("faqs", [])
        idx = range(len(faqs)) if body.get("all") else [int(i) for i in body.get("indices", [])]
        edits = {int(k): v for k, v in (body.get("edits") or {}).items()}
        added = []
        for i in idx:
            if not 0 <= i < len(faqs) or faqs[i].get("status") == "approved":
                continue
            ans = edits.get(i, faqs[i]["answer"])
            e = self.store.add_entry(sid, None, faqs[i]["question"], ans, body.get("expert", "expert"))
            faqs[i].update(status="approved", answer=ans, qna_id=e.get("qna_id"))
            added.append(e.get("qna_id"))
        self.store.write_json(sid, "knowledge/faq_draft.json", d)
        return {"approved": added, "n_approved_total": sum(f.get("status") == "approved" for f in faqs)}

    def example_status(self, sid):
        """HITL 예시 현황 + Step별 few-shot 승격 검토 (shadow — 판정에 켜지 않는다)."""
        if self.examples is None:
            return {"enabled": False, "reason": "예시 수집이 꺼져 있다 (서버 --collect-examples, 수행자 동의 필요)"}
        counts = self.examples.counts(sid)
        out = {"enabled": True, "skill_id": sid, "steps": {}}
        emb_dir = AI_ROOT / "models/dinov2-small"
        emb = None
        if emb_dir.is_dir() and any(c["neg"] >= 2 and c["pos"] >= 2 for c in counts.values()):
            from .fewshot import DinoEmbedder, open_rgb
            emb = getattr(self, "_dino", None) or DinoEmbedder(emb_dir)
            self._dino = emb
        from .examples import promotion_report
        for step_id, c in counts.items():
            if emb is None:
                out["steps"][step_id] = {**c, "status": "collecting"}
                continue
            P = emb.encode([open_rgb(str(p)) for p in self.examples.files(sid, step_id, "pos")]) if c["pos"] else []
            N = emb.encode([open_rgb(str(p)) for p in self.examples.files(sid, step_id, "neg")]) if c["neg"] else []
            out["steps"][step_id] = {**c, **promotion_report(P, N)}
        return out

    def clip(self, m, _h):
        """전수자 영상 구간 mp4 (Q&A '전수자 영상 보기'). 승인 Skill만, 구간 최대 20초, 결과는 캐시."""
        return self._clip_file(m[1], float(m[2]), float(m[3])).read_bytes(), "video/mp4"

    def _prebuild_clips(self):
        for s in list(self.performer.skills.values()):
            for st in s.steps:
                c = st.lesson_clip
                if c:
                    try:
                        self._clip_file(s.skill_id, c["start"], c["end"])
                    except Exception:  # noqa: BLE001 — 영상이 없는 Skill(prototype)은 건너뛴다
                        break

    def _clip_file(self, sid, t0, t1):
        from .expert import media
        s = self.performer.get_skill(sid)
        proc = json.loads(Path(AI_ROOT / s.source["procedure"]).read_text(encoding="utf-8"))
        video = AI_ROOT / ((proc.get("source") or {}).get("video") or "")
        if not video.is_file():
            raise KeyError("전수자 영상 없음")
        dur = (proc.get("source") or {}).get("video_duration_sec") or 1e9
        t0, t1 = max(0.0, t0), min(t1, dur, t0 + 20.0)
        if t1 - t0 < 0.5:
            raise ApiError(400, "구간이 너무 짧다")
        out = AI_ROOT / "server/runs/clips" / f"{sid}_{t0:.1f}_{t1:.1f}.mp4"
        if not out.is_file():
            tmp = out.with_suffix(f".{threading.get_ident()}.part.mp4")   # 미리 만들기와 요청이 겹쳐도 반쯤 쓴 파일을 보내지 않는다
            media.clip(video, t0, t1, tmp)
            tmp.replace(out)
        return out

    def upload_manual(self, m, handler):
        """POST /api/expert/skills/{id}/manual?model=SL-M2030  본문 = PDF bytes."""
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(handler.path).query)
        n = int(handler.headers.get("Content-Length") or 0)
        if n <= 0 or n > 80 * 1024 * 1024:
            raise ApiError(400, "PDF 크기 오류 (최대 80MB)")
        model = (qs.get("model") or [""])[0]
        if not model:
            raise ApiError(400, "model 파라미터 필요 (예: SL-M2030)")
        return self.ingest_manual(m[1], handler.rfile.read(n), model, (qs.get("product") or [None])[0])

    def raw_routes(self):
        return [("POST", r"/api/expert/videos", self.upload_video),
                ("POST", r"/api/expert/uploads/([^/]+)/parts/(\d+)", self.upload_part),
                ("POST", r"/api/expert/skills/([^/]+)/manual", self.upload_manual),
                ("GET", r"/api/skills/([^/]+)/clip/([0-9.]+)-([0-9.]+)\.mp4", self.clip),
                ("GET", r"/api/expert/skills/([^/]+)/steps/([^/]+)/reference\.jpg", self.draft_reference)]

    def serve(self, host="127.0.0.1", port=8800, *, access_key=None):
        return serve(self.performer, host, port, extra_routes=self.routes(), raw_routes=self.raw_routes(), access_key=access_key,
                     pages={"/expert": "expert.html", "/measure": "measure.html", "/": "learn.html", "/index.html": "learn.html", "/learn": "learn.html",
                            "/demo": "performer_demo.html"})        # 기본 = 레슨(튜토리얼, E27). 기존 연속 확인 화면은 /demo


def _upload_stats(mode, nbytes, seconds, **extra):
    """업로드 측정값 + 서버 창 한 줄. seconds: single = 본문을 받은 시간, split = 시작부터 마지막 조각까지(앱 쪽 간격 포함)."""
    mb = nbytes / 2**20
    out = {"mode": mode, "bytes": nbytes, "mb": round(mb, 1), "seconds": round(seconds, 2),
           "mb_per_s": round(mb / seconds, 2) if seconds > 0 else None, **extra}
    print(f"[{time.strftime('%H:%M:%S')}] 업로드 {mode} {mb:.1f} MB · {seconds:.1f} s · "
          f"{out['mb_per_s'] or '-'} MB/s" + (f" · 조각 {extra['parts']}개" if "parts" in extra else ""), flush=True)
    return out


def _need(body, key):
    if not body.get(key):
        raise ApiError(400, f"{key} 필요")
    return body[key]


def _valid_id(s):
    if not s or not re.fullmatch(r"[a-z0-9][a-z0-9_]{1,40}", s):
        raise ApiError(400, "skill_id는 영문 소문자·숫자·_ (2~41자)")
    return s
