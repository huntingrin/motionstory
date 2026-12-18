"""Use cases for brief, status, confirm, plan, and render."""

from __future__ import annotations

import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from . import pipeline, store
from .errors import MotionstoryError
from .schema import (
    canonical_sha256,
    changed_fields,
    confirmable_snapshot,
    load_json,
    validate_brief,
    validate_timeline,
    validate_timeline_against_brief,
)

DRAFT_TEMPLATE: dict[str, Any] = {
    "title": "",
    "goal": "",
    "duration_s": None,
    "style": "",
    "requirements": "",
    "direction": "",
    "sources": [],
    "beats": [],
}

CONFIRM_HELP = (
    "confirm 需要 --user-statement：请填写用户明确确认需求与方向的原始表述；"
    "不得由工具猜测、代填或自动确认。"
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _archive_stamp() -> str:
    return datetime.now().astimezone().strftime("%Y%m%dT%H%M%S%f")


def _new_project_dir(argument: str) -> Path:
    project = Path(argument).expanduser()
    if project.exists() and not project.is_dir():
        raise MotionstoryError(f"工程路径已存在但不是目录：{project}")
    try:
        project.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MotionstoryError(f"无法创建工程目录 {project}：{exc}") from exc
    return project.resolve()


def _existing_project_dir(argument: str) -> Path:
    project = Path(argument).expanduser()
    if not project.is_dir():
        raise MotionstoryError(f"工程目录不存在：{project}（请确认 PROJECT 路径，或先运行 brief 生成草案）")
    return project.resolve()


def _require_brief(project: Path) -> dict[str, Any]:
    path = store.brief_path(project)
    if not path.exists():
        raise MotionstoryError("未找到 brief.json：请先运行 brief 生成创作草案并填写。")
    data = load_json(path, "brief.json")
    if not isinstance(data, dict):
        raise MotionstoryError("brief.json 顶层必须是 JSON 对象。")
    return data


def _format_issue_block(prefix: str, issues: list[str]) -> str:
    return prefix + "\n" + "\n".join(f" - {issue}" for issue in issues)


def _confirmation_problem(project: Path, brief: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str], str | None]:
    current = store.current_confirmation(project)
    snapshot = confirmable_snapshot(brief)
    if current is None:
        return (
            None,
            [],
            "尚未确认需求与方向：请先取得用户明确确认，再运行 confirm --user-statement '<用户原话>'；禁止自动确认。",
        )
    changed = changed_fields(current.get("snapshot"), snapshot)
    digest_matches = canonical_sha256(snapshot) == current.get("digest")
    if digest_matches and not changed:
        return current, [], None
    fields = ", ".join(changed) if changed else "内容摘要"
    return (
        current,
        changed,
        f"确认已失效：brief 的以下内容在确认后发生变化：{fields}。请向用户重新确认并运行 confirm，再继续制作。",
    )


def _pending_questions(
    project: Path, data: dict[str, Any], issues: list[str], valid: bool
) -> list[str]:
    questions: list[str] = []
    field_questions = (
        ("brief.title", "影片标题是什么？"),
        ("brief.goal", "这支片子要达成什么目标？"),
        ("brief.duration_s", "目标时长是多少秒？"),
        ("brief.style", "希望采用什么风格？"),
        ("brief.requirements", "有哪些必须满足的要求？"),
        ("brief.direction", "内容方向或叙事结构希望怎么走？"),
    )
    for prefix, question in field_questions:
        if any(item.startswith(prefix) for item in issues):
            questions.append(question)
    if any(item.startswith("brief.sources") for item in issues):
        questions.append("请提供至少一份本地原料，把素材放进工程目录，并在 sources 中用相对工程根目录的路径登记。")
    if any(item.startswith("brief.beats") for item in issues):
        questions.append("请修正 beats 的缺项或类型；确认前 beats 可以是空数组。")
    if any(item.startswith("brief.music") for item in issues):
        questions.append("请把 music 改成工程内存在的音频相对路径，或省略 music。")
    if any("未知字段" in item for item in issues):
        questions.append("请删除 brief.json 中的未知字段，保持约定结构。")
    if valid:
        current, _, problem = _confirmation_problem(project, data)
        if problem:
            questions.append(problem)
        del current
    elif issues and not questions:
        questions.append("请先修正 brief.issues 列出的 brief.json 问题（或运行 brief 生成草案并补全）。")
    return questions


