"""Stage A — 관찰. 영상을 '발화 문장 + 무발화 대기 구간' 단위로 나누고, 단위마다 무엇이 화면에서 바뀌었는지 기록한다.

  units = speech_units(transcript, duration, activity)      # 발화 문장(STT) = Step 경계의 1차 근거, 긴 무발화 = 대기 구간
  obs   = LocalVLMObserver(client, video).observe(units)     # 로컬 VLM: 단위별 keyframe 4장 → 전/후 상태 JSON
  obs   = GeminiObserver(client).observe(video, transcript)  # Gemini: 영상+오디오 전체 (STT 시각을 함께 주어 정렬)
  obs   = ReplayObserver(path).observe(...)                  # 기록된 관찰 재사용 (오프라인 데모·회귀)

관찰 하나 = {"id", "t_start", "t_end", "action_t", "speech", "target", "action", "before", "after", "visible", "kind",
             "source": "SPOKEN+OBSERVED" | "OBSERVED" | "SPOKEN"}
- kind: "speech"(발화 문장 구간) | "wait"(말 없이 화면만 변하는 구간: 예열 깜빡임, 추출 중)
- SPOKEN/OBSERVED 분리(v1 교훈): 말한 내용(speech)과 화면에서 확인한 내용(before/after)을 섞지 않는다.

근거 사례: ShowHowTo(CVPR 2025)·DenseStep2M — ASR 문장 시각으로 단계를 나누고 keyframe을 연결.
           v1 Gemini 실험 — 발화 없는 시간 변화(깜빡임 멈춤, 추출 종료)는 화면 관찰로만 잡힌다 → wait 단위가 필요.
"""

import json
from pathlib import Path

from ..llm import complete_json
from . import media

OBS_SCHEMA = {
    "type": "object",
    "properties": {
        "target": {"type": "string", "description": "작업 대상 부품/물체 이름 (한국어)"},
        "target_en": {"type": "string", "description": "같은 대상의 짧은 영어 이름 (물체 검출용, 예: cup, lever, cable, button, case)"},
        "action": {"type": "string", "description": "화면에서 보인 행동. 보이지 않으면 빈 문자열"},
        "before": {"type": "string", "description": "첫 장면의 대상 상태"},
        "after": {"type": "string", "description": "마지막 장면의 대상 상태 (행동이 아니라 결과 상태)"},
        "visible": {"type": "boolean", "description": "말한 행동/변화가 화면에서 실제로 확인되는가"},
        "temporal_change": {"type": "string", "description": "시간에 따라 반복·지속되는 변화 (깜빡임, 흐름 등). 없으면 빈 문자열"},
    },
    "required": ["target", "target_en", "action", "before", "after", "visible", "temporal_change"],
}

OBS_PROMPT = """너는 작업 교육 영상을 관찰하는 기록자다. 사진 {n}장은 같은 영상의 {t0:.1f}초~{t1:.1f}초 구간을 시간 순서로 뽑은 것이다.
이 구간의 전수자 발화: "{speech}"

규칙
- 발화 내용을 그대로 옮기지 말고, 사진에서 실제로 보이는 것만 before/after/action에 쓴다.
- after는 마지막 사진에서 대상이 어떤 상태인지 '결과 상태'로 쓴다 (예: "헤드가 위로 열려 있고 캡슐 홀더가 보인다", "케이블이 케이스 뒷면 단자에 꽂혀 있다").
- 회전 방향은 '시계/반시계' 대신 화면 기준 위치로 쓴다 (예: "레버 손잡이가 화면 왼쪽을 향한다").
- 발화한 행동이 사진에서 보이지 않으면 visible=false.
JSON만 출력한다."""


