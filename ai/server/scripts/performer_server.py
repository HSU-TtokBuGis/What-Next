"""Performer prototype 서버 (실제 verifier). 데모 UI: http://127.0.0.1:8800/

  ai/.venv/Scripts/python server/scripts/performer_server.py                # d1 llama-server는 이미 떠 있다고 가정
  ai/.venv/Scripts/python server/scripts/performer_server.py --start-d1     # d1 llama-server도 함께 띄운다
  옵션: --host 0.0.0.0 (같은 LAN의 휴대폰에서 접속) --port 8800
        --experiment-log [DIR]   check·client 이벤트를 JSONL로 기록 (기본 server/runs/performer_sessions_<시각>)
        --save-check-frames      (experiment-log와 함께) 분석한 check frame만 저장. 일반 세션에서는 저장하지 않는다
  UI: /?check_mode=manual | strict | handheld  (MANUAL_TRIGGER / STRICT_AUTO(기존 AUTO_MONITOR, auto도 같음) / HANDHELD_AUTO 실험)
      /?debug=1 (motion·scene·check 수·overlay·시도 라벨·motion 측정 버튼, motion_sample 로그)  /?calib=1 (측정 버튼만)

- Approved Skill: server/data/skills/*.json. 각 skill의 verification_spec_dir registry를 쓴다.
- d1이 없으면 s04 확인은 CHECK_ERROR로 응답한다 (서버는 계속 동작, COMPLETE fallback 없음).
"""

import argparse
import os
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from whatnext.performer import ApprovedSkill, ExperimentLog, PerformerService, build_real_check_service  # noqa: E402
from whatnext.performer_api import serve  # noqa: E402
from whatnext.verifiers.router import SpecRegistry  # noqa: E402

SKILLS = Path(os.environ["WHATNEXT_SKILLS_DIR"]) if os.environ.get("WHATNEXT_SKILLS_DIR") else AI / "server/data/skills"   # 실험용 skill 폴더 override


def load_all():
    skills, specs = {}, []
    for p in sorted(SKILLS.glob("*.json")):
        s = ApprovedSkill.load(p)
        skills[s.skill_id] = s
        specs += list(s.registry.specs.values())
    return skills, SpecRegistry(specs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8800)
    ap.add_argument("--start-d1", action="store_true")
    ap.add_argument("--experiment-log", nargs="?", const="", default=None)
    ap.add_argument("--save-check-frames", action="store_true")
    a = ap.parse_args()
    import time
    log = None
    if a.experiment_log is not None:
        d = Path(a.experiment_log) if a.experiment_log else AI / "server/runs" / time.strftime("performer_sessions_%Y%m%d_%H%M%S")
        log = ExperimentLog(d, save_frames=a.save_check_frames)
        print(f"experiment log → {log.path} (frames: {a.save_check_frames})", flush=True)
    elif a.save_check_frames:
        ap.error("--save-check-frames는 --experiment-log와 함께만 쓴다")
    d1 = None
    if a.start_d1:
        import d1_server
        d1 = d1_server.start(AI / "server/runs/performer_server_llama.log")
        print(f"d1 ready in {d1_server.wait_ready(d1):.1f}s", flush=True)
    skills, registry = load_all()
    service = PerformerService(skills, build_real_check_service(registry), experiment_log=log)
    httpd = serve(service, a.host, a.port)
    print(f"skills: {list(skills)}  →  http://{a.host}:{a.port}/", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if d1 is not None:
            d1.terminate()


if __name__ == "__main__":
    main()