def cmd_brief(argument: str) -> dict[str, Any]:
    project = _new_project_dir(argument)
    path = store.brief_path(project)
    created = False
    if not path.exists():
        try:
            store.write_json_atomic(path, DRAFT_TEMPLATE)
        except OSError as exc:
            raise MotionstoryError(f"无法生成 brief.json：{exc}") from exc
        created = True
    if not path.is_file():
        raise MotionstoryError(f"brief.json 不是文件：{path}")
    data = load_json(path, "brief.json")
    if not isinstance(data, dict):
        raise MotionstoryError("brief.json 顶层必须是 JSON 对象；请修正后再读取。")
    issues = validate_brief(project, data, require_beats=False)
    valid = not issues
    return {
        "project": str(project),
        "brief_path": "brief.json",
        "created": created,
        "valid": valid,
        "draft": data,
        "missing": issues,
        "pending_questions": _pending_questions(project, data, issues, valid),
    }


def cmd_status(argument: str) -> dict[str, Any]:
    project = _existing_project_dir(argument)
    brief_exists = store.brief_path(project).is_file()
    brief_data: dict[str, Any] | None = None
    brief_issues: list[str] = []
    plan_brief_issues: list[str] = []
    if not brief_exists:
        brief_issues = ["brief.json 不存在；请先运行 brief 生成创作草案并补全。"]
        plan_brief_issues = list(brief_issues)
    else:
        try:
            loaded = load_json(store.brief_path(project), "brief.json")
        except MotionstoryError as exc:
            brief_issues = [str(exc)]
            plan_brief_issues = list(brief_issues)
        else:
            if not isinstance(loaded, dict):
                brief_issues = ["brief.json: 顶层必须是 JSON 对象"]
                plan_brief_issues = list(brief_issues)
            else:
                brief_data = loaded
                brief_issues = validate_brief(project, loaded, require_beats=False)
                plan_brief_issues = validate_brief(project, loaded, require_beats=True)

    records = store.list_confirmations(project)
    current = records[-1] if records else None
    if brief_data is not None and current is not None:
        snapshot = confirmable_snapshot(brief_data)
        changed = changed_fields(current.get("snapshot"), snapshot)
        matches = canonical_sha256(snapshot) == current.get("digest")
    else:
        changed = []
        matches = False
    confirmation_report = {
        "exists": current is not None,
        "current_version": current["version"] if current else None,
        "confirmed_at": current.get("confirmed_at") if current else None,
        "user_statement": current.get("user_statement") if current else None,
        "digest": current.get("digest") if current else None,
        "matches_brief": matches,
        "changed_fields": changed,
        "history_versions": [record["version"] for record in records],
    }

    confirmation_block = ""
    if current is None:
        confirmation_block = (
            "尚未确认需求与方向：请向用户确认后运行 confirm --user-statement '<用户原话>'；禁止自动确认。"
        )
    elif not matches:
        fields = ", ".join(changed) if changed else "内容摘要"
        confirmation_block = f"当前确认已失效（变更字段：{fields}）；请向用户重新确认并运行 confirm。"

    timeline_exists = store.timeline_path(project).is_file()
    timeline_data: Any = None
    timeline_valid = False
    timeline_sha: str | None = None
    schema_issues: list[str] = []
    compat_issues: list[str] = []
    if timeline_exists:
        try:
            raw = store.timeline_path(project).read_bytes()
            timeline_sha = store.sha256_bytes(raw)
            timeline_data = load_json(store.timeline_path(project), "timeline.json")
        except (OSError, MotionstoryError) as exc:
            schema_issues = [str(exc)]
        else:
            schema_issues = validate_timeline(project, timeline_data)
            timeline_valid = not schema_issues
            if timeline_valid:
                if brief_data is not None:
                    compat_issues = validate_timeline_against_brief(timeline_data, brief_data)
                else:
                    compat_issues = ["brief.json 无效或缺失，无法核对时间线与 brief 的一致性。"]

    plan_record: dict[str, Any] | None = None
    plan_error: str | None = None
    try:
        plan_record = store.read_plan_record(project)
    except MotionstoryError as exc:
        plan_error = str(exc)

    hand_edited = bool(
        plan_record
        and timeline_sha
        and isinstance(plan_record.get("timeline_sha256"), str)
        and plan_record["timeline_sha256"] != timeline_sha
    )
    plan_confirmation_current = bool(
        plan_record
        and current is not None
        and plan_record.get("confirmation_digest") == current.get("digest")
        and plan_record.get("confirmation_version") == current.get("version")
    )
    beats_changed = bool(
        plan_record
        and brief_data is not None
        and isinstance(plan_record.get("brief_beats_sha256"), str)
        and canonical_sha256(brief_data.get("beats")) != plan_record.get("brief_beats_sha256")
    )

    blocking_plan = list(plan_brief_issues)
    if confirmation_block:
        blocking_plan.append(confirmation_block)

    blocking_render = list(brief_issues)
    if confirmation_block:
        blocking_render.append(confirmation_block)
    if not timeline_exists:
        blocking_render.append("未找到 timeline.json：请先运行 plan 生成时间线。")
    else:
        blocking_render.extend(schema_issues)
        blocking_render.extend(compat_issues)
    if plan_error:
        blocking_render.append(plan_error)
    elif plan_record is None:
        blocking_render.append("未找到 plan 绑定记录（.motionstory/plan.json）：请先运行 plan 生成并绑定时间线。")
    elif current is not None and not plan_confirmation_current:
        blocking_render.append(
            f"当前 timeline.json 绑定的是旧确认（版本 {plan_record.get('confirmation_version')}），"
            f"与当前确认版本 {current.get('version')} 不一致；请重新 plan。"
        )

    shots_count = None
    duration_s = None
    if isinstance(timeline_data, dict):
        if isinstance(timeline_data.get("shots"), list):
            shots_count = len(timeline_data["shots"])
        duration_s = timeline_data.get("duration_s")

    return {
        "project": str(project),
        "brief": {
            "exists": brief_exists,
            "path": "brief.json",
            "valid": not brief_issues,
            "issues": brief_issues,
            "pending_questions": _pending_questions(project, brief_data or {}, brief_issues, not brief_issues and brief_data is not None),
        },
        "confirmation": confirmation_report,
        "timeline": {
            "exists": timeline_exists,
            "valid": timeline_valid,
            "issues": schema_issues,
            "compatible_with_brief": bool(timeline_exists and timeline_valid and not compat_issues),
            "compatibility_issues": compat_issues,
            "duration_s": duration_s,
            "shots": shots_count,
            "sha256": timeline_sha,
            "hand_edited_since_plan": hand_edited,
            "plan": plan_record,
            "plan_error": plan_error,
            "plan_confirmation_current": plan_confirmation_current,
            "beats_changed_since_plan": beats_changed,
        },
        "outputs": store.list_outputs(project),
        "can_plan": not blocking_plan,
        "can_render": not blocking_render,
        "blocking_plan": blocking_plan,
        "blocking_render": blocking_render,
    }


