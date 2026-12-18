"""Shared helpers for tests/cli. Only stdlib and local FFmpeg are used."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI_DIR = Path(__file__).resolve().parent
REPO_ROOT = CLI_DIR.parents[1]
DOUBLES_DIR = CLI_DIR / "doubles"


def run_cli(root: Path, args: list[str], extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "motionstory", *args],
        cwd=str(root),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def run_repo_cli(args: list[str], extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return run_cli(REPO_ROOT, args, extra_env)


def parse_json_stdout(completed: subprocess.CompletedProcess) -> dict:
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"stdout is not JSON: {exc}\nstdout={completed.stdout!r}\nstderr={completed.stderr!r}"
        ) from exc


def make_isolated_root(tmp: Path) -> Path:
    """Copy the CLI package into a temp module root without relying on sibling modules."""
    iso = tmp / "iso-root"
    iso.mkdir(parents=True)
    shutil.copytree(
        REPO_ROOT / "motionstory",
        iso / "motionstory",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return iso


def install_double(iso_root: Path, name: str) -> None:
    """Install a test double as python3 -m <name>. Test-only, never production modules."""
    source = DOUBLES_DIR / f"{name}_main.py"
    target_dir = iso_root / name
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "__init__.py").write_text("", encoding="utf-8")
    shutil.copyfile(source, target_dir / "__main__.py")


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def make_beat(index: int = 1, **overrides: object) -> dict:
    beat = {
        "purpose": f"purpose-{index}",
        "title": f"标题{index}",
        "text": f"第 {index} 段文字",
        "source_ids": ["note"],
        "show_source": False,
        "layout": "title" if index == 1 else "closing",
        "weight": 1.0,
    }
    beat.update(overrides)
    return beat


def sample_brief(project: Path, *, title: str = "样例片·确认", duration_s: float = 2.0, beats: list | None = None) -> dict:
    materials = project / "materials"
    materials.mkdir(parents=True, exist_ok=True)
    (materials / "note.txt").write_text("自制裁剪说明，不含任何私有素材。\n", encoding="utf-8")
    brief = {
        "title": title,
        "goal": "验证跨助手接续与确认状态",
        "duration_s": duration_s,
        "style": "简洁信息卡",
        "requirements": "只用工程内自制裁剪材料",
        "direction": "先提出问题，再给出结论",
        "sources": [{"id": "note", "path": "materials/note.txt"}],
        "beats": beats if beats is not None else [],
    }
    write_json(project / "brief.json", brief)
    return brief


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def generate_silent_video(path: Path, seconds: float, *, color: str = "0x3366cc") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=160x90:r=10:d={seconds:.3f}",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-movflags",
        "+faststart",
        str(path),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ffprobe_media(path: Path) -> dict:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(completed.stdout)


def decode_check(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path), "-f", "null", "-"],
        text=True,
        capture_output=True,
        check=False,
    )


def generate_tone_wav(path: Path, seconds: float, *, frequency: int = 440) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={frequency}:sample_rate=48000:duration={seconds:.3f}",
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(path),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)


class CliCase(unittest.TestCase):
    """Isolated root + fresh project for each test. No sibling module is copied in."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="motionstory-cli-")
        self.tmp = Path(self._tmp.name)
        self.iso = make_isolated_root(self.tmp)
        self.project = self.tmp / "project"
        self.project.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def cli(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return run_cli(self.iso, list(args), env)

    def ok(self, *args: str, env: dict[str, str] | None = None) -> dict:
        completed = self.cli(*args, env=env)
        self.assertEqual(completed.returncode, 0, msg=f"stdout={completed.stdout}\nstderr={completed.stderr}")
        return parse_json_stdout(completed)

    def fail(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        completed = self.cli(*args, env=env)
        self.assertNotEqual(completed.returncode, 0, msg=f"expected failure, stdout={completed.stdout}")
        self.assertTrue(completed.stderr.strip(), msg="failure must explain the reason on stderr")
        return completed

    def confirmations(self) -> list[Path]:
        directory = self.project / ".motionstory" / "confirmations"
        if not directory.is_dir():
            return []
        return sorted(directory.glob("v*.json"))
