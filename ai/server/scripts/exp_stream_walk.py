"""E25 — 실시간 연속 스트림 시뮬레이션: 수행자가 카메라를 켜 둔 채 Step을 차례로 진행할 때
AI가 '제때·정확히' 다음 Step으로 넘기는가.

  ai/.venv/Scripts/python server/scripts/exp_stream_walk.py [--preset d1|gpu8] [--view none|shift] [--hz 2]

- 영상을 카메라처럼 흘린다: 미리 4 fps로 뽑아 둔 프레임에서, 시계는 max(1/hz, 실제 check 지연)만큼 진행 (실시간 제약 그대로).
- 앱 정책 그대로: 연속 COMPLETE 2회(completeConfirmationCount=2) → 다음 Step.
- 자동 확인 Step이 정답 구간 끝 + grace초까지 완료를 못 잡으면 수행자가 '직접 확인'을 누른 것으로 본다 (fallback).
- 직접 확인 Step(ASSISTED_MANUAL 등)은 정답 구간 끝에 수행자가 누른다.
- --view shift: 다른 사람·다른 자리에서 든 카메라처럼 확대·이동·회전·밝기를 스트림 전체에 고정 적용 (시점 차이 근사).

측정 (Step마다): auto(자동 진행) / premature(그 Step 동작 시작 전에 넘어감 = 잘못된 진행) / early(완료 장면보다 3초+ 앞) /
delay(완료 장면 대비 검출 지연) / fallback(직접 확인으로 넘어감), check 지연 p50·p95, 실시간 여부.
한계: 전수자 영상 자체를 수행자 스트림으로 쓰므로 시점 편향이 있다 (--view shift로 일부 보정).
"""

import argparse
import io
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_multi_object import GT, match_steps  # noqa: E402

SKILLS = ["nespresso_auto", "dyson_auto", "buds_auto", "printer_auto"]
FPS = 4


def extract(video, tmp):
    from whatnext.expert.media import _bin
    tmp.mkdir(parents=True, exist_ok=True)
    subprocess.run([_bin("ffmpeg"), "-v", "error", "-i", str(video), "-vf",
                    f"fps={FPS},scale='if(gt(iw,ih),min(1024,iw),-2)':'if(gt(iw,ih),-2,min(1024,ih))'",
                    "-q:v", "3", str(tmp / "f%05d.jpg")], check=True)
    return sorted(tmp.glob("f*.jpg"))


def shift_view(jpg):
    from PIL import Image, ImageEnhance
    im = Image.open(io.BytesIO(jpg)).convert("RGB")
    w, h = im.size
    im = im.rotate(5, resample=Image.BILINEAR, expand=False)
    cw, ch = int(w * 0.82), int(h * 0.82)
    x0, y0 = int(w * 0.12), int(h * 0.04)                    # 확대 + 오른쪽 아래로 치우친 자리
    im = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.BILINEAR)
    im = ImageEnhance.Brightness(im).enhance(0.8)
    im = ImageEnhance.Color(im).enhance(0.85)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


def shift2_view(jpg):
    from PIL import Image, ImageEnhance
    im = Image.open(io.BytesIO(jpg)).convert("RGB")
    w, h = im.size
    im = im.rotate(-7, resample=Image.BILINEAR, expand=False)
    cw, ch = int(w * 0.72), int(h * 0.72)
    x0, y0 = int(w * 0.02), int(h * 0.20)                    # 더 확대 + 왼쪽 아래
    im = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.BILINEAR)
    im = ImageEnhance.Brightness(im).enhance(1.15)
    im = ImageEnhance.Contrast(im).enhance(0.85)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return b.getvalue()


def walk(app, sid, frames, gts, view, hz, grace, confirm):
    skill = app.performer.skills[sid]
    proc = json.loads((app.store.skill_dir(sid) / "procedure.json").read_text(encoding="utf-8"))
    gid = dict(zip([s["step_id"] for s in proc["steps"]], match_steps(proc["steps"], gts)))
    gby = {g["id"]: g for g in gts}
    sess = app.performer.start_session(sid)
    n = len(skill.steps)
    t, rows, lat = 0.0, [], []
    dur = len(frames) / FPS
    for i in range(n):
        v = sess.view()
        st = v["step"]
        g = gby.get(gid.get(st["step_id"]))
        obs = ((next(s for s in proc["steps"] if s["step_id"] == st["step_id"]).get("evidence") or {}).get("observation_range"))
        start, end = (g["t"] if g else (obs or [t, t + 5]))
        ctime = g["complete_t"] if g else end
        row = {"step": st["step_id"], "gt": g["id"] if g else None, "capability": st["capability"],
               "instr": st["instruction"][:30], "gt_start": start, "complete_t": ctime}
        auto = st["capability"] in ("AUTO_VERIFY", "AI_ASSIST") and st.get("check_input") == "frame"
        if auto:
            consec, statuses, first_complete = 0, [], None
            deadline = min(dur - 0.3, end + grace)
            while t <= deadline:
                jpg = frames[min(len(frames) - 1, int(t * FPS))].read_bytes()
                if view == "shift":
                    jpg = shift_view(jpg)
                elif view == "shift2":
                    jpg = shift2_view(jpg)
                t0 = time.perf_counter()
                r = sess.request_check(jpg, {"step_id": st["step_id"], "check_mode": "STREAM_SIM"})
                L = time.perf_counter() - t0
                lat.append(L * 1000)
                s = r.get("status")
                statuses.append(s)
                if s == "COMPLETE":
                    consec += 1
                    first_complete = first_complete if first_complete is not None else round(t, 1)
                else:
                    consec = 0
                t += max(1.0 / hz, L)
                if consec >= confirm:
                    break
            row.update(n_checks=len(statuses), n_complete=statuses.count("COMPLETE"), first_complete=first_complete)
            if consec >= confirm:
                row.update(advance="auto", at=round(t, 1), delay=round(t - ctime, 1),
                           premature=t < start, early=t < ctime - 3.0)
            else:
                t = max(t, end)
                row.update(advance="fallback_manual", at=round(t, 1))
                sess.manual_confirm()
        else:
            t = max(t, end)
            row.update(advance="manual", at=round(t, 1))
            if st.get("manual_allowed", True):
                sess.manual_confirm()
        rows.append(row)
        if i + 1 < n:
            sess.next()
    return rows, lat


