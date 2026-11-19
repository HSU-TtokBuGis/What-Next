"""E15 — 수행자 판정 모델 비교 (같은 사진·같은 자동 기준·같은 정책): 네스프레소 iPhone 104장(독립) + 새 물체 3개.

  ai/.venv/Scripts/python server/scripts/exp_model_bench.py build               # 평가 이미지 고정 (한 번)
  ai/.venv/Scripts/python server/scripts/exp_model_bench.py run d1 qwen8b qwen35 lfm3 smolvlm gemini [--modes full crop]
  ai/.venv/Scripts/python server/scripts/exp_model_bench.py report

판정 정책: 생성형 VLM = {"state": complete|not_complete|unsure, "confidence"} → complete & conf ≥ 0.8 이면 COMPLETE.
           d1-2B = choice 확률, COMPLETE 선택지가 1위이고 p ≥ 0.8 (server 운영 정책과 같음).
입력: full(화면 전체) / crop(GDINO가 수행자 사진에서 Step 대상 target_en을 찾아 25% 여백으로 자름, 못 찾으면 전체).
지표: coverage(양성 중 COMPLETE), FC(음성 중 COMPLETE), AUC(확신 점수 순위), 지연 p50.
새 물체 사진은 전수자 영상에서 뽑았다 (정답 Step 완료 시각 = 양성, 시작 전 = 음성, 증강 3) → 전수자 시점에 가까운 조건.
"""

import argparse
import io
import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

OUT = AI / "server/runs/e15_bench"
DATA = OUT / "data"
POLICY = 0.8
SCHEMA = {"type": "object", "properties": {"state": {"type": "string", "enum": ["complete", "not_complete", "unsure"]},
                                           "confidence": {"type": "number"}}, "required": ["state", "confidence"]}
PROMPT = """작업 지시: {instruction}
완료 기준: {criteria}

사진은 수행자의 휴대폰 카메라 화면이다. 지금 이 사진에서 완료 기준이 이미 충족된 상태인가?
- 기준의 모든 조건이 사진에서 분명히 보일 때만 complete.
- 작업 전이거나 조건 중 하나라도 보이지 않으면 not_complete. 판단할 수 없으면 unsure.
confidence는 그 판단의 확신(0~1). JSON만: {{"state": "...", "confidence": 0.0}}"""


