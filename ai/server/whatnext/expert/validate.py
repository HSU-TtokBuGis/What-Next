"""Stage C — 코드 검증. AI 초안이 근거(관찰·STT)와 맞는지 확인하고, 문제를 전수자 검토 항목으로 남긴다.

검사 (error = 승인 불가, warning = 검토 필요 표시)
- schema: procedure.validate (v2 규칙 그대로)
- evidence 시각이 영상 길이 안 / 근거 관찰 구간 안
- source_speech가 실제 STT에 있는가 (글자 bigram 겹침) — 모델이 발화를 지어내지 않았는가
- complete criteria가 '행동'이 아니라 '결과 상태'인가 (행동 어미·손 언급)
- 회전 어휘(시계/반시계) 금지 — v1 방향 hallucination
- 관찰 중 어떤 Step에도 쓰이지 않은 발화 → 누락 가능성
"""

import re

from ..procedure import BANNED_CRITERIA_WORDS, ProcedureError, _step, validate as schema_validate, Procedure

ACTION_PATTERNS = re.compile(r"(하는 중|는 중이다|누른다|돌린다|넣는다|집는다|잡는다|손가락|손이 |손으로)")


def _bigrams(s):
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def speech_support(text, transcript):
    """text의 글자 bigram 중 STT 전체에 있는 비율 (0–1)."""
    if not text.strip():
        return None
    b = _bigrams(text)
    full = _bigrams(" ".join(s.text for s in transcript.segments))
    return round(len(b & full) / max(len(b), 1), 3)


GROUNDING_MIN = 0.30     # 경고 전용. E11: 예시 복사(0.357)와 정상 바꿔쓰기(0.357)가 겹쳐 거부권으로는 못 쓴다


def criteria_grounding(step, observations):
    """완료 기준의 글자 bigram 중 이 Step 근거(전수자 발화·말한 결과·영상 관찰)에 있는 비율 (E11: 프롬프트 예시 복사 탐지).
    근거가 없으면 None."""
    ev = step.get("evidence") or {}
    by_id = {o["id"]: o for o in observations or []}
    parts = [ev.get("source_speech") or ""] + list(ev.get("spoken_results") or []) + list(ev.get("observed_after") or [])
    for k in ev.get("observation_ids") or []:
        o = by_id.get(k) or {}
        parts += [o.get("speech") or "", o.get("after") or "", o.get("target") or "", o.get("before") or ""]
    src = _bigrams(re.sub(r"[^가-힣a-zA-Z0-9]", "", " ".join(parts)))
    crit = re.sub(r"(있다|있습니다|입니다|이다|되어|하고|으며|있으며|않는다|않습니다)", "", " ".join(step["criteria"]["complete"]))
    cb = _bigrams(re.sub(r"[^가-힣a-zA-Z0-9]", "", crit))
    if not cb or not src:
        return None
    return round(len(cb & src) / len(cb), 3)


VIEWPOINT_RE = re.compile(r"화면\s*(기준\s*(으로)?|의|에서)?\s*(왼쪽|오른쪽|위쪽|아래쪽|중앙|가운데|위|아래)")
MULTI_RE = re.compile(r"(있으며|이며|하며|되며|가며|오며|있고|이고,|그리고)")


def criteria_lint(complete):
    """완료 기준 점검 (2026-11-15 휴대폰 테스트: '케이스가 열려 있으며 이어폰이 내부에 보입니다' → 이어폰이 밖에 있으면 열어도 미완료).
    - 촬영 시점 표현('화면 왼쪽')은 수행자가 다른 방향에서 비추면 틀린 기준이 된다.
    - 조건을 여러 개 이으면 지시문에 없는 부수 상황까지 요구하게 된다."""
    out = []
    for c in complete or ():
        if VIEWPOINT_RE.search(c):
            out.append(f"완료 기준에 촬영 시점 표현(화면 왼쪽 등)이 있음 → 수행자는 다른 방향에서 비춥니다. 부품 기준으로 고치세요: \"{c[:50]}\"")
        if MULTI_RE.search(c):
            out.append(f"완료 기준에 조건이 여러 개 → 지시문이 만드는 변화 하나만 남기세요 (부수 상황은 AI가 미완료로 판단): \"{c[:50]}\"")
    return out


