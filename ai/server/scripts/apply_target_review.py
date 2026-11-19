"""E26 — 저장된 Skill 4개에 작업 위치 영역 넣기: Qwen3-VL-8B 제안(runs/e26_target/refbox_vlm.json) → 전수자 검토 대행.

  ai/.venv/Scripts/python server/scripts/apply_target_review.py [--dry]

검토 대행 규칙 (Claude가 전수자 역할, 사람 정답 gt.json 기준 — 검토 화면에서 전수자가 하는 일과 같다):
  제안이 정답과 맞음 → confirm / 틀림·제안 없음인데 보임 → 다시 그리기(set) / 화면에 안 보임 → 영역 없음(remove)
"""

import json
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_target_eval import OUT, judge  # noqa: E402
from whatnext.expert.targets import apply_proposals, set_target  # noqa: E402
from whatnext.store import _rel  # noqa: E402

STORE = AI / "server/data/store/skills"


def main():
    dry = "--dry" in sys.argv
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    vlm = {r["id"]: r for r in json.loads((OUT / "refbox_vlm.json").read_text(encoding="utf-8"))["qwen3-vl-8b"]}
    log = {}
    for sid in ["nespresso_auto", "dyson_auto", "buds_auto", "printer_auto"]:
        sd = STORE / sid
        skill = json.loads((sd / "skill.json").read_text(encoding="utf-8"))
        proc = json.loads((sd / "procedure.json").read_text(encoding="utf-8"))
        img = lambda s: _rel(sd / "reference_frames" / f"{s}.jpg")  # noqa: E731
        props = {}
        for st in proc["steps"]:
            r = vlm.get(f"{sid}__{st['step_id']}__ref")
            if r is not None:
                props[st["step_id"]] = {"box": r["box"], "proposed_by": "vlm:qwen3-vl-8b", "visible": r["box"] is not None}
        apply_proposals(skill, proc, props, img)
        for st in proc["steps"]:
            k = f"{sid}__{st['step_id']}__ref"
            g, p = gt.get(k), (props.get(st["step_id"]) or {}).get("box")
            if g is None:
                set_target(skill, st["step_id"], "remove")
                act = "remove (안 보임)"
            elif p is not None and judge(p, g) == "hit":
                set_target(skill, st["step_id"], "confirm", editor="claude_as_expert(E26)")
                act = "confirm"
            else:
                set_target(skill, st["step_id"], "set", box=g, image_rel=img(st["step_id"]), editor="claude_as_expert(E26)")
                act = "redraw" + (" (제안 틀림)" if p is not None else " (제안 없음)")
            log[k] = act
        if not dry:
            (sd / "skill.json").write_text(json.dumps(skill, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print(Counter(v.split(" ")[0] for v in log.values()))
    for k, v in log.items():
        if v != "confirm":
            print(" ", k, v)


if __name__ == "__main__":
    main()