# ---------------------------------------------------------------- dataset
def build_variant(tag, suffix):
    """같은 사진·정답에 기준 문구만 다른 초안(예: Gemini 초안 *_gem)에서 가져온 manifest_<tag>.json (E16: 초안 품질 = 판정 결과)."""
    from exp_multi_object import GT, STORE, match_steps
    items = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    gtmap = {}
    for base in ("nespresso", "dyson", "buds", "printer"):
        sid = f"{base}_{suffix}"
        proc = json.loads((STORE / sid / "procedure.json").read_text(encoding="utf-8"))
        gk = f"{base}_auto"
        for s, gid in zip(proc["steps"], match_steps(proc["steps"], GT[gk]["steps"])):
            if gid and (gk, gid) not in gtmap:
                gtmap[(gk, gid)] = s
    # 원래 manifest의 auto Step → 정답 Step → 다른 초안의 Step
    auto_to_gt = {}
    for base in ("nespresso", "dyson", "buds", "printer"):
        gk = f"{base}_auto"
        proc = json.loads((STORE / gk / "procedure.json").read_text(encoding="utf-8"))
        for s, gid in zip(proc["steps"], match_steps(proc["steps"], GT[gk]["steps"])):
            auto_to_gt[(gk, s["step_id"])] = gid
    out, miss = [], 0
    for it in items:
        gid = auto_to_gt.get((it["skill"], it["step"]))
        s = gtmap.get((it["skill"], gid))
        if s is None or not s["criteria"]["complete"]:
            miss += 1
            continue
        out.append({**it, "instruction": s["instruction"], "criteria": s["criteria"]["complete"], "criteria_from": f"{it['skill'].split('_')[0]}_{suffix}"})
    (OUT / f"manifest_{tag}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(tag, "items", len(out), "missing", miss)


def build():
    from exp_multi_object import GT, STORE, augment, match_steps
    from exp_reference_compare import samples
    from whatnext.expert.media import frame_at
    DATA.mkdir(parents=True, exist_ok=True)
    items = []
    e9 = sorted((AI / "server/runs").glob("exp_e9_auto_criteria_nespresso_anchored_norefine_*"))[-1]
    rows = json.loads((e9 / "rows.json").read_text(encoding="utf-8"))
    pairs = json.loads((e9 / "summary.json").read_text(encoding="utf-8"))["pairs"]
    paths = {s["id"]: s["path"] for s in samples()}
    nproc = json.loads((STORE / "nespresso_auto/procedure.json").read_text(encoding="utf-8"))
    nby = {s["step_id"]: s for s in nproc["steps"]}
    for r in rows:
        st = nby[pairs[r["step"]]["auto_step"]]
        f = DATA / f"nes_{r['id'].replace('@', '_')}.jpg"
        if not f.exists():          # iPhone 사진은 EXIF 회전(6)으로 저장돼 있다 → 바로 세워 저장 (모델에 옆으로 누운 사진을 주지 않는다)
            from PIL import Image, ImageOps
            im = ImageOps.exif_transpose(Image.open(paths[r["id"]])).convert("RGB")
            im.thumbnail((1600, 1600))
            im.save(f, "JPEG", quality=92)
        items.append({"id": r["id"], "set": "nespresso_iphone", "skill": "nespresso_auto", "step": st["step_id"], "pos": r["pos"],
                      "file": f.name, "instruction": st["instruction"], "criteria": st["criteria"]["complete"],
                      "target_en": [x for x in ((st.get("visual_target") or {}).get("name_en"), "coffee machine") if x],
                      "d1_e9_p": r["p_auto"]})
    rng = random.Random(7)
    for sid in ("dyson_auto", "buds_auto", "printer_auto"):
        proc = json.loads((STORE / sid / "procedure.json").read_text(encoding="utf-8"))
        skill = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
        gts = {g["id"]: g for g in GT[sid]["steps"]}
        video = AI / GT[sid]["video"]
        for s, gid in zip(proc["steps"], match_steps(proc["steps"], GT[sid]["steps"])):
            if gid is None or s["verification"]["type"] not in ("static_state", "spatial_relation") or not s["criteria"]["complete"]:
                continue
            g = gts[gid]
            for kind, t in (("pos", g["complete_t"]), ("neg", max(0.3, g["t"][0] - 0.5))):
                base = frame_at(video, t)
                for k, v in enumerate([base] + [augment(base, rng) for _ in range(3)]):
                    iid = f"{sid}:{s['step_id']}:{kind}:{k}"
                    f = DATA / (iid.replace(":", "_") + ".jpg")
                    f.write_bytes(v)
                    items.append({"id": iid, "set": "new_objects", "skill": sid, "step": s["step_id"], "pos": kind == "pos",
                                  "file": f.name, "instruction": s["instruction"], "criteria": s["criteria"]["complete"],
                                  "target_en": [x for x in ((s.get("visual_target") or {}).get("name_en"), skill.get("equipment_en")) if x],
                                  "capability": (skill["steps"].get(s["step_id"]) or {}).get("capability")})
    (OUT / "manifest.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print("items", len(items), {k: sum(i["set"] == k for i in items) for k in ("nespresso_iphone", "new_objects")})


# ---------------------------------------------------------------- backends
def parse_state(text):
    try:
        d = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        return d.get("state"), float(d.get("confidence") or 0)
    except Exception:  # noqa: BLE001
        t = (text or "").lower()
        st = "not_complete" if "not_complete" in t or "not complete" in t else ("complete" if "complete" in t else "unsure")
        return st, 0.5


class VLMBackend:
    def __init__(self, client, name):
        self.client, self.name = client, name

    def judge(self, img_bytes, it):
        from whatnext.llm import complete_json
        try:
            d = complete_json(self.client, PROMPT.format(instruction=it["instruction"], criteria=" / ".join(it["criteria"])),
                              SCHEMA, images=[img_bytes], max_tokens=120)
            st, conf = d.get("state"), float(d.get("confidence") or 0)
        except Exception as e:  # noqa: BLE001
            return {"state": "error", "conf": 0.0, "score": 0.0, "error": str(e)[:120]}
        score = conf if st == "complete" else (0.0 if st == "not_complete" else 0.3 * conf)
        return {"state": st, "conf": conf, "score": score, "complete": st == "complete" and conf >= POLICY}


REF_PROMPT = """사진 3장: (1) 전수자가 이 단계를 하기 전 장면, (2) 전수자가 이 단계를 끝낸 장면, (3) 지금 수행자의 휴대폰 화면.
카메라 각도·거리·배경은 달라도 된다. 장비의 **상태**만 비교한다.
작업 지시: {instruction}
완료 기준: {criteria}

(3)의 상태가 (2) 완료 장면과 같은 상태인가, 아니면 (1) 작업 전 상태인가?
- (2)처럼 완료 기준이 분명히 충족되어 있으면 complete, (1)처럼 아직이면 not_complete, 판단할 수 없으면 unsure.
JSON만: {{"state": "...", "confidence": 0.0}}"""


class RefVLMBackend(VLMBackend):
    """전수자 시연 장면(작업 전·완료)을 함께 보여 주는 판정 (SAVA-X·in-context 예시 방향, E21)."""

    def judge(self, img_bytes, it):
        from whatnext.llm import complete_json
        rd = AI / "server/data/store/skills" / it["skill"] / "reference_frames"
        before, done = rd / f"{it['step']}_before.jpg", rd / f"{it['step']}.jpg"
        if not (before.is_file() and done.is_file()):
            return {"state": "error", "conf": 0.0, "score": 0.0, "error": "참고 장면 없음"}
        try:
            d = complete_json(self.client, REF_PROMPT.format(instruction=it["instruction"], criteria=" / ".join(it["criteria"])),
                              SCHEMA, images=[before.read_bytes(), done.read_bytes(), img_bytes], max_tokens=120)
            st, conf = d.get("state"), float(d.get("confidence") or 0)
        except Exception as e:  # noqa: BLE001
            return {"state": "error", "conf": 0.0, "score": 0.0, "error": str(e)[:120]}
        score = conf if st == "complete" else (0.0 if st == "not_complete" else 0.3 * conf)
        return {"state": st, "conf": conf, "score": score, "complete": st == "complete" and conf >= POLICY}


class D1Backend:
    name = "d1"

    def __init__(self):
        from exp_selfcal import CHOICES, p_complete
        from whatnext.d1_verifier import D1ServerClient
        from whatnext.verifiers.choice_models import D1ChoiceModel
        self.m, self.CH, self.pc = D1ChoiceModel(D1ServerClient(timeout_s=20)), CHOICES, p_complete

    def judge(self, img_bytes, it):
        from PIL import Image
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        im.thumbnail((768, 768))
        state = f"작업 단계: {it['instruction']}\n완료 기준: {' / '.join(it['criteria'])}\n사진은 지금 수행자 카메라 화면이다. 사진의 상태만 판단한다."
        try:
            p = self.pc(self.m.decide(im, state, "현재 상태에 가장 잘 맞는 선택지 하나를 고른다.", self.CH)["probabilities"])
        except Exception as e:  # noqa: BLE001
            return {"state": "error", "score": 0.0, "error": str(e)[:120]}
        return {"state": "complete" if p >= POLICY else "other", "score": p, "complete": p >= POLICY}


class SmolVLMBackend:
    name = "smolvlm"

    def __init__(self):
        import glob

        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor
        path = glob.glob(str(Path.home() / ".cache/huggingface/hub/models--HuggingFaceTB--SmolVLM2-500M-Video-Instruct/snapshots/*"))[0]
        self.torch = torch
        self.proc = AutoProcessor.from_pretrained(path)
        self.model = AutoModelForImageTextToText.from_pretrained(path, torch_dtype=torch.float16).to("cuda").eval()

    def judge(self, img_bytes, it):
        from PIL import Image
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        text = PROMPT.format(instruction=it["instruction"], criteria=" / ".join(it["criteria"]))
        msgs = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": text}]}]
        prompt = self.proc.apply_chat_template(msgs, add_generation_prompt=True)
        x = self.proc(text=prompt, images=[im], return_tensors="pt").to("cuda", self.torch.float16)
        with self.torch.inference_mode():
            out = self.model.generate(**x, max_new_tokens=40, do_sample=False)
        txt = self.proc.batch_decode(out[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0]
        st, conf = parse_state(txt)
        score = conf if st == "complete" else 0.0
        return {"state": st, "conf": conf, "score": score, "complete": st == "complete" and conf >= POLICY, "raw": txt[:80]}


def make_backend(name, procs, out):
    import model_server
    from whatnext.llm import GeminiClient, OpenAICompatClient
    srv = {"qwen8b": "qwen3-vl-8b", "qwen35": "qwen3.5-2b", "lfm3": "lfm3-vl-2b", "d1": "d1-2b",
           "lfm3ref": "lfm3-vl-2b", "qwen8bref": "qwen3-vl-8b"}.get(name)
    if srv:
        if not OpenAICompatClient(model_server.url(srv)).health():
            procs.append(model_server.start(srv, out / f"{srv}.log"))
            model_server.wait_ready(srv, procs[-1])
        if name == "d1":
            return D1Backend()
        if name.endswith("ref"):
            return RefVLMBackend(OpenAICompatClient(model_server.url(srv), model=srv, timeout_s=60, image_max_edge=640), name)
        return VLMBackend(OpenAICompatClient(model_server.url(srv), model=srv, timeout_s=60, image_max_edge=768), name)
    if name == "smolvlm":
        return SmolVLMBackend()
    if name.startswith("gemini"):
        model = name.split(":", 1)[1] if ":" in name else "gemini-3.5-flash-lite"
        return VLMBackend(GeminiClient(model, min_interval_s=4.5, retries=6, timeout_s=60), name)
    raise ValueError(name)


# ---------------------------------------------------------------- run / report
def run(names, modes, sets, variant=""):
    from whatnext.fewshot import crop_target, open_rgb
    mf = OUT / (f"manifest_{variant}.json" if variant else "manifest.json")
    items = [i for i in json.loads(mf.read_text(encoding="utf-8")) if i["set"] in sets]
    det = None
    if "crop" in modes:
        from whatnext.gdino_detector import GroundingDinoDetector
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        crops = {}
        for it in items:
            im, info = crop_target(open_rgb(str(DATA / it["file"])), det, it["target_en"])
            b = io.BytesIO()
            im.save(b, "JPEG", quality=90)
            crops[it["id"]] = (b.getvalue(), info)
        del det
        import torch
        torch.cuda.empty_cache()
    for name in names:
        procs = []
        try:
            be = make_backend(name, procs, OUT)
            for mode in modes:
                f = OUT / f"res_{name.replace(':', '_')}_{mode}{'__' + variant if variant else ''}.jsonl"
                done = set()
                if f.exists():
                    done = {json.loads(x)["id"] for x in f.read_text(encoding="utf-8").splitlines() if x.strip()}
                with open(f, "a", encoding="utf-8") as fo:
                    for n, it in enumerate(items):
                        if it["id"] in done:
                            continue
                        img = crops[it["id"]][0] if mode == "crop" else (DATA / it["file"]).read_bytes()
                        t0 = time.perf_counter()
                        r = be.judge(img, it)
                        r.update(id=it["id"], ms=round((time.perf_counter() - t0) * 1000), mode=mode,
                                 crop=(crops[it["id"]][1] if mode == "crop" else None))
                        fo.write(json.dumps(r, ensure_ascii=False) + "\n")
                        fo.flush()
                        if n % 25 == 0:
                            print(name, mode, n, len(items), r.get("state"), r.get("ms"), flush=True)
        finally:
            for p in procs:
                p.terminate()
                p.wait(30)


def auc(pos, neg):
    if not pos or not neg:
        return None
    return round(sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg)), 3)


def report():
    items = {i["id"]: i for i in json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))}
    table = {}
    for f in sorted(OUT.glob("res_*.jsonl")):
        key = f.stem[4:]
        rs = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        for st in ("nespresso_iphone", "new_objects"):
            sub = [r for r in rs if items[r["id"]]["set"] == st]
            if not sub:
                continue
            P = [r for r in sub if items[r["id"]]["pos"]]
            N = [r for r in sub if not items[r["id"]]["pos"]]
            per_skill = {}
            for sk in sorted({items[r["id"]]["skill"] for r in sub}):
                ps = [r for r in P if items[r["id"]]["skill"] == sk]
                ns = [r for r in N if items[r["id"]]["skill"] == sk]
                per_skill[sk] = f"{sum(bool(r.get('complete')) for r in ps)}/{len(ps)} · FC {sum(bool(r.get('complete')) for r in ns)}/{len(ns)}"
            table.setdefault(st, {})[key] = {
                "coverage": f"{sum(bool(r.get('complete')) for r in P)}/{len(P)}",
                "fc": f"{sum(bool(r.get('complete')) for r in N)}/{len(N)}",
                "auc": auc([r.get("score", 0) for r in P], [r.get("score", 0) for r in N]),
                "errors": sum(r.get("state") == "error" for r in sub),
                "ms_p50": round(statistics.median([r["ms"] for r in sub])), "per_skill": per_skill}
    print(json.dumps(table, ensure_ascii=False, indent=1))
    (OUT / "report.json").write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("build", "build-variant", "run", "report"))
    ap.add_argument("--variant", default="", help="manifest_<variant>.json 사용 (예: gem = Gemini 초안 기준)")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--modes", nargs="+", default=["full", "crop"])
    ap.add_argument("--sets", nargs="+", default=["nespresso_iphone", "new_objects"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    {"build": lambda: build(), "build-variant": lambda: build_variant(a.variant, a.variant),
     "run": lambda: run(a.names, a.modes, a.sets, a.variant), "report": lambda: report()}[a.cmd]()


if __name__ == "__main__":
    main()
