"""Offline regression checks using temporary, synthetic media; no API calls."""

import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_skill_draft import main
from src.stt.adapter import nearby_transcript, validate_segments
from src.structuring.adapter import validate_draft
from src.video.preprocess import run_media


class EvidenceTests(unittest.TestCase):
    def test_overlap_includes_long_speech(self):
        segments = [{"start": 0, "end": 10, "text": "long"}, {"start": 20, "end": 21, "text": "later"}]
        self.assertEqual([s["segment_id"] for s in nearby_transcript(segments, 5)], [0])

    def test_invalid_timestamp_rejected(self):
        for start, end in ((-1, 2), (2, 1), (0, float("nan")), (0, 20)):
            with self.assertRaises(ValueError):
                validate_segments([{"start": start, "end": end, "text": "x"}], 10)

    def test_draft_requires_real_evidence_and_warning_quote(self):
        segments = [{"start": 0, "end": 1, "text": "뜨거우니 조심하세요."}]
        observations = [{"timestamp": 0, "visible_state": "컵이 놓여 있다"}]
        draft = {"skill_title": "작업", "steps": [{
            "order": 1, "instruction": "컵을 놓는다", "warning": None,
            "expert_tip": None, "visual_target": "컵",
            "visual_check": {"enabled": False, "expected_state": None},
            "evidence": {"stt_segment_ids": [0], "observation_timestamps": [0]},
        }]}
        self.assertTrue(validate_draft(copy.deepcopy(draft), segments, observations)["steps"][0]["needs_review"])
        invalid = copy.deepcopy(draft)
        invalid["steps"][0]["warning"] = "일반 상식 경고"
        with self.assertRaises(ValueError):
            validate_draft(invalid, segments, observations)
        invalid = copy.deepcopy(draft)
        invalid["steps"][0]["evidence"]["stt_segment_ids"] = [99]
        with self.assertRaises(ValueError):
            validate_draft(invalid, segments, observations)
        invalid = copy.deepcopy(draft)
        invalid["steps"][0]["visual_check"] = {"enabled": True, "expected_state": "켜짐"}
        with self.assertRaises(ValueError):
            validate_draft(invalid, segments, [{"timestamp": 0, "visible_state": None}])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        output_root = Path(__file__).resolve().parent / "outputs"
        output_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="regression-", dir=output_root)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def video(self, name, duration, audio):
        path = self.root / name
        command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=160x120:r=10"]
        if audio:
            command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000"]
        command += ["-t", str(duration), "-c:v", "mpeg4"]
        if audio:
            command += ["-c:a", "aac"]
        run_media(command + [str(path)])
        return path

    def run_pipeline(self, video, *options):
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["--video", str(video), "--output-dir", str(self.root / "outputs"), *options])
        data = {name: json.loads((self.root / "outputs" / f"{name}.json").read_text(encoding="utf-8"))
                for name in ("stt_segments", "frame_observations", "skill_draft", "eval_summary")}
        return code, data

    def test_audio_video_end_to_end_and_missing_key_fallback(self):
        video = self.video("sample with spaces.mp4", 4.5, True)
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            code, data = self.run_pipeline(video, "--provider", "openai")
        self.assertEqual(code, 0)
        self.assertEqual(data["eval_summary"]["provider"], "mock")
        self.assertEqual(len(data["stt_segments"]), 1)
        self.assertEqual([o["timestamp"] for o in data["frame_observations"]], [0, 2, 4])
        self.assertTrue(data["skill_draft"]["is_mock"])
        for observation in data["frame_observations"]:
            self.assertTrue(Path(observation["image_path"]).is_file())
            self.assertIsNone(observation["visible_state"])

    def test_short_silent_video(self):
        code, data = self.run_pipeline(self.video("silent.mp4", 0.5, False))
        self.assertEqual(code, 0)
        self.assertEqual(data["stt_segments"], [])
        self.assertEqual(data["eval_summary"]["num_keyframes"], 1)
        self.assertTrue(any("No audio" in w for w in data["eval_summary"]["warnings"]))

    def test_failure_replaces_previous_success(self):
        self.run_pipeline(self.video("valid.mp4", 0.5, False))
        code, data = self.run_pipeline(self.root / "missing.mp4")
        self.assertEqual(code, 1)
        self.assertEqual(data["skill_draft"]["steps"], [])
        self.assertEqual(data["eval_summary"]["status"], "failed")
        self.assertEqual(data["frame_observations"], [])

    def test_corrupt_input_is_not_success(self):
        video = self.root / "broken.mp4"
        video.write_bytes(b"not a video")
        code, data = self.run_pipeline(video)
        self.assertEqual(code, 1)
        self.assertEqual(data["eval_summary"]["status"], "failed")

    def test_api_failure_is_not_mock_success(self):
        video = self.video("sample.mp4", 0.5, True)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-placeholder"}), \
                patch("test_skill_draft.create_client", side_effect=RuntimeError("simulated API failure")):
            code, data = self.run_pipeline(video, "--provider", "openai")
        self.assertEqual(code, 1)
        self.assertFalse(data["skill_draft"]["is_mock"])
        self.assertEqual(data["eval_summary"]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