def speech_units(transcript, duration, activity=None, *, min_gap=6.0, merge_short=1.2):
    """STT 문장 → 단위. 문장 사이 무발화가 min_gap 이상이면 그 구간을 wait 단위로 추가한다.
    activity가 있으면 wait 구간 안에서 화면 변화가 거의 없는 경우(정지 화면)는 제외한다."""
    segs = [s for s in transcript.segments if s.text.strip()]
    units, prev_end = [], 0.0
    for s in segs:
        if s.start - prev_end >= min_gap and prev_end > 0:
            units.append({"kind": "wait", "t_start": round(prev_end, 2), "t_end": round(s.start, 2), "speech": ""})
        if units and units[-1]["kind"] == "speech" and s.end - s.start < merge_short:
            units[-1]["t_end"], units[-1]["speech"] = s.end, units[-1]["speech"] + " " + s.text.strip()
        else:
            units.append({"kind": "speech", "t_start": round(s.start, 2), "t_end": round(s.end, 2), "speech": s.text.strip()})
        prev_end = s.end
    if duration - prev_end >= min_gap:
        units.append({"kind": "wait", "t_start": round(prev_end, 2), "t_end": round(duration - 0.2, 2), "speech": ""})
    # 발화 단위의 관찰 끝 = 다음 단위 시작 (행동은 말한 직후에 끝나는 경우가 많다: v1 '버튼 53.0 발화 → 53.5~54.5 누름')
    for i, u in enumerate(units):
        nxt = units[i + 1]["t_start"] if i + 1 < len(units) else duration
        u["obs_end"] = round(min(nxt, u["t_end"] + 4.0) if u["kind"] == "speech" else u["t_end"], 2)
        u["id"] = i
    if activity:
        # 상대 활동량 = 구간 평균 / 영상 전체 평균. 손에 든 카메라는 기본 흔들림이 커서 절대값으로는 대기/행동을 못 가른다 (E11:
        # 네스프레소 추출 대기 0.42~0.59, 프린터 말없이 받침대 끼우기 0.76, 다이슨 마지막 0.97)
        allv = [d for _, d in activity]
        ref = (sum(allv) / len(allv)) if allv else 0.0
        for u in units:
            if u["kind"] == "wait":
                vals = [d for t, d in activity if u["t_start"] <= t <= u["t_end"]]
                u["activity_mean"] = round(sum(vals) / len(vals), 4) if vals else 0.0
                u["activity_rel"] = round(u["activity_mean"] / ref, 3) if ref > 0 else None
    return units


def keyframe_times(u, n=4):
    t0, t1 = u["t_start"], u.get("obs_end", u["t_end"])
    if t1 - t0 < 0.5:
        t1 = t0 + 0.5
    return [round(t0 + (t1 - t0) * k / (n - 1), 2) for k in range(n)]


class LocalVLMObserver:
    """단위마다 keyframe 4장 → 로컬 VLM(Qwen3-VL 등) 1회. 영상 전체를 한 번에 넣지 않는다 (소형 VLM의 시간 이해 한계, v1 교훈)."""

    name = "local_vlm_keyframes"

    def __init__(self, client, video, *, n_frames=4, frame_edge=640, frame_fn=None, cache_path=None):
        self.client, self.video, self.n, self.edge = client, video, n_frames, frame_edge
        self.frame_fn = frame_fn or (lambda t: media.frame_at(video, t, frame_edge))
        self.cache_path = Path(cache_path) if cache_path else None    # 단위별 결과 캐시 (긴 offline job 재시작용)

    def _cache(self):
        if self.cache_path and self.cache_path.is_file():
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        return {}

    def observe(self, units, transcript=None):
        out, cache = [], self._cache()
        for u in units:
            key = f"{u['kind']}:{u['t_start']}:{u.get('obs_end')}:{getattr(self.client, 'name', '')}"
            if key in cache:     # 관찰(VLM 결과)만 캐시. 단위 쪽 값(활동량 등)은 이번 계산을 쓴다 (E11: 옛 캐시에 activity_rel 없음)
                out.append({**cache[key], "id": u["id"], "activity_rel": u.get("activity_rel")})
                continue
            ts = keyframe_times(u, self.n)
            frames = [self.frame_fn(t) for t in ts]
            prompt = OBS_PROMPT.format(n=len(frames), t0=ts[0], t1=ts[-1], speech=u["speech"] or "(발화 없음)")
            try:
                d = complete_json(self.client, prompt, OBS_SCHEMA, images=frames, max_tokens=600)
                err = None
            except Exception as e:  # 한 단위 실패가 전체를 막지 않는다 → 관찰 없음으로 기록, 검토 필요
                d, err = {}, f"{type(e).__name__}: {e}"[:200]
            ob = _obs(u, d, ts, err)
            out.append(ob)
            if self.cache_path and err is None:
                cache[key] = ob
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        return out


