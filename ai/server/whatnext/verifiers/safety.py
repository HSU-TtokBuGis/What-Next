"""Safety gate contract — gate는 판정을 '더 안전한 방향'으로만 바꿀 수 있다 (monotonic refinement).

안전 순서 (완료를 주장하는 정도가 낮을수록 안전):
    COMPLETE_EVIDENCE  >  UNKNOWN  >  INCOMPLETE_EVIDENCE
허용: 같은 값 유지, COMPLETE → UNKNOWN, COMPLETE → INCOMPLETE, UNKNOWN → INCOMPLETE
금지: UNKNOWN → COMPLETE, INCOMPLETE → UNKNOWN, INCOMPLETE → COMPLETE
모든 gate 결과는 verifier가 is_safe_transition으로 검사하고, 위반하면 SafetyContractError를 낸다.
"""

COMPLETE, INCOMPLETE, UNKNOWN = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
_RANK = {COMPLETE: 2, UNKNOWN: 1, INCOMPLETE: 0}


class SafetyContractError(RuntimeError):
    pass


def is_safe_transition(before, after):
    return before in _RANK and after in _RANK and _RANK[after] <= _RANK[before]


def check_transition(before, after, who="gate"):
    if not is_safe_transition(before, after):
        raise SafetyContractError(f"{who}: {before} → {after}는 허용되지 않는 transition (safety gate는 demote만 가능)")
    return after
