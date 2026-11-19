"""E28 — [다 했어요] 판정을 더 정확하게: 판정 모델·입력 방식·손 가림 비교 (레슨 모드).

같은 화면 = E27b rows 중 AI_ASSIST Step (완료 직후 / 아직 안 함 / 동작 중 × 시점 none·shift·shift2·phone).
  - single : 지금 화면 1장 + 지시·완료 기준 → complete / not_complete / unsure + confidence (second_opinion.PROMPT)
  - pair   : [작업 전(수행자가 [해볼게요] 때 비춘 화면), 지금] 2장 → '지시한 변화가 일어나 완료 기준이 충족됐나' (작업 검증 특허의 전/후 비교)
  모델: LFM3-VL-2B (0.4 s, 2.5 GB), Qwen3-VL-8B (≈6 GB, 단독)
  손: MediaPipe Hand Landmarker — 손 개수, 손 상자가 화면 가운데 영역/작업 위치와 겹치는가
d1·자기 보정 결과는 E27c·E27d rows를 (skill, step, view, label, t)로 붙여 조합 정책을 표로 비교한다.

  ai/.venv/Scripts/python server/scripts/exp_judges.py --rows <e27b rows.json> --d1 <e27c rows.json> --claim <e27d rows.json>
"""

import argparse
import io
import json
import sys
import time
from pathlib import Path

from PIL import Image

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_pair_verify import VIEWS  # noqa: E402
from exp_stream_walk import FPS  # noqa: E402

PAIR_SCHEMA = {"type": "object", "properties": {"changed": {"type": "boolean"},
                                                "state": {"type": "string", "enum": ["complete", "not_complete", "unsure"]},
                                                "confidence": {"type": "number"}}, "required": ["changed", "state", "confidence"]}
PAIR_PROMPT = """작업 지시: {instruction}
완료 기준: {criteria}

사진 2장은 같은 수행자의 휴대폰 카메라 화면이다. 첫 번째 = 작업 시작 전, 두 번째 = 지금.
1) changed: 두 사진 사이에 지시한 대상의 상태가 실제로 바뀌었는가 (카메라 위치·밝기 차이는 무시).
2) state: 지금(두 번째) 사진에서 완료 기준이 분명히 충족됐으면 complete, 아직 작업 전이거나 진행 중·손이 가려 확인할 수 없으면 not_complete, 판단 불가면 unsure.
confidence는 state의 확신(0~1). JSON만: {{"changed": true, "state": "...", "confidence": 0.0}}"""


