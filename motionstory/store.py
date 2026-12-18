"""Owner of files inside a project.

Layout:
    brief.json                              assistant-managed draft
    timeline.json                           director output, may be hand-edited
    output/<slug>-vNN.mp4                   published renders, never overwritten
    .motionstory/confirmations/vNNNN.json   immutable confirmation versions
    .motionstory/plan.json                  binding of timeline install to confirmation
    .motionstory/timeline-history/          archives of replaced timelines
    .motionstory/staging/                   temporary work, removed after each command
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .errors import MotionstoryError
from .schema import canonical_sha256

STATE_DIR = ".motionstory"
CONFIRM_DIR = "confirmations"
PLAN_FILE = "plan.json"
HISTORY_DIR = "timeline-history"
STAGING_DIR = "staging"

_CONFIRM_FILE_RE = re.compile(r"^v(\d{4,})\.json$")


def brief_path(project: Path) -> Path:
    return project / "brief.json"


def timeline_path(project: Path) -> Path:
    return project / "timeline.json"


def state_dir(project: Path) -> Path:
    return project / STATE_DIR


def confirmations_dir(project: Path) -> Path:
    return state_dir(project) / CONFIRM_DIR


def plan_record_path(project: Path) -> Path:
    return state_dir(project) / PLAN_FILE


def outputs_dir(project: Path) -> Path:
    return project / "output"


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        _fsync_dir(path.parent)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def dumps_json(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_json_atomic(path: Path, value: Any) -> None:
    write_atomic(path, dumps_json(value))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_confirmation(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    version = record.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return False
    snapshot = record.get("snapshot")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("sources"), list):
        return False
    if not isinstance(record.get("user_statement"), str) or not record["user_statement"].strip():
        return False
    if not isinstance(record.get("confirmed_at"), str) or not record["confirmed_at"].strip():
        return False
    if not isinstance(record.get("digest"), str):
        return False
    return record["digest"] == canonical_sha256(snapshot)


def confirmation_file_numbers(project: Path) -> list[int]:
    directory = confirmations_dir(project)
    if not directory.is_dir():
        return []
    numbers = []
    for entry in directory.iterdir():
        match = _CONFIRM_FILE_RE.match(entry.name)
        if match and entry.is_file():
            numbers.append(int(match.group(1)))
    return sorted(numbers)


def list_confirmations(project: Path) -> list[dict[str, Any]]:
    """Return valid immutable confirmation records ordered by version."""
    records = []
    for number in confirmation_file_numbers(project):
        path = confirmations_dir(project) / f"v{number:04d}.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if _valid_confirmation(record) and record["version"] == number:
            records.append(record)
    return records


def current_confirmation(project: Path) -> dict[str, Any] | None:
    records = list_confirmations(project)
    return records[-1] if records else None


def record_confirmation(
    project: Path, snapshot: dict[str, Any], user_statement: str, confirmed_at: str
) -> dict[str, Any]:
    existing = confirmation_file_numbers(project)
    version = existing[-1] + 1 if existing else 1
    record = {
        "version": version,
        "confirmed_at": confirmed_at,
        "user_statement": user_statement,
        "snapshot": snapshot,
        "digest": canonical_sha256(snapshot),
    }
    path = confirmations_dir(project) / f"v{version:04d}.json"
    # The version number is greater than every existing file, so os.replace
    # cannot overwrite an earlier confirmation.
    write_json_atomic(path, record)
    return record


def read_plan_record(project: Path) -> dict[str, Any] | None:
    path = plan_record_path(project)
    if not path.exists():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MotionstoryError(f"plan 绑定记录损坏：{path}（{exc}）；请重新运行 plan。") from exc
    if not isinstance(record, dict):
        raise MotionstoryError(f"plan 绑定记录格式无效：{path}；请重新运行 plan。")
    return record


def write_plan_record(project: Path, record: dict[str, Any]) -> None:
    write_json_atomic(plan_record_path(project), record)


def archive_timeline(project: Path, data: bytes, timestamp: str) -> str:
    history = state_dir(project) / HISTORY_DIR
    digest = sha256_bytes(data)[:8]
    stem = f"timeline-{timestamp}-{digest}"
    candidate = history / f"{stem}.json"
    counter = 2
    while candidate.exists():
        candidate = history / f"{stem}-{counter}.json"
        counter += 1
    write_atomic(candidate, data)
    return candidate.relative_to(project).as_posix()


def list_outputs(project: Path) -> list[dict[str, Any]]:
    directory = outputs_dir(project)
    if not directory.is_dir():
        return []
    outputs = []
    for entry in sorted(directory.iterdir()):
        if entry.is_file() and entry.suffix.lower() == ".mp4":
            outputs.append(
                {
                    "path": entry.relative_to(project).as_posix(),
                    "size_bytes": entry.stat().st_size,
                }
            )
    return outputs
