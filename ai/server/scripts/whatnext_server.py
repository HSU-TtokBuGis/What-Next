"""What-Next AI 통합 서버 — 전수자(영상 업로드·검토·승인·질문 답변) + 수행자(인식·Step 안내·상태 확인·질문).

  ai/.venv/Scripts/python server/scripts/whatnext_server.py --start-models
      수행자 화면: http://127.0.0.1:8800/        전수자 화면: http://127.0.0.1:8800/expert
  옵션
    --host 0.0.0.0           같은 LAN 휴대폰 (iPhone 카메라는 HTTPS 필요 → Cloudflare Quick Tunnel 등)
    --start-models           d1-2B(상태 확인) + Qwen3.5-2B(Q&A) llama-server를 함께 띄운다 (RTX 3050 8GB에 동시 적재 가능)
    --qa-llm local|gemini|none   Q&A 답변 모델 (none = 추출형 답변만, LLM 없음)
    --expert-observer local|gemini|replay  전수자 분석 관찰 모델 (local = Qwen3-VL-8B: 분석하는 동안 d1/Qwen2B를 내린다)
    --experiment-log [DIR]   check·client 이벤트 JSONL
- 승인된 Skill: server/data/store/skills/*(status=approved) + server/data/skills/*.json(prototype, 수동 승격 spec 포함)
"""

import os
import argparse
import sys
import threading
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.llm import GeminiClient, OpenAICompatClient  # noqa: E402
from whatnext.performer import ExperimentLog, build_real_check_service  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.verifiers.router import SpecRegistry  # noqa: E402

# 예전 방식 레슨(nespresso_coffee). 앱 목록에 싣지 않는다. 실험할 때만 --legacy-skills로 켠다
LEGACY = sorted((AI / "server/data/skills").glob("*.json"))


def realtime_models(a):
    """수행자 실시간 모델 목록 (8 GB: d1 2.4 + LFM3 2.5 + Qwen2B 2 + GDINO 1 → LFM3를 쓰면 Q&A는 Gemini/없음)."""
    names = ["d1-2b"]
    if getattr(a, "second_opinion", "none") == "lfm3":
        names.append("lfm3-vl-2b")
    if a.qa_llm == "local":
        names.append("qwen3.5-2b")
    if a.qa_llm == "lfm3" and "lfm3-vl-2b" not in names:
        names.append("lfm3-vl-2b")
    return names