def key(r):
    return (r["skill"], r["step"], r["view"], r["label"], round(float(r["t"]), 2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--d1", required=True)
    ap.add_argument("--claim", required=True)
    ap.add_argument("--models", default="lfm3-vl-2b,qwen3-vl-8b")
    a = ap.parse_args()
    from whatnext.llm import OpenAICompatClient, complete_json
    from whatnext.verifiers.second_opinion import PROMPT, SCHEMA
    rows = [r for r in json.loads(Path(a.rows).read_text(encoding="utf-8")) if r["cap"] == "AI_ASSIST"]
    out = AI / "server/runs" / time.strftime("e28_judges_%Y%m%d_%H%M%S")
    (out / "img").mkdir(parents=True)
    store = AI / "server/runs/mobile_store/skills"
    procs = {}
    for sid in {r["skill"] for r in rows}:
        procs[sid] = {s["step_id"]: s for s in json.loads((store / sid / "procedure.json").read_text(encoding="utf-8"))["steps"]}
    frames = {sid: sorted((AI / "server/runs/e25_frames" / sid).glob("f*.jpg")) for sid in procs}

    def img(sid, t, view):
        fr = frames[sid]
        return Image.open(io.BytesIO(VIEWS[view](fr[min(len(fr) - 1, int(t * FPS))].read_bytes()))).convert("RGB")

    # 손 (CPU, 모델 서버 불필요)
    from whatnext.mediapipe_hands import HandLandmarkActorProvider
    hands = HandLandmarkActorProvider(AI / "models/mediapipe-hand-landmarker/hand_landmarker.task")
    res = {}
    for r in rows:
        im = img(r["skill"], r["t"], r["view"])
        acts, _ = hands.observe(im, ["hand"])
        w, h = im.size
        boxes = [[a.box[0] / w, a.box[1] / h, a.box[2] / w, a.box[3] / h] for a in acts]
        center = any(b[0] < 0.8 and b[2] > 0.2 and b[1] < 0.85 and b[3] > 0.15 for b in boxes)
        area = max([(b[2] - b[0]) * (b[3] - b[1]) for b in boxes] or [0.0])
        res[key(r)] = {**{k: r[k] for k in ("skill", "step", "view", "label", "t")}, "hands": len(acts),
                       "hand_center": center, "hand_area": round(area, 4)}
    print("hands done", flush=True)
    for name in a.models.split(","):
        url = model_server.url(name)
        proc = None
        if not OpenAICompatClient(url).health():
            proc = model_server.start(name, out / f"{name}.log")
            model_server.wait_ready(name, proc)
        client = OpenAICompatClient(url, model=name, timeout_s=60, image_max_edge=768)
        try:
            for r in rows:
                s = procs[r["skill"]][r["step"]]
                crit = " / ".join(s["criteria"]["complete"])
                cur, before = img(r["skill"], r["t"], r["view"]), img(r["skill"], r["t_u"], r["view"])
                for mode in ("single", "pair"):
                    t0 = time.perf_counter()
                    try:
                        if mode == "single":
                            d = complete_json(client, PROMPT.format(instruction=s["instruction"], criteria=crit), SCHEMA,
                                              images=[cur], max_tokens=60, retries=0)
                        else:
                            d = complete_json(client, PAIR_PROMPT.format(instruction=s["instruction"], criteria=crit), PAIR_SCHEMA,
                                              images=[before, cur], max_tokens=80, retries=0)
                    except Exception as e:  # noqa: BLE001
                        d = {"state": "error", "confidence": 0.0, "error": str(e)[:100]}
                    res[key(r)][f"{name}_{mode}"] = {"state": d.get("state"), "conf": float(d.get("confidence") or 0),
                                                     "changed": d.get("changed"), "ms": round((time.perf_counter() - t0) * 1000)}
            print(name, "done", flush=True)
            (out / "rows_partial.json").write_text(json.dumps(list(res.values()), ensure_ascii=False, indent=0), encoding="utf-8")
        finally:
            if proc is not None:
                proc.terminate()
                proc.wait(timeout=60)
    # E27c·E27d rows는 E27b rows와 같은 순서로 만들어졌다 → (skill, step, view, label) 안의 순번으로 시각을 되찾는다
    order = {}
    for r in rows:
        order.setdefault((r["skill"], r["step"], r["view"], r["label"]), []).append(round(float(r["t"]), 2))
    for f, tag in ((a.d1, "d1"), (a.claim, "claim")):
        seen = {}
        for x in json.loads(Path(f).read_text(encoding="utf-8")):
            if tag == "d1" and x.get("crit") != "core":
                continue
            if tag == "claim" and x.get("mode") != "baseline":
                continue
            g = (x["skill"], x["step"], x["view"], x["label"])
            if "t" in x:
                k = key(x)
            else:
                i = seen.get(g, 0)
                seen[g] = i + 1
                ts = order.get(g, [])
                if i >= len(ts):
                    continue
                k = (*g, ts[i])
            if k in res:
                res[k][tag] = {"status": x["status"], "rule": x.get("rule"), "p": x.get("p"), "choice": x.get("choice"),
                               "selfcal": x.get("selfcal")}
    rows_out = list(res.values())
    (out / "rows.json").write_text(json.dumps(rows_out, ensure_ascii=False, indent=0), encoding="utf-8")
    print("out:", out)


if __name__ == "__main__":
    main()
