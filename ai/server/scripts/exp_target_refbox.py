"""E26b — 참고 장면(전수자 완료 장면)에서 '작업 위치' 영역을 자동으로 정하는 방법 비교.

  ai/.venv/Scripts/python server/scripts/exp_target_refbox.py [--models qwen3-vl-8b,lfm3-vl-2b]

- GDINO: visual_target.name_en으로 검출 (E26: 27개 중 15 맞음)
- VLM grounding: Step 지시문·대상·위치 설명을 주고 상자를 0~1000 좌표로 받는다 (Qwen-VL 계열은 grounding 학습됨)
정답 = runs/e26_target/gt.json (ref). '안 보임'을 맞게 답했는지도 본다.
"""

import argparse
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_target_eval import OUT, judge, load  # noqa: E402

SCHEMA = {"type": "object", "properties": {"visible": {"type": "boolean"},
          "box": {"type": "array", "items": {"type": "integer"}}}, "required": ["visible", "box"]}
PROMPT = """사진은 작업 단계를 끝낸 장면이다.
작업 단계: {instr}
대상: {name} ({name_en}) / 위치: {where}
수행자가 이 단계에서 **보고 손으로 작업하는 곳**(대상 부품·자리)을 감싸는 상자를 [x0, y0, x1, y1]로 답한다.
좌표는 사진 왼쪽 위 (0,0), 오른쪽 아래 (1000,1000) 기준 정수. 사람 손은 상자에 넣지 않는다.
그 곳이 사진에 보이지 않으면 visible=false, box=[]. JSON만."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="qwen3-vl-8b")
    a = ap.parse_args()
    from whatnext.llm import OpenAICompatClient, complete_json
    items = [i for i in json.loads((OUT / "items.json").read_text(encoding="utf-8")) if i["kind"] == "ref"]
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    res = {}
    for name in a.models.split(","):
        proc = None
        if not OpenAICompatClient(model_server.url(name)).health():
            proc = model_server.start(name, OUT / f"{name}.log")
            model_server.wait_ready(name, proc)
        cl = OpenAICompatClient(model_server.url(name), model=name, timeout_s=60, image_max_edge=896)
        rows = []
        try:
            for it in items:
                im = load(it["id"])
                t0 = time.perf_counter()
                try:
                    d = complete_json(cl, PROMPT.format(instr=it["instruction"], name=it["name"], name_en=it["name_en"],
                                                        where=it["where"]), SCHEMA, images=[im], max_tokens=120)
                except Exception as e:  # noqa: BLE001
                    d = {"visible": False, "box": [], "error": str(e)[:80]}
                b = d.get("box") or []
                box = [min(max(v / 1000, 0), 1) for v in b] if d.get("visible") and len(b) == 4 and b[2] > b[0] and b[3] > b[1] else None
                j = judge(box, gt.get(it["id"]))
                rows.append({"id": it["id"], "box": box, "judge": j, "ms": round((time.perf_counter() - t0) * 1000)})
                print(name, it["id"], j, box, flush=True)
        finally:
            if proc:
                proc.terminate()
        res[name] = rows
        print(name, {k: sum(r["judge"] == k for r in rows) for k in ("hit", "wrong", "abstain")})
    (OUT / "refbox_vlm.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
