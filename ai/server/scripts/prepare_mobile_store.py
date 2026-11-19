"""휴대폰 테스트용 store 준비: 자동 생성 Skill 4개를 runs/mobile_store로 복사해 승인한다.

원본 data/store의 Skill은 초안(draft) 그대로 둔다 (전수자 검토 화면 테스트용).
승인은 '전수자 검토를 마친 것'으로 간주한다 (작업 위치 영역은 E26에서 Claude가 전수자 역할로 확인한 상태).
설명서 제안(주의·사실)도 함께 승인한다 — 앱에는 설명서 승인 화면이 없으므로, 이것이 없으면 '주의 · 설명서'와
질문 답 출처 '설명서'가 앱에 나오지 않는다. 충돌 경고(현장 방식과 다름)는 승인하지 않는다.

  ai/.venv/Scripts/python server/scripts/prepare_mobile_store.py            # 없으면 만든다
  ai/.venv/Scripts/python server/scripts/prepare_mobile_store.py --reset    # 지우고 새로 (이전 테스트의 QnA·요청도 지움)
"""

import argparse
import shutil
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.app import approve_manual  # noqa: E402
from whatnext.expert.review import approve_skill  # noqa: E402
from whatnext.store import Store  # noqa: E402

SKILLS = ["nespresso_auto", "dyson_auto", "buds_auto", "printer_auto"]
DEFAULT = AI / "server/runs/mobile_store"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default=str(DEFAULT))
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    root = Path(a.store)
    if root.exists() and a.reset:
        shutil.rmtree(root)
    st = Store(root)
    src = AI / "server/data/store"
    for sid in SKILLS:
        if st.skill_dir(sid).exists():
            print(f"{sid}: 이미 있음 (새로 만들려면 --reset)")
            continue
        st.import_skill_dir(src / "skills" / sid)
        qna = src / "qna" / f"{sid}.json"                  # 전수자 QnA가 있으면 함께 (질문 답변 근거)
        if qna.is_file():
            (root / "qna").mkdir(parents=True, exist_ok=True)
            shutil.copy2(qna, root / "qna" / qna.name)
        manual = approve_manual(st, sid)
        approve_skill(st, sid, "mobile_test_setup", criteria_confirmed=True)
        sk = st.read_json(sid, "skill.json")
        n = sum(1 for t in (sk.get("targets") or {}).values() if t.get("status") == "confirmed")
        print(f"{sid}: 승인 ({sk.get('title')}, 확인된 작업 위치 영역 {n}개, 설명서 제안 {len(manual)}개)")
    print(f"store: {root}")


if __name__ == "__main__":
    main()
