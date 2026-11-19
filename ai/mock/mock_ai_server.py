"""What-Next 가짜 AI 서버 — GPU·AI 모델 없이, 진짜 AI 서버와 같은 API·같은 응답 형식으로 동작한다 (프론트·백엔드 팀 개발용).

  python ai/mock/mock_ai_server.py                      # http://127.0.0.1:8800 (백엔드 기본 AI_URL과 같음)
  python ai/mock/mock_ai_server.py --port 8800 --check pass --latency-ms 0
  python ai/mock/mock_ai_server.py --reset              # 저장된 질문·요청·새 작업을 지우고 처음 상태로

필요한 것: Python 3.11+ 와 numpy, pillow (pip install -r ai/mock/requirements.txt). GPU·torch·모델 파일은 필요 없다.

진짜 서버 코드(ai/server/whatnext)를 그대로 쓰고, 모델이 하던 일(판정·"여기" 위치·장비 인식·전수자 영상 분석)만
ai/mock/fakes.py의 시나리오로 바꾼다. 화면 데이터·통과 확정·안내·Q&A·초안 검토 규칙은 진짜와 같다.
  - Q&A는 진짜 서버의 근거 검색·전수자 전달 규칙 그대로이고, 문장 생성 모델(LLM)만 없다 → 전수자 발화 원문 인용으로 답한다.
  - 시나리오는 실행 중에도 바꿀 수 있다:  GET /mock  (지금 설정·설명)   POST /mock/config {"check": "pass"}   POST /mock/reset
"""

import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
AI = HERE.parent
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(HERE))

from whatnext.app import WhatNextApp, _valid_id, approve_manual  # noqa: E402
from whatnext.expert.review import approve_skill  # noqa: E402
from whatnext.performer_api import ApiError  # noqa: E402
from whatnext.store import Store  # noqa: E402

from fakes import FakeMatcher, FakePipeline, FakeRecognizer, FakeSelfCal, MockConfig, ScriptedCheck, _Counter  # noqa: E402
import whatnext.expert.media as _media  # noqa: E402

# 전수자 원본 영상(ai/test/inputs)은 git에 없다(AI 담당 PC에만). 승인 전 자체 검사가 원본 영상에서 프레임을 뽑는데,
# 팀원 PC에는 영상이 없어 승인이 500으로 실패했다 → 영상이 없으면 git에 있는 참고 장면 한 장으로 대신한다.
# (가짜 판정은 화면 내용과 상관없이 시나리오대로라 결과가 같다)
_PLACEHOLDER = sorted((Path(__file__).resolve().parents[1] / "server/data/store/skills/buds_auto/reference_frames").glob("*.jpg"))[0]
_frame_at_real = _media.frame_at


def _frame_at(video, t, *a, **k):
    if not Path(video).is_file():
        return _PLACEHOLDER.read_bytes()
    return _frame_at_real(video, t, *a, **k)


_media.frame_at = _frame_at

SRC = AI / "server/data/store"
APPROVED = ["buds_auto", "nespresso_auto", "printer_auto"]     # 수행자 레슨용 (승인됨)
DRAFTS = ["dyson_auto"]                                        # 전수자 '초안 검토'용 (검토 대기)
TEMPLATE = "dyson_auto"                                        # 새 영상 업로드 → 이 Skill 모양의 초안이 만들어진다
CLIPS = HERE / "clips"
STATE = HERE / ".state"                                        # 가짜 서버의 저장소 (git 제외)
HELP = {
    "check": "normal(기본: 자동 확인 4번째부터 완료) · pass(항상 완료) · never(항상 아직) · error(판정 오류)",
    "pass_after": "check=normal에서 몇 번째 자동 확인부터 완료인가 (기본 4)",
    "locate": "box(전수자 상자) · none(못 찾음)",
    "recognize": "auto(첫 Skill) · none(인식 실패) · ambiguous(후보가 비슷) · <skill_id>",
    "analysis": "normal(분석 성공) · fail(분석 실패)",
    "analysis_seconds": "전수자 영상 분석에 걸리는 시간 (기본 20초)",
    "latency_ms": "판정·위치·인식·질문 응답에 더할 지연 (기본 150). 2000이면 로딩 화면을 보기 쉽다",
    "clips": "on(Step마다 시연 영상) · off(영상 없음 → 앱 '배우기 · 사진 대체' 화면)",
}


