"""E27 — 저장된 자동 생성 Skill 4개의 완료 기준을 '지시문이 만드는 변화 하나'로 고친다 (Claude가 전수자 역할로 검토).

2026-11-15 휴대폰 테스트에서 AI 완료 0회. 원인 중 하나는 기준 문구였다:
  - 부수 조건: 버즈 s01 "케이스가 열려 있으며 이어폰이 내부에 보입니다" (수행자의 이어폰은 바닥에 있었다)
  - 촬영 시점 표현: 다이슨 s01 "화면 기준으로 왼쪽", 네스프레소 s05·s09 "레버 손잡이가 화면 왼쪽/오른쪽"
  - 지시문과 반대: 네스프레소 s05 '레버를 왼쪽으로 돌린다'의 기준이 '덮개가 열린 상태'
전수자 검토 화면과 같은 경로(apply_edits)로 고쳐 review 기록(by=claude_as_expert(E27))이 남는다. 실제 전수자 검토를 대신한 것이다.

  ai/.venv/Scripts/python server/scripts/apply_core_criteria.py            # data/store (초안) 수정
  ai/.venv/Scripts/python server/scripts/prepare_mobile_store.py --reset   # 휴대폰 테스트 store 다시 만들기
"""

import json
import shutil
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.expert.review import apply_edits  # noqa: E402
from whatnext.expert.validate import criteria_lint  # noqa: E402
from whatnext.store import Store  # noqa: E402

EDITOR = "claude_as_expert(E27)"
CORE = {
    "nespresso_auto": {
        "s02": "머신 상단 덮개가 열려 있다.",
        "s03": "캡슐이 캡슐 홀더 안에 들어가 있다.",
        "s04": "머신 상단 덮개가 닫혀 있다.",
        "s05": "레버가 잠금 위치로 돌려져 덮개가 잠겨 있다.",
        "s06": "머신 전면 불빛이 깜빡이지 않고 켜져 있다.",
        "s07": "머신이 커피 추출을 시작해 작동 중이다.",
        "s08": "컵에 커피가 채워져 있다.",
        "s09": "머신 상단 덮개가 열려 있다.",
        "s10": "캡슐 홀더가 비어 있다.",
        "s11": "머신 상단 덮개가 닫혀 있다.",
    },
    "dyson_auto": {
        "s01": "전원 레버가 위로 올라가 켜짐 위치에 있다.",
        "s02": "손잡이의 전원 스위치가 켜짐 쪽으로 밀려 있다.",
        "s03": "손잡이 버튼이 눌려 표시등이 켜져 있다.",
        "s04": "드라이어 헤드가 돌려져 온도 조절 버튼이 보인다.",
        "s05": "노즐 링이 드라이어 헤드 끝에 붙어 있다.",
        "s06": "노즐 링이 드라이어 헤드에서 떨어져 있다.",
        "s07": "다른 노즐이 드라이어 끝에 붙어 있다.",
    },
    "buds_auto": {
        "s01": "케이스 뚜껑이 열려 있다.",
        "s02": "이어폰 두 개가 케이스 안에 꽂혀 있다.",
        "s03": "케이스 뚜껑이 닫혀 있다.",
        "s04": "케이스 뒷면 단자에 C타입 케이블이 꽂혀 있다.",
        "s05": "충전기가 전원 콘센트에 꽂혀 있다.",
    },
    "printer_auto": {
        "s01": "프린터 손잡이가 아래로 내려가 있다.",
        "s02": "받침대가 프린터 앞쪽 구멍 두 개에 꽂혀 있다.",
        "s03": "연결 케이블이 프린터 뒷면 위쪽 단자에 꽂혀 있다.",
        "s04": "전원 케이블이 프린터 뒷면 아래쪽 단자에 꽂혀 있다.",
    },
}


def main():
    root = AI / "server/data/store"
    st = Store(root)
    backup = AI / "server/runs" / time.strftime("backup_criteria_%Y%m%d_%H%M%S")
    for sid, steps in CORE.items():
        d = st.skill_dir(sid)
        (backup / sid).mkdir(parents=True, exist_ok=True)
        for f in ("procedure.json", "skill.json"):
            shutil.copy2(d / f, backup / sid / f)
        proc = st.read_json(sid, "procedure.json")
        old = {s["step_id"]: s["criteria"]["complete"] for s in proc["steps"]}
        edits = {"steps": {k: {"complete": [v]} for k, v in steps.items() if k in old}}
        assert not any(criteria_lint([v]) for v in steps.values()), "고친 기준도 lint에 걸린다"
        apply_edits(st, sid, edits, EDITOR)
        for k, v in steps.items():
            if k in old and old[k] != [v]:
                print(f"{sid} {k}: {' / '.join(old[k])}  →  {v}")
    print("backup:", backup)
    (backup / "edits.json").write_text(json.dumps(CORE, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
