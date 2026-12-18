"""Static contract checks for the motionstory skill package.

Run from the workspace root:
    python3 -m unittest discover -s skills/motionstory/tests -v

These checks prove the skill files, example, and desk-drill fixtures are
internally consistent. They do not invoke the motionstory CLI or render
any media, and they do not claim integration or audiovisual acceptance.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import struct
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]

EXAMPLE_IMAGE_SHA256 = "b3721b919a6f0207b1a366d91422c2d37934d5157b7805fba5834ec553438e48"

ALLOWED_BRIEF_KEYS = {
    "title", "goal", "duration_s", "style", "requirements", "direction",
    "sources", "beats", "music",
}
REQUIRED_BEAT_KEYS = {"purpose", "title", "text", "source_ids", "show_source", "layout", "weight"}
OPTIONAL_BEAT_KEYS = {"image", "voice", "sfx"}
BASE_LAYOUTS = {"title", "quote", "evidence", "image", "closing"}


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_brief_contract(root: Path, data: object, *, require_beats: bool) -> list[str]:
    """Check the published brief.json contract without importing the CLI."""
    issues: list[str] = []
    if not isinstance(data, dict):
        return ["brief.json must be an object"]
    unknown = sorted(set(data) - ALLOWED_BRIEF_KEYS)
    if unknown:
        issues.append(f"unknown brief keys: {unknown}")
    for key in ("title", "goal", "style", "requirements", "direction"):
        if key not in data or not _is_text(data[key]):
            issues.append(f"{key} must be a non-empty string")
    if "duration_s" not in data or not _is_number(data["duration_s"]) or data["duration_s"] <= 0:
        issues.append("duration_s must be a positive number of seconds")

    source_ids: set[str] = set()
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        issues.append("sources must be a non-empty array")
    else:
        for index, item in enumerate(sources):
            label = f"sources[{index}]"
            if not isinstance(item, dict) or set(item) != {"id", "path"}:
                issues.append(f"{label} must contain exactly id and path")
                continue
            sid = item.get("id")
            if not _is_text(sid):
                issues.append(f"{label}.id must be a non-empty string")
            elif sid in source_ids:
                issues.append(f"{label}.id duplicates {sid!r}")
            else:
                source_ids.add(sid)
            _check_relative_file(root, item.get("path"), f"{label}.path", issues)

    if "music" in data:
        _check_relative_file(root, data["music"], "music", issues)

    beats = data.get("beats")
    if not isinstance(beats, list):
        issues.append("beats must be an array")
        return issues
    if require_beats and not beats:
        issues.append("beats must contain at least one beat")
    for index, beat in enumerate(beats):
        label = f"beats[{index}]"
        if not isinstance(beat, dict):
            issues.append(f"{label} must be an object")
            continue
        unknown = sorted(set(beat) - REQUIRED_BEAT_KEYS - OPTIONAL_BEAT_KEYS)
        if unknown:
            issues.append(f"{label} has unknown keys: {unknown}")
        for key in ("purpose", "title", "text", "layout"):
            if not _is_text(beat.get(key)):
                issues.append(f"{label}.{key} must be a non-empty string")
        refs = beat.get("source_ids")
        if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
            issues.append(f"{label}.source_ids must be an array of strings")
        else:
            for ref in refs:
                if ref not in source_ids:
                    issues.append(f"{label}.source_ids references unknown id {ref!r}")
        if not isinstance(beat.get("show_source"), bool):
            issues.append(f"{label}.show_source must be a boolean")
        weight = beat.get("weight")
        if not _is_number(weight) or weight <= 0:
            issues.append(f"{label}.weight must be a positive number")
        for key in OPTIONAL_BEAT_KEYS:
            if key in beat:
                _check_relative_file(root, beat[key], f"{label}.{key}", issues)
    return issues


def _check_relative_file(root: Path, value: object, label: str, issues: list[str]) -> None:
    if not _is_text(value):
        issues.append(f"{label} must be a non-empty relative path string")
        return
    if Path(value).is_absolute() or value.startswith("~"):
        issues.append(f"{label} must be relative: {value!r}")
        return
    try:
        root_resolved = root.resolve()
        target = (root / value).resolve(strict=False)
        target.relative_to(root_resolved)
    except (OSError, ValueError):
        issues.append(f"{label} escapes the project root: {value!r}")
        return
    if not target.is_file():
        issues.append(f"{label} does not exist as a file: {value!r}")


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def text_files() -> list[Path]:
    suffixes = {".md", ".json", ".py", ".tsv", ".txt", ".sh"}
    return sorted(
        path for path in SKILL_ROOT.rglob("*")
        if path.is_file() and path.suffix in suffixes and "__pycache__" not in path.parts
    )


class SkillDocumentTests(unittest.TestCase):
    def test_frontmatter_and_core_files(self) -> None:
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
        self.assertIsNotNone(match, "SKILL.md needs YAML frontmatter")
        front = match.group(1)
        self.assertRegex(front, r"(?m)^name:\s*motionstory\s*$")
        self.assertRegex(front, r"(?m)^description:\s*\S+")
        for rel in ("references/directing.md", "references/project-format.md", "examples/minimal/README.md", "cases/README.md"):
            self.assertTrue((SKILL_ROOT / rel).is_file(), f"missing {rel}")

    def test_skill_requires_explicit_user_confirmation(self) -> None:
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        for required in (
            "只有用户针对当前视频方案和需求的明确肯定才算确认",
            "不要替用户编造确认语",
            "confirm PROJECT --user-statement",
            "python3 -m motionstory status PROJECT",
            "python3 -m motionstory plan PROJECT",
            "python3 -m motionstory render PROJECT",
            "不伪造时间线或成片",
        ):
            self.assertIn(required, text)

    def test_markdown_links_resolve(self) -> None:
        link_pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for path in sorted(SKILL_ROOT.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for target in link_pattern.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                resolved = (path.parent / target.split("#", 1)[0]).resolve()
                self.assertTrue(resolved.exists(), f"{path.relative_to(SKILL_ROOT)} links to missing {target}")

    def test_format_reference_names_full_contract(self) -> None:
        text = (SKILL_ROOT / "references" / "project-format.md").read_text(encoding="utf-8")
        for token in (
            "title", "goal", "duration_s", "style", "requirements", "direction",
            "sources", "beats", "music", "purpose", "text", "source_ids",
            "show_source", "layout", "weight", "image", "voice", "sfx",
            "shots", "id", "start_s", "end_s",
            "python3 -m motionstory brief", "python3 -m motionstory status",
            "python3 -m motionstory confirm", "python3 -m motionstory plan",
            "python3 -m motionstory render",
            "python3 -m director", "python3 -m visual", "python3 -m audio",
        ):
            self.assertIn(token, text, f"project-format.md omits {token}")

    def test_public_docs_have_no_local_paths_or_secret_markers(self) -> None:
        unsafe = re.compile(r"(/Users/|/home/|/private/var/|BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})")
        for path in text_files():
            if path.resolve() == Path(__file__).resolve():
                continue
            content = path.read_text(encoding="utf-8")
            self.assertIsNone(unsafe.search(content), f"local path or secret marker in {path.relative_to(SKILL_ROOT)}")


class ExampleTests(unittest.TestCase):
    def test_minimal_example_meets_brief_contract(self) -> None:
        root = SKILL_ROOT / "examples" / "minimal"
        data = load_json(root / "brief.json")
        self.assertEqual(validate_brief_contract(root, data, require_beats=True), [])
        assert isinstance(data, dict)
        self.assertEqual(data["duration_s"], 20)
        self.assertNotIn("music", data)
        layouts = {beat["layout"] for beat in data["beats"]}
        self.assertTrue({"title", "quote", "image", "closing"} <= layouts)
        self.assertTrue(all(layout in BASE_LAYOUTS for layout in layouts))
        self.assertEqual({beat["show_source"] for beat in data["beats"]}, {True, False})
        image_beat = next(beat for beat in data["beats"] if beat["layout"] == "image")
        self.assertEqual(image_beat["image"], "assets/three-stage-card.png")
        self.assertIn("card", image_beat["source_ids"])
        self.assertTrue((root / "assets" / "notes.md").read_text(encoding="utf-8").strip())

    def test_example_image_is_expected_png(self) -> None:
        image = SKILL_ROOT / "examples" / "minimal" / "assets" / "three-stage-card.png"
        raw = image.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXAMPLE_IMAGE_SHA256)
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", raw[16:24])
        self.assertEqual((width, height), (1600, 900))

    def test_readme_explains_how_to_run(self) -> None:
        text = (SKILL_ROOT / "examples" / "minimal" / "README.md").read_text(encoding="utf-8")
        for token in ("motionstory", "confirm", "plan", "render", "ffprobe", "不覆盖旧文件"):
            self.assertIn(token, text)

    def test_validator_catches_broken_copies(self) -> None:
        root = SKILL_ROOT / "examples" / "minimal"
        base = load_json(root / "brief.json")
        assert isinstance(base, dict)
        broken_cases = []
        missing_source = copy.deepcopy(base)
        missing_source["sources"][0]["path"] = "assets/missing.md"
        broken_cases.append(missing_source)
        bad_weight = copy.deepcopy(base)
        bad_weight["beats"][0]["weight"] = 0
        broken_cases.append(bad_weight)
        unknown_ref = copy.deepcopy(base)
        unknown_ref["beats"][1]["source_ids"] = ["nope"]
        broken_cases.append(unknown_ref)
        escape = copy.deepcopy(base)
        escape["sources"][0]["path"] = "../unconfirmed/brief.json"
        broken_cases.append(escape)
        for broken in broken_cases:
            with self.subTest(broken=broken):
                self.assertNotEqual(validate_brief_contract(root, broken, require_beats=True), [])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(validate_brief_contract(Path(tmp), base, require_beats=True), [])


class DeskDrillTests(unittest.TestCase):
    def test_unconfirmed_case_is_valid_but_unconfirmed(self) -> None:
        root = SKILL_ROOT / "cases" / "unconfirmed"
        data = load_json(root / "brief.json")
        self.assertEqual(validate_brief_contract(root, data, require_beats=False), [])
        assert isinstance(data, dict)
        self.assertEqual(data["beats"], [])
        self.assertFalse((root / ".motionstory").exists())
        self.assertFalse((root / "output").exists())
        transcript = (root / "README.md").read_text(encoding="utf-8")
        for token in ("案头演练", "不是 CLI 实测", "未在本次执行", "不运行 `confirm`", "show_source"):
            self.assertIn(token, transcript)

    def test_handoff_case_changes_duration_and_reflows_beats(self) -> None:
        root = SKILL_ROOT / "cases" / "handoff"
        v1 = load_json(root / "brief.v1.json")
        v2 = load_json(root / "brief.v2.json")
        self.assertEqual(validate_brief_contract(root, v1, require_beats=True), [])
        self.assertEqual(validate_brief_contract(root, v2, require_beats=True), [])
        assert isinstance(v1, dict) and isinstance(v2, dict)
        self.assertEqual(v1["duration_s"], 20)
        self.assertEqual(v2["duration_s"], 180)
        for key in ("title", "goal", "style", "requirements", "direction", "sources"):
            self.assertEqual(v1[key], v2[key], f"{key} should stay fixed across the duration change")
        self.assertGreater(len(v2["beats"]), len(v1["beats"]))
        self.assertNotEqual(
            [beat["weight"] for beat in v1["beats"]],
            [beat["weight"] for beat in v2["beats"]],
        )
        titles = [beat["title"] for beat in v2["beats"]]
        texts = [beat["text"] for beat in v2["beats"]]
        self.assertEqual(len(titles), len(set(titles)), "v2 beats must not mechanically repeat titles")
        self.assertEqual(len(texts), len(set(texts)), "v2 beats must not mechanically repeat copy")
        for beat in v2["beats"]:
            self.assertTrue(beat["source_ids"], "every v2 beat must keep its source trail")
            self.assertEqual(beat["source_ids"], ["event-notes"])
        self.assertFalse((root / ".motionstory").exists())
        self.assertFalse((root / "output").exists())
        transcript = (root / "README.md").read_text(encoding="utf-8")
        for token in (
            "案头演练",
            "真实复验",
            "不是真实跨助手会话",
            "`render` 未执行",
            "changed_fields",
            "duration_s",
            "--user-statement",
            "180",
        ):
            self.assertIn(token, transcript)

    def test_cases_readme_distinguishes_drill_from_real_run(self) -> None:
        text = (SKILL_ROOT / "cases" / "README.md").read_text(encoding="utf-8")
        for token in (
            "案头演练",
            "未执行 CLI",
            "真实 `motionstory` CLI 与 `director` 复验",
            "不是真实跨助手会话",
            "没有执行 `render`",
            "静态校验只证明",
        ):
            self.assertIn(token, text)

    def test_handoff_verifier_is_optional_and_separate_from_static_tests(self) -> None:
        verifier = SKILL_ROOT / "tests" / "verify_handoff_flow.py"
        self.assertTrue(verifier.is_file())
        self.assertFalse(verifier.name.startswith("test_"), "module-dependent verifier must not gate static test discovery")
        text = verifier.read_text(encoding="utf-8")
        self.assertIn("--ctx", text)
        self.assertIn("duration_s", text)
        self.assertIn("180", text)


if __name__ == "__main__":
    unittest.main()
