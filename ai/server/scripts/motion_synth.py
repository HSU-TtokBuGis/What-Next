"""HANDHELD motion — synthetic 시퀀스 생성기 (pipeline 검증·잠정 기본값용. 실제 iPhone calibration을 대체하지 않는다).

정지 사진 1장에 손-held 카메라 움직임(손떨림·호흡 sway·미세 회전/scale·자동 노출 변화·센서 noise)을 입히고,
manipulation 시퀀스에는 추가로 "작업물"(사진 자체에서 잘라낸 patch)과 "손"(타원)이 움직이게 한다.

  ai/.venv/Scripts/python server/scripts/motion_synth.py --image <사진> --out <폴더> [--seconds 24] [--intensity 1.0]
      → <폴더>/HANDHELD_IDLE.lseq, MANIPULATION.lseq  (4 fps, strict sample 160 wide + handheld sample 긴 변 192)
  --y4m 15  : 같은 움직임을 Chrome 가짜 카메라용 y4m(15 fps, 540×720)로도 쓴다 (headless end-to-end).

.lseq 형식: 첫 줄 JSON header, 이후 frame마다 JSON 한 줄 {t, moving, strict:[w,h,b64], hand:[w,h,b64]}.
장비·작업 이름 없음 — 어떤 사진이든 쓸 수 있다.
"""

import argparse
import base64
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

STRICT_W, HAND_EDGE = 160, 192


class Jitter:
    """손-held 카메라: 저주파 sway + 호흡 + 떨림(AR(1)) + 느린 drift + 미세 회전·scale + 노출 gain."""

    def __init__(self, rng, intensity=1.0):
        self.r, self.k = rng, intensity
        self.ph = rng.uniform(0, 2 * math.pi, 8)
        self.tremor = np.zeros(3)
        self.drift = np.zeros(2)
        self.last_t = 0.0

    def at(self, t):
        k, ph = self.k, self.ph
        dt = max(1e-3, t - self.last_t)
        self.last_t = t
        a = math.exp(-dt / 0.08)                                  # 떨림 상관 시간 80 ms
        self.tremor = a * self.tremor + math.sqrt(1 - a * a) * self.r.normal(0, 1, 3)
        self.drift += self.r.normal(0, 0.0012 * math.sqrt(dt), 2) * k
        tx = k * (0.010 * math.sin(2 * math.pi * 0.23 * t + ph[0]) + 0.004 * math.sin(2 * math.pi * 0.31 * t + ph[1])
                  + 0.0018 * self.tremor[0]) + self.drift[0]
        ty = k * (0.008 * math.sin(2 * math.pi * 0.19 * t + ph[2]) + 0.005 * math.sin(2 * math.pi * 0.29 * t + ph[3])
                  + 0.0018 * self.tremor[1]) + self.drift[1]
        rot = k * (0.35 * math.sin(2 * math.pi * 0.17 * t + ph[4]) + 0.06 * self.tremor[2])        # degree
        scale = 1 + k * 0.003 * math.sin(2 * math.pi * 0.13 * t + ph[5])
        gain = 1 + k * (0.02 * math.sin(2 * math.pi * 0.07 * t + ph[6]))
        return tx, ty, rot, scale, gain


def affine(img, tx, ty, rot, scale):
    """출력 좌표 → 입력 좌표 affine (PIL). tx,ty는 정규화(폭/높이 비율)."""
    w, h = img.size
    th = math.radians(rot)
    c, s = math.cos(th) / scale, math.sin(th) / scale
    cx, cy = w / 2, h / 2
    ox, oy = cx - tx * w, cy - ty * h
    # in = R^-1 (out - (center + t)) + center
    a, b, d, e = c, s, -s, c
    return img.transform(img.size, Image.AFFINE, (a, b, cx - a * ox - b * oy, d, e, cy - d * ox - e * oy),
                         resample=Image.BICUBIC, fillcolor=(0, 0, 0))