class GPUModels:
    """8 GB GPU에서 실시간 모델(d1+Qwen2B)과 offline 모델(Qwen3-VL-8B)을 번갈아 띄운다."""

    def __init__(self, start):
        self.start, self.procs, self.lock = start, {}, threading.Lock()
        if start:
            model_server.kill_orphans()          # 이전 서버가 강제로 꺼지며 남긴 llama-server (GPU 메모리를 잡고 있다)

    def up(self, *names):
        names = [n for n in names if not model_server.is_remote(n)]          # 원격 GPU 서버 모델은 여기서 띄우지 않는다
        if not self.start:
            return
        for n in names:
            if n not in self.procs or self.procs[n].poll() is not None:
                self.procs[n] = model_server.start(n, AI / f"server/runs/server_{n}.log")
        for n in names:
            print(f"{n} ready {model_server.wait_ready(n, self.procs[n]):.1f}s", flush=True)

    def down(self, *names):
        names = [n for n in names if not model_server.is_remote(n)]
        for n in names:
            p = self.procs.pop(n, None)
            if p is not None:
                p.terminate()
                p.wait(timeout=30)

    def stop_all(self):
        self.down(*list(self.procs))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8800)
    ap.add_argument("--start-models", action="store_true")
    ap.add_argument("--collect-examples", action="store_true",
                    help="수행자 확인 장면을 Step 예시로 저장 (HITL 플라이휠, 동의 받은 현장에서만)")
    ap.add_argument("--qa-llm", choices=("local", "lfm3", "gemini", "none"), default="local",
                    help="Q&A 답 작성: local=Qwen3.5-2B, lfm3=LFM3-VL-2B (E17: 정답 18/37·오답 0 — 두 번째 판정 의견과 같은 서버 공유)")
    ap.add_argument("--qa-glossary", action="store_true", help="전수자 용어 사전으로 질문 확장 (E19: 효과 불확실, 기본 끔)")
    ap.add_argument("--selfcal", default="on", choices=["on", "off"],
                    help="E25 세션 자기 보정 참고 장면 판정 (DINOv2-base, d1과 OR). 스트림 자동 진행 3/20 → 10/20, 잘못 진행 0")
    ap.add_argument("--target-match", default="on", choices=["on", "off"],
                    help="E26 화면 영역 표시: 전수자가 확인한 완료 장면 영역을 SIFT→DINOv2로 수행자 화면에 (정밀도 0.93)")
    ap.add_argument("--qa-manual-reference", action="store_true",
                    help="승인 안 된 설명서 문단을 수행자 '참고'로 표시 (E23: 정답 약 1/3 → 기본 끔. 승인된 설명서 사실은 항상 사용)")
    ap.add_argument("--preset", choices=("none", "gpu8"), default="none",
                    help="gpu8 = 8 GB GPU 권장 구성: d1 + LFM3 (두 모델 합의 판정 + LFM3 Q&A), 전수자 분석은 Qwen3-VL-8B 교체")
    ap.add_argument("--expert-observer", choices=("local", "gemini", "replay"), default="local")
    ap.add_argument("--second-opinion", choices=("none", "lfm3"), default="none",
                    help="범용 판정 두 모델 합의 (d1 + LFM3-VL-2B, E15). 8 GB GPU에서는 --qa-llm gemini|none과 함께 쓴다")
    ap.add_argument("--expert-vlm", choices=("qwen8b", "gemini"), default="qwen8b",
                    help="전수자 keyframe 관찰·구조화 모델. gemini면 GPU 교체가 없어 분석 중에도 수행자 판정이 계속된다 (E16)")
    ap.add_argument("--gemini-model", default="gemini-3.5-flash-lite", help="무료 등급에서 응답이 안정적인 모델 (E15: 3.8-flash 503 과부하)")
    ap.add_argument("--store", default=str(AI / "server/data/store"))
    ap.add_argument("--experiment-log", nargs="?", const="", default=None)
    ap.add_argument("--save-frames", action="store_true",
                    help="--experiment-log에 판정한 화면(jpg)도 저장 (테스트 참가자 동의 필요). 실기기 결과를 다시 돌려 볼 수 있다")
    ap.add_argument("--access-key", default=os.environ.get("WHATNEXT_ACCESS_KEY") or None,
                    help="팀 공용 AI 서버 접속 키 (환경 변수 WHATNEXT_ACCESS_KEY). 설정하면 X-Access-Key 헤더가 맞는 요청만 받는다")
    ap.add_argument("--remote-gpu", default=os.environ.get("WHATNEXT_REMOTE_GPU") or None,
                    help="원격 GPU 서버(model_gateway.py) 주소. 예: https://xxxx.trycloudflare.com (환경 변수 WHATNEXT_REMOTE_GPU)")
    ap.add_argument("--remote-key", default=os.environ.get("WHATNEXT_REMOTE_KEY") or None,
                    help="원격 GPU 서버 키 (환경 변수 WHATNEXT_REMOTE_KEY)")
    ap.add_argument("--remote-models", default="analysis",
                    help="원격으로 돌릴 모델: analysis(전수자 분석 Qwen3-VL-8B만, 권장) · all(모든 llama 모델) · 이름,이름")
    ap.add_argument("--https", action="store_true",
                    help="자체 서명 인증서로 HTTPS (같은 Wi-Fi 휴대폰 카메라용, 인증서는 runs/certs에 자동 생성)")
    ap.add_argument("--legacy-skills", action="store_true",
                    help="예전 방식 레슨(server/data/skills, nespresso_coffee)도 싣는다. 실험용, 기본 끔")
    a = ap.parse_args()
    if a.remote_gpu:
        from whatnext import remote
        names = (remote.ANALYSIS_MODELS if a.remote_models == "analysis" else tuple(model_server.MODELS) if a.remote_models == "all"
                 else tuple(x.strip() for x in a.remote_models.split(",") if x.strip()))
        unknown = [n for n in names if n not in model_server.MODELS]
        if unknown:
            sys.exit(f"모르는 모델 이름: {unknown} (가능: {', '.join(model_server.MODELS)})")
        remote.configure(a.remote_gpu, a.remote_key, names)
        print(remote.describe(), flush=True)
    gpu = GPUModels(a.start_models)
    if a.preset == "gpu8":
        a.second_opinion, a.qa_llm = "lfm3", "lfm3"
    gpu.up(*realtime_models(a))
    qa_llm = None
    if a.qa_llm == "local":
        qa_llm = OpenAICompatClient(model_server.url("qwen3.5-2b"), model="qwen3.5-2b", timeout_s=8)
    elif a.qa_llm == "lfm3":
        qa_llm = OpenAICompatClient(model_server.url("lfm3-vl-2b"), model="lfm3-vl-2b", timeout_s=8)
    elif a.qa_llm == "gemini":
        qa_llm = GeminiClient(a.gemini_model, timeout_s=15, retries=1)
    from whatnext.gdino_detector import GroundingDinoDetector
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
    second = None
    if a.second_opinion == "lfm3":
        from whatnext.verifiers.second_opinion import SecondOpinionVLM
        second = SecondOpinionVLM(OpenAICompatClient(model_server.url("lfm3-vl-2b"), model="lfm3-vl-2b", timeout_s=1.5, image_max_edge=768))
    check = build_real_check_service(SpecRegistry([]), d1_url=model_server.url("d1-2b"), detector=det, second_opinion=second)

    def pipeline_factory():
        return _Swap(gpu, a, lambda: store)

    def recognizer_factory():
        from whatnext.recognition import SkillRecognizer
        emb = None
        if (AI / "models/dinov2-small").is_dir():      # E20: 다각도 등록 + DINOv2 → iPhone 104/104, 오인식 13 → 8
            from whatnext.fewshot import DinoEmbedder
            emb = DinoEmbedder(AI / "models/dinov2-small")
        return SkillRecognizer(det, embedder=emb, w_dino=1.0 if emb else 0.0)

    selfcal, matcher, dino = None, None, None
    if (AI / "models/dinov2-base").is_dir():
        from whatnext.fewshot import DinoEmbedder
        dino = DinoEmbedder(AI / "models/dinov2-base")          # 자기 보정·영역 매칭이 같은 모델을 함께 쓴다
    if a.selfcal == "on" and dino is not None:
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        selfcal = SelfCalibratedReference(dino)
    if a.target_match == "on":
        from whatnext.target_match import ReferenceRegionMatcher
        obj_stage = None
        if dino is not None:                     # E31: 다른 장소·배경에서도 물체 단위로 "여기"를 찾는다 (GDINO + DINOv2)
            from whatnext.target_match import ObjectStage
            obj_stage = ObjectStage(det, dino)
        matcher = ReferenceRegionMatcher(dino.model if dino is not None else None, object_stage=obj_stage)
    store = Store(a.store)
    log = None
    if a.experiment_log is not None:
        log = ExperimentLog(Path(a.experiment_log) if a.experiment_log else AI / "server/runs" / time.strftime("sessions_%Y%m%d_%H%M%S"),
                            save_frames=a.save_frames)
    from whatnext.d1_verifier import D1ServerClient
    from whatnext.qa import D1Answerability
    app = WhatNextApp(store, check_service=check, qa_llm=qa_llm, qa_verifier=D1Answerability(D1ServerClient(model_server.url("d1-2b"), timeout_s=2.0)),
                      detector=det, pipeline_factory=pipeline_factory,
                      legacy_skill_files=LEGACY if a.legacy_skills else (), experiment_log=log, recognizer_factory=recognizer_factory,
                      collect_examples=a.collect_examples, qa_glossary=a.qa_glossary,
                      qa_manual_reference=a.qa_manual_reference, selfcal=selfcal, target_matcher=matcher)
    print("warmup:", app.warmup(), flush=True)
    httpd = app.serve(a.host, a.port, access_key=a.access_key)
    if a.access_key:
        print("접속 키 사용: 요청마다 헤더 X-Access-Key가 필요합니다", flush=True)
    scheme = "http"
    if a.https:
        from mobile_https import wrap_https
        wrap_https(httpd, AI / "server/runs/certs")
        scheme = "https"
    print(f"skills: {list(app.performer.skills)}  →  수행자 {scheme}://{a.host}:{a.port}/   전수자 {scheme}://{a.host}:{a.port}/expert", flush=True)
    if a.host == "0.0.0.0":
        from mobile_https import lan_ips
        for ip in lan_ips():
            print(f"  휴대폰(같은 네트워크): {scheme}://{ip}:{a.port}/   (기존 화면: {scheme}://{ip}:{a.port}/demo)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        gpu.stop_all()


class _Swap:
    """전수자 분석이 도는 동안 실시간 모델(d1, Qwen2B)을 내리고 Qwen3-VL-8B를 올렸다가, 끝나면 되돌린다 (8 GB GPU).
    분석은 한 번에 하나씩 한다: 둘이 동시에 돌면 같은 포트에 8B를 두 번 띄우거나, 먼저 끝난 쪽이 8B를 끄고 실시간 모델을
    올려 다른 분석이 깨진다. 뒤에 온 영상은 '앞 분석을 기다리는 중'으로 줄을 선다."""

    _lock = threading.Lock()
    _waiting = 0

    def __init__(self, gpu, a, store_fn):
        self.gpu, self.a, self.store_fn = gpu, a, store_fn

    def run(self, *args, **kw):
        progress = kw.get("progress") or (lambda *_: None)
        if not _Swap._lock.acquire(blocking=False):
            _Swap._waiting += 1
            progress("queued", f"앞 영상 분석이 끝나길 기다리는 중 (대기 {_Swap._waiting}개)")
            _Swap._lock.acquire()
            _Swap._waiting -= 1
        try:
            return self._run(*args, **kw)
        finally:
            _Swap._lock.release()

    def _run(self, *args, **kw):
        import argparse as _a

        import expert_pipeline
        local = (self.a.expert_observer == "local" and self.a.expert_vlm == "qwen8b"   # Qwen3-VL-8B만 GPU 교체
                 and not model_server.is_remote("qwen3-vl-8b"))                        # 원격 GPU로 분석하면 교체 없음 → 판정 계속
        if local:
            self.gpu.down(*realtime_models(self.a))
        srv = None
        try:
            ns = _a.Namespace(observer=self.a.expert_observer, replay=None, structurer="anchored",
                              llm="gemini" if self.a.expert_observer == "gemini" else "local", vlm=self.a.expert_vlm,
                              gemini_model=self.a.gemini_model, whisper="medium", no_detector=False, refine=False,
                              skill_id=kw.get("skill_id") or (args[1] if len(args) > 1 else "skill"))
            pipe, srv = expert_pipeline.build(ns, self.store_fn())
            return pipe.run(*args, **kw)
        finally:
            if srv is not None:
                srv.terminate()
                srv.wait(timeout=30)
            if local:
                self.gpu.up(*realtime_models(self.a))


if __name__ == "__main__":
    main()
