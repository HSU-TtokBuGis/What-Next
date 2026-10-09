"""Run from the project root: python ai/test/test_skill_draft.py"""

import argparse
import json
import os
from pathlib import Path
import sys
import time
import uuid

AI_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_ROOT))

from src.providers import create_client, select_provider
from src.stt.adapter import nearby_transcript, transcribe_audio
from src.structuring.adapter import generate_skill_draft
from src.video.preprocess import extract_audio, extract_keyframes, inspect_video
from src.vlm.adapter import analyze_frame


def save_json(path, data):
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Standalone video -> reviewable Skill Draft experiment")
    parser.add_argument("--video", type=Path, default=AI_ROOT / "test/samples/expert_video.mp4")
    parser.add_argument("--output-dir", type=Path, default=AI_ROOT / "test/outputs")
    parser.add_argument("--provider", choices=("mock", "openai"), default="mock")
    args = parser.parse_args(argv)
    started = time.perf_counter()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    provider, warnings = select_provider(args.provider)
    if provider == "mock":
        warnings.append("MOCK: STT/VLM/Skill Draft are synthetic; this run does not measure AI accuracy.")
    info, segments, frames, observations = {}, [], [], []
    draft = {"skill_title": "", "steps": [], "is_mock": provider == "mock", "needs_review": True}
    status, error = "failed", None
    run_id = uuid.uuid4().hex[:12]
    try:
        video = args.video.resolve()
        if not video.is_file():
            raise FileNotFoundError(f"Place your recording at {video}, or pass --video PATH.")
        info = inspect_video(video)
        print("1. Input video:", video)
        print(f"   {info['duration_sec']:.2f}s | {info['fps']:.2f} FPS | {info['width']}x{info['height']}")
        print(f"   Provider: {provider}")
        for warning in warnings:
            print("   WARNING:", warning)
        media_dir = output / "runs" / run_id
        media_dir.mkdir(parents=True)
        audio = extract_audio(video, media_dir / "audio.wav", info["has_audio"])
        if audio is None:
            warnings.append("No audio stream: STT is empty; only visual observations are available.")
        client = create_client() if provider == "openai" else None
        segments = transcribe_audio(audio, provider=provider, duration_sec=info["duration_sec"], client=client)
        print(f"2. STT segments: {len(segments)}")
        frames = extract_keyframes(video, media_dir / "frames", info["duration_sec"])
        print(f"3. Keyframes: {len(frames)} (every 2s, starting at 0s)")
        print("4. VLM observations:")
        for frame in frames:
            observation = analyze_frame(
                Path(frame["image_path"]), nearby_transcript(segments, frame["timestamp"]),
                timestamp=frame["timestamp"], provider=provider, client=client,
                model=os.environ.get("WHAT_NEXT_VLM_MODEL", "gpt-4o-mini"),
            )
            observations.append(observation)
            print(f"   {observation['timestamp']:6.1f}s | action={observation['action']} | "
                  f"target={observation['target']} | state={observation['visible_state']} | "
                  f"alignment={observation['transcript_alignment']}", flush=True)
        draft = generate_skill_draft(
            segments, observations, provider=provider, client=client,
            model=os.environ.get("WHAT_NEXT_LLM_MODEL", "gpt-4o-mini"),
        )
        if not draft["steps"]:
            warnings.append("No supported work steps were generated; manually review the source video.")
        if any(o["transcript_alignment"] == "conflict" for o in observations):
            warnings.append("Some frames conflict with narration; review frame_observations.json.")
        status = "completed"
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        error = str(exc)
    except Exception as exc:
        # Do not silently turn provider failures into successful mock results.
        error = f"Provider failure ({type(exc).__name__}); check credentials, network, model access and API limits."
    finally:
        if error:
            warnings.append(error)
            print("ERROR:", error)
        draft.update(status=status, run_id=run_id)
        for name, data in (("stt_segments.json", segments),
                           ("frame_observations.json", observations), ("skill_draft.json", draft)):
            save_json(output / name, data)
        save_json(output / "eval_summary.json", {
            "video_duration_sec": info.get("duration_sec", 0),
            "num_keyframes": len(frames), "num_stt_segments": len(segments),
            "num_generated_steps": len(draft["steps"]),
            "processing_time_sec": round(time.perf_counter() - started, 3),
            "warnings": warnings, "status": status, "run_id": run_id,
            "provider": provider, "requested_provider": args.provider,
            "is_mock": provider == "mock", "video_path": str(args.video.resolve()),
            "video_info": info,
        })
    if status == "completed":
        print(f"5. Generated steps: {len(draft['steps'])}")
        print(f"6. Skill Draft JSON: {output / 'skill_draft.json'}")
        return 0
    print(f"Failure details saved: {output / 'eval_summary.json'}")
    return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
