"""E25b — 스트림 프레임별 판정 신호 기록 (오프라인 정책 비교용).

  ai/.venv/Scripts/python server/scripts/exp_stream_log.py

자동 확인 Step마다 [이전 Step 정답 끝(없으면 시작−6초), 정답 끝 + 4초] 구간을 2 fps로, 시점 3가지(none·shift·shift2)에서
- d1 criteria_choice 확률 (앱 경로 그대로 request_check)
- DINOv2-base 전체 화면 임베딩
을 기록하고, Step 참고 장면(전수자 완료·시작 전 이미지) 임베딩도 저장한다. → runs/e25_log/{log.json, emb.npy}
"""

import io
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_multi_object import GT, match_steps  # noqa: E402
from exp_stream_walk import FPS, SKILLS, extract, shift2_view, shift_view  # noqa: E402

HZ = 2.0


VIEWS = {"none": lambda b: b, "shift": shift_view, "shift2": shift2_view}


def main():
    from PIL import Image
    from whatnext.app import WhatNextApp
    from whatnext.fewshot import DinoEmbedder
    from whatnext.gdino_detector import GroundingDinoDetector
    from whatnext.llm import OpenAICompatClient
    from whatnext.performer import build_real_check_service
    from whatnext.store import Store
    from whatnext.verifiers.router import SpecRegistry
    out = AI / "server/runs/e25_log"
    out.mkdir(parents=True, exist_ok=True)
    procs = []
    if not OpenAICompatClient(model_server.url("d1-2b")).health():
        procs.append(model_server.start("d1-2b", out / "d1.log"))
        model_server.wait_ready("d1-2b", procs[-1])
    recs, embs, refs = [], [], {}
    try:
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        dino = DinoEmbedder(AI / "models/dinov2-base")
        store = Store(Path(tempfile.mkdtemp(prefix="wn_e25b_")))
        for sid in SKILLS:
            store.import_skill_dir(AI / "server/data/store/skills" / sid)
            sk = store.read_json(sid, "skill.json")
            sk["status"] = "draft"
            store.write_json(sid, "skill.json", sk)
        app = WhatNextApp(store, check_service=build_real_check_service(SpecRegistry([]), detector=det))
        for sid in SKILLS:
            app.approve(sid, {"criteria_confirmed": True, "selftest": False})
        app.warmup()

        def emb(jpg):
            im = Image.open(io.BytesIO(jpg)).convert("RGB")
            im.thumbnail((896, 896))
            embs.append(dino.encode([im])[0])
            return len(embs) - 1

        for sid in SKILLS:
            fd = AI / "server/runs/e25_frames" / sid
            frames = sorted(fd.glob("f*.jpg")) if fd.is_dir() and any(fd.glob("f*.jpg")) else extract(AI / GT[sid]["video"], fd)
            dur = len(frames) / FPS
            proc = json.loads((store.skill_dir(sid) / "procedure.json").read_text(encoding="utf-8"))
            gts = GT[sid]["steps"]
            gid = match_steps(proc["steps"], gts)
            gby = {g["id"]: g for g in gts}
            skill = app.performer.skills[sid]
            rdir = store.skill_dir(sid) / "reference_frames"
            prev_end = None
            for i, st in enumerate(skill.steps):
                g = gby.get(gid[i])
                if g is None:
                    continue
                start, end = g["t"]
                if st.capability in ("AUTO_VERIFY", "AI_ASSIST") and st.check_input == "frame":
                    key = f"{sid}/{st.step_id}"
                    refs[key] = {r: emb((rdir / f"{st.step_id}{suf}.jpg").read_bytes())
                                 for r, suf in (("complete", ""), ("before", "_before")) if (rdir / f"{st.step_id}{suf}.jpg").is_file()}
                    w0 = max(0.0, prev_end if prev_end is not None else start - 6.0)
                    w0 = min(w0, start)
                    w1 = min(dur - 0.3, end + 4.0)
                    sess = app.performer.start_session(sid)
                    for _ in range(i):
                        sess.next()
                    for view, fn in VIEWS.items():
                        t = w0
                        while t <= w1:
                            jpg = fn(frames[min(len(frames) - 1, int(t * FPS))].read_bytes())
                            r = sess.request_check(jpg)
                            ev = r.get("evidence") or {}
                            dec = ev.get("decision") or {}
                            recs.append({"sid": sid, "step": st.step_id, "gt": g["id"], "view": view, "t": round(t, 2),
                                         "w0": w0, "start": start, "end": end, "complete_t": g["complete_t"],
                                         "status": r.get("status"), "probs": dec.get("probabilities"), "choice": ev.get("choice"),
                                         "p_choice": ev.get("choice_probability"), "emb": emb(jpg)})
                            t += 1.0 / HZ
                    print(sid, st.step_id, "logged", flush=True)
                prev_end = end
    finally:
        for p in procs:
            p.terminate()
    np.save(out / "emb.npy", np.stack(embs))
    (out / "log.json").write_text(json.dumps({"recs": recs, "refs": refs}, ensure_ascii=False), encoding="utf-8")
    print("→", out, len(recs))


if __name__ == "__main__":
    main()
