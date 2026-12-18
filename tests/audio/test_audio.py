"""End-to-end tests for python3 -m audio against real WAV files on disk."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import (  # noqa: E402
    REPO_ROOT,
    SR,
    best_lag_against_source,
    build_timeline,
    independent_ebur128,
    read_wav,
    rms_db,
    run_audio,
    run_ffprobe,
    synth_chirp,
    synth_hot_transient,
    synth_music_bed,
    synth_sfx,
    synth_tone,
    synth_voice_like,
    tone_energy_at,
    write_project,
)

def _short_mix_assets() -> dict[str, np.ndarray]:
    return {
        "assets/voice_01.wav": synth_voice_like(3.0, f0=210.0, amp=0.20, rate=4.5, seed=1),
        "assets/voice_02.wav": synth_voice_like(3.4, f0=185.0, amp=0.20, rate=3.9, seed=2),
        "assets/voice_03.wav": synth_voice_like(3.1, f0=235.0, amp=0.20, rate=4.7, seed=3),
        "assets/music.wav": synth_music_bed(17.0),
        "assets/chime.wav": synth_sfx(),
    }


def _short_mix_timeline(duration_s: float = 16.0) -> dict:
    shots = [
        {"id": "s01", "start_s": 0.0, "end_s": 4.0, "voice": "assets/voice_01.wav"},
        {"id": "s02", "start_s": 4.0, "end_s": 9.0, "voice": "assets/voice_02.wav"},
        {"id": "s02b", "start_s": 9.0, "end_s": 11.6, "title": "音乐呼吸"},
        {"id": "s03", "start_s": 11.6, "end_s": duration_s, "voice": "assets/voice_03.wav", "sfx": "assets/chime.wav"},
    ]
    return build_timeline(duration_s, shots, music="assets/music.wav", title="自制短片段")


class AudioMixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="motionstory-audio-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out_dir = self.tmp / "out"
        self.out_dir.mkdir()

    def assert_ok(self, proc, context: str = "") -> None:
        self.assertEqual(proc.returncode, 0, f"{context}\nstdout={proc.stdout}\nstderr={proc.stderr}")

    def assert_failed(self, proc, *needles: str) -> None:
        self.assertNotEqual(proc.returncode, 0, f"expected failure, stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertTrue(proc.stderr.strip(), "failure must explain the reason on stderr")
        for needle in needles:
            self.assertIn(needle, proc.stderr, f"stderr missing {needle!r}:\n{proc.stderr}")

    def test_short_mix_real_wav_format_loudness_and_cues(self) -> None:
        project = write_project(self.tmp / "short", _short_mix_timeline(), _short_mix_assets())
        output = self.out_dir / "short.wav"
        report_path = self.out_dir / "short.json"
        proc = run_audio(project, output, report=report_path)
        self.assert_ok(proc, "short mix")
        self.assertTrue(output.is_file())
        self.assertTrue(report_path.is_file())

        rate, audio = read_wav(output)
        self.assertEqual(rate, SR)
        self.assertEqual(audio.shape, (16 * SR, 2))
        probe = run_ffprobe(output)
        stream = next(item for item in probe["streams"] if item["codec_type"] == "audio")
        self.assertEqual(stream["codec_name"], "pcm_s16le")
        self.assertEqual(int(stream["sample_rate"]), SR)
        self.assertEqual(int(stream["channels"]), 2)
        self.assertAlmostEqual(float(probe["format"]["duration"]), 16.0, places=3)

        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["counts"], {"voice_cues": 3, "sfx_cues": 1, "music_tracks": 1})
        self.assertEqual(report["output_samples"], 16 * SR)
        self.assertAlmostEqual(report["output_duration_s"], 16.0, places=6)
        self.assertEqual([row["placed_sample"] for row in report["voice_cues"]], [0, 4 * SR, int(round(11.6 * SR))])
        for row in report["voice_cues"]:
            self.assertLessEqual(row["end_s"], row["shot_end_s"] + 1e-6)
            self.assertGreater(row["voice_over_music_rms_db"], 8.0, row)
        self.assertGreaterEqual(report["voice_over_music"]["min_db"], 8.0)
        self.assertEqual(report["sfx_cues"][0]["placed_sample"], int(round(11.6 * SR)))
        self.assertEqual(report["sfx_cues"][0]["tail_clipped_samples"], 0)
        self.assertTrue(report["music"]["source_trimmed"])
        self.assertAlmostEqual(report["music"]["source_duration_s"], 17.0, places=3)
        self.assertFalse(report["music"]["looped"])

        final = independent_ebur128(output)
        self.assertAlmostEqual(report["loudness"]["integrated_lufs"], final["integrated_lufs"], delta=0.15)
        self.assertAlmostEqual(report["loudness"]["true_peak_dbtp"], final["true_peak_dbtp"], delta=0.15)
        self.assertGreaterEqual(report["loudness"]["integrated_lufs"], -16.8)
        self.assertLessEqual(report["loudness"]["integrated_lufs"], -15.2)
        self.assertLessEqual(report["loudness"]["true_peak_dbtp"], -1.0)

        # Independent checks on the delivered samples: music is alive in the speech-free gap,
        # voice is present where planned, and nothing clips.
        gap = audio[int(10.0 * SR) : int(11.2 * SR)]
        first_voice = audio[int(0.4 * SR) : int(1.2 * SR)]
        self.assertGreater(rms_db(gap), -40.0)
        self.assertGreater(rms_db(first_voice), -26.0)
        self.assertLess(float(np.max(np.abs(audio))), 0.99)
        self.assertLessEqual(int(np.max(np.abs(np.round(audio * 32767.0)))), 32767)
        # The chime's 1760 Hz partial is absent from the bed's fundamentals/harmonics used here.
        before_cue = tone_energy_at(audio[int(11.0 * SR) : int(11.5 * SR)], 1760.0)
        during_cue = tone_energy_at(audio[int(11.62 * SR) : int(11.95 * SR)], 1760.0)
        self.assertGreater(during_cue, before_cue * 4.0)

    def test_voice_and_sfx_start_at_shot_times_without_early_or_cropped_audio(self) -> None:
        voice_a = synth_chirp(0.9, 300.0, 700.0, amp=0.24)
        voice_b = synth_chirp(1.1, 420.0, 980.0, amp=0.24)
        voice_c = synth_voice_like(0.7, f0=250.0, amp=0.2, seed=9)
        timeline = build_timeline(
            6.0,
            [
                {"id": "v1", "start_s": 0.0, "end_s": 2.0, "voice": "assets/v1.wav"},
                {"id": "v2", "start_s": 2.0, "end_s": 4.0, "voice": "assets/v2.wav"},
                {"id": "v3", "start_s": 4.0, "end_s": 6.0, "voice": "assets/v3.wav"},
            ],
            source_paths=["assets/v1.wav"],
            title="落点测试",
        )
        project = write_project(self.tmp / "placement", timeline, {"assets/v1.wav": voice_a, "assets/v2.wav": voice_b, "assets/v3.wav": voice_c})
        output = self.out_dir / "placement.wav"
        proc = run_audio(project, output, report=self.out_dir / "placement.json")
        self.assert_ok(proc, "placement")
        _, audio = read_wav(output)
        mono = audio.mean(axis=1)
        for source, start_s in ((voice_a, 0.0), (voice_b, 2.0), (voice_c, 4.0)):
            expected = int(round(start_s * SR))
            lag, score = best_lag_against_source(mono, source.mean(axis=1), expected, search=2400)
            self.assertLessEqual(abs(lag), 48, f"voice at {start_s}s should align within 1 ms, lag={lag}")
            self.assertGreater(score, 0.8)
        # Silence between clips and after the last clip inside its shot must stay silent.
        self.assertLess(rms_db(audio[int(1.1 * SR) : int(1.9 * SR)]), -75.0)
        self.assertLess(rms_db(audio[int(3.2 * SR) : int(3.95 * SR)]), -75.0)
        # The end of the last voice clip must still carry signal, not be cut short.
        self.assertGreater(rms_db(audio[int(4.45 * SR) : int(4.65 * SR)]), -55.0)
        self.assertLess(rms_db(audio[int(4.8 * SR) : int(5.8 * SR)]), -75.0)

        # SFX-only project with a delayed shot gives exact sample placement.
        sfx = synth_sfx(0.35, 1900.0, 0.5)
        sfx_timeline = build_timeline(
            2.0,
            [
                {"id": "lead", "start_s": 0.0, "end_s": 1.0},
                {"id": "hit", "start_s": 1.0, "end_s": 2.0, "sfx": "assets/hit.wav"},
            ],
            source_paths=["assets/hit.wav"],
            title="音效落点",
        )
        sfx_project = write_project(self.tmp / "sfx", sfx_timeline, {"assets/hit.wav": sfx})
        sfx_out = self.out_dir / "sfx.wav"
        proc = run_audio(sfx_project, sfx_out)
        self.assert_ok(proc, "sfx placement")
        _, sfx_audio = read_wav(sfx_out)
        lag, score = best_lag_against_source(sfx_audio.mean(axis=1), sfx.mean(axis=1), SR, search=2400)
        self.assertEqual(lag, 0)
        self.assertGreater(score, 0.999)
        self.assertTrue(np.all(sfx_audio[:SR] == 0.0))
        self.assertTrue(np.all(sfx_audio[int(1.37 * SR) :] == 0.0))

    def test_longer_timeline_reflows_cues_and_loops_short_music_without_blank_bed(self) -> None:
        music = synth_music_bed(4.0, freqs=(330.0, 440.0, 587.33), amp=0.12)
        voice_1 = synth_voice_like(3.2, f0=205.0, amp=0.2, seed=11)
        voice_2 = synth_voice_like(4.2, f0=190.0, amp=0.2, seed=12)
        voice_3 = synth_voice_like(3.2, f0=225.0, amp=0.2, seed=13)
        timeline = build_timeline(
            30.0,
            [
                {"id": "a", "start_s": 0.0, "end_s": 5.0},
                {"id": "b", "start_s": 5.0, "end_s": 10.0, "voice": "assets/v1.wav"},
                {"id": "c", "start_s": 10.0, "end_s": 20.0},
                {"id": "d", "start_s": 20.0, "end_s": 26.0, "voice": "assets/v2.wav"},
                {"id": "e", "start_s": 26.0, "end_s": 30.0, "voice": "assets/v3.wav"},
            ],
            music="assets/music.wav",
            title="变长重排测试",
        )
        project = write_project(
            self.tmp / "longer",
            timeline,
            {"assets/music.wav": music, "assets/v1.wav": voice_1, "assets/v2.wav": voice_2, "assets/v3.wav": voice_3},
        )
        output = self.out_dir / "longer.wav"
        report_path = self.out_dir / "longer.json"
        proc = run_audio(project, output, report=report_path)
        self.assert_ok(proc, "longer timeline")
        _, audio = read_wav(output)
        self.assertEqual(audio.shape, (30 * SR, 2))
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertAlmostEqual(report["output_duration_s"], 30.0, places=6)
        self.assertEqual([row["start_s"] for row in report["voice_cues"]], [5.0, 20.0, 26.0])
        self.assertEqual([row["placed_sample"] for row in report["voice_cues"]], [5 * SR, 20 * SR, 26 * SR])
        for row in report["voice_cues"]:
            self.assertLessEqual(row["end_s"], row["shot_end_s"] + 1e-6)
        music_info = report["music"]
        self.assertTrue(music_info["looped"])
        self.assertGreaterEqual(music_info["loop_count"], 8)
        self.assertAlmostEqual(music_info["source_duration_s"], 4.0, places=3)
        self.assertAlmostEqual(music_info["used_duration_s"], 30.0, places=3)
        self.assertGreater(music_info["crossfade_s"], 0.0)
        self.assertTrue(any("循环扩展" in warning for warning in report["warnings"]))
        # Music continues across the longer running time and across loop seams, with no blank stretch.
        for start_s, end_s in ((0.5, 4.5), (10.5, 19.5), (25.0, 25.7)):
            window = audio[int(start_s * SR) : int(end_s * SR)]
            self.assertGreater(rms_db(window), -45.0, f"music gap {start_s}-{end_s}s should not be blank")
        seam_zone = audio[int(10.5 * SR) : int(19.5 * SR)]
        frame = int(0.05 * SR)
        hop = int(0.025 * SR)
        levels = [rms_db(seam_zone[i : i + frame]) for i in range(0, len(seam_zone) - frame, hop)]
        self.assertGreater(min(levels), -50.0, "no dropout at loop crossfade seams")
        # Voice still sits in the moved slots and is fully present near the end.
        self.assertGreater(rms_db(audio[int(27.0 * SR) : int(29.0 * SR)]), -35.0)
        self.assertGreaterEqual(report["voice_over_music"]["min_db"], 8.0)

    def test_missing_assets_are_reported_together_and_no_output_is_created(self) -> None:
        timeline = build_timeline(
            4.0,
            [
                {"id": "sA", "start_s": 0.0, "end_s": 2.0, "voice": "assets/nope_voice.wav"},
                {"id": "sB", "start_s": 2.0, "end_s": 4.0, "sfx": "assets/nope_sfx.wav"},
            ],
            music="assets/nope_music.wav",
            source_paths=["assets/note.txt"],
        )
        project = write_project(self.tmp / "missing", timeline, extra_files={"assets/note.txt": "非音频原料"})
        output = self.out_dir / "missing.wav"
        report_path = self.out_dir / "missing.json"
        proc = run_audio(project, output, report=report_path)
        self.assert_failed(
            proc,
            "timeline.music",
            "assets/nope_music.wav",
            "sA",
            "assets/nope_voice.wav",
            "sB",
            "assets/nope_sfx.wav",
            "文件不存在",
        )
        self.assertFalse(output.exists())
        self.assertFalse(report_path.exists())
        self.assertEqual([path.name for path in output.parent.glob(".missing.wav.tmp*")], [])

        empty = self.tmp / "no_timeline"
        empty.mkdir()
        proc = run_audio(empty, self.out_dir / "none.wav")
        self.assert_failed(proc, "timeline.json", "plan")
        self.assertFalse((self.out_dir / "none.wav").exists())

    def test_voice_longer_than_shot_or_sfx_past_end_is_rejected_not_truncated(self) -> None:
        long_voice = synth_voice_like(1.5, f0=210.0, amp=0.2, seed=4)
        voice_timeline = build_timeline(
            3.0,
            [
                {"id": "tooLong", "start_s": 0.0, "end_s": 1.0, "voice": "assets/long.wav"},
                {"id": "rest", "start_s": 1.0, "end_s": 3.0},
            ],
            source_paths=["assets/long.wav"],
        )
        project = write_project(self.tmp / "overflow_voice", voice_timeline, {"assets/long.wav": long_voice})
        output = self.out_dir / "overflow_voice.wav"
        proc = run_audio(project, output)
        self.assert_failed(proc, "tooLong", "1.500s", "1.000s", "不截断关键人声", "超出")
        self.assertFalse(output.exists())

        long_sfx = synth_sfx(0.8)
        sfx_timeline = build_timeline(
            3.0,
            [
                {"id": "body", "start_s": 0.0, "end_s": 2.6},
                {"id": "tailHit", "start_s": 2.6, "end_s": 3.0, "sfx": "assets/hit.wav"},
            ],
            source_paths=["assets/hit.wav"],
        )
        project = write_project(self.tmp / "overflow_sfx", sfx_timeline, {"assets/hit.wav": long_sfx})
        output = self.out_dir / "overflow_sfx.wav"
        proc = run_audio(project, output)
        self.assert_failed(proc, "tailHit", "0.800s", "超出时间线总长 3.000s", "不截断关键音效")
        self.assertFalse(output.exists())

        # An sfx tail may cross into a following shot when it still ends inside the film.
        spill_timeline = build_timeline(
            2.0,
            [
                {"id": "spill", "start_s": 0.0, "end_s": 0.4, "sfx": "assets/hit.wav"},
                {"id": "next", "start_s": 0.4, "end_s": 2.0},
            ],
            source_paths=["assets/hit.wav"],
        )
        project = write_project(self.tmp / "spill", spill_timeline, {"assets/hit.wav": synth_sfx(0.8)})
        output = self.out_dir / "spill.wav"
        proc = run_audio(project, output, report=self.out_dir / "spill.json")
        self.assert_ok(proc, "sfx spilling into next shot")
        report = json.loads((self.out_dir / "spill.json").read_text(encoding="utf-8"))
        self.assertTrue(report["sfx_cues"][0]["extends_past_own_shot"])
        self.assertEqual(report["sfx_cues"][0]["tail_clipped_samples"], 0)

    def test_music_and_voice_coexist_with_measured_ducking_in_delivered_wav(self) -> None:
        timeline = build_timeline(
            8.0,
            [
                {"id": "bed", "start_s": 0.0, "end_s": 2.0},
                {"id": "speak", "start_s": 2.0, "end_s": 4.2, "voice": "assets/voice.wav"},
                {"id": "breath", "start_s": 4.2, "end_s": 8.0},
            ],
            music="assets/music.wav",
            title="人声与音乐并存",
        )
        project = write_project(
            self.tmp / "coexist",
            timeline,
            {
                "assets/music.wav": synth_tone(8.0, 1000.0, 0.14),
                "assets/voice.wav": synth_voice_like(2.0, f0=220.0, amp=0.16, rate=3.5, seed=21),
            },
        )
        output = self.out_dir / "coexist.wav"
        report_path = self.out_dir / "coexist.json"
        proc = run_audio(project, output, report=report_path)
        self.assert_ok(proc, "music and voice")
        _, audio = read_wav(output)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["counts"]["voice_cues"], 1)
        self.assertEqual(report["counts"]["music_tracks"], 1)
        self.assertGreaterEqual(report["voice_over_music"]["min_db"], 8.0)

        before = tone_energy_at(audio[int(1.0 * SR) : int(1.8 * SR)], 1000.0)
        during = tone_energy_at(audio[int(2.6 * SR) : int(3.6 * SR)], 1000.0)
        after = tone_energy_at(audio[int(5.0 * SR) : int(6.2 * SR)], 1000.0)
        self.assertGreater(before, 0.01)
        self.assertGreater(after, 0.01)
        duck_db_before = 20.0 * np.log10(before / during)
        duck_db_after = 20.0 * np.log10(after / during)
        # -8 dB smooth ducking plus about -2 dB mid-band carve at 1 kHz.
        self.assertGreater(duck_db_before, 7.0)
        self.assertLess(duck_db_before, 13.0)
        self.assertGreater(duck_db_after, 7.0)
        self.assertLess(duck_db_after, 13.0)
        self.assertAlmostEqual(duck_db_before, duck_db_after, delta=1.0)
        # Voice is present in its window (220 Hz fundamental projection above silence).
        self.assertGreater(tone_energy_at(audio[int(2.5 * SR) : int(3.5 * SR)], 220.0), 0.003)

    def test_limiter_keeps_hot_transients_below_true_peak_ceiling(self) -> None:
        timeline = build_timeline(
            3.0,
            [{"id": "hot", "start_s": 0.0, "end_s": 3.0, "voice": "assets/hot.wav"}],
            source_paths=["assets/hot.wav"],
            title="尖峰限幅测试",
        )
        project = write_project(self.tmp / "limiter", timeline, {"assets/hot.wav": synth_hot_transient(3.0)})
        output = self.out_dir / "limiter.wav"
        report_path = self.out_dir / "limiter.json"
        proc = run_audio(project, output, report=report_path)
        self.assert_ok(proc, "limiter")
        _, audio = read_wav(output)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertTrue(report["mastering"]["limited"])
        self.assertGreater(report["mastering"]["max_limiter_reduction_db"], 2.0)
        final = independent_ebur128(output)
        self.assertAlmostEqual(report["loudness"]["true_peak_dbtp"], final["true_peak_dbtp"], delta=0.2)
        self.assertLessEqual(final["true_peak_dbtp"], -1.0)
        self.assertLessEqual(report["loudness"]["true_peak_dbtp"], -1.0)
        self.assertLess(float(np.max(np.abs(audio))), 0.80)
        # Heavily sparse spikes are shaved by the limiter, so integrated loudness ends below the
        # pre-limit target but remains a real, usable mix rather than clipped distortion.
        self.assertGreater(report["loudness"]["integrated_lufs"], -23.0)
        self.assertLess(report["loudness"]["integrated_lufs"], -14.5)

    def test_repeat_render_is_deterministic_and_existing_outputs_are_preserved(self) -> None:
        project = write_project(self.tmp / "repeat", _short_mix_timeline(), _short_mix_assets())
        first = self.out_dir / "first.wav"
        first_report = self.out_dir / "first.json"
        second = self.out_dir / "second.wav"
        second_report = self.out_dir / "second.json"
        self.assert_ok(run_audio(project, first, report=first_report), "first render")
        self.assert_ok(run_audio(project, second, report=second_report), "second render")
        first_bytes = first.read_bytes()
        self.assertEqual(first_bytes, second.read_bytes())
        report_one = json.loads(first_report.read_text(encoding="utf-8"))
        self.assertEqual(report_one["output_sha256"], hashlib.sha256(first_bytes).hexdigest())
        self.assertEqual(report_one["output_bytes"], len(first_bytes))
        self.assertEqual(report_one["output_sha256"], json.loads(second_report.read_text(encoding="utf-8"))["output_sha256"])

        # Refuses to overwrite an existing output unless --force is explicit.
        before_hash = hashlib.sha256(first.read_bytes()).hexdigest()
        proc = run_audio(project, first)
        self.assert_failed(proc, "已存在", "未覆盖")
        self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), before_hash)

        # A failing forced render keeps the existing output and report untouched.
        broken_timeline = json.loads((project / "timeline.json").read_text(encoding="utf-8"))
        broken_timeline["shots"][0]["voice"] = "assets/vanished.wav"
        (project / "timeline.json").write_text(json.dumps(broken_timeline, ensure_ascii=False), encoding="utf-8")
        proc = run_audio(project, first, "--force", report=first_report)
        self.assert_failed(proc, "assets/vanished.wav", "文件不存在")
        self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), before_hash)
        self.assertEqual(json.loads(first_report.read_text(encoding="utf-8"))["output_sha256"], report_one["output_sha256"])

        # Restore timeline, forced rerender is allowed and deterministic.
        (project / "timeline.json").write_text(json.dumps(_short_mix_timeline(), ensure_ascii=False), encoding="utf-8")
        proc = run_audio(project, first, "--force", report=first_report)
        self.assert_ok(proc, "forced rerender")
        self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), before_hash)

    def test_invalid_timelines_and_unsafe_paths_are_actionable(self) -> None:
        # Broken JSON.
        broken = self.tmp / "broken_json"
        broken.mkdir()
        (broken / "timeline.json").write_text("{not json", encoding="utf-8")
        proc = run_audio(broken, self.out_dir / "broken.wav")
        self.assert_failed(proc, "timeline.json", "不是有效的 JSON", "第 1 行")
        self.assertFalse((self.out_dir / "broken.wav").exists())

        # Gap between shots.
        gap_timeline = build_timeline(
            5.0,
            [{"id": "first", "start_s": 0.0, "end_s": 2.0}, {"id": "second", "start_s": 2.5, "end_s": 5.0}],
            source_paths=["assets/note.txt"],
        )
        project = write_project(self.tmp / "gap", gap_timeline, extra_files={"assets/note.txt": "note"})
        proc = run_audio(project, self.out_dir / "gap.wav")
        self.assert_failed(proc, "second", "必须与上一镜 end_s 连续", "不能留空或重叠")
        self.assertFalse((self.out_dir / "gap.wav").exists())

        # Absolute asset path and path escaping the project root.
        escape_timeline = build_timeline(
            2.0,
            [{"id": "bad", "start_s": 0.0, "end_s": 2.0, "voice": "/tmp/absolute.wav"}],
            music="../outside.wav",
            source_paths=["assets/note.txt"],
        )
        project = write_project(self.tmp / "escape", escape_timeline, extra_files={"assets/note.txt": "note"})
        proc = run_audio(project, self.out_dir / "escape.wav")
        self.assert_failed(proc, "timeline.music", "路径超出工程根目录", "不能使用绝对路径")
        self.assertFalse((self.out_dir / "escape.wav").exists())

    def test_timeline_without_audio_sources_outputs_exact_silence(self) -> None:
        timeline = build_timeline(
            2.0,
            [{"id": "only", "start_s": 0.0, "end_s": 2.0}],
            source_paths=["assets/note.txt"],
            title="无音频素材",
        )
        project = write_project(self.tmp / "silent", timeline, extra_files={"assets/note.txt": "只有文字原料"})
        output = self.out_dir / "silent.wav"
        report_path = self.out_dir / "silent.json"
        proc = run_audio(project, output, report=report_path)
        self.assert_ok(proc, "silent timeline")
        _, audio = read_wav(output)
        self.assertEqual(audio.shape, (2 * SR, 2))
        self.assertTrue(np.all(audio == 0.0))
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["counts"], {"voice_cues": 0, "sfx_cues": 0, "music_tracks": 0})
        self.assertTrue(any("等长静音" in warning for warning in report["warnings"]))
        self.assertIsNone(report["voice_over_music"])
        self.assertIsNone(report["loudness"]["true_peak_dbtp"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
