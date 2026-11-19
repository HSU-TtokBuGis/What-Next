"""전수자 영상 처리 유틸 (ffmpeg/ffprobe만 사용). 영상 원본은 수정하지 않는다.

  probe(video)                  → {"duration": 163.3, "width": 1080, "height": 1920, "fps": 30.0, "has_audio": True}
  extract_audio(video, wav)     → 16 kHz mono wav (STT 입력)
  frame_at(video, t, max_edge)  → JPEG bytes (t초 시점 프레임)
  frames_at(video, ts, ...)     → [JPEG bytes]
  activity_curve(video, fps)    → [(t, 화면 변화량)] — 손·물체가 움직이는 구간과 정지 구간을 나누는 데 쓴다
"""

import json
import shutil
import subprocess
from pathlib import Path


class MediaError(RuntimeError):
    pass


def _bin(name):
    p = shutil.which(name)
    if not p:
        raise MediaError(f"{name}을 찾을 수 없다 (PATH에 ffmpeg 설치 필요)")
    return p


def _run(cmd, *, binary=False, timeout=600):
    r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise MediaError(f"{Path(cmd[0]).name} 실패 ({r.returncode}): {r.stderr.decode('utf-8', 'replace')[-500:]}")
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def probe(video):
    out = json.loads(_run([_bin("ffprobe"), "-v", "error", "-print_format", "json", "-show_streams", "-show_format",
                           str(video)]))
    vs = next((s for s in out.get("streams", []) if s.get("codec_type") == "video"), None)
    if vs is None:
        raise MediaError(f"영상 stream 없음: {video}")
    num, _, den = (vs.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    w, h = int(vs["width"]), int(vs["height"])
    rot = 0
    for sd in vs.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270):
        w, h = h, w
    return {"duration": round(float(out["format"]["duration"]), 3), "width": w, "height": h, "fps": round(fps, 3),
            "has_audio": any(s.get("codec_type") == "audio" for s in out["streams"])}


def extract_audio(video, wav_path):
    wav_path = Path(wav_path)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(wav_path)])
    return wav_path


def frame_at(video, t, max_edge=1024, quality=3):
    """t초 프레임 1장 (JPEG). -ss를 -i 앞에 두면 keyframe 기준 빠른 seek 후 정확히 디코딩한다.
    영상 끝과 같거나 넘는 시각은 frame이 없다 → 0.5 s씩 앞당겨 최대 3번 다시 시도한다."""
    vf = f"scale='if(gt(iw,ih),min({max_edge},iw),-2)':'if(gt(iw,ih),-2,min({max_edge},ih))'"
    last = None
    for back in (0.0, 0.5, 1.0, 1.5):
        tt = max(0.0, float(t) - back)
        try:
            data = _run([_bin("ffmpeg"), "-v", "error", "-ss", f"{tt:.3f}", "-i", str(video), "-frames:v", "1",
                         "-vf", vf, "-q:v", str(quality), "-f", "image2pipe", "-vcodec", "mjpeg", "-"], binary=True)
            if data:
                return data
        except MediaError as e:
            last = e
        if tt == 0.0:
            break
    raise MediaError(f"t={t}에서 프레임을 얻지 못했다: {last}")


def frames_at(video, ts, max_edge=1024):
    return [frame_at(video, t, max_edge) for t in ts]


def activity_curve(video, fps=4.0, width=96):
    """저해상도 grayscale로 연속 프레임 평균 |Δ| (0~1). 반환 [(t, diff)]. 장면 정지/움직임 구간 분할용."""
    import numpy as np
    info = probe(video)
    h = int(round(width * info["height"] / info["width"] / 2) * 2) or width
    raw = _run([_bin("ffmpeg"), "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={width}:{h},format=gray",
                "-f", "rawvideo", "-"], binary=True, timeout=1200)
    n = len(raw) // (width * h)
    arr = np.frombuffer(raw[: n * width * h], dtype=np.uint8).reshape(n, h, width).astype(np.float32) / 255.0
    out = [(0.0, 0.0)]
    for i in range(1, n):
        out.append((round(i / fps, 3), float(np.abs(arr[i] - arr[i - 1]).mean())))
    return out


def clip(video, start, end, out_path, *, height=480):
    """전수자 영상의 [start, end] 구간을 작은 mp4(480p, 음성 포함)로 자른다. Q&A 답의 '전수자 영상 보기' (AssistQ·Vid2Coach)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run([_bin("ffmpeg"), "-v", "error", "-y", "-ss", f"{max(0.0, start):.2f}", "-to", f"{end:.2f}", "-i", str(video),
          "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "64k",
          "-movflags", "+faststart", str(out_path)])
    return out_path
