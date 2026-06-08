#!/usr/bin/env python3
"""Export local Codex chat threads from jsonl files to Markdown."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


INVALID_FILENAME_CHARS = r'<>:"/\\|?*'
MAX_FILENAME_PART_LENGTH = 80
MAX_FILENAME_LENGTH = 160
DEFAULT_CONFIG_FILENAME = "codex_chat_exporter.config.json"
ENV_CODEX_HOME_KEYS = ("CODEX_CHAT_EXPORTER_CODEX_HOME", "CODEX_HOME")
ROLLOUT_THREAD_ID_PATTERN = re.compile(
    r"rollout-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-(.+)\.jsonl$"
)


@dataclass
class ThreadIndexEntry:
    thread_id: str
    thread_name: str
    updated_at: str


@dataclass
class ChatMessage:
    role: str
    text: str
    timestamp: str
    phase: str | None = None


@dataclass
class ThreadProjectInfo:
    project_name: str
    project_path: str


@dataclass
class ExportResult:
    thread_id: str
    thread_name: str
    project_name: str
    project_path: str
    project_dir: Path
    markdown_path: Path
    copied_jsonl_paths: list[Path]
    message_count: int


def parse_limit_value(value: str | int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return None if value <= 0 else value

    text = str(value).strip().lower()
    if not text or text in {"all", "0", "全部"}:
        return None

    limit = int(text)
    return None if limit <= 0 else limit


def load_config(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_config(path: Path, config: dict) -> None:
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def resolve_codex_home(config_path: Path, cli_value: Path | None) -> Path:
    if cli_value is not None:
        return cli_value.expanduser()

    config = load_config(config_path)
    config_value = config.get("codex_home")
    if config_value:
        return Path(str(config_value)).expanduser()

    for env_key in ENV_CODEX_HOME_KEYS:
        env_value = os.environ.get(env_key)
        if env_value:
            return Path(env_value).expanduser()

    return Path.home() / ".codex"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read local Codex session jsonl files and export chats to Markdown."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(DEFAULT_CONFIG_FILENAME),
        help="Config file path. Default: %(default)s",
    )
    parser.add_argument(
        "--codex-home",
        type=Path,
        help="Codex data directory. Overrides config and environment variables.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List local threads from session_index.jsonl.")
    list_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum number of threads to print. Default: %(default)s",
    )

    export_parser = subparsers.add_parser("export", help="Export one thread to Markdown.")
    export_parser.add_argument("--thread-id", help="Thread ID to export. Default: latest thread.")
    export_parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path.cwd(),
        help="Directory where output files will be written. Default: current directory.",
    )
    export_parser.add_argument(
        "--title",
        help="Optional title override. Default: thread_name from session metadata.",
    )
    export_parser.add_argument(
        "--no-copy-jsonl",
        action="store_true",
        help="Skip copying source rollout jsonl files into the project.",
    )
    export_parser.add_argument(
        "--stdout",
        action="store_true",
        help="Print the Markdown to stdout in addition to writing the file.",
    )

    subparsers.add_parser("gui", help="Open the desktop GUI.")

    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict]:
    records: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records


def load_session_index(codex_home: Path) -> list[ThreadIndexEntry]:
    index_path = codex_home / "session_index.jsonl"
    if not index_path.exists():
        raise FileNotFoundError(f"session_index.jsonl not found under {codex_home}")

    entries: list[ThreadIndexEntry] = []
    for record in read_jsonl(index_path):
        entries.append(
            ThreadIndexEntry(
                thread_id=record["id"],
                thread_name=record.get("thread_name", "").strip(),
                updated_at=record.get("updated_at", ""),
            )
        )
    entries.sort(key=lambda entry: entry.updated_at, reverse=True)
    return entries


def summarize_rollout_file(path: Path) -> ThreadIndexEntry | None:
    thread_id = ""
    thread_name = ""
    updated_at = ""

    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue

            record = json.loads(line)
            record_type = record.get("type")
            payload = record.get("payload", {})

            if record_type == "session_meta":
                payload_id = str(payload.get("id", "")).strip()
                payload_time = str(payload.get("timestamp", "")).strip()
                if payload_id:
                    thread_id = payload_id
                if payload_time:
                    updated_at = payload_time
                continue

            if record_type == "event_msg" and payload.get("type") == "thread_name_updated":
                candidate_name = str(payload.get("thread_name", "")).strip()
                if candidate_name:
                    thread_name = candidate_name
                continue

            if record_type == "event_msg" and payload.get("type") == "user_message" and not thread_name:
                first_line = str(payload.get("message", "")).strip().splitlines()
                if first_line:
                    thread_name = first_line[0][:60].strip()

    if not thread_id:
        match = ROLLOUT_THREAD_ID_PATTERN.match(path.name)
        if match:
            thread_id = match.group(1)
        else:
            thread_id = path.stem
    if not updated_at:
        updated_at = dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
    if not thread_name:
        thread_name = f"untitled-{thread_id[:8]}"

    return ThreadIndexEntry(thread_id=thread_id, thread_name=thread_name, updated_at=updated_at)


def load_thread_catalog(codex_home: Path) -> list[ThreadIndexEntry]:
    entries_by_id: dict[str, ThreadIndexEntry] = {}

    try:
        for entry in load_session_index(codex_home):
            entries_by_id[entry.thread_id] = entry
    except FileNotFoundError:
        pass

    sessions_dir = codex_home / "sessions"
    if sessions_dir.exists():
        for path in sessions_dir.rglob("rollout-*.jsonl"):
            summary = summarize_rollout_file(path)
            if summary is None:
                continue

            existing = entries_by_id.get(summary.thread_id)
            if existing is None:
                entries_by_id[summary.thread_id] = summary
                continue

            merged_name = existing.thread_name or summary.thread_name
            merged_updated_at = max(existing.updated_at, summary.updated_at)
            entries_by_id[summary.thread_id] = ThreadIndexEntry(
                thread_id=summary.thread_id,
                thread_name=merged_name,
                updated_at=merged_updated_at,
            )

    entries = list(entries_by_id.values())
    entries.sort(key=lambda entry: entry.updated_at, reverse=True)
    return entries


def find_rollout_files(codex_home: Path, thread_id: str) -> list[Path]:
    sessions_dir = codex_home / "sessions"
    if not sessions_dir.exists():
        raise FileNotFoundError(f"sessions directory not found under {codex_home}")

    files = sorted(
        (path for path in sessions_dir.rglob("rollout-*.jsonl") if thread_id in path.name),
        key=lambda path: path.name,
    )
    if not files:
        raise FileNotFoundError(f"No rollout jsonl files found for thread {thread_id}")
    return files


def collect_thread_name(rollout_files: Iterable[Path], fallback: str) -> str:
    thread_name = fallback
    for file_path in rollout_files:
        for record in read_jsonl(file_path):
            if record.get("type") != "event_msg":
                continue
            payload = record.get("payload", {})
            if payload.get("type") == "thread_name_updated":
                candidate = str(payload.get("thread_name", "")).strip()
                if candidate:
                    thread_name = candidate
    return thread_name


def collect_thread_project_info(rollout_files: Iterable[Path]) -> ThreadProjectInfo:
    project_path = ""
    for file_path in rollout_files:
        for record in read_jsonl(file_path):
            payload = record.get("payload", {})
            if record.get("type") == "session_meta":
                candidate = str(payload.get("cwd", "")).strip()
                if candidate:
                    project_path = candidate
            elif record.get("type") == "turn_context":
                candidate = str(payload.get("cwd", "")).strip()
                if candidate:
                    project_path = candidate

    if not project_path:
        return ThreadProjectInfo(project_name="project", project_path="")

    project_name = Path(project_path).name or project_path
    return ThreadProjectInfo(project_name=project_name, project_path=project_path)


def extract_messages(rollout_files: Iterable[Path]) -> list[ChatMessage]:
    messages: list[ChatMessage] = []
    for file_path in rollout_files:
        for record in read_jsonl(file_path):
            record_type = record.get("type")
            payload = record.get("payload", {})

            if record_type == "event_msg" and payload.get("type") == "user_message":
                text = str(payload.get("message", "")).strip()
                if text:
                    messages.append(
                        ChatMessage(
                            role="user",
                            text=text,
                            timestamp=record.get("timestamp", ""),
                        )
                    )
                continue

            if record_type != "response_item":
                continue
            if payload.get("type") != "message" or payload.get("role") != "assistant":
                continue

            text_parts = []
            for content in payload.get("content", []):
                content_type = content.get("type")
                if content_type in {"output_text", "input_text"}:
                    text_parts.append(content.get("text", ""))

            text = "".join(text_parts).strip()
            if not text:
                continue

            messages.append(
                ChatMessage(
                    role="assistant",
                    text=text,
                    timestamp=record.get("timestamp", ""),
                    phase=payload.get("phase"),
                )
            )
    return messages


def sanitize_filename_part(value: str, fallback: str) -> str:
    cleaned = value.strip()
    cleaned = re.sub(rf"[{re.escape(INVALID_FILENAME_CHARS)}]", "_", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.strip(" .")
    if not cleaned:
        cleaned = fallback
    return cleaned[:MAX_FILENAME_PART_LENGTH].rstrip(" .")


def build_export_basename(project_name: str, title: str) -> str:
    project_part = sanitize_filename_part(project_name, "project")
    title_part = sanitize_filename_part(title, "untitled")
    base = f"{project_part}-{title_part}"
    return base[:MAX_FILENAME_LENGTH].rstrip(" .")


def render_markdown(
    *,
    thread_id: str,
    thread_name: str,
    rollout_files: list[Path],
    messages: list[ChatMessage],
    project_name: str,
    project_path: str,
) -> str:
    exported_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    lines = [
        f"# {thread_name}",
        "",
        f"- Project: `{project_name}`",
        f"- Project Path: `{project_path or 'unknown'}`",
        f"- Thread ID: `{thread_id}`",
        f"- Exported At: `{exported_at}`",
        f"- Source Files: {', '.join(f'`{path.name}`' for path in rollout_files)}",
        f"- Message Count: `{len(messages)}`",
        "",
        "---",
        "",
    ]

    user_index = 0
    assistant_index = 0
    orphan_assistant_index = 0

    for message in messages:
        phase = f" ({message.phase})" if message.phase else ""
        if message.role == "user":
            user_index += 1
            assistant_index = 0
            section_number = str(user_index)
            heading_prefix = "##"
        elif user_index > 0:
            assistant_index += 1
            section_number = f"{user_index}.{assistant_index}"
            heading_prefix = "###"
        else:
            orphan_assistant_index += 1
            section_number = f"0.{orphan_assistant_index}"
            heading_prefix = "###"

        lines.append(f"{heading_prefix} {section_number}. {message.role.title()}{phase}")
        if message.timestamp:
            lines.append(f"Time: `{message.timestamp}`")
            lines.append("")
        lines.append(message.text)
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def latest_thread(entries: list[ThreadIndexEntry]) -> ThreadIndexEntry:
    if not entries:
        raise ValueError("No threads found in session_index.jsonl")
    return entries[0]


def find_thread_entry(entries: list[ThreadIndexEntry], thread_id: str) -> ThreadIndexEntry:
    for entry in entries:
        if entry.thread_id == thread_id:
            return entry
    raise ValueError(f"Thread ID not found in session_index.jsonl: {thread_id}")


def export_thread_to_directory(
    *,
    codex_home: Path,
    project_dir: Path,
    thread_id: str | None = None,
    title: str | None = None,
    copy_jsonl: bool = True,
) -> ExportResult:
    project_dir = project_dir.expanduser().resolve()
    project_dir.mkdir(parents=True, exist_ok=True)

    entries = load_thread_catalog(codex_home)
    entry = latest_thread(entries) if not thread_id else find_thread_entry(entries, thread_id)

    rollout_files = find_rollout_files(codex_home, entry.thread_id)
    thread_name = title or collect_thread_name(rollout_files, entry.thread_name) or "untitled"
    project_info = collect_thread_project_info(rollout_files)
    resolved_project_name = project_info.project_name
    messages = extract_messages(rollout_files)

    if not messages:
        raise ValueError(f"No user/assistant messages found for thread {entry.thread_id}")

    base_name = build_export_basename(resolved_project_name, thread_name)
    md_path = project_dir / f"{base_name}.md"
    md_content = render_markdown(
        thread_id=entry.thread_id,
        thread_name=thread_name,
        rollout_files=rollout_files,
        messages=messages,
        project_name=resolved_project_name,
        project_path=project_info.project_path,
    )
    md_path.write_text(md_content, encoding="utf-8")

    copied_paths: list[Path] = []
    if copy_jsonl:
        jsonl_dir = project_dir / "source-jsonl"
        jsonl_dir.mkdir(parents=True, exist_ok=True)
        for file_path in rollout_files:
            target = jsonl_dir / file_path.name
            shutil.copy2(file_path, target)
            copied_paths.append(target)

    return ExportResult(
        thread_id=entry.thread_id,
        thread_name=thread_name,
        project_name=resolved_project_name,
        project_path=project_info.project_path,
        project_dir=project_dir,
        markdown_path=md_path,
        copied_jsonl_paths=copied_paths,
        message_count=len(messages),
    )


def export_thread(args: argparse.Namespace) -> int:
    codex_home = resolve_codex_home(args.config.expanduser(), args.codex_home)
    result = export_thread_to_directory(
        codex_home=codex_home,
        project_dir=args.project_dir,
        thread_id=args.thread_id,
        title=args.title,
        copy_jsonl=not args.no_copy_jsonl,
    )

    print(f"Markdown written to: {result.markdown_path}")
    if result.copied_jsonl_paths:
        print("Copied source jsonl:")
        for copied in result.copied_jsonl_paths:
            print(f"  - {copied}")
    if args.stdout:
        print()
        print(result.markdown_path.read_text(encoding="utf-8"))
    return 0


def list_threads(args: argparse.Namespace) -> int:
    codex_home = resolve_codex_home(args.config.expanduser(), args.codex_home)
    entries = load_thread_catalog(codex_home)
    limit = parse_limit_value(args.limit)
    selected_entries = entries if limit is None else entries[:limit]
    for entry in selected_entries:
        print(f"{entry.updated_at}  {entry.thread_id}  {entry.thread_name}")
    return 0


def launch_gui(args: argparse.Namespace) -> int:
    import codex_chat_exporter_gui

    return codex_chat_exporter_gui.launch_gui(args)


def main() -> int:
    args = parse_args()
    try:
        if args.command == "list":
            return list_threads(args)
        if args.command == "export":
            return export_thread(args)
        if args.command == "gui":
            return launch_gui(args)
        raise ValueError(f"Unsupported command: {args.command}")
    except Exception as exc:  # pragma: no cover
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