class MockApp(WhatNextApp):
    """진짜 WhatNextApp + 가짜 모델. 업로드 저장 위치와 영상 구간(클립)만 가짜 서버용으로 바꾼다."""

    def __init__(self, store, cfg):
        self.cfg = cfg
        counter = self._counter = _Counter()
        super().__init__(store, check_service=ScriptedCheck(cfg, counter), selfcal=FakeSelfCal(cfg),
                         target_matcher=FakeMatcher(cfg), pipeline_factory=lambda: FakePipeline(cfg, store, SRC / "skills" / TEMPLATE),
                         recognizer_factory=lambda: FakeRecognizer(cfg, lambda: list(self.performer.skills.values())))

    # 승인 전 자체 검사: 진짜 코드 그대로. 가짜 판정 횟수를 매번 처음부터 세어, 몇 번째 승인이든 같은 결과가 나오게 한다
    def selftest(self, sid, apply=True):
        with self._counter.lock:
            for k in [k for k in self._counter.n if k[0] == "selftest"]:
                del self._counter.n[k]
        return super().selftest(sid, apply)

    # 질문: 진짜 서버의 Q&A 코드 그대로 + 지연 (생성 모델이 없어 바로 답하므로 'AI 답변 생성 중' 화면을 볼 수 있게)
    def ask(self, sid, body):
        self.cfg.sleep()
        return super().ask(sid, body)

    # 시연 영상 끄기 (clips=off): Step의 lesson_clip을 비운다. 다시 켜면 원래대로
    def reload_skills(self):
        out = super().reload_skills()
        self._apply_clips()
        return out

    def _apply_clips(self):
        for sk in self.performer.skills.values():
            for st in sk.steps:                         # StepInfo는 frozen dataclass → 가짜 서버에서만 직접 바꾼다
                if not hasattr(st, "_mock_clip"):
                    object.__setattr__(st, "_mock_clip", st.lesson_clip)
                object.__setattr__(st, "lesson_clip", st._mock_clip if self.cfg.clips == "on" else None)

    # 전수자 영상 업로드: 진짜 서버와 같은 검사·응답, 파일은 .state/uploads에 (분석은 가짜)
    def upload_video(self, m, handler):
        from urllib.parse import unquote
        q = dict(p.split("=", 1) for p in (handler.path.split("?", 1)[1].split("&") if "?" in handler.path else []) if "=" in p)
        q = {k: unquote(v) for k, v in q.items()}
        sid = _valid_id(q.get("skill_id"))
        n = int(handler.headers.get("Content-Length") or 0)
        if not 0 < n <= 400 * 1024 * 1024:
            raise ApiError(413, "영상이 너무 큽니다 (최대 400 MB)") if n else ApiError(400, "영상이 비어 있습니다 (본문 = 영상 bytes, Content-Type: video/mp4)")
        dst = Path(self.store.root) / "uploads" / f"{sid}_{int(time.time())}.mp4"
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(dst, "wb") as f:
            left = n
            while left:
                chunk = handler.rfile.read(min(left, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        return self.start_job(dst, sid, q.get("title"), q.get("equipment"))

    # 전수자 시연 영상 구간: 원본 영상 대신 미리 잘라 둔 클립 (ai/mock/clips). 없으면 같은 Skill에서 가장 많이 겹치는 클립
    def _clip_file(self, sid, t0, t1):
        base = self.performer.get_skill(sid).source.get("skill_file", "")
        src_id = Path(base).parent.name if base else sid
        for key in (sid, src_id, TEMPLATE if sid not in APPROVED + DRAFTS else None):
            if not key:
                continue
            exact = CLIPS / f"{key}_{t0:.1f}_{t1:.1f}.mp4"
            if exact.is_file():
                return exact
            best, ov = None, 0.0
            for p in CLIPS.glob(f"{key}_*.mp4"):
                try:
                    a, b = (float(x) for x in p.stem[len(key) + 1:].split("_"))
                except ValueError:
                    continue
                o = min(b, t1) - max(a, t0)
                if o > ov:
                    best, ov = p, o
            if best is not None:
                return best
            clips = sorted(CLIPS.glob(f"{key}_*.mp4"))
            if clips:
                return clips[0]
        raise KeyError("가짜 서버에 이 영상 구간이 없음")

    def routes(self):
        return [("GET", r"/mock", lambda m, b: {"mock": True, "config": self.cfg.as_dict(), "help": HELP,
                                                  "skills": {"approved": APPROVED, "drafts": DRAFTS}}),
                ("POST", r"/mock/config", lambda m, b: {"mock": True, "config": self._config(b)}),
                ("POST", r"/mock/reset", lambda m, b: self.reset())] + super().routes()

    def _config(self, b):
        try:
            out = self.cfg.update(b)
        except (ValueError, TypeError) as e:
            raise ApiError(400, str(e)) from None
        self._apply_clips()
        return out

    def reset(self):
        """질문·요청·새 작업·세션을 지우고 처음 상태로 (설정은 유지)."""
        with self.performer.lock if hasattr(self.performer, "lock") else threading.Lock():
            prepare_store(Path(self.store.root), reset=True)
            self.performer.sessions.clear()
            self.reload_skills()
        return {"mock": True, "reset": True, "skills": list(self.performer.skills)}


def prepare_store(root, reset=False):
    if reset and root.exists():
        for child in root.iterdir():
            shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink(missing_ok=True)
    st = Store(root)
    for sid in APPROVED + DRAFTS:
        if st.skill_dir(sid).exists():
            continue
        st.import_skill_dir(SRC / "skills" / sid)
        qna = SRC / "qna" / f"{sid}.json"
        if qna.is_file():
            (root / "qna").mkdir(parents=True, exist_ok=True)
            shutil.copy2(qna, root / "qna" / qna.name)
        approve_manual(st, sid)                         # 설명서 제안(주의·사실) 승인 — 공용 진짜 서버 store와 같게
        if sid in APPROVED:
            approve_skill(st, sid, "mock_setup", criteria_confirmed=True)
        else:
            _seed_lint(st, sid)
    return st


# 검토 대기 초안에 Figma '초안 검토 · 완료 기준 경고' 두 가지(촬영 방향 · 여러 조건)가 보이도록 완료 기준 2개를 바꿔 둔다.
# 가짜 서버 저장소(.state)에만 쓴다. 진짜 서버의 경고 규칙(validate.criteria_lint_codes)이 그대로 경고를 만든다.
DEMO_LINT = {"s02": "손잡이의 전원 스위치가 화면 오른쪽으로 밀려 있다.",           # VIEWPOINT
             "s05": "링이 드라이어 헤드 앞에 붙어 있으며 바람이 나온다."}          # MULTI


def _seed_lint(st, sid):
    proc = st.read_json(sid, "procedure.json")
    for step in (proc or {}).get("steps", []):
        if step["step_id"] in DEMO_LINT:
            step["criteria"]["complete"] = [DEMO_LINT[step["step_id"]]]
    if proc:
        st.write_json(sid, "procedure.json", proc)


def build(state_dir=STATE, reset=False, **cfg):
    store = prepare_store(Path(state_dir), reset=reset)
    app = MockApp(store, MockConfig(**cfg))
    app.reload_skills()
    return app


def main():
    ap = argparse.ArgumentParser(description="What-Next 가짜 AI 서버 (GPU 필요 없음)")
    ap.add_argument("--host", default=os.environ.get("MOCK_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("MOCK_PORT", 8800)))
    ap.add_argument("--state", default=str(STATE), help="가짜 서버 저장소 폴더 (기본 ai/mock/.state)")
    ap.add_argument("--reset", action="store_true", help="저장된 질문·요청·새 작업을 지우고 시작")
    ap.add_argument("--check", choices=MockConfig.KEYS["check"])
    ap.add_argument("--pass-after", type=int)
    ap.add_argument("--locate", choices=MockConfig.KEYS["locate"])
    ap.add_argument("--recognize")
    ap.add_argument("--analysis", choices=MockConfig.KEYS["analysis"])
    ap.add_argument("--analysis-seconds", type=float)
    ap.add_argument("--latency-ms", type=int)
    ap.add_argument("--clips", choices=MockConfig.KEYS["clips"])
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    app = build(a.state, a.reset, check=a.check, pass_after=a.pass_after, locate=a.locate, recognize=a.recognize,
                analysis=a.analysis, analysis_seconds=a.analysis_seconds, latency_ms=a.latency_ms, clips=a.clips)
    httpd = app.serve(a.host, a.port)
    print(f"가짜 AI 서버  http://{a.host}:{a.port}   (GPU 없음 · 응답 형식은 진짜 AI 서버와 같음)", flush=True)
    print(f"  Skill: 승인 {APPROVED} · 검토 대기 {DRAFTS}", flush=True)
    print(f"  설정: {json.dumps(app.cfg.as_dict(), ensure_ascii=False)}   바꾸기: POST /mock/config", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
