"""진짜 AI 서버와 가짜 AI 서버의 응답 모양 비교 (contract_probe.py 기록 2개).

  python ai/mock/compare_contract.py real.json mock.json [--report report.md]

같은 요청 순서에서 각 응답의
  - HTTP 상태 코드
  - JSON 키 구조 (중첩 포함)와 값 종류 (문자열·숫자·참거짓·목록·객체)
를 비교한다. 값 자체(판정 결과·문장·지연)는 모델에 따라 다르므로 비교하지 않는다.
  · 한쪽이 null인 키는 '비어 있을 수 있음'으로 보고 차이로 세지 않는다.
  · 진짜·가짜가 다른 판정을 내려 생기는 차이(예: 진짜는 답, 가짜는 전수자에게 전달)는 ALLOWED에 이유와 함께 적는다.
종료 코드: 차이가 없으면(허용 목록 제외) 0.
"""

import json
import sys
from pathlib import Path

# 이름 → 허용하는 이유. 응답의 '모양'이 아니라 '판정 결과'가 달라서 생기는 차이만 둔다.
ALLOWED = {
    "ask.grounded": "진짜는 LLM이 전수자 발화로 답을 만들고(ANSWERED), 가짜는 LLM이 없어 전수자에게 전달(NEEDS_EXPERT)할 수 있다",
    "recognize": "진짜 인식 결과에 따라 후보 수가 다르다",
    "skills.list": "진짜 서버는 예전 방식 Skill(nespresso_coffee, legacy)을 하나 더 싣는다",
    "skills.list_after_approve": "진짜 서버는 예전 방식 Skill(nespresso_coffee, legacy)을 하나 더 싣는다",
    "expert.skills": "진짜 서버는 예전 방식 Skill에 legacy=true를 붙인다",
    "expert.job_finished": "진짜 분석 결과(report)는 파이프라인 단계별 상세를 담는다 (가짜는 요약만). 앱·백엔드는 status·progress·error·result.skill_id만 쓴다",
    "expert.approve": "자체 검사(selftest)는 진짜 판정 모델이 있을 때만 결과를 붙인다",
}
# 경로 → 이유: 이 경로 아래는 모델 내부 진단값이라 모양이 달라도 된다 (앱은 쓰지 않는다)
IGNORE_PATHS = {
    ".evidence.selfcal": "자기 보정 진단값 (모델 내부)",
    ".evidence.timing_ms": "단계별 지연 (모델 내부)",
    ".evidence.reference_confidence": "검출 점수 (모델 내부)",
    ".guidance.target_region.basis": "'여기' 상자를 찾은 방법의 진단값",
    ".match": "'여기' 매칭 진단값",
    ".guidance.debug": "디버그 전용",
    ".answerability": "Q&A 판정기 확률 (진짜만)",
    ".answer_support": "Q&A 생성 답의 근거 비율 (진짜만)",
    ".mode": "Q&A 답을 만든 방식 (llm / extractive …)",
    ".sources": "Q&A 근거 목록 (내용에 따라 개수·종류가 다르다)",
    ".related": "Q&A 관련 원문 (애매할 때만)",
    ".llm_error": "LLM 장애 진단",
    ".verifier_error": "판정기 장애 진단",
    ".query_expanded": "용어 확장 질문 (진단)",
    ".result.report": "분석 파이프라인 상세",
    ".payload.video_path": "업로드 파일 위치 (서버 내부)",
    ".traceback": "분석 실패 상세 (서버 내부)",
}


# 상황에 따라 생기는 키 (없을 수도 있다고 문서에 적은 것)
OPTIONAL = {"stage": "분석이 첫 단계에 들어가야 생긴다", "clip": "근거 영상 구간이 있을 때만", "hint": "잘못된 행동 안내가 있을 때만",
            "assist": "직접 확인 Step에서만", "related": "애매할 때만", "reference_info": "설정을 켰을 때만",
            "traceback": "분석 실패 상세 (서버 내부)"}


def sig(v, path=""):
    for p in IGNORE_PATHS:
        if path.endswith(p):
            return "*"
    if v is None:
        return None
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "num"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        items = [sig(x, path + "[]") for x in v]
        merged = None
        for it in items:
            merged = _merge(merged, it)
        return ["list", merged]
    if isinstance(v, dict):
        return {k: sig(x, f"{path}.{k}") for k, x in v.items()}
    return type(v).__name__


def _merge(a, b):
    if a is None:
        return b
    if b is None:
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        return {k: _merge(a.get(k), b.get(k)) for k in set(a) | set(b)}
    if isinstance(a, list) and isinstance(b, list):
        return ["list", _merge(a[1], b[1])]
    return a


def diff(a, b, path=""):
    """a=진짜, b=가짜. [(경로, 진짜 모양, 가짜 모양)]"""
    if a == "*" or b == "*" or a is None or b is None:
        return []
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k not in b:
                if a[k] not in ("*", None) and k not in OPTIONAL:
                    out.append((f"{path}.{k}", _short(a[k]), "(없음)"))
            elif k not in a:
                if b[k] not in ("*", None) and k not in OPTIONAL:
                    out.append((f"{path}.{k}", "(없음)", _short(b[k])))
            else:
                out += diff(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        return diff(a[1], b[1], path + "[]")
    if a != b:
        return [(path or ".", _short(a), _short(b))]
    return []


def _short(s):
    t = json.dumps(s, ensure_ascii=False)
    return t if len(t) < 60 else t[:57] + "…"


def compare(real_rows, mock_rows):
    mock = {}
    for r in mock_rows:
        mock.setdefault(r["name"], r)
    rows = []
    for r in real_rows:
        m = mock.get(r["name"])
        if m is None:
            rows.append({"name": r["name"], "ok": False, "allowed": False, "problems": [("(요청)", "있음", "가짜 기록에 없음")]})
            continue
        probs = []
        if r["status"] != m["status"]:
            probs.append(("(HTTP 상태)", r["status"], m["status"]))
        if r.get("content_type") != m.get("content_type"):
            probs.append(("(Content-Type)", r.get("content_type"), m.get("content_type")))
        if "response" in r and "response" in m:
            probs += diff(sig(r["response"]), sig(m["response"]))
        allowed = bool(probs) and r["name"] in ALLOWED
        rows.append({"name": r["name"], "ok": not probs, "allowed": allowed, "problems": probs})
    return rows


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    real = json.loads(Path(args[0]).read_text(encoding="utf-8"))["rows"]
    mock = json.loads(Path(args[1]).read_text(encoding="utf-8"))["rows"]
    res = compare(real, mock)
    bad = [r for r in res if not r["ok"] and not r["allowed"]]
    lines = [f"# 진짜 ↔ 가짜 AI 서버 응답 비교", "", f"요청 {len(res)}개 · 같음 {sum(r['ok'] for r in res)} · "
             f"허용된 차이 {sum(r['allowed'] for r in res)} · **차이 {len(bad)}**", ""]
    for r in res:
        mark = "같음" if r["ok"] else ("허용" if r["allowed"] else "**차이**")
        lines.append(f"- {mark} `{r['name']}`" + (f" — {ALLOWED[r['name']]}" if r["allowed"] else ""))
        for p, a, b in r["problems"]:
            lines.append(f"  - `{p}` 진짜 {a} / 가짜 {b}")
    text = "\n".join(lines)
    print(text)
    if "--report" in sys.argv:
        Path(sys.argv[sys.argv.index("--report") + 1]).write_text(text + "\n", encoding="utf-8")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
