"""s05/s12 head-closed 후보용 데이터셋 — 기존 이미지 재사용 + derived manifest (원본 수정 없음).

  ai/.venv/Scripts/python server/scripts/head_visibility_dataset.py build     # manifest + 파생 crop + contact sheet
  ai/.venv/Scripts/python server/scripts/head_visibility_dataset.py inventory # 상태별 unique 수 · source · 시점

출처 (sha256으로 중복 제거)
  - 전수자 영상 프레임: dev s01/s04/s06_expert_v1 (기존) + 이번에 ffmpeg로 추출한 전이 구간 프레임 (images/xv_*.jpg)
  - iPhone: static_spatial_v1 29장 (= test/testPicture), s06 레버 사진 15장 (= dev s06_nohand_state_v1 = test/s06_nohand_capture)
  - 파생 crop (images/dc_*.jpg): 위 iPhone/영상 이미지를 잘라 '헤드가 화면 밖' 구도를 만든 것. 독립 시점이 아니다. 원본과 같은 split.
라벨 (human_reviewed = 이번 작업에서 이미지를 직접 보고 확정, inferred = 기존 metadata에서 옮김)
  state      : CLOSED | OPEN | PARTIAL | NOT_VISIBLE | AMBIGUOUS
  hand       : none | on_head (헤드·레버를 잡거나 누름 — 진행 중) | other (캡슐 등)
  visibility : VISIBLE | CUT (일부 잘림) | OUT (헤드 영역이 화면 밖) | OCCLUDED
split
  dev        : 전수자 영상 프레임 + s06 레버 iPhone 15장 + 그 파생 crop — 정책·gate 결정에만 사용
  regression : static_spatial_v1 29장 + 그 파생 crop — 이미 여러 번 본 데이터. 평가 전용, 독립 증거 아님
  holdout    : 없음 (기존 iPhone 이미지는 모두 이전 실험에서 사용됨) → 승격하려면 최소 신규 촬영 필요
"""

import hashlib
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
OUT = AI / "server/data/dev/state_head_visibility_v1"
IMG = OUT / "images"
BENCH = AI / "server/data/benchmark/static_spatial_v1/images"
DEV = AI / "server/data/dev"

