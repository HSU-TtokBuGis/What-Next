"""전수자 영상 → Skill 초안 (CLI). 서버 없이 한 번 돌려 결과를 Store에 만든다.

  ai/.venv/Scripts/python server/scripts/expert_pipeline.py --video test/inputs/test1_nespressoMachine.mp4 \
      --skill-id nespresso_auto --title "네스프레소 캡슐 커피 추출" --observer local --structurer llm

  --observer   local  : Whisper + 로컬 Qwen3-VL-8B keyframe 관찰 (기본, 키 불필요, 수 분)
               gemini : Gemini 영상+오디오 (GEMINI_API_KEY 필요)
               replay : --replay 파일 (예: v1 Gemini 관찰 기록) 재사용
  --structurer llm (관찰 모델과 같은 서버/Gemini) | rule (LLM 없음)
  --store      기본 server/data/store
"""

import argparse
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from whatnext.expert.observe import GeminiObserver, LocalVLMObserver, ReplayObserver  # noqa: E402
from whatnext.expert.pipeline import ExpertPipeline  # noqa: E402
from whatnext.expert.references import mediapipe_hand_counter  # noqa: E402
from whatnext.expert.structure import AnchoredStructurer, LLMStructurer, RuleStructurer  # noqa: E402
from whatnext.expert.stt import FasterWhisperSTT, Transcript  # noqa: E402
from whatnext.llm import GeminiClient, OpenAICompatClient  # noqa: E402
from whatnext.store import Store  # noqa: E402


def build(a, store):
    srv, client = None, None
    if a.vlm == "gemini" or a.observer == "gemini" or (a.structurer == "llm" and a.llm == "gemini"):
        client = GeminiClient(a.gemini_model, min_interval_s=4.5, retries=6, timeout_s=300)   # 무료 등급: 요청 간격 + backoff
    elif a.observer == "local" or a.structurer in ("llm", "anchored"):
        import model_server
        url = model_server.url("qwen3-vl-8b")
        client = OpenAICompatClient(url, model="qwen3-vl-8b", timeout_s=300, image_max_edge=640)
        if model_server.is_remote("qwen3-vl-8b"):
            if not client.health():
                raise RuntimeError(f"원격 GPU 서버의 qwen3-vl-8b에 연결할 수 없어요 ({url}). GPU 서버가 켜져 있는지, 주소·키를 확인해 주세요")
        elif not client.health():
            srv = model_server.start("qwen3-vl-8b", AI / "server/runs/expert_qwen8b_server.log")
            try:
                print(f"qwen3-vl-8b ready {model_server.wait_ready('qwen3-vl-8b', srv):.1f}s", flush=True)
            except Exception:
                srv.terminate()                  # 못 올라온 8B가 GPU를 잡은 채 남지 않게 (2026-11-18: 실패 뒤 실시간 모델과 겹쳐 떠 있었다)
                srv.wait(timeout=30)
                raise
    if a.observer == "local":
        cache = AI / "server/runs/obs_cache" / f"{a.skill_id}.json"
        obs_factory = lambda video: LocalVLMObserver(client, video, cache_path=cache)  # noqa: E731
    elif a.observer == "gemini":
        obs_factory = lambda video: GeminiObserver(client)  # noqa: E731
    else:
        obs_factory = lambda video: ReplayObserver(a.replay)  # noqa: E731
    structurer = {"anchored": AnchoredStructurer, "llm": LLMStructurer}.get(a.structurer, lambda c: RuleStructurer())(client)
    det = None
    if not a.no_detector:
        from whatnext.gdino_detector import GroundingDinoDetector
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny")
    hands = mediapipe_hand_counter(AI / "models/mediapipe-hand-landmarker/hand_landmarker.task")
    stt = FasterWhisperSTT(a.whisper, device="cpu")
    # Stage D2(완료 장면으로 기준 정제)는 기본 끔: E9에서 기준이 길어지며 판정 coverage가 21/48 → 1/48로 붕괴 (FC는 둘 다 0)
    refiner = client if (client is not None and getattr(a, "refine", False)) else None
    return ExpertPipeline(store, stt=stt, observer_factory=obs_factory, structurer=structurer, detector=det,
                          hand_counter=hands, refiner_client=refiner), srv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--skill-id", required=True)
    ap.add_argument("--title")
    ap.add_argument("--equipment")
    ap.add_argument("--observer", choices=("local", "gemini", "replay"), default="local")
    ap.add_argument("--replay")
    ap.add_argument("--structurer", choices=("anchored", "llm", "rule"), default="anchored")
    ap.add_argument("--llm", choices=("local", "gemini"), default="local")
    ap.add_argument("--gemini-model", default="gemini-3.5-flash-lite")
    ap.add_argument("--vlm", choices=("qwen8b", "gemini"), default="qwen8b",
                    help="keyframe 관찰·구조화 모델 (같은 발화 단위·keyframe으로 모델만 바꿔 비교, E16)")
    ap.add_argument("--whisper", default="medium")
    ap.add_argument("--transcript", help="이미 만든 STT json 재사용")
    ap.add_argument("--store", default=str(AI / "server/data/store"))
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--no-detector", action="store_true")
    ap.add_argument("--refine", action="store_true", help="Stage D2: 완료 장면으로 기준 정제 (실험용, 기본 끔 — E9)")
    a = ap.parse_args()
    store = Store(a.store)
    if store.skill_path(a.skill_id).exists():
        if not a.overwrite:
            sys.exit(f"이미 있음: {a.skill_id} (--overwrite)")
        import shutil
        shutil.rmtree(store.skill_dir(a.skill_id))
    pipe, srv = build(a, store)
    try:
        t0 = time.time()
        rep = pipe.run(AI / a.video, a.skill_id, title_hint=a.title, equipment_hint=a.equipment,
                       transcript=Transcript.load(a.transcript) if a.transcript else None,
                       progress=lambda st, msg: print(f"[{time.time() - t0:6.1f}s] {st}: {msg}", flush=True))
    finally:
        if srv is not None:
            srv.terminate()
    print(json.dumps({k: rep.get(k) for k in ("timings", "models", "total_sec", "capabilities", "structure_problems",
                                              "temporal_calibration", "observation_errors", "structure_fallback")},
                     ensure_ascii=False, indent=1))
    print("validation:", json.dumps(rep["validation"], ensure_ascii=False, indent=1))
    print("→", store.skill_dir(a.skill_id))


if __name__ == "__main__":
    main()
