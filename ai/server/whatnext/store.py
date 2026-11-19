"""파일 기반 저장소 — backend가 붙기 전 prototype용. 같은 메서드를 DB로 구현하면 교체된다 (docs/backend_contract.md).

  <root>/skills/<skill_id>/skill.json            approved_skill/1 (+ status: draft | approved)
                           procedure.json        v2 Procedure
                           specs/*.json          verification spec (자동 생성 + 승격된 specialized)
                           reference_frames/     sNN.jpg (완료 장면), sNN_before.jpg
                           knowledge/            transcript.json, observations.json (Q&A 근거)
                           report.json           파이프라인 실행 기록 (시간, 모델, 검증 결과)
  <root>/qna/<skill_id>.json                     {"entries": [...전수자 답변 QnA...], "requests": [...전수자 질문 요청...]}
  <root>/jobs/<job_id>.json                      전수자 영상 분석 작업 상태
"""

import json
import shutil
import threading
import time
import uuid
from pathlib import Path

from .paths import AI_ROOT


def _write_text_atomic(p, text, tries=20):
    """다른 스레드·프로세스가 읽는 중에도 반쯤 쓴 파일이 보이지 않게: 임시 파일에 다 쓴 뒤 바꿔 끼운다.
    Windows는 누가 파일을 열고 있는 순간 바꿔 끼우기가 PermissionError로 실패할 수 있어 잠깐 기다렸다 다시 한다.
    (전수자 분석 job을 앱이 3초마다 확인하는데, 제자리 쓰기라 가끔 반쯤 쓴 JSON을 읽어 '400 JSON 본문이 아닙니다'가 났다)"""
    p = Path(p)
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex[:8]}.tmp")      # 동시에 쓰는 스레드끼리 임시 파일이 겹치지 않게
    tmp.write_text(text, encoding="utf-8")
    for i in range(tries):
        try:
            tmp.replace(p)
            return
        except PermissionError:
            if i == tries - 1:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.02)


def _read_json_file(p, tries=20):
    """바꿔 끼우는 순간(Windows)과 겹쳐도 다시 읽는다."""
    for i in range(tries):
        try:
            return json.loads(Path(p).read_text(encoding="utf-8"))
        except (PermissionError, json.JSONDecodeError):
            if i == tries - 1:
                raise
            time.sleep(0.02)


def _rel(p):
    p = Path(p).resolve()
    try:
        return p.relative_to(AI_ROOT.resolve()).as_posix()
    except ValueError:
        return str(p)


