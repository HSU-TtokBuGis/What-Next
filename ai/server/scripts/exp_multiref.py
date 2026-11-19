"""E30a — 전수자 완료 장면을 여러 장으로: 완료 장면을 시점 변형(확대·이동·회전)한 기준 몇 장을 더해 자기 보정 판정이
수행자 시점 차이에 덜 흔들리는가. (같은 영상의 다른 시각 프레임은 평가 화면과 겹칠 수 있어 쓰지 않는다)

E27b rows(AI 확인 Step, 시점 4종)의 U(작업 전 등록 화면)·F(판정 화면)를 다시 임베딩하고
  sc = max cos(F, {C, C_aug...}),  sn = max cos(F, {U, B, B_aug...})  → sc − sn > margin  (그리고 1 − cos(F,U) > 0.02)
평가용 phone 변형(회전 12°, 0.66배 영역)과 겹치지 않게 기준 변형은 회전 ±6°, 0.85배 영역(작업 위치 쪽)으로 만든다.

  ai/.venv/Scripts/python server/scripts/exp_multiref.py --rows <e27b rows.json>
"""

import argparse
import io
import json
import sys
import time
from pathlib import Path

from PIL import Image

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_pair_verify import VIEWS  # noqa: E402
from exp_stream_walk import FPS  # noqa: E402

STORE = AI / "server/runs/mobile_store/skills"


def augment(im, box=None):
    """기준 변형 4장: 작업 위치 쪽 0.85배 확대, 좌·우로 치우친 0.85배, 회전 ±6°."""
    w, h = im.size
    cx, cy = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else (0.5, 0.5)
    out = []
    for dx in (0.0, -0.08, 0.08):
        s = 0.85
        x0 = min(max(cx + dx - s / 2, 0), 1 - s)
        y0 = min(max(cy - s / 2, 0), 1 - s)
        out.append(im.crop((int(x0 * w), int(y0 * h), int((x0 + s) * w), int((y0 + s) * h))).resize((w, h), Image.BILINEAR))
    for ang in (-6, 6):
        out.append(im.rotate(ang, resample=Image.BILINEAR))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    a = ap.parse_args()
    from whatnext.fewshot import DinoEmbedder
    dino = DinoEmbedder(AI / "models/dinov2-base")
    enc = lambda ims: dino.encode(ims)  # noqa: E731
    rows = [r for r in json.loads(Path(a.rows).read_text(encoding="utf-8")) if r["cap"] == "AI_ASSIST"]
    frames = {sid: sorted((AI / "server/runs/e25_frames" / sid).glob("f*.jpg")) for sid in {r["skill"] for r in rows}}
    refs = {}
    for sid in frames:
        sk = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
        for st, b in sk["steps"].items():
            C, B = STORE / sid / "reference_frames" / f"{st}.jpg", STORE / sid / "reference_frames" / f"{st}_before.jpg"
            if not C.is_file():
                continue
            t = (sk.get("targets") or {}).get((b.get("target") or {}).get("region") or "")
            box = t["box"] if t and t.get("status") == "confirmed" else None
            cim, bim = Image.open(C).convert("RGB"), Image.open(B).convert("RGB") if B.is_file() else None
            e = {"C": enc([cim])[0], "Caug": enc(augment(cim, box))}
            if bim is not None:
                e["B"], e["Baug"] = enc([bim])[0], enc(augment(bim, box))
            refs[(sid, st)] = e

    def img(sid, t, view):
        fr = frames[sid]
        return Image.open(io.BytesIO(VIEWS[view](fr[min(len(fr) - 1, int(t * FPS))].read_bytes()))).convert("RGB")
    out = []
    for r in rows:
        e = refs.get((r["skill"], r["step"]))
        if e is None:
            continue
        F, U = enc([img(r["skill"], r["t"], r["view"]), img(r["skill"], r["t_u"], r["view"])])
        cU = float(F @ U)
        rec = {k: r[k] for k in ("skill", "step", "view", "label", "t")}
        rec["change"] = 1 - cU
        sB = float(F @ e["B"]) if "B" in e else -1
        rec["single"] = float(F @ e["C"]) - max(cU, sB)
        cmax = max(float(F @ e["C"]), float((e["Caug"] @ F).max()))
        bmax = max(sB, float((e["Baug"] @ F).max()) if "Baug" in e else -1)
        rec["multi"] = cmax - max(cU, bmax)                 # 완료·시작 전 모두 변형 추가 (대칭)
        rec["multi_c"] = cmax - max(cU, sB)                 # 완료만 변형 추가
        out.append(rec)
    d = AI / "server/runs" / time.strftime("e30a_multiref_%Y%m%d_%H%M%S")
    d.mkdir(parents=True)
    (d / "rows.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print("방식 | margin | 완료 직후 | 아직 안 함 | 동작 중 | phone 완료 | phone 아직 안 함")
    for key in ("single", "multi", "multi_c"):
        for m in (0.0, 0.02, 0.04):
            ok = lambda x: x[key] > m and x["change"] > 0.02  # noqa: E731
            c = [f"{sum(ok(x) for x in out if x['label'] == lab)}/{sum(1 for x in out if x['label'] == lab)}" for lab in ("pos", "notdone", "during")]
            c += [f"{sum(ok(x) for x in out if x['label'] == lab and x['view'] == 'phone')}" for lab in ("pos", "notdone")]
            print(f"{key} | {m} | " + " | ".join(c))
    print("out:", d)


if __name__ == "__main__":
    main()