def cmd_confirm(argument: str, user_statement: str | None) -> dict[str, Any]:
    if user_statement is None or not isinstance(user_statement, str) or not user_statement.strip():
        raise MotionstoryError(CONFIRM_HELP)
    project = _existing_project_dir(argument)
    brief = _require_brief(project)
    issues = validate_brief(project, brief, require_beats=False)
    if issues:
        raise MotionstoryError(_format_issue_block("brief.json 尚不能确认，请先修正以下缺项：", issues))
    statement = user_statement.strip()
    snapshot = confirmable_snapshot(brief)
    digest = canonical_sha256(snapshot)
    current = store.current_confirmation(project)
    confirm_dir = store.confirmations_dir(project)
    if current is not None and current.get("digest") == digest:
        relative = (confirm_dir / f"v{current['version']:04d}.json").relative_to(project).as_posix()
        return {
            "recorded": False,
            "already_current": True,
            "version": current["version"],
            "confirmation_path": relative,
            "confirmed_at": current["confirmed_at"],
            "digest": current["digest"],
            "user_statement": current["user_statement"],
            "message": "当前 brief 的需求与方向已由此版本确认，未新增版本。",
        }
    confirmed_at = _now_iso()
    record = store.record_confirmation(project, snapshot, statement, confirmed_at)
    relative = (confirm_dir / f"v{record['version']:04d}.json").relative_to(project).as_posix()
    return {
        "recorded": True,
        "already_current": False,
        "version": record["version"],
        "confirmation_path": relative,
        "confirmed_at": record["confirmed_at"],
        "digest": record["digest"],
        "user_statement": record["user_statement"],
        "snapshot": record["snapshot"],
    }