class Store:
    def __init__(self, root):
        self.root = Path(root)
        for d in ("skills", "qna", "jobs"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    # ---------- skills ----------
    def skill_dir(self, skill_id):
        if not skill_id or "/" in skill_id or "\\" in skill_id or skill_id.startswith("."):
            raise ValueError(f"잘못된 skill_id: {skill_id!r}")
        return self.root / "skills" / skill_id

    def skill_ids(self, status=None):
        out = []
        for p in sorted((self.root / "skills").glob("*/skill.json")):
            d = _read_json_file(p)
            if status is None or d.get("status") == status or (status == "approved" and d.get("status", "").startswith("approved")):
                out.append(p.parent.name)
        return out

    def read_json(self, skill_id, name):
        p = self.skill_dir(skill_id) / name
        return _read_json_file(p) if p.is_file() else None

    def write_json(self, skill_id, name, data):
        p = self.skill_dir(skill_id) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        _write_text_atomic(p, json.dumps(data, ensure_ascii=False, indent=1))
        return p

    def write_bytes(self, skill_id, name, data):
        p = self.skill_dir(skill_id) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def skill_path(self, skill_id):
        return self.skill_dir(skill_id) / "skill.json"

    def rel(self, p):
        return _rel(p)

    def import_skill_dir(self, src_dir, skill_id=None, overwrite=False):
        dst = self.skill_dir(skill_id or Path(src_dir).name)
        if dst.exists():
            if not overwrite:
                raise FileExistsError(dst)
            shutil.rmtree(dst)
        shutil.copytree(src_dir, dst)
        # skill.json의 procedure·specs·reference·knowledge 경로를 새 위치로 (E25: 안 바꾸면 가져온 Skill이 원래 위치의
        # 지식·설명서 승인을 계속 읽어 새 store에서 승인한 내용이 수행자·Q&A에 반영되지 않았다)
        sj = dst / "skill.json"
        if sj.is_file():
            old, new = Path(_rel(Path(src_dir))).as_posix() + "/", Path(_rel(dst)).as_posix() + "/"

            def fix(v):
                if isinstance(v, dict):
                    return {k: fix(x) for k, x in v.items()}
                if isinstance(v, list):
                    return [fix(x) for x in v]
                return new + v[len(old):] if isinstance(v, str) and v.startswith(old) else v
            if old != new:
                d = json.loads(sj.read_text(encoding="utf-8"))
                sj.write_text(json.dumps(fix(d), ensure_ascii=False, indent=1), encoding="utf-8")
        return dst

    # ---------- QnA / 전수자 요청 ----------
    def _qna_path(self, skill_id):
        self.skill_dir(skill_id)   # id 검증
        return self.root / "qna" / f"{skill_id}.json"

    def qna(self, skill_id):
        p = self._qna_path(skill_id)
        return _read_json_file(p) if p.is_file() else {"entries": [], "requests": []}

    def _save_qna(self, skill_id, d):
        p = self._qna_path(skill_id)
        _write_text_atomic(p, json.dumps(d, ensure_ascii=False, indent=1))

    def add_request(self, skill_id, step_id, question, *, session_id=None, context=None):
        with self._lock:
            d = self.qna(skill_id)
            req = {"request_id": "q-" + uuid.uuid4().hex[:10], "skill_id": skill_id, "step_id": step_id,
                   "question": question.strip(), "status": "open", "created_at": time.time(), "session_ids": [session_id] if session_id else [],
                   "context": context or {}, "answer": None, "answered_at": None, "answered_by": None, "asked_count": 1}
            d["requests"].append(req)
            self._save_qna(skill_id, d)
            return req

    def bump_request(self, skill_id, request_id, session_id=None):
        with self._lock:
            d = self.qna(skill_id)
            r = next(r for r in d["requests"] if r["request_id"] == request_id)
            r["asked_count"] = r.get("asked_count", 1) + 1
            if session_id and session_id not in r["session_ids"]:
                r["session_ids"].append(session_id)
            self._save_qna(skill_id, d)
            return r

    def answer_request(self, skill_id, request_id, answer, *, answered_by="expert", step_id=None):
        """전수자 답변 → 요청 닫기 + QnA entry 추가 (다음 질문부터 근거로 쓰인다)."""
        if not answer or not answer.strip():
            raise ValueError("답변이 비어 있다")
        with self._lock:
            d = self.qna(skill_id)
            r = next((r for r in d["requests"] if r["request_id"] == request_id), None)
            if r is None:
                raise KeyError(f"요청 없음: {request_id}")
            r.update(status="answered", answer=answer.strip(), answered_at=time.time(), answered_by=answered_by)
            entry = {"qna_id": "a-" + uuid.uuid4().hex[:10], "step_id": step_id or r["step_id"], "question": r["question"],
                     "answer": answer.strip(), "answered_by": answered_by, "from_request": request_id, "created_at": time.time()}
            d["entries"].append(entry)
            self._save_qna(skill_id, d)
            return r, entry

    def add_entry(self, skill_id, step_id, question, answer, answered_by="expert"):
        with self._lock:
            d = self.qna(skill_id)
            e = {"qna_id": "a-" + uuid.uuid4().hex[:10], "step_id": step_id, "question": question, "answer": answer,
                 "answered_by": answered_by, "from_request": None, "created_at": time.time()}
            d["entries"].append(e)
            self._save_qna(skill_id, d)
            return e

    def requests(self, skill_id=None, status=None):
        ids = [skill_id] if skill_id else [p.stem for p in (self.root / "qna").glob("*.json")]
        out = []
        for sid in ids:
            out += [r for r in self.qna(sid)["requests"] if status is None or r["status"] == status]
        return sorted(out, key=lambda r: r["created_at"])

    # ---------- jobs ----------
    def new_job(self, kind, payload):
        job = {"job_id": "j-" + uuid.uuid4().hex[:10], "kind": kind, "status": "queued", "created_at": time.time(),
               "updated_at": time.time(), "progress": [], "payload": payload, "result": None, "error": None}
        self.save_job(job)
        return job

    def save_job(self, job):
        job["updated_at"] = time.time()
        p = self.root / "jobs" / f"{job['job_id']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)        # 분석 중에 저장소를 초기화(가짜 서버 reset)해도 작업 스레드가 죽지 않게
        _write_text_atomic(p, json.dumps(job, ensure_ascii=False, indent=1))

    def job(self, job_id):
        p = self.root / "jobs" / f"{job_id}.json"
        if not p.is_file() or "/" in job_id or "\\" in job_id:
            raise KeyError(f"job 없음: {job_id}")
        return _read_json_file(p)
