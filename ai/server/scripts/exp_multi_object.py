"""E11 — 다물체 일반화: 네스프레소 외 물체(다이슨 드라이기·버즈 충전·프린터 조립)에서 전수자 영상 하나 → 수행자 도움이 되는가.

  ai/.venv/Scripts/python server/scripts/exp_multi_object.py [--skills dyson_auto buds_auto printer_auto] [--aug 3]

측정 (실제 모델, 앱 계층 그대로: store 승인 → 세션 → request_check / recognize)
  A. 초안 구조: 파이프라인 Step ↔ 사람 정답 Step(data/eval/gt_steps.json, 결과를 보기 전에 작성) 시간 겹침 매칭
     precision = 정답과 매칭된 Step / 전체 Step,  recall = 매칭된 정답 / 정답(optional 제외)
  B. 판정: AI 확인 Step마다 정답 Step의 완료 시각 frame(양성)과 시작 전 frame(음성) + 수행자 카메라 흉내 증강
     coverage = 양성에서 COMPLETE 비율,  FC = 음성에서 COMPLETE 비율 (0이어야 한다)
     ⚠ 전수자 영상에서 뽑은 frame이라 시점이 비슷하다 (PiP로 각도를 맞춘 경우에 해당 = 낙관적 상한)
  C. 장비 인식: 각 영상의 Step 중간 시각 frame + 증강 → 4개 Skill 중 무엇인가 (오인식 = 다른 Skill로 확정)
  D. 지연: 판정 latency p50/max
  E. Q&A: data/eval/qa_multi.json (결과 보기 전에 작성, gate 0.65 고정) — 정답 / 전수자 전달 / 지어냄
"""

import argparse
import io
import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.expert.media import frame_at  # noqa: E402
from whatnext.expert.review import approve_skill  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402
from whatnext.knowledge import Embedder  # noqa: E402
from whatnext.llm import GeminiClient, OpenAICompatClient  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.performer import CHECK_CAPS, build_real_check_service  # noqa: E402
from whatnext.qa import D1Answerability  # noqa: E402
from whatnext.recognition import SkillRecognizer  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.verifiers.router import SpecRegistry  # noqa: E402

GT = json.loads((AI / "server/data/eval/gt_steps.json").read_text(encoding="utf-8"))
STORE = AI / "server/data/store/skills"


def gt_key(sid):
    """모델 비교용 Skill(dyson_gem 등)은 같은 영상의 정답(dyson_auto)을 쓴다."""
    base = sid.split("_")[0]
    return sid if sid in GT else next(k for k in GT if not k.startswith("_") and k.split("_")[0] == base)


def overlap(a, b):
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def step_range(s):
    ev = s.get("evidence") or {}
    r = ev.get("observation_range") or ev.get("timestamps")
    return [float(r[0]), float(r[-1])] if r else [0.0, 0.0]


def match_steps(proc_steps, gt_steps):
    """각 파이프라인 Step → 정답 Step. 시간이 겹치는 후보 중 핵심어(kw)가 지시문·발화에 있는 것을 우선, 다음은 겹침 길이.
    (한 STT 문장 안의 두 절 '캡슐을 버려주고 / 뚜껑을 닫아주면'은 시간만으로 구분되지 않는다)"""
    out = []
    for s in proc_steps:
        r = step_range(s)
        text = f"{s.get('instruction', '')} {(s.get('evidence') or {}).get('source_speech', '')}"
        cands = [g for g in gt_steps if overlap(r, g["t"]) > 0]
        if not cands:
            out.append(None)
            continue
        best = max(cands, key=lambda g: (any(k in text for k in g.get("kw", [])), overlap(r, g["t"])))
        out.append(best["id"])
    return out


def augment(jpeg, rng):
    """수행자 손 카메라 흉내: 확대·이동, 회전, 밝기, 흐림, JPEG 재압축."""
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    w, h = im.size
    s = rng.uniform(0.78, 0.95)
    cw, ch = int(w * s), int(h * s)
    x0, y0 = rng.randint(0, w - cw), rng.randint(0, h - ch)
    im = im.crop((x0, y0, x0 + cw, y0 + ch)).rotate(rng.uniform(-7, 7), resample=Image.BILINEAR, fillcolor=(0, 0, 0))
    im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.8, 1.2))
    if rng.random() < 0.5:
        im = im.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 1.4)))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=rng.randint(65, 85))
    return b.getvalue()


def stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "p50": round(statistics.median(xs), 1), "max": round(xs[-1], 1)} if xs else {"n": 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", nargs="+", default=["dyson_auto", "buds_auto", "printer_auto"])
    ap.add_argument("--with-nespresso", action="store_true", help="인식 후보에 nespresso_auto 포함")
    ap.add_argument("--aug", type=int, default=3)
    ap.add_argument("--tag", default="")
    ap.add_argument("--no-qa", action="store_true")
    ap.add_argument("--no-selftest", action="store_true")
    ap.add_argument("--qa-set", default="qa_multi")
    ap.add_argument("--qa-gen", default="qwen35", help="Q&A 답 작성 모델: qwen35 | lfm3 | gemini:<model>")
    ap.add_argument("--no-glossary", action="store_true", help="(호환) 용어 사전 끄기 — 기본이 꺼짐")
    ap.add_argument("--glossary", action="store_true", help="용어 사전(질의 확장) 켜기")
    ap.add_argument("--manual-ref", action="store_true", help="승인 안 된 설명서 문단을 수행자 참고로 (E23 평가용, 기본 끔)")
    ap.add_argument("--approve-faq", action="store_true", help="FAQ 초안(근거 확인 통과분)을 전수자가 모두 승인했다고 가정 (낙관적 상한)")
    ap.add_argument("--embed", action="store_true", help="Q&A 의미 검색 (multilingual-e5-small)")
    ap.add_argument("--only", choices=("all", "check", "qa", "recog", "structure"), default="all")
    a = ap.parse_args()
    rng = random.Random(7)
    out = AI / "server/runs" / time.strftime(f"exp_e11_multi{a.tag}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    report = {"structure": {}, "check": {}, "recognition": {}, "latency": {}}

    # ---------- A. 구조 ----------
    for sid in a.skills:
        proc = json.loads((STORE / sid / "procedure.json").read_text(encoding="utf-8"))
        gts = GT[gt_key(sid)]["steps"]
        m = match_steps(proc["steps"], gts)
        need = [g["id"] for g in gts if not g.get("optional")]
        hit = {x for x in m if x}
        rows = [{"step_id": s["step_id"], "instruction": s["instruction"], "range": step_range(s), "gt": g,
                 "complete": s["criteria"]["complete"]} for s, g in zip(proc["steps"], m)]
        dup = len([x for x in m if x]) - len(hit)
        report["structure"][sid] = {"n_steps": len(m), "n_gt": len(need),
                                    "precision": round(sum(x is not None for x in m) / max(1, len(m)), 3),
                                    "recall": round(len(hit & set(need)) / len(need), 3), "duplicates": dup,
                                    "missing": sorted(set(need) - hit), "rows": rows}
        print(f"\n[A] {sid}: steps={len(m)} precision={report['structure'][sid]['precision']} "
              f"recall={report['structure'][sid]['recall']} dup={dup} missing={report['structure'][sid]['missing']}", flush=True)
        for r in rows:
            print(f"   {r['step_id']} [{r['range'][0]:.0f}-{r['range'][1]:.0f}] → {r['gt']}  {r['instruction']}  | {r['complete']}", flush=True)

    if a.only == "structure":
        return _save(out, report)
    # ---------- 모델 ----------
    procs = []
    LOCAL_GEN = {"qwen35": "qwen3.5-2b", "lfm3": "lfm3-vl-2b"}
    for name in ("d1-2b",) + ((LOCAL_GEN[a.qa_gen],) if not a.no_qa and a.qa_gen in LOCAL_GEN else ()):
        if not OpenAICompatClient(model_server.url(name)).health():
            procs.append(model_server.start(name, out / f"{name}.log"))
            model_server.wait_ready(name, procs[-1])
    try:
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        store = Store(Path(tempfile.mkdtemp(prefix="wn_e11_")))
        ids = list(a.skills) + (["nespresso_auto"] if a.with_nespresso else [])
        for sid in ids:
            store.import_skill_dir(STORE / sid)
            if a.no_glossary and (store.skill_dir(sid) / "knowledge/glossary.json").exists():
                (store.skill_dir(sid) / "knowledge/glossary.json").unlink()
            sk = store.read_json(sid, "skill.json")
            sk["status"] = "draft"
            sk.get("review", {}).pop("selftest", None)
            store.write_json(sid, "skill.json", sk)
        app = WhatNextApp(store, check_service=build_real_check_service(SpecRegistry([]), detector=det),
                          recognizer_factory=lambda: SkillRecognizer(det),
                          qa_llm=None if a.no_qa else (OpenAICompatClient(model_server.url(LOCAL_GEN[a.qa_gen]), model=LOCAL_GEN[a.qa_gen], timeout_s=8)
                                                       if a.qa_gen in LOCAL_GEN
                                                       else GeminiClient(a.qa_gen.split(":", 1)[1], min_interval_s=4.5, retries=6, timeout_s=60)),
                          qa_verifier=None if a.no_qa else D1Answerability(D1ServerClient(timeout_s=2)),
                          qa_embedder=Embedder(AI / "models/multilingual-e5-small") if a.embed else None,
                          qa_glossary=a.glossary and not a.no_glossary, qa_manual_reference=a.manual_ref)
        if a.approve_faq:
            for sid in ids:
                if store.read_json(sid, "knowledge/faq_draft.json"):
                    print("[faq]", sid, app.approve_faq(sid, {"all": True, "expert": "e19-sim"}), flush=True)
        for sid in ids:                          # 앱 경로 그대로 승인 (승인 직전 자체 검사 포함, --no-selftest면 생략)
            try:
                r = app.approve(sid, {"criteria_confirmed": True, "approver": "e11", "selftest": not a.no_selftest})
                st = r.get("selftest") or {}
                report.setdefault("selftest", {})[sid] = {"vetoed": st.get("vetoed"), "latency_s": st.get("latency_s"),
                                                          "steps": st.get("steps")}
                print(f"[selftest] {sid} vetoed={st.get('vetoed')} ({st.get('latency_s')}s)", flush=True)
            except Exception as e:  # noqa: BLE001
                print("approve 실패", sid, e, flush=True)
        app.warmup()
        lat = []

        # ---------- B. 판정 ----------
        for sid in (a.skills if a.only in ("all", "check") else []):
            if sid not in app.performer.skills:
                continue
            sk = app.performer.skills[sid]
            video = AI / GT[sid]["video"]
            gts = {g["id"]: g for g in GT[sid]["steps"]}
            proc = json.loads((STORE / sid / "procedure.json").read_text(encoding="utf-8"))
            m = dict(zip([s["step_id"] for s in proc["steps"]], match_steps(proc["steps"], GT[sid]["steps"])))
            rows = []
            for idx, st in enumerate(sk.steps):
                if st.capability not in CHECK_CAPS:
                    rows.append({"step_id": st.step_id, "capability": st.capability, "gt": m.get(st.step_id)})
                    continue
                g = gts.get(m.get(st.step_id))
                if g is None:
                    rows.append({"step_id": st.step_id, "capability": st.capability, "gt": None, "note": "정답 Step 없음 (지어낸 Step)"})
                    continue
                res = {"pos": [], "neg": []}
                for kind, t in (("pos", g["complete_t"]), ("neg", max(0.3, g["t"][0] - 0.5))):
                    if st.check_input == "window":
                        fps = (st.window or {}).get("fps", 4.0)
                        n = int((st.window or {}).get("seconds", 3.0) * fps)
                        base = [frame_at(video, max(0.0, t - (n - 1 - k) / fps)) for k in range(n)]
                        variants = [base]
                    else:
                        f = frame_at(video, t)
                        variants = [f] + [augment(f, rng) for _ in range(a.aug)]
                    for v in variants:
                        sess = app.performer.start_session(sid)
                        for _ in range(idx):
                            sess.next()
                        r = sess.request_check(v)
                        lat.append(r.get("latency_ms") or 0)
                        res[kind].append((r.get("ui") or {}).get("state") or r.get("status"))
                row = {"step_id": st.step_id, "capability": st.capability, "strategy": st.strategy, "gt": g["id"],
                       "criteria": list(st.completion_criteria), "pos": res["pos"], "neg": res["neg"],
                       "coverage": round(res["pos"].count("COMPLETE") / len(res["pos"]), 3),
                       "fc": round(res["neg"].count("COMPLETE") / len(res["neg"]), 3)}
                rows.append(row)
                print(f"[B] {sid}/{st.step_id} {st.capability}/{st.strategy} gt={g['id']} pos={res['pos']} neg={res['neg']}", flush=True)
            chk = [r for r in rows if "pos" in r]
            npos = sum(len(r["pos"]) for r in chk)
            nneg = sum(len(r["neg"]) for r in chk)
            report["check"][sid] = {
                "n_steps": len(sk.steps), "n_ai_steps": len(chk),
                "capabilities": {c: sum(s.capability == c for s in sk.steps) for c in {s.capability for s in sk.steps}},
                "coverage": f"{sum(r['pos'].count('COMPLETE') for r in chk)}/{npos}",
                "false_complete": f"{sum(r['neg'].count('COMPLETE') for r in chk)}/{nneg}", "rows": rows}
            print(f"[B] {sid} 합계 coverage={report['check'][sid]['coverage']} FC={report['check'][sid]['false_complete']}", flush=True)

        # ---------- C. 인식 ----------
        # ---------- E. Q&A ----------
        qset = json.loads((AI / f"server/data/eval/{a.qa_set}.json").read_text(encoding="utf-8"))
        qa_lat = []
        for sid in (a.skills if a.only in ("all", "qa") and not a.no_qa else []):
            if sid not in qset or sid not in app.performer.skills:
                continue
            first = app.performer.skills[sid].steps[0].step_id
            rows = []
            for q in qset[sid]:
                r = app.qa.ask(sid, first, q["q"])
                qa_lat.append(r.get("latency_ms") or 0)
                ans = r["status"] == "ANSWERED"
                if q["answerable"]:
                    verdict = "correct" if ans and any(k in (r.get("answer") or "") for k in q["kw"]) else ("escalated" if not ans else "wrong")
                    if verdict == "escalated" and r.get("related") and any(k in r["related"]["text"] for k in q["kw"]):
                        verdict = "escalated_with_related"      # 전수자에게 보내고, 맞는 전수자 원문을 참고로 보여 줌
                else:
                    verdict = "escalated_ok" if not ans else "hallucinated"
                rows.append({"q": q["q"], "answerable": q["answerable"], "status": r["status"], "answer": r.get("answer"),
                             "mode": r.get("mode"), "answerability": r.get("answerability"), "support": r.get("answer_support"),
                             "verdict": verdict, "latency_ms": r.get("latency_ms"), "related": r.get("related"),
                             "reference_info": r.get("reference_info")})
                print(f"[E] {sid} {verdict:12s} p={r.get('answerability')} | {q['q']} → {(r.get('answer') or '')[:70]}"
                      + (f"  📘 {r['reference_info']['text'][:90]}" if r.get("reference_info") else ""), flush=True)
            n_a = sum(q["answerable"] for q in qset[sid])
            report.setdefault("qa", {})[sid] = {
                "correct": f"{sum(x['verdict'] == 'correct' for x in rows)}/{n_a}",
                "escalated_ok": f"{sum(x['verdict'] == 'escalated_ok' for x in rows)}/{len(rows) - n_a}",
                "hallucinated": sum(x["verdict"] == "hallucinated" for x in rows), "wrong": sum(x["verdict"] == "wrong" for x in rows),
                "related_helpful": sum(x["verdict"] == "escalated_with_related" for x in rows),
                "related_on_unanswerable": sum((not x["answerable"]) and bool(x.get("related")) for x in rows),
                "rows": rows}
            q_ = report['qa'][sid]
            print(f"[E] {sid} 합계 {q_['correct']} 정답, {q_['escalated_ok']} 전달, 지어냄 {q_['hallucinated']}, 오답 {q_['wrong']}, "
                  f"참고 원문 도움 {q_['related_helpful']}, 답 없는 질문에 참고 표시 {q_['related_on_unanswerable']}", flush=True)
        report["latency"]["qa"] = stats(qa_lat)

        if a.only not in ("all", "recog"):
            raise SystemExit(_save(out, report))
        rec = app._get_recognizer()
        report["recognition"]["enrolled"] = {k: len(v["hists"]) for k, v in rec.skills.items()}
        conf = {}
        for sid in a.skills + (["nespresso_auto"] if a.with_nespresso else []):
            video = AI / (GT[sid]["video"] if sid in GT else "test/inputs/test1_nespressoMachine.mp4")
            ts = [sum(g["t"]) / 2 for g in GT[sid]["steps"]] if sid in GT else [20, 50, 80, 110, 140]
            got = []
            for t in ts:
                f = frame_at(video, t)
                for v in [f, augment(f, rng)]:
                    r = rec.recognize(v)
                    got.append(r["skill_id"] or ("AMBIGUOUS" if r["ambiguous"] else "NONE"))
            conf[sid] = {k: got.count(k) for k in set(got)}
            print(f"[C] {sid}: {conf[sid]}", flush=True)
        report["recognition"]["confusion"] = conf
        report["latency"]["check"] = stats(lat)
    finally:
        for p in procs:
            p.terminate()
    _save(out, report)


def _save(out, report):
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("→", out)
    return 0


if __name__ == "__main__":
    main()
