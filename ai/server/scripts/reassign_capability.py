"""저장된 Skill에 바뀐 capability 규칙을 반영.

  기본: 보수적 — AI_ASSIST → ASSISTED_MANUAL 낮추기만.
  --promote (E32): 완료 기준을 고친 뒤(apply_core_criteria.py) 다시 분류해 ASSISTED_MANUAL → AI_ASSIST 올리기도 한다
                   (예: 버즈 s02 '녹색 불이 들어온다'가 빠져 '이어폰 두 개가 케이스 안에 꽂혀 있다'). 판정 spec도 함께 쓴다.
  ai/.venv/Scripts/python server/scripts/reassign_capability.py nespresso_auto dyson_auto buds_auto printer_auto [--dry] [--promote]
"""

import json
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.expert.capability import assign  # noqa: E402

STORE = AI / "server/data/store/skills"


def main():
    dry = "--dry" in sys.argv
    for sid in [a for a in sys.argv[1:] if not a.startswith("--")]:
        d = STORE / sid
        proc = json.loads((d / "procedure.json").read_text(encoding="utf-8"))
        skill = json.loads((d / "skill.json").read_text(encoding="utf-8"))
        new, specs = assign(proc)
        spec_of = {sp["step_id"]: sp for sp in specs}
        changed = []
        for st in proc["steps"]:
            b, nb = skill["steps"].get(st["step_id"], {}), new.get(st["step_id"], {})
            if b.get("capability") == "AI_ASSIST" and nb.get("capability") == "ASSISTED_MANUAL":
                b.pop("verification_spec_id", None)
                b.update(capability="ASSISTED_MANUAL", capability_reason=nb["capability_reason"])
                if nb.get("observe_seconds"):
                    b["observe_seconds"] = nb["observe_seconds"]
                changed.append((st["step_id"], st["instruction"][:30]))
            elif ("--promote" in sys.argv and b.get("capability") == "ASSISTED_MANUAL" and nb.get("capability") == "AI_ASSIST"
                  and st["step_id"] in spec_of):
                sp = spec_of[st["step_id"]]
                if not dry:
                    (d / "specs").mkdir(exist_ok=True)
                    (d / "specs" / f"{sp['step_id']}.{sp['verifier_type']}.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1),
                                                                                         encoding="utf-8")
                b.pop("observe_seconds", None)
                b.update(capability="AI_ASSIST", capability_reason=nb["capability_reason"], verification_spec_id=sp["spec_id"])
                changed.append((st["step_id"], "↑ AI_ASSIST", st["instruction"][:30]))
        print(sid, changed)
        if changed and not dry:
            (d / "skill.json").write_text(json.dumps(skill, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
