"""E26 — 화면 영역 표시(Visual Target) 평가 세트 만들기.

  ai/.venv/Scripts/python server/scripts/exp_target_build.py

Skill 4개의 모든 Step에 대해
- ref  : 전수자 완료 장면(reference_frames/sNN.jpg) — 영역을 '정의'하는 이미지
- live : 같은 영상의 다른 시각 2장 (Step 시작 +1 s, 시작과 완료 장면의 중간) — 수행자 화면 근사
을 runs/e26_target/에 모으고, 사람이 정답 상자를 적을 수 있게 10% 격자를 그린 확인용 시트를 만든다.
정답은 runs/e26_target/gt.json {image_id: [x0,y0,x1,y1] (0~1) | null(안 보임)} 에 적는다.
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_multi_object import GT, match_steps  # noqa: E402

SKILLS = ["nespresso_auto", "dyson_auto", "buds_auto", "printer_auto"]
OUT = AI / "server/runs/e26_target"
FPS = 4


def grid(im, label):
    im = im.copy().convert("RGB")
    im.thumbnail((520, 520))
    d = ImageDraw.Draw(im)
    w, h = im.size
    try:
        f = ImageFont.truetype("arial.ttf", 13)
    except OSError:
        f = ImageFont.load_default()
    for i in range(1, 10):
        x, y = w * i / 10, h * i / 10
        col = (255, 0, 0) if i == 5 else (255, 255, 0)
        d.line([(x, 0), (x, h)], fill=col, width=1)
        d.line([(0, y), (w, y)], fill=col, width=1)
        d.text((x + 2, 2), str(i), fill=(255, 0, 0), font=f)
        d.text((2, y + 2), str(i), fill=(255, 0, 0), font=f)
    d.rectangle([0, h - 20, w, h], fill=(0, 0, 0))
    d.text((4, h - 18), label, fill=(255, 255, 255), font=f)
    return im


def main():
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    (OUT / "sheets").mkdir(exist_ok=True)
    items = []
    for sid in SKILLS:
        sd = AI / "server/data/store/skills" / sid
        proc = json.loads((sd / "procedure.json").read_text(encoding="utf-8"))
        skill = json.loads((sd / "skill.json").read_text(encoding="utf-8"))
        gts = GT[sid]["steps"]
        gby = {g["id"]: g for g in gts}
        gid = match_steps(proc["steps"], gts)
        frames = sorted((AI / "server/runs/e25_frames" / sid).glob("f*.jpg"))
        for st, g_id in zip(proc["steps"], gid):
            vt = st.get("visual_target") or {}
            base = {"sid": sid, "step": st["step_id"], "name": vt.get("name"), "name_en": vt.get("name_en"),
                    "where": vt.get("where"), "instruction": st["instruction"],
                    "capability": (skill["steps"].get(st["step_id"]) or {}).get("capability"),
                    "equipment_en": proc["source"].get("equipment_en")}
            ref = sd / "reference_frames" / f"{st['step_id']}.jpg"
            if not ref.is_file():
                continue
            iid = f"{sid}__{st['step_id']}__ref"
            Image.open(ref).convert("RGB").save(OUT / "img" / f"{iid}.jpg", quality=92)
            items.append({**base, "id": iid, "kind": "ref"})
            g = gby.get(g_id)
            if g:
                t0, tc = g["t"][0], g["complete_t"]
                for tag, t in (("start", t0 + 1.0), ("mid", (t0 + tc) / 2)):
                    f = frames[min(len(frames) - 1, int(t * FPS))]
                    lid = f"{sid}__{st['step_id']}__{tag}"
                    Image.open(f).convert("RGB").save(OUT / "img" / f"{lid}.jpg", quality=92)
                    items.append({**base, "id": lid, "kind": "live", "t": round(t, 2), "ref_id": iid})
    (OUT / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    # 확인용 시트: Step마다 [ref, start, mid] 한 줄
    by_step = {}
    for it in items:
        by_step.setdefault((it["sid"], it["step"]), []).append(it)
    for (sid, step), its in by_step.items():
        ims = [grid(Image.open(OUT / "img" / f"{it['id']}.jpg"), f"{it['id'].split('__')[2]} | {it['name']}({it['name_en']})")
               for it in its]
        W, H = sum(i.width for i in ims) + 8 * (len(ims) - 1), max(i.height for i in ims)
        sheet = Image.new("RGB", (W, H), "white")
        x = 0
        for i in ims:
            sheet.paste(i, (x, 0))
            x += i.width + 8
        sheet.save(OUT / "sheets" / f"{sid}__{step}.jpg", quality=90)
    print(len(items), "items,", len(by_step), "steps →", OUT)


if __name__ == "__main__":
    main()
