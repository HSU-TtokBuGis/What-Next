"""E30b — [다 했어요]를 더 안전하게·더 잘 잡게 (실서버 HTTP, 실제 d1 + 자기 보정 + 영역 매칭).

같은 화면(E27b rows, AI 확인 Step, 시점 4종)으로
  burst : 작업 전 등록 → [다 했어요] 뒤 0.4초 간격 3장(t, t+0.4, t+0.8)을 각각 판정 → 3장 모두 / 2장 이상 통과
  hand  : 판정 화면에서 MediaPipe 손 상자가 '여기' 상자(/locate)와 겹치면 보류 (손이 대상을 잡고 있는 중)
  crop  : d1에 작업 위치 주변(상자 2배, 최소 0.4)만 잘라 보낸 판정 (등록 없음 = d1 단독) vs 전체 화면 d1 단독

  (서버) whatnext_server.py --start-models --port 8803 --store server/runs/mobile_store
  ai/.venv/Scripts/python server/scripts/exp_claim_burst.py --rows <e27b rows.json> --port 8803
"""

import argparse
import base64
import io
import json
import sys
import time
from pathlib import Path

from PIL import Image

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_claim_path import call  # noqa: E402
from exp_pair_verify import VIEWS  # noqa: E402
from exp_stream_walk import FPS  # noqa: E402

OFFSETS = (0.0, 0.4, 0.8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--port", type=int, default=8803)
    a = ap.parse_args()
    from whatnext.mediapipe_hands import HandLandmarkActorProvider
    hands = HandLandmarkActorProvider(AI / "models/mediapipe-hand-landmarker/hand_landmarker.task")
    rows = [r for r in json.loads(Path(a.rows).read_text(encoding="utf-8")) if r["cap"] == "AI_ASSIST"]
    frames = {sid: sorted((AI / "server/runs/e25_frames" / sid).glob("f*.jpg")) for sid in {r["skill"] for r in rows}}
    out = AI / "server/runs" / time.strftime("e30b_burst_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)

    def jpg(sid, t, view):
        fr = frames[sid]
        return VIEWS[view](fr[min(len(fr) - 1, int(t * FPS))].read_bytes())
    b64 = lambda b: "data:image/jpeg;base64," + base64.b64encode(b).decode()  # noqa: E731

    def session_at(sid, step):
        v = call(a.port, "POST", "/api/sessions", {"skill_id": sid})
        while v["step"]["step_id"] != step and not v["is_last"]:
            v = call(a.port, "POST", f"/api/sessions/{v['session_id']}/next")
        return v

    res = []
    for r in rows:
        v = session_at(r["skill"], r["step"])
        if v["step"]["step_id"] != r["step"] or not v["step"]["visual_check"]["available"]:
            continue
        sid = v["session_id"]
        call(a.port, "POST", f"/api/sessions/{sid}/baseline", {"image_base64": b64(jpg(r["skill"], r["t_u"], r["view"]))})
        burst = []
        for off in OFFSETS:
            c = call(a.port, "POST", f"/api/sessions/{sid}/check",
                     {"image_base64": b64(jpg(r["skill"], r["t"] + off, r["view"])),
                      "meta": {"step_id": r["step"], "check_mode": "E30B", "trigger_reason": "user_claim"}})
            burst.append(c["status"] == "COMPLETE")
        f0 = jpg(r["skill"], r["t"], r["view"])
        loc = call(a.port, "POST", f"/api/sessions/{sid}/locate", {"image_base64": b64(f0)})
        tr = (loc.get("guidance") or {}).get("target_region")
        tbox = [tr["x"], tr["y"], tr["x"] + tr["width"], tr["y"] + tr["height"]] if tr else None
        im = Image.open(io.BytesIO(f0)).convert("RGB")
        acts, _ = hands.observe(im, ["hand"])
        W, H = im.size
        hand_on = False
        for h in acts:
            hb = [h.box[0] / W, h.box[1] / H, h.box[2] / W, h.box[3] / H]
            if tbox:
                ix = max(0, min(hb[2], tbox[2]) - max(hb[0], tbox[0])) * max(0, min(hb[3], tbox[3]) - max(hb[1], tbox[1]))
                if ix > 0.25 * (tbox[2] - tbox[0]) * (tbox[3] - tbox[1]):
                    hand_on = True
        crop_status = None
        if tbox:
            cx, cy = (tbox[0] + tbox[2]) / 2, (tbox[1] + tbox[3]) / 2
            bw, bh = max((tbox[2] - tbox[0]) * 2, 0.4), max((tbox[3] - tbox[1]) * 2, 0.4)
            x0, y0 = max(0, cx - bw / 2), max(0, cy - bh / 2)
            crop = im.crop((int(x0 * W), int(y0 * H), int(min(1, x0 + bw) * W), int(min(1, y0 + bh) * H)))
            bb = io.BytesIO()
            crop.save(bb, "JPEG", quality=90)
            v2 = session_at(r["skill"], r["step"])
            c2 = call(a.port, "POST", f"/api/sessions/{v2['session_id']}/check",
                      {"image_base64": b64(bb.getvalue()), "meta": {"step_id": r["step"], "check_mode": "E30B_CROP", "trigger_reason": "user_claim"}})
            crop_status = c2["status"]
        res.append({k: r[k] for k in ("skill", "step", "view", "label", "t")} |
                   {"burst": burst, "target": tbox is not None, "hands": len(acts), "hand_on_target": hand_on, "crop": crop_status})
    (out / "rows.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    P = {"1장 (현재)": lambda x: x["burst"][0],
         "3장 모두": lambda x: all(x["burst"]),
         "3장 중 2장": lambda x: sum(x["burst"]) >= 2,
         "1장 + 손이 대상 위면 보류": lambda x: x["burst"][0] and not x["hand_on_target"],
         "3장 중 2장 + 손 보류": lambda x: sum(x["burst"]) >= 2 and not x["hand_on_target"],
         "d1 작업 위치 잘라서 (단독)": lambda x: x["crop"] == "COMPLETE",
         "1장 OR d1 잘라서": lambda x: x["burst"][0] or x["crop"] == "COMPLETE",
         "3장 중 2장 OR d1 잘라서": lambda x: sum(x["burst"]) >= 2 or x["crop"] == "COMPLETE"}
    lines = ["정책 | 완료 직후 | 아직 안 함(잘못) | 동작 중 | phone 완료", "---|---|---|---|---"]
    for name, f in P.items():
        c = [f"{sum(map(f, [x for x in res if x['label'] == lab]))}/{sum(1 for x in res if x['label'] == lab)}" for lab in ("pos", "notdone", "during")]
        c.append(str(sum(map(f, [x for x in res if x["label"] == "pos" and x["view"] == "phone"]))))
        lines.append(f"{name} | " + " | ".join(c))
    lines.append("")
    lines.append(f"영역 찾음: {sum(x['target'] for x in res)}/{len(res)}, 손이 대상 위: "
                 + str({lab: sum(x['hand_on_target'] for x in res if x['label'] == lab) for lab in ('pos', 'notdone', 'during')}))
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("out:", out)


if __name__ == "__main__":
    main()
