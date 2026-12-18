"""Regression: narration is a local audio file and pacing follows its real duration."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import make_project, single_brief, timeline_problems, write_wav  # noqa: E402

from director import DirectorError, beat_floor, build_timeline, load_brief  # noqa: E402

TEXT_BEAT = {"purpose": "开场短文", "title": "早安", "text": "窗边有一杯温水。"}


def text_brief(duration_s: float, voice: str) -> dict:
    return single_brief("title", duration_s=duration_s, voice=voice, **TEXT_BEAT)


def two_beat_brief(duration_s: float, voice: str) -> dict:
    return {
        "title": "两镜旁白长度对照",
        "goal": "核对同一路径换成不同长度的真实音频后镜头时长按实际变化",
        "duration_s": duration_s,
        "style": "素色",
        "requirements": "",
        "direction": "开场后收束",
        "sources": [{"id": "S1", "path": "raw/note.txt"}],
        "beats": [
            {"purpose": "开场", "title": "早安", "text": "窗边有一杯温水。", "source_ids": ["S1"],
             "show_source": False, "layout": "title", "weight": 1.0, "voice": voice},
            {"purpose": "收束", "title": "温水", "text": "杯口还冒着热气。", "source_ids": ["S1"],
             "show_source": False, "layout": "quote", "weight": 1.0},
        ],
    }


class RealVoicePacingCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def audio_project(self, name: str, brief: dict, voice_path: str, seconds: float, *, tone: bool = True) -> Path:
        project = make_project(self.tmp, brief, name, voice_durations={voice_path: seconds})
        if tone:
            write_wav(project / voice_path, seconds, tone_hz=440.0)
        return project

    def test_same_audio_different_relative_path_keeps_identical_pacing(self) -> None:
        seconds = 1.611667
        expected_audio_s = round(seconds * 48000) / 48000
        paths = ("assets/voice.wav", "assets/audio/narration.wav")
        results: dict[str, tuple[float, float, dict]] = {}
        audio_bytes: dict[str, bytes] = {}
        briefs: dict[str, dict] = {}
        for index, path in enumerate(paths):
            brief = text_brief(4.0, path)
            briefs[path] = brief
            project = self.audio_project(f"path_{index}", brief, path, seconds)
            audio_bytes[path] = (project / path).read_bytes()
            timeline = build_timeline(project)
            floor = beat_floor(load_brief(project).beats[0])
            results[path] = (floor.voice_s, floor.total_s, timeline)
        self.assertEqual(audio_bytes[paths[0]], audio_bytes[paths[1]])
        for path in paths:
            timeline = results[path][2]
            self.assertEqual(timeline_problems(timeline, briefs[path]), [])
            self.assertEqual(timeline["shots"][0]["voice"], path)
            self.assertEqual(timeline["shots"][0]["end_s"], 4.0)
            self.assertAlmostEqual(results[path][0], 0.45 + expected_audio_s + 0.60, delta=1e-5)
        self.assertAlmostEqual(results[paths[0]][0], results[paths[1]][0], places=9)
        self.assertAlmostEqual(results[paths[0]][1], results[paths[1]][1], places=9)
        timings = [
            [(shot["start_s"], shot["end_s"]) for shot in results[path][2]["shots"]]
            for path in paths
        ]
        self.assertEqual(timings[0], timings[1])
        self.assertEqual(timings[0], [(0.0, 4.0)])

    def test_same_voice_path_different_audio_length_changes_floor_and_acceptance(self) -> None:
        voice_path = "assets/voice.wav"
        short_project = self.audio_project("short", text_brief(4.0, voice_path), voice_path, 1.5)
        short_floor = beat_floor(load_brief(short_project).beats[0])
        self.assertAlmostEqual(short_floor.voice_s, 0.45 + 1.5 + 0.60, places=6)
        self.assertEqual(timeline_problems(build_timeline(short_project), text_brief(4.0, voice_path)), [])

        long_project = self.audio_project("long_at_4", text_brief(4.0, voice_path), voice_path, 4.0)
        long_floor = beat_floor(load_brief(long_project).beats[0])
        self.assertAlmostEqual(long_floor.voice_s, 0.45 + 4.0 + 0.60, places=6)
        with self.assertRaises(DirectorError) as caught:
            build_timeline(long_project)
        message = "\n".join(caught.exception.issues)
        self.assertIn("不足以容纳", message)
        self.assertIn("至少 5.050 秒", message)

        long_at_6_brief = text_brief(6.0, voice_path)
        long_at_6 = self.audio_project("long_at_6", long_at_6_brief, voice_path, 4.0)
        timeline = build_timeline(long_at_6)
        self.assertEqual(timeline_problems(timeline, long_at_6_brief), [])
        self.assertEqual(timeline["shots"][0]["end_s"], 6.0)
        self.assertEqual(timeline["shots"][0]["voice"], voice_path)

    def test_same_target_reflows_when_same_voice_path_audio_length_changes(self) -> None:
        voice_path = "assets/audio/take.wav"
        short_brief = two_beat_brief(12.0, voice_path)
        long_brief = two_beat_brief(12.0, voice_path)
        short_timeline = build_timeline(self.audio_project("two_short", short_brief, voice_path, 1.0))
        long_timeline = build_timeline(self.audio_project("two_long", long_brief, voice_path, 4.5))
        self.assertEqual(timeline_problems(short_timeline, short_brief), [])
        self.assertEqual(timeline_problems(long_timeline, long_brief), [])
        short_durations = [shot["end_s"] - shot["start_s"] for shot in short_timeline["shots"]]
        long_durations = [shot["end_s"] - shot["start_s"] for shot in long_timeline["shots"]]
        self.assertAlmostEqual(sum(short_durations), 12.0, places=6)
        self.assertAlmostEqual(sum(long_durations), 12.0, places=6)
        self.assertGreaterEqual(long_durations[0] + 1e-6, 5.55)
        self.assertGreater(long_durations[0], short_durations[0] + 0.5)
        self.assertLess(long_durations[1], short_durations[1])
        self.assertNotEqual([round(d, 3) for d in short_durations], [round(d, 3) for d in long_durations])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg and ffprobe")
    def test_voice_format_supported_by_local_media_tools_is_measured(self) -> None:
        voice_path = "assets/audio/narration_take_one.m4a"
        brief = text_brief(4.0, voice_path)
        project = make_project(self.tmp, brief, "m4a_voice")
        target = project / voice_path
        subprocess.run(
            [
                shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.25",
                "-c:a", "aac", "-b:a", "96k", str(target),
            ],
            check=True, capture_output=True, timeout=60,
        )
        floor = beat_floor(load_brief(project).beats[0])
        timeline = build_timeline(project)
        self.assertEqual(timeline_problems(timeline, brief), [])
        self.assertEqual(timeline["shots"][0]["voice"], voice_path)
        self.assertEqual(timeline["shots"][0]["end_s"], 4.0)
        # Pacing uses the ~1.25s audio, not the 32-character relative path.
        self.assertGreater(floor.voice_s, 0.45 + 1.0 + 0.60)
        self.assertLess(floor.voice_s, 0.45 + 1.6 + 0.60)

    def test_missing_or_unreadable_voice_file_is_reported_not_ignored(self) -> None:
        voice_path = "assets/voice.wav"
        brief = text_brief(4.0, voice_path)
        missing = self.audio_project("missing", brief, voice_path, 1.5, tone=False)
        (missing / voice_path).unlink()
        with self.assertRaises(DirectorError) as caught:
            build_timeline(missing)
        message = "\n".join(caught.exception.issues)
        self.assertIn("beats[0].voice", message)
        self.assertIn("指向的本地素材不存在或不是文件", message)

        corrupt = self.audio_project("corrupt", brief, voice_path, 1.5, tone=False)
        (corrupt / voice_path).write_text("not an audio stream\n", encoding="utf-8")
        with self.assertRaises(DirectorError) as caught:
            build_timeline(corrupt)
        message = "\n".join(caught.exception.issues)
        self.assertIn("beats[0].voice", message)
        self.assertIn("无法测量真实音频时长", message)


if __name__ == "__main__":
    unittest.main()