def _obs(u, d, ts, err=None):
    visible = bool(d.get("visible")) if d else False
    src = ("SPOKEN+OBSERVED" if visible else "SPOKEN") if u["speech"] else "OBSERVED"
    return {"id": u["id"], "kind": u["kind"], "t_start": u["t_start"], "t_end": u.get("obs_end", u["t_end"]),
            "speech_end": u["t_end"], "action_t": round((u["t_start"] + u.get("obs_end", u["t_end"])) / 2, 2),
            "speech": u["speech"], "target": d.get("target", ""), "target_en": d.get("target_en", ""),
            "action": d.get("action", ""), "before": d.get("before", ""), "after": d.get("after", ""),
            "temporal_change": d.get("temporal_change", ""), "visible": visible, "source": src,
            "keyframes": ts, "error": err, "activity_rel": u.get("activity_rel")}


GEMINI_OBS_SCHEMA = {
    "type": "object",
    "properties": {"observations": {"type": "array", "items": {
        "type": "object",
        "properties": {"t_start": {"type": "number"}, "t_end": {"type": "number"}, "action_t": {"type": "number"},
                       "speech": {"type": "string"}, **OBS_SCHEMA["properties"]},
        "required": ["t_start", "t_end", "action_t", "speech", *OBS_SCHEMA["required"]]}}},
    "required": ["observations"],
}

GEMINI_PROMPT = """영상은 전수자가 장비 사용법을 말하며 시연하는 인수인계 영상이다. 영상과 오디오를 모두 보고 듣는다.
아래는 같은 영상의 STT 결과다 (시각은 초, 신뢰할 수 있는 발화 시각이다):
{stt}

작업을 구간별 관찰로 나눠라. 발화 문장마다 1개 이상, 그리고 말없이 화면만 바뀌는 구간(대기, 표시등 변화, 액체 흐름 등)도 관찰로 만든다.
- speech: 그 구간 발화(위 STT 문장을 그대로). 없으면 빈 문자열.
- before/after/action: 화면에서 직접 보인 것만. after는 결과 상태로.
- 회전 방향은 '시계/반시계' 대신 화면 기준 위치로 쓴다.
- 말한 행동이 화면에서 보이지 않으면 visible=false. 추측은 쓰지 않는다.
JSON만 출력한다."""


class GeminiObserver:
    name = "gemini_video"

    def __init__(self, client):
        self.client = client

    def observe(self, video, transcript):
        stt = "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text}" for s in transcript.segments)
        d = json.loads(self.client.analyze_video(video, GEMINI_PROMPT.format(stt=stt), GEMINI_OBS_SCHEMA))
        out = []
        for i, o in enumerate(sorted(d["observations"], key=lambda x: x["t_start"])):
            u = {"id": i, "kind": "speech" if o.get("speech") else "wait", "t_start": o["t_start"], "t_end": o["t_end"],
                 "obs_end": o["t_end"], "speech": o.get("speech", "")}
            ob = _obs(u, o, [o["t_start"], o.get("action_t", o["t_start"]), o["t_end"]])
            ob["action_t"] = o.get("action_t", ob["action_t"])
            out.append(ob)
        return out


class ReplayObserver:
    """기록된 관찰 파일 재사용. v1 Gemini Stage A 결과(video_observations.json) 형식도 읽는다."""

    name = "replay"

    def __init__(self, path):
        self.path = Path(path)

    def observe(self, *_args, **_kw):
        d = json.loads(self.path.read_text(encoding="utf-8"))
        if isinstance(d, list):
            return d
        out = []
        for i, o in enumerate(d.get("observations", [])):           # v1 Gemini 형식
            vis = o.get("visual_confidence") in ("high", "medium") and bool(o.get("visual_action"))
            speech = o.get("speech") or ""
            out.append({"id": i, "kind": "speech" if speech else "wait", "t_start": o["timestamp_start"],
                        "t_end": o["timestamp_end"], "speech_end": o["timestamp_end"],
                        "action_t": o.get("action_timestamp") or round((o["timestamp_start"] + o["timestamp_end"]) / 2, 2),
                        "speech": speech, "target": o.get("target_part") or o.get("target") or "", "target_en": "",
                        "action": o.get("visual_action") or "",
                        "before": o.get("visible_state_before") or o.get("before_state") or "",
                        "after": o.get("visible_state_after") or o.get("after_state") or "",
                        "temporal_change": o.get("temporal_change") or "",
                        "visible": vis or bool(o.get("visible_state_after")),
                        "source": ("SPOKEN+OBSERVED" if speech else "OBSERVED"), "keyframes": [], "error": None,
                        "inferred_removed": bool(o.get("inferred"))})
        return out