def criteria_lint_codes(complete):
    """앱 초안 검토 화면용 (Figma '완료 기준 경고'): 문장 대신 코드로 — 앱은 code별 문구를 그린다.
    VIEWPOINT = 촬영 방향 표현, MULTI = 조건이 여러 개."""
    out = []
    for c in complete or ():
        if VIEWPOINT_RE.search(c):
            out.append({"code": "VIEWPOINT", "criterion": c, "message": "완료 기준에 촬영 방향 표현이 있어요"})
        if MULTI_RE.search(c):
            out.append({"code": "MULTI", "criterion": c, "message": "조건이 여러 개예요 — 변화 하나만 남기세요"})
    return out


def validate_draft(proc_dict, observations, transcript, duration):
    errors, warnings = [], []
    try:
        proc = Procedure(proc_dict["procedure_id"], proc_dict["version"], proc_dict["title"], proc_dict["status"],
                         proc_dict["source"], tuple(_step(s) for s in proc_dict["steps"]))
        errors += schema_validate(proc)
    except (KeyError, TypeError, ValueError, ProcedureError) as e:
        errors.append(f"schema: {e}")
    used = set()
    for s in proc_dict["steps"]:
        p = f"[{s['step_id']}]"
        ev = s.get("evidence", {})
        used.update(ev.get("observation_ids", []))
        for t in ev.get("timestamps", []):
            if not 0 <= t <= duration + 0.5:
                errors.append(f"{p} evidence 시각 {t}s가 영상 길이({duration}s) 밖")
        if re.search(r"(시연|보여\s?준다|설명한다|가리키)", s.get("instruction", "")):
            warnings.append(f"{p} 지시문이 수행자 행동이 아니라 전수자 시연을 묘사함: \"{s['instruction'][:40]}\"")
        sp = ev.get("source_speech", "")
        sup = speech_support(sp, transcript) if transcript else None
        if sup is not None and sup < 0.6:
            warnings.append(f"{p} source_speech가 STT와 맞지 않음 (bigram {sup}): \"{sp[:40]}\"")
        LOC = ("아래", "위", "안", "옆", "앞", "뒤", "사이", "가운데", "중앙", "맞춰", "끼워", "왼쪽", "오른쪽", "방향")
        if s["verification"]["type"] in ("spatial_relation", "static_state") and s["criteria"]["complete"] and                 not any(w in c for c in s["criteria"]["complete"] for w in LOC):
            warnings.append(f"{p} 완료 기준에 위치·기준 물체가 없음 → 말하지 않은 조건(예: '추출구 바로 아래', '뒷면 아래쪽 단자')을 보강하세요: "
                            f"\"{s['criteria']['complete'][0]}\"")
        warnings += [f"{p} {w}" for w in criteria_lint(s["criteria"]["complete"])]
        g = criteria_grounding(s, observations)
        if g is not None and g < GROUNDING_MIN:
            warnings.append(f"{p} 완료 기준이 이 Step의 발화·관찰과 거의 겹치지 않음 (근거율 {g}) → 지어낸 기준일 수 있음: "
                            f"\"{(s['criteria']['complete'] or [''])[0][:50]}\"")
        for c in s["criteria"]["complete"]:
            if re.search(r"(확인할 수 없|보이지 않|알 수 없)", c):
                warnings.append(f"{p} 완료 기준이 스스로 '확인할 수 없다'고 말함 → 기준 재작성 또는 수동 확인 필요: \"{c}\"")
            if ACTION_PATTERNS.search(c):
                warnings.append(f"{p} 완료 기준이 결과 상태가 아니라 행동/손을 묘사함: \"{c}\"")
            for w in BANNED_CRITERIA_WORDS:
                if w in c:
                    errors.append(f"{p} 완료 기준에 회전 어휘 '{w}'")
        if any(m["origin"] == "proposed" for m in s["criteria"]["mistakes"]):
            warnings.append(f"{p} AI가 제안한 실수/교정 문구 {len(s['criteria']['mistakes'])}개 — 전수자 확인 필요")
    for o in observations:
        if o["speech"] and o["id"] not in used and len(o["speech"]) > 6:
            warnings.append(f"발화 관찰 {o['id']} ({o['t_start']:.1f}s \"{o['speech'][:30]}\")이 어떤 Step에도 쓰이지 않음")
    return {"errors": errors, "warnings": warnings, "ok": not errors}