def summarize(rows, lat):
    autos = [r for r in rows if r["advance"] == "auto"]
    checkable = [r for r in rows if r["advance"] in ("auto", "fallback_manual")]
    return {"steps": len(rows), "checkable": len(checkable), "auto": len(autos),
            "premature": sum(r.get("premature", False) for r in autos), "early": sum(r.get("early", False) for r in autos),
            "fallback": sum(r["advance"] == "fallback_manual" for r in rows),
            "delay_med": statistics.median([r["delay"] for r in autos]) if autos else None,
            "lat_p50": round(statistics.median(lat)) if lat else None,
            "lat_p95": round(sorted(lat)[int(len(lat) * 0.95) - 1]) if len(lat) > 1 else None, "n_checks": len(lat)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", default="d1", choices=["d1", "gpu8"])
    ap.add_argument("--view", default="none", choices=["none", "shift", "shift2"])
    ap.add_argument("--selfcal", action="store_true", help="E25 세션 자기 보정 판정 켜기")
    ap.add_argument("--hz", type=float, default=2.0)
    ap.add_argument("--grace", type=float, default=4.0)
    ap.add_argument("--confirm", type=int, default=2)
    ap.add_argument("--skills", default=",".join(SKILLS))
    ap.add_argument("--no-selftest", action="store_true")
    a = ap.parse_args()
    from whatnext.app import WhatNextApp
    from whatnext.gdino_detector import GroundingDinoDetector
    from whatnext.llm import OpenAICompatClient
    from whatnext.performer import build_real_check_service
    from whatnext.store import Store
    from whatnext.verifiers.router import SpecRegistry
    out = AI / "server/runs" / time.strftime(f"exp_e25_stream_{a.preset}{'_selfcal' if a.selfcal else ''}_{a.view}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    names = ["d1-2b"] + (["lfm3-vl-2b"] if a.preset == "gpu8" else [])
    procs = []
    for nm in names:
        if not OpenAICompatClient(model_server.url(nm)).health():
            procs.append(model_server.start(nm, out / f"{nm}.log"))
            model_server.wait_ready(nm, procs[-1])
    report = {"args": vars(a), "skills": {}}
    try:
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        second = None
        if a.preset == "gpu8":
            from whatnext.verifiers.second_opinion import SecondOpinionVLM
            second = SecondOpinionVLM(OpenAICompatClient(model_server.url("lfm3-vl-2b"), model="lfm3-vl-2b", timeout_s=1.5,
                                                         image_max_edge=768))
        store = Store(Path(tempfile.mkdtemp(prefix="wn_e25_")))
        sids = a.skills.split(",")
        for sid in sids:
            store.import_skill_dir(AI / "server/data/store/skills" / sid)
            sk = store.read_json(sid, "skill.json")
            sk["status"] = "draft"
            sk.get("review", {}).pop("selftest", None)
            store.write_json(sid, "skill.json", sk)
        sc = None
        if a.selfcal:
            from whatnext.fewshot import DinoEmbedder
            from whatnext.verifiers.selfcal import SelfCalibratedReference
            sc = SelfCalibratedReference(DinoEmbedder(AI / "models/dinov2-base"))
        app = WhatNextApp(store, check_service=build_real_check_service(SpecRegistry([]), detector=det, second_opinion=second),
                          selfcal=sc)
        for sid in sids:
            app.approve(sid, {"criteria_confirmed": True, "selftest": not a.no_selftest})
        print("warmup", app.warmup(), flush=True)
        cache = AI / "server/runs/e25_frames"
        for sid in sids:
            video = AI / GT[sid]["video"]
            fd = cache / sid
            frames = sorted(fd.glob("f*.jpg")) if fd.is_dir() and any(fd.glob("f*.jpg")) else extract(video, fd)
            rows, lat = walk(app, sid, frames, GT[sid]["steps"], a.view, a.hz, a.grace, a.confirm)
            sm = summarize(rows, lat)
            report["skills"][sid] = {"summary": sm, "rows": rows}
            print(f"## {sid}: {sm}", flush=True)
            for r in rows:
                print("   ", {k: r.get(k) for k in ("step", "gt", "capability", "advance", "at", "complete_t", "delay",
                                                     "premature", "early", "n_checks", "n_complete", "first_complete", "instr")},
                      flush=True)
    finally:
        for p in procs:
            p.terminate()
    tot = {k: sum(s["summary"][k] for s in report["skills"].values()) for k in ("steps", "checkable", "auto", "premature",
                                                                                  "early", "fallback", "n_checks")}
    report["total"] = tot
    print("TOTAL", tot)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
