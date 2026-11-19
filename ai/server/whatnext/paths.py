"""공용 자산 경로. ai/ 아래 공용 위치만 허용하고 V1 내부는 참조하지 않는다.

AI_ROOT는 이 파일 위치(ai/server/whatnext/)에서 계산하며, WHATNEXT_AI_ROOT 환경변수로 바꿀 수 있다.
Procedure JSON 안의 자산 참조는 'test/inputs/xxx.mp4'처럼 ai/ 기준 상대 경로로 쓴다.
"""

import os
from pathlib import Path

AI_ROOT = Path(os.environ.get("WHATNEXT_AI_ROOT") or Path(__file__).resolve().parents[2])
V2_ROOT = AI_ROOT / "server"

SHARED = {
    "inputs": AI_ROOT / "test" / "inputs",              # 전수자 원본 영상
    "test_pictures": AI_ROOT / "test" / "testPicture",  # 수행자 테스트 사진
    "models": AI_ROOT / "models",
    "runtime": AI_ROOT / "runtime",
}

# Procedure/benchmark 데이터가 참조할 수 있는 ai/ 기준 최상위 위치
_ALLOWED_PREFIXES = ("test/inputs/", "test/testPicture/", "models/", "runtime/", "server/")


class AssetPathError(ValueError):
    pass


def resolve_asset(ref: str) -> Path:
    """'test/inputs/a.mp4' 같은 ai/ 기준 참조를 절대 경로로 바꾼다. 존재 여부는 확인하지 않는다."""
    norm = ref.replace("\\", "/").removeprefix("./")
    if ".." in norm.split("/") or Path(norm).is_absolute() or norm.startswith("/"):
        raise AssetPathError(f"ai/ 기준 상대 경로만 허용 (상위/절대 경로 금지): {ref}")
    if not norm.startswith(_ALLOWED_PREFIXES):
        raise AssetPathError(f"공용 자산 또는 server/ 아래만 참조할 수 있다 (V1 결합 금지): {ref}")
    return AI_ROOT / norm
