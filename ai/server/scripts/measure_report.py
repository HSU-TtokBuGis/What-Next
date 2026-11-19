"""업로드·분석 측정 모아 보기 — 서버 저장소의 전수자 분석 작업(job)마다 업로드 속도와 분석 시간을 표로 보여 준다.

  ai/.venv/Scripts/python server/scripts/measure_report.py                         # 기본 store (server/data/store)
  ai/.venv/Scripts/python server/scripts/measure_report.py --store server/runs/team_store
  ... --json out.json                                                              # 표 대신 JSON으로 저장

업로드 값은 서버가 본문을 받은 기준이다(휴대폰 → 터널 → 서버). 휴대폰 측정 페이지(/measure)의 결과와 함께 보면
'휴대폰 쪽이 느린지, 서버까지 가는 길이 느린지'를 나눠 볼 수 있다.
"""
import argparse
import json
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]


def rows(store):
    for p in sorted((Path(store) / "jobs").glob("*.json"), key=lambda x: x.stat().st_mtime):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        up = (j.get("payload") or {}).get("upload") or {}
        t = j.get("timing") or {}
        yield {"job_id": j.get("job_id"), "skill_id": (j.get("payload") or {}).get("skill_id"), "status": j.get("status"),
               "upload_mode": up.get("mode"), "upload_mb": up.get("mb"), "upload_s": up.get("seconds"), "upload_mb_per_s": up.get("mb_per_s"),
               "parts": up.get("parts"), "queue_s": t.get("queue_seconds"), "analysis_s": t.get("analysis_seconds"),
               "video_s": t.get("video_seconds"), "analysis_per_video_s": t.get("analysis_per_video_second"), "stages": t.get("stages")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default=str(AI / "server/data/store"))
    ap.add_argument("--json")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    data = list(rows(a.store))
    if a.json:
        Path(a.json).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(data)}개 → {a.json}")
        return
    if not data:
        print(f"측정 기록이 없어요: {a.store}/jobs")
        return
    f = lambda v, d=1: "-" if v is None else (f"{v:.{d}f}" if isinstance(v, (int, float)) else str(v))  # noqa: E731
    print(f"{'작업':<14} {'상태':<7} {'업로드':>9} {'시간':>7} {'속도':>9} {'대기':>6} {'분석':>7} {'영상':>6} {'배수':>5}  가장 긴 단계")
    for r in data:
        st = r["stages"] or {}
        top = max(st.items(), key=lambda kv: kv[1]) if st else ("-", None)
        print(f"{(r['skill_id'] or '')[:14]:<14} {r['status'] or '':<7} {f(r['upload_mb']):>6} MB {f(r['upload_s']):>6}s "
              f"{f(r['upload_mb_per_s'], 2):>6}MB/s {f(r['queue_s']):>5}s {f(r['analysis_s']):>6}s {f(r['video_s']):>5}s "
              f"{f(r['analysis_per_video_s'], 2):>5}  {top[0]} {f(top[1])}s")
    print("\n배수 = 분석 시간 ÷ 영상 길이 (예: 3.0이면 2분 영상에 6분)")


if __name__ == "__main__":
    main()
