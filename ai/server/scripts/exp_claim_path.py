"""E27d — 레슨 화면의 실제 판정 경로를 실서버(HTTP, 실제 d1 + 자기 보정)로 측정한다.

레슨 흐름 그대로: Step 진입 → [해볼게요] 화면을 /baseline 으로 등록 → [다 했어요] 화면 1장을 /check (trigger_reason=user_claim).
화면은 E27b rows의 시각(작업 전 U / 완료 직후 / 아직 안 함 / 동작 중)을 쓰고, 시점 변형(none·shift·shift2·phone)을 적용한다.
비교: 같은 화면을 baseline 없이(기존 연속 확인처럼) 보냈을 때.

  (서버) ai/.venv/Scripts/python server/scripts/whatnext_server.py --start-models --port 8802 --store server/runs/mobile_store
  ai/.venv/Scripts/python server/scripts/exp_claim_path.py --rows server/runs/e27_pair_.../rows.json --port 8802
"""

import argparse
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_pair_verify import VIEWS  # noqa: E402
from exp_stream_walk import FPS  # noqa: E402


def call(port, method, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--port", type=int, default=8802)
    a = ap.parse_args()
    rows = json.loads(Path(a.rows).read_text(encoding="utf-8"))
    out = AI / "server/runs" / time.strftime("e27d_claim_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    frames = {sid: sorted((AI / "server/runs/e25_frames" / sid).glob("f*.jpg")) for sid in {r["skill"] for r in rows}}
    b64 = lambda jpg: "data:image/jpeg;base64," + base64.b64encode(jpg).decode()  # noqa: E731

    def frame(sid, t, view):
        fr = frames[sid]
        return VIEWS[view](fr[min(len(fr) - 1, int(t * FPS))].read_bytes())

    res = []
    for r in rows:
        if r["cap"] != "AI_ASSIST":
            continue
        for mode in ("baseline", "no_baseline"):
            v = call(a.port, "POST", "/api/sessions", {"skill_id": r["skill"]})
            sid = v["session_id"]
            while v["step"]["step_id"] != r["step"] and not v["is_last"]:
                v = call(a.port, "POST", f"/api/sessions/{sid}/next")
            if v["step"]["step_id"] != r["step"] or not v["step"]["visual_check"]["available"]:
                continue
            bl = None
            if mode == "baseline":
                bl = call(a.port, "POST", f"/api/sessions/{sid}/baseline", {"image_base64": b64(frame(r["skill"], r["t_u"], r["view"]))})
            c = call(a.port, "POST", f"/api/sessions/{sid}/check",
                     {"image_base64": b64(frame(r["skill"], r["t"], r["view"])),
                      "meta": {"step_id": r["step"], "check_mode": "E27D", "trigger_reason": "user_claim"}})
            ev = c.get("evidence") or {}
            res.append({"mode": mode, "skill": r["skill"], "step": r["step"], "view": r["view"], "label": r["label"], "t": r["t"],
                        "status": c["status"], "rule": ev.get("rule"), "p": ev.get("choice_probability"),
                        "selfcal": (ev.get("selfcal") or {}).get("rule"), "baseline_ok": (bl or {}).get("baseline"),
                        "latency_ms": c.get("latency_ms")})
    (out / "rows.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    lines = ["방식 | 시점 | 완료 직후 → 통과 | 아직 안 함 → 통과(잘못) | 동작 중 → 통과", "---|---|---|---|---"]
    for mode in ("baseline", "no_baseline"):
        for v in ("none", "shift", "shift2", "phone", "all"):
            cells = []
            for lab in ("pos", "notdone", "during"):
                xs = [x for x in res if x["mode"] == mode and x["label"] == lab and (v == "all" or x["view"] == v)]
                cells.append(f"{sum(x['status'] == 'COMPLETE' for x in xs)}/{len(xs)}")
            lines.append(f"{mode} | {v} | " + " | ".join(cells))
    by = {}
    for x in res:
        if x["mode"] == "baseline" and x["label"] == "pos" and x["status"] == "COMPLETE":
            by[x["rule"]] = by.get(x["rule"], 0) + 1
    lat = sorted(x["latency_ms"] for x in res if x["latency_ms"] is not None)
    lines += ["", f"통과 근거 (baseline, 완료 직후): {by}", f"판정 지연 p50 {lat[len(lat) // 2]:.0f} ms · p95 {lat[int(len(lat) * .95)]:.0f} ms"]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("out:", out)


if __name__ == "__main__":
    main()