class Manip:
    """사진에서 잘라낸 patch(작업물)를 손(타원)이 잡고 옮긴다. 이동/정지를 번갈아 하며 손이 들어왔다 나간다."""

    def __init__(self, base, rng):
        w, h = base.size
        self.ps = int(0.2 * w)
        self.src = (int(0.40 * w), int(0.62 * h))
        self.patch = base.crop((self.src[0], self.src[1], self.src[0] + self.ps, self.src[1] + self.ps))
        self.r = rng
        # 일정: (구간 길이 s, 상태) — move: patch+손 이동, hold: 손이 patch 위에서 멈춤, out: 손 나감, in: 손 들어옴
        self.plan = []
        t = 0.0
        while t < 400:
            for dur, st in ((1.2, "in"), (1.6, "move"), (0.6, "hold"), (1.4, "move"), (0.9, "out"), (1.3, "idle")):
                self.plan.append((t, t + dur * rng.uniform(0.8, 1.25), st))
                t = self.plan[-1][1]
        self.pos = np.array(self.src, float)
        self.targets = [np.array([0.15 * w, 0.62 * h]), np.array([0.62 * w, 0.66 * h]), np.array([0.40 * w, 0.58 * h])]
        self.ti = 0

    def state(self, t):
        for a, b, st in self.plan:
            if a <= t < b:
                return st, (t - a) / (b - a)
        return "idle", 0.0

    def draw(self, img, t, dt):
        w, h = img.size
        st, f = self.state(t)
        if st == "move":
            tgt = self.targets[self.ti % len(self.targets)]
            step = tgt - self.pos
            n = np.linalg.norm(step)
            sp = 0.22 * w * dt
            self.pos = tgt.copy() if n <= sp else self.pos + step / n * sp
            if n <= sp:
                self.ti += 1
        # 원래 자리에 빈 배경(주변색) + 옮겨진 patch
        out = img.copy()
        d = ImageDraw.Draw(out)
        bg = tuple(int(v) for v in np.asarray(img.crop((self.src[0] - 8, self.src[1], self.src[0], self.src[1] + self.ps))).reshape(-1, 3).mean(0))
        d.rectangle([self.src[0], self.src[1], self.src[0] + self.ps, self.src[1] + self.ps], fill=bg)
        out.paste(self.patch, (int(self.pos[0]), int(self.pos[1])))
        hand_on = st in ("in", "move", "hold", "out")
        if hand_on:
            px, py = self.pos + self.ps / 2
            if st == "in":
                hx = w + 0.2 * w - (w + 0.2 * w - px) * f
            elif st == "out":
                hx = px + (w + 0.2 * w - px) * f
            else:
                hx = px
            hy = py - 0.05 * h
            rw, rh = 0.16 * w, 0.10 * h
            hand = Image.new("L", img.size, 0)
            ImageDraw.Draw(hand).ellipse([hx - rw, hy - rh, hx + rw, hy + rh], fill=255)
            ImageDraw.Draw(hand).rectangle([min(hx, w + 9), hy - rh * 0.6, w + 10, hy + rh * 0.6], fill=255)   # 팔
            hand = hand.filter(ImageFilter.GaussianBlur(3))
            skin = Image.new("RGB", img.size, (196, 150, 122))
            out = Image.composite(skin, out, hand)
        moving = st in ("in", "move", "out")
        return out, moving, st


def render(image, kind, seconds, fps, size_w, seed, intensity):
    with Image.open(image) as im:
        base = ImageOps.exif_transpose(im).convert("RGB")
    base = base.resize((size_w, round(base.height * size_w / base.width)), Image.LANCZOS)
    rng = np.random.default_rng(seed)
    jit = Jitter(rng, intensity)
    man = Manip(base, rng) if kind == "MANIPULATION" else None
    n = int(seconds * fps)
    for i in range(n):
        t = i / fps
        scene, moving, st = (base, False, "idle")
        if man:
            scene, moving, st = man.draw(base, t, 1 / fps)
        tx, ty, rot, scale, gain = jit.at(t)
        fr = affine(scene, tx, ty, rot, scale)
        a = np.asarray(fr, np.float32) * gain + rng.normal(0, 2.0, (fr.height, fr.width, 1))
        yield t, moving, st, Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def luma(img, w, h):
    g = img.convert("L").resize((w, h), Image.BILINEAR)
    return base64.b64encode(np.asarray(g, np.uint8).tobytes()).decode()


def write_lseq(image, kind, out, seconds, seed, intensity, fps=4):
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(json.dumps({"kind": kind, "image": str(image), "fps": fps, "seconds": seconds, "seed": seed, "intensity": intensity,
                            "synthetic": True}) + "\n")
        for t, moving, st, fr in render(image, kind, seconds, fps, 768, seed, intensity):
            sw, sh = STRICT_W, round(fr.height * STRICT_W / fr.width)
            s = HAND_EDGE / max(fr.size)
            hw, hh = max(8, round(fr.width * s)), max(8, round(fr.height * s))
            f.write(json.dumps({"t": round(t, 3), "moving": moving, "phase": st,
                                "strict": [sw, sh, luma(fr, sw, sh)], "hand": [hw, hh, luma(fr, hw, hh)]}) + "\n")
    return out


def write_y4m(image, kinds, out, seconds, seed, intensity, fps=15, width=540):
    """kinds 순서대로 이어 붙인 y4m (Chrome fake camera는 끝나면 처음부터 반복)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    first = True
    with open(out, "wb") as f:
        for kind, sec in kinds:
            for t, moving, st, fr in render(image, kind, sec, fps, width, seed, intensity):
                if first:
                    f.write(f"YUV4MPEG2 W{fr.width} H{fr.height} F{fps}:1 Ip A1:1 C420jpeg\n".encode())
                    first = False
                ycc = np.asarray(fr.convert("YCbCr"), np.uint8)
                y = ycc[:, :, 0]
                cb = np.asarray(Image.fromarray(ycc[:, :, 1]).resize((fr.width // 2, fr.height // 2), Image.BILINEAR))
                cr = np.asarray(Image.fromarray(ycc[:, :, 2]).resize((fr.width // 2, fr.height // 2), Image.BILINEAR))
                f.write(b"FRAME\n" + y.tobytes() + cb.tobytes() + cr.tobytes())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seconds", type=float, default=24)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--intensity", type=float, default=1.0)
    ap.add_argument("--y4m", type=int, default=0, help="fps (0 = 안 씀)")
    ap.add_argument("--y4m-plan", default="HANDHELD_IDLE:8", help="예: HANDHELD_IDLE:8,MANIPULATION:10")
    a = ap.parse_args()
    out = Path(a.out)
    if a.y4m:
        plan = [(k, float(s)) for k, s in (x.split(":") for x in a.y4m_plan.split(","))]
        print(write_y4m(a.image, plan, out / "synthetic.y4m", a.seconds, a.seed, a.intensity, fps=a.y4m))
        return
    for kind in ("HANDHELD_IDLE", "MANIPULATION"):
        print(write_lseq(a.image, kind, out / f"{kind}.lseq", a.seconds, a.seed, a.intensity))


if __name__ == "__main__":
    main()