H = "human_reviewed"
# ---- 전수자 영상 dev 프레임 (state_focus_v1에서 crop sheet로 human review 한 head 라벨을 이번에 full frame으로 재확인)
EXPERT = [
    # (dataset, frame, state, hand, visibility)
    ("s04_expert_v1", "s04dev_t012_00", "CLOSED", "on_head", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t013_00", "OPEN", "none", "VISIBLE"), ("s04_expert_v1", "s04dev_t014_00", "OPEN", "on_head", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t015_00", "OPEN", "none", "VISIBLE"), ("s04_expert_v1", "s04dev_t015_50", "OPEN", "none", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t016_00", "OPEN", "none", "VISIBLE"), ("s04_expert_v1", "s04dev_t016_50", "OPEN", "none", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t017_00", "OPEN", "other", "VISIBLE"), ("s04_expert_v1", "s04dev_t017_50", "OPEN", "other", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t018_00", "OPEN", "other", "VISIBLE"), ("s04_expert_v1", "s04dev_t018_50", "OPEN", "other", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t018_75", "OPEN", "other", "VISIBLE"), ("s04_expert_v1", "s04dev_t019_00", "OPEN", "other", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t019_25", "OPEN", "none", "VISIBLE"), ("s04_expert_v1", "s04dev_t019_50", "OPEN", "none", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t020_00", "OPEN", "on_head", "VISIBLE"), ("s04_expert_v1", "s04dev_t020_50", "PARTIAL", "on_head", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t020_75", "PARTIAL", "on_head", "VISIBLE"), ("s04_expert_v1", "s04dev_t021_00", "PARTIAL", "on_head", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t156_75", "PARTIAL", "on_head", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t157_00", "PARTIAL", "none", "VISIBLE"), ("s04_expert_v1", "s04dev_t157_25", "OPEN", "none", "VISIBLE"),
    ("s04_expert_v1", "s04dev_t158_00", "OPEN", "none", "VISIBLE"), ("s04_expert_v1", "s04dev_t159_00", "OPEN", "on_head", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t009_00", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t010_00", "CLOSED", "none", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t012_00", "CLOSED", "on_head", "VISIBLE"), ("s06_expert_v1", "s06dev_t021_50", "CLOSED", "on_head", "OCCLUDED"),
    ("s06_expert_v1", "s06dev_t022_00", "CLOSED", "on_head", "OCCLUDED"), ("s06_expert_v1", "s06dev_t022_75", "CLOSED", "none", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t023_50", "CLOSED", "on_head", "VISIBLE"), ("s06_expert_v1", "s06dev_t024_50", "CLOSED", "on_head", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t025_50", "CLOSED", "on_head", "VISIBLE"), ("s06_expert_v1", "s06dev_t026_75", "CLOSED", "on_head", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t027_25", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t030_00", "CLOSED", "none", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t040_00", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t060_00", "CLOSED", "none", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t100_00", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t140_00", "CLOSED", "none", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t150_00", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t152_50", "CLOSED", "none", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t153_00", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t153_25", "CLOSED", "on_head", "OCCLUDED"),
    ("s06_expert_v1", "s06dev_t154_00", "CLOSED", "on_head", "VISIBLE"), ("s06_expert_v1", "s06dev_t155_00", "CLOSED", "on_head", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t156_00", "CLOSED", "on_head", "VISIBLE"), ("s06_expert_v1", "s06dev_t156_50", "PARTIAL", "on_head", "VISIBLE"),
    ("s06_expert_v1", "s06dev_t161_50", "CLOSED", "none", "VISIBLE"), ("s06_expert_v1", "s06dev_t163_00", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t000_00", "CLOSED", "none", "VISIBLE"), ("s01_expert_v1", "s01dev_t004_50", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t006_50", "CLOSED", "none", "VISIBLE"), ("s01_expert_v1", "s01dev_t008_00", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t008_75", "CLOSED", "none", "VISIBLE"), ("s01_expert_v1", "s01dev_t009_50", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t011_00", "CLOSED", "on_head", "VISIBLE"), ("s01_expert_v1", "s01dev_t055_00", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t075_00", "CLOSED", "none", "VISIBLE"), ("s01_expert_v1", "s01dev_t130_00", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t145_00", "CLOSED", "none", "VISIBLE"), ("s01_expert_v1", "s01dev_t152_00", "CLOSED", "none", "VISIBLE"),
    ("s01_expert_v1", "s01dev_t162_00", "CLOSED", "none", "VISIBLE"),
]
# ---- 이번에 추출한 전이 구간 (같은 timestamp가 dev에 있으면 제외: 21.0 → s04dev_t021_00)
EXTRACTED = [
    ("xv_t020_60", "PARTIAL", "on_head"), ("xv_t020_80", "PARTIAL", "on_head"), ("xv_t020_90", "PARTIAL", "on_head"),
    ("xv_t021_10", "AMBIGUOUS", "on_head"), ("xv_t021_20", "CLOSED", "on_head"), ("xv_t021_40", "CLOSED", "on_head"),
    ("xv_t021_70", "CLOSED", "on_head"), ("xv_t156_30", "CLOSED", "on_head"), ("xv_t156_50", "PARTIAL", "on_head"),
    ("xv_t156_70", "PARTIAL", "on_head"), ("xv_t156_85", "PARTIAL", "on_head"), ("xv_t157_00", "PARTIAL", "on_head"),
    ("xv_t159_00", "OPEN", "on_head"), ("xv_t159_30", "PARTIAL", "on_head"), ("xv_t159_60", "PARTIAL", "on_head"),
    ("xv_t159_90", "AMBIGUOUS", "on_head"), ("xv_t160_20", "CLOSED", "on_head"), ("xv_t160_50", "CLOSED", "on_head"),
    ("xv_t160_80", "CLOSED", "on_head"), ("xv_t161_10", "CLOSED", "on_head"),
]
# ---- iPhone 레버 사진 (5–9시). full frame 재확인: 모두 헤드가 끝까지 내려와 닫힘. 레버 각도는 헤드 닫힘과 무관 (잠금은 s06)
NOHAND = [(n, "CLOSED", "none", "VISIBLE") for n in ("lock9_01", "lock9_02", "lock9_03", "un5_01", "un5_02", "un5_03", "un6_01",
                                                    "un6_02", "un6_03", "un7_01", "un7_02", "un7_03", "un8_01", "un8_02", "un8_03")]
# ---- benchmark 29 (full frame + region overlay 재확인). s01 사진 대부분은 헤드가 열린 채 촬영됨
BENCHMARK = {
    **{k: ("OPEN", "none", "VISIBLE") for k in ("s01_complete_01", "s01_complete_02", "s01_complete_03", "s01_complete_04",
                                                  "s01_complete_05", "s01_complete_06", "s01_incomplete_01", "s01_incomplete_02",
                                                  "s04_complete_01", "s04_complete_02", "s04_complete_03", "s04_complete_05",
                                                  "s04_incomplete_01", "s04_incomplete_03")},
    "s01_incomplete_08": ("OPEN", "other", "VISIBLE"),
    # 헤드가 열려 위로 들림 + 머신 box가 이미지 위 끝에서 잘림 (이전 False COMPLETE 계열). 홀더는 보여 OPEN 판단 가능
    **{k: ("OPEN", "other" if k in ("s01_incomplete_04", "s01_incomplete_05") else "none", "CUT")
       for k in ("s01_incomplete_03", "s01_incomplete_04", "s01_incomplete_05", "s01_incomplete_06", "s01_incomplete_07")},
    "s04_complete_04": ("OPEN", "none", "CUT"),                      # 측면, 열린 헤드 윗부분이 화면 위로 잘림
    "s04_incomplete_02": ("OPEN", "other", "VISIBLE"), "s04_incomplete_04": ("OPEN", "other", "VISIBLE"),
    "s06_complete_01": ("CLOSED", "none", "VISIBLE"), "s06_complete_02": ("CLOSED", "none", "VISIBLE"),
    "s06_incomplete_01": ("CLOSED", "on_head", "VISIBLE"), "s06_incomplete_02": ("CLOSED", "none", "VISIBLE"),
    "s06_incomplete_03": ("CLOSED", "none", "VISIBLE"), "s06_incomplete_04": ("CLOSED", "on_head", "VISIBLE"),
}
# ---- 파생 crop: (원본 키, crop 이름, (x0, y0, x1, y1) 비율). 라벨은 crop sheet를 보고 확정 (DERIVED_LABELS)
DERIVED_SPECS = {"low": (0.0, 0.55, 1.0, 1.0),        # 아래쪽만 — 헤드가 화면 위로 나감
                 "low_wide": (0.0, 0.45, 1.0, 1.0),
                 "side": (0.0, 0.15, 0.42, 0.85)}     # 왼쪽 일부만 — 헤드 대부분이 화면 옆으로 나감
DERIVED_SOURCES = {
    "dev": ["nohand:lock9_01", "nohand:un5_02", "nohand:un6_03", "nohand:un7_01", "nohand:un8_02",
            "expert:s06dev_t040_00", "expert:s06dev_t100_00", "expert:s04dev_t015_00", "expert:s04dev_t019_50"],
    "regression": ["bench:s06_complete_01", "bench:s06_incomplete_02", "bench:s01_complete_01", "bench:s01_complete_04",
                   "bench:s04_complete_01", "bench:s04_complete_02"],
}
DERIVED_LABELS = {}   # 예외 라벨만 (없음). derived_review.jpg 37장 확인 결과 전부 NOT_VISIBLE (low=헤드 윗면 화면 밖, side=일부만)
DERIVED_REVIEWED = True


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def src_path(key):
    kind, name = key.split(":")
    if kind == "nohand":
        return DEV / "s06_nohand_state_v1/images" / f"{name}.jpg"
    if kind == "bench":
        return BENCH / f"{name}.jpg"
    ds = {"s04": "s04_expert_v1", "s06": "s06_expert_v1", "s01": "s01_expert_v1"}[name[:3]]
    return DEV / ds / "images" / f"{name}.jpg"


def rel(p):
    return str(Path(p).resolve().relative_to(AI)).replace("\\", "/")


def build():
    from PIL import Image, ImageOps
    IMG.mkdir(parents=True, exist_ok=True)
    items = []

    def add(image_id, path, source, viewpoint, split, state, hand, vis, provenance, derived_from=None, t=None):
        items.append({"image_id": image_id, "path": rel(path), "sha256": sha(path), "source": source, "viewpoint": viewpoint,
                      "split": split, "state_label": state, "hand": hand, "visibility_label": vis,
                      "label_provenance": provenance, "derived_from": derived_from, "timestamp_s": t})

    for ds, fid, st, hand, vis in EXPERT:
        add(fid, DEV / ds / "images" / f"{fid}.jpg", f"dev/{ds} (expert video frame)", "expert_video", "dev", st, hand, vis,
            H + " (state_focus_v1 crop sheet + full frame 재확인)", t=float(fid[-6:].replace("_", ".")))
    for fid, st, hand in EXTRACTED:
        add(fid, IMG / f"{fid}.jpg", "expert video (이번 ffmpeg 추출, 전이 구간)", "expert_video", "dev", st, hand, "VISIBLE", H,
            t=float(fid[4:].replace("_", ".")))
    for n, st, hand, vis in NOHAND:
        add(f"nohand_{n}", DEV / "s06_nohand_state_v1/images" / f"{n}.jpg", "iPhone s06 레버 각도 촬영 (dev/s06_nohand_state_v1)",
            "iphone", "dev", st, hand, vis, H + " (full frame: 헤드 닫힘 확인, 레버 각도 라벨은 기존 metadata)")
    for k, (st, hand, vis) in BENCHMARK.items():
        add(f"bench_{k}", BENCH / f"{k}.jpg", "iPhone static_spatial_v1 (benchmark 이미지, 라벨은 이 manifest의 head 상태)",
            "iphone", "regression", st, hand, vis, H + " (full frame + region overlay)")
    for split, keys in DERIVED_SOURCES.items():
        for key in keys:
            src = src_path(key)
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                for cname, (x0, y0, x1, y1) in DERIVED_SPECS.items():
                    if cname == "low_wide" and not key.startswith("bench"):
                        continue
                    cid = f"dc_{key.split(':')[1]}_{cname}"
                    W, Hh = im.size
                    im.crop((round(x0 * W), round(y0 * Hh), round(x1 * W), round(y1 * Hh))).save(IMG / f"{cid}.jpg", quality=92)
                    st, hand, vis = DERIVED_LABELS.get(cid, ("NOT_VISIBLE", "none", "CUT" if cname == "side" else "OUT"))
                    add(cid, IMG / f"{cid}.jpg", f"파생 crop ({cname}) — 원본 {rel(src)}", "derived_" + ("iphone" if not key.startswith("expert") else "expert_video"),
                        split, st, hand, vis, H + " (derived_review.jpg crop sheet)" if (DERIVED_REVIEWED or cid in DERIVED_LABELS) else "pending_review", derived_from=rel(src))
    shas, uniq, dups = {}, [], []
    for it in items:                                   # 같은 이미지가 여러 dev 폴더에 복사됨 → 첫 항목만 집계
        if it["sha256"] in shas:
            prev = shas[it["sha256"]]
            if prev["state_label"] != it["state_label"]:
                raise SystemExit(f"중복 이미지 라벨 불일치: {it['image_id']} vs {prev['image_id']}")
            dups.append({"dropped": it["image_id"], "kept": prev["image_id"], "path": it["path"]})
            continue
        shas[it["sha256"]] = it
        uniq.append(it)
    items = uniq
    doc = {"dataset_id": "state_head_visibility_v1", "created": time.strftime("%Y-%m-%d %H:%M:%S"),
           "purpose": "s05/s12 '헤드 완전히 닫힘' 후보 — visibility gate + state 실험. 원본 이미지·기존 라벨은 수정하지 않는다",
           "splits": {"dev": "정책·gate 결정", "regression": "평가 전용 (이미 여러 번 본 benchmark 이미지 — 독립 증거 아님)",
                      "holdout": "없음 — 기존 iPhone 이미지는 모두 이전 실험에서 사용됨"},
           "states": ["CLOSED", "OPEN", "PARTIAL", "NOT_VISIBLE", "AMBIGUOUS"], "sha256_duplicates_dropped": dups, "items": items}
    (OUT / "manifest.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sheet([it for it in items if it["image_id"].startswith("dc_")], OUT / "derived_review.jpg")
    print(len(items), "items", OUT / "manifest.json")


def sheet(items, out, w=200, h=230):
    from PIL import Image, ImageDraw, ImageOps
    n = len(items)
    cols = 8
    sh = Image.new("RGB", (w * cols, (h + 16) * ((n + cols - 1) // cols)), "white")
    for i, it in enumerate(items):
        with Image.open(AI / it["path"]) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((w, h))
            sh.paste(im, ((i % cols) * w, (i // cols) * (h + 16) + 16))
        ImageDraw.Draw(sh).text(((i % cols) * w + 2, (i // cols) * (h + 16) + 2), it["image_id"][3:30], fill="black")
    sh.save(out, quality=85)


def inventory():
    doc = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    rows = {}
    for it in doc["items"]:
        r = rows.setdefault(it["state_label"], {"n": 0, "by_split": {}, "by_viewpoint": {}, "hand_on_head": 0, "sources": set()})
        r["n"] += 1
        r["by_split"][it["split"]] = r["by_split"].get(it["split"], 0) + 1
        r["by_viewpoint"][it["viewpoint"]] = r["by_viewpoint"].get(it["viewpoint"], 0) + 1
        r["hand_on_head"] += it["hand"] == "on_head"
        r["sources"].add(it["source"].split(" (")[0].split(" —")[0])
    for k, r in rows.items():
        r["sources"] = sorted(r["sources"])
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    return rows


if __name__ == "__main__":
    {"build": build, "inventory": inventory}[sys.argv[1]]()
