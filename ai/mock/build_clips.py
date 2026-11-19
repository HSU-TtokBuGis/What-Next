"""(AI 담당용) 가짜 서버가 보낼 전수자 시연 클립을 ai/mock/clips에 만든다.

원본 전수자 영상(ai/test/inputs)은 git에 없으므로, 팀원 PC의 가짜 서버는 미리 잘라 둔 클립만 쓴다.
Skill 데이터를 바꿨으면 원본 영상이 있는 PC에서 다시 실행해 clips를 갱신한다.

  ai/.venv/Scripts/python ai/mock/build_clips.py
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mock_ai_server as M  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    M.CLIPS.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="wn_mockclips_", dir=M.AI / "server/runs"))
    try:
        store = M.prepare_store(tmp)
        for sid in M.DRAFTS:                         # 초안도 수행자 쪽 클립 계산을 위해 잠시 승인한 것처럼 읽는다
            M.approve_skill(store, sid, "mock_clips", criteria_confirmed=True)
        from whatnext.app import WhatNextApp
        real = WhatNextApp(store, check_service=None)
        real.reload_skills()
        made, total = 0, 0
        for sid in M.APPROVED + M.DRAFTS:
            s = real.performer.get_skill(sid)
            for st in s.steps:
                c = st.lesson_clip
                if not c:
                    continue
                out = M.CLIPS / f"{sid}_{c['start']:.1f}_{c['end']:.1f}.mp4"
                if not out.is_file():
                    src = real._clip_file(sid, c["start"], c["end"])      # 진짜 서버와 같은 방법으로 자른다 (ffmpeg, 원본 영상 필요)
                    shutil.copy2(src, out)
                    made += 1
                total += out.stat().st_size
        print(json.dumps({"clips": len(list(M.CLIPS.glob("*.mp4"))), "new": made, "MB": round(total / 1e6, 1)}, ensure_ascii=False))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