def cmd_plan(argument: str) -> dict[str, Any]:
    project = _existing_project_dir(argument)
    brief = _require_brief(project)
    issues = validate_brief(project, brief, require_beats=True)
    if issues:
        raise MotionstoryError(_format_issue_block("brief.json 尚未就绪，不能 plan：", issues))
    current, _, problem = _confirmation_problem(project, brief)
    if problem:
        raise MotionstoryError(problem)
    assert current is not None  # problem is None only with a current confirmation
    pipeline.ensure_module_available("director", "plan 生成可编辑时间线")

    staging_root = store.state_dir(project) / store.STAGING_DIR
    staging_root.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="plan-", dir=str(staging_root)))
    try:
        produced = workdir / "timeline.json"
        pipeline.run_project_module("director", project, produced, "时间线")
        timeline = load_json(produced, "director 输出的 timeline.json")
        timeline_issues = validate_timeline(project, timeline)
        if not timeline_issues:
            timeline_issues = validate_timeline_against_brief(timeline, brief)
        if timeline_issues:
            raise MotionstoryError(
                _format_issue_block("director 输出的时间线不符合约定，未替换现有工程时间线：", timeline_issues)
            )
        produced_bytes = produced.read_bytes()
        timeline_file = store.timeline_path(project)
        archived = None
        if timeline_file.exists():
            if not timeline_file.is_file():
                raise MotionstoryError(f"timeline.json 路径已存在但不是文件：{timeline_file}")
            archived = store.archive_timeline(project, timeline_file.read_bytes(), _archive_stamp())
        store.write_atomic(timeline_file, produced_bytes)
        plan_record = {
            "confirmation_version": current["version"],
            "confirmation_digest": current["digest"],
            "planned_at": _now_iso(),
            "timeline_sha256": store.sha256_bytes(produced_bytes),
            "brief_beats_sha256": canonical_sha256(brief.get("beats")),
        }
        store.write_plan_record(project, plan_record)
        return {
            "planned": True,
            "timeline_path": "timeline.json",
            "confirmation_version": current["version"],
            "confirmation_digest": current["digest"],
            "duration_s": timeline["duration_s"],
            "shots": len(timeline["shots"]),
            "archived_previous_timeline": archived,
            "timeline_sha256": plan_record["timeline_sha256"],
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def cmd_render(argument: str) -> dict[str, Any]:
    project = _existing_project_dir(argument)
    brief = _require_brief(project)
    issues = validate_brief(project, brief, require_beats=False)
    if issues:
        raise MotionstoryError(_format_issue_block("brief.json 无效，不能 render：", issues))
    current, _, problem = _confirmation_problem(project, brief)
    if problem:
        raise MotionstoryError(problem)
    assert current is not None

    timeline_file = store.timeline_path(project)
    if not timeline_file.is_file():
        raise MotionstoryError("未找到 timeline.json：请先运行 plan 生成时间线，再执行 render。")
    timeline = load_json(timeline_file, "timeline.json")
    timeline_issues = validate_timeline(project, timeline)
    if timeline_issues:
        raise MotionstoryError(_format_issue_block("timeline.json 无效，不能 render：", timeline_issues))
    compat_issues = validate_timeline_against_brief(timeline, brief)
    if compat_issues:
        raise MotionstoryError(
            _format_issue_block(
                "timeline.json 与当前已确认的 brief 不一致，不能沿用旧时间线或旧片长：",
                compat_issues,
            )
            + "\n手调时间线可以修改镜头内容与节奏；修改标题、时长、风格、方向或来源后，请重新确认并 plan。"
        )

    plan_record = store.read_plan_record(project)
    if plan_record is None:
        raise MotionstoryError("未找到 plan 绑定记录（.motionstory/plan.json）：请先运行 plan 生成并绑定时间线。")
    if not isinstance(plan_record.get("confirmation_digest"), str) or not isinstance(
        plan_record.get("confirmation_version"), int
    ):
        raise MotionstoryError("plan 绑定记录缺少确认版本信息；请重新运行 plan。")
    if (
        plan_record["confirmation_digest"] != current["digest"]
        or plan_record["confirmation_version"] != current["version"]
    ):
        raise MotionstoryError(
            f"当前 timeline.json 由旧确认（版本 {plan_record.get('confirmation_version')}）生成，"
            f"与当前确认（版本 {current['version']}）不一致；请重新 plan 生成新时间线。"
        )

    timeline_bytes = timeline_file.read_bytes()
    timeline_sha = store.sha256_bytes(timeline_bytes)
    hand_edited = timeline_sha != plan_record.get("timeline_sha256")
    expected_duration = float(timeline["duration_s"])

    pipeline.ensure_executable("ffmpeg")
    pipeline.ensure_executable("ffprobe")
    pipeline.ensure_module_available("visual", "无声画面生成")
    pipeline.ensure_module_available("audio", "混音生成")

    staging_root = store.state_dir(project) / store.STAGING_DIR
    staging_root.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="render-", dir=str(staging_root)))
    try:
        video = workdir / "visual.mp4"
        audio = workdir / "audio.wav"
        rendered = workdir / "rendered.mp4"
        pipeline.run_project_module("visual", project, video, "无声画面")
        video_probe = pipeline.probe_media(video)
        pipeline.validate_intermediate(video_probe, "video", expected_duration, "visual 无声画面")
        pipeline.run_project_module("audio", project, audio, "混音")
        audio_probe = pipeline.probe_media(audio)
        pipeline.validate_intermediate(audio_probe, "audio", expected_duration, "audio 混音")
        final_probe = pipeline.compose_mp4(video, audio, rendered, expected_duration)
        output_relative, final_path = pipeline.publish_output(project, timeline["title"], rendered)
        summary = pipeline.summarize_probe(final_probe)
        return {
            "rendered": True,
            "output": output_relative,
            "bytes": final_path.stat().st_size,
            "duration_s": summary["duration_s"],
            "video": summary.get("video"),
            "audio": summary.get("audio"),
            "shots": len(timeline["shots"]),
            "confirmation_version": current["version"],
            "timeline_sha256": timeline_sha,
            "hand_edited_timeline": hand_edited,
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def dispatch(command: str, argument: str, user_statement: str | None = None) -> dict[str, Any]:
    if command == "brief":
        return cmd_brief(argument)
    if command == "status":
        return cmd_status(argument)
    if command == "confirm":
        return cmd_confirm(argument, user_statement)
    if command == "plan":
        return cmd_plan(argument)
    if command == "render":
        return cmd_render(argument)
    raise MotionstoryError(f"未知命令：{command}")
