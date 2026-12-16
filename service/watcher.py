#!/usr/bin/env python3
"""Antigravity Sidecar watcher that imports exported Gemini Markdown chats into Antigravity."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

DEFAULT_WATCH_DIR = Path.home() / "Downloads" / "gemini-chats"
DEFAULT_IMPORTS_DIR = Path(__file__).resolve().parent.parent / "imports"
DEFAULT_PROJECTS_DIR = Path.home() / ".gemini" / "config" / "projects"
DEFAULT_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"
DEFAULT_PROJECT_ID = ""
DEFAULT_MODEL = "flash"
DEFAULT_HTTP_PORT = 18765
DEFAULT_POLL_INTERVAL = 1.0
DEFAULT_STABLE_SECONDS = 1.5
DEFAULT_MAX_INLINE_CHARS = 180_000
DEFAULT_FAILURE_COOLDOWN_SECONDS = 15.0
IGNORED_SUFFIXES = (".crdownload", ".tmp", ".part")

LOGGER = logging.getLogger("gemini-chat-sync")


@dataclass(frozen=True)
class WatcherConfig:
    watch_dir: Path
    imports_dir: Path
    project_id: str
    model: str
    state_file: Path
    projects_dir: Path = DEFAULT_PROJECTS_DIR
    http_port: int = DEFAULT_HTTP_PORT
    poll_interval: float = DEFAULT_POLL_INTERVAL
    stable_seconds: float = DEFAULT_STABLE_SECONDS
    max_inline_chars: int = DEFAULT_MAX_INLINE_CHARS
    failure_cooldown_seconds: float = DEFAULT_FAILURE_COOLDOWN_SECONDS
    brain_dir: Path = DEFAULT_BRAIN_DIR


def default_state_file() -> Path:
    data_dir = os.environ.get("ANTIGRAVITY_EXECUTABLE_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / "state.json"
    return Path(__file__).resolve().parent / "state.json"


def load_config_from_env() -> WatcherConfig:
    watch_dir = Path(os.environ.get("GEMINI_SYNC_WATCH_DIR", str(DEFAULT_WATCH_DIR))).expanduser()
    imports_dir = Path(os.environ.get("GEMINI_SYNC_IMPORTS_DIR", str(DEFAULT_IMPORTS_DIR))).expanduser()
    projects_dir = Path(os.environ.get("GEMINI_SYNC_PROJECTS_DIR", str(DEFAULT_PROJECTS_DIR))).expanduser()
    project_id = os.environ.get("GEMINI_SYNC_PROJECT_ID", DEFAULT_PROJECT_ID).strip() or DEFAULT_PROJECT_ID
    model = os.environ.get("GEMINI_SYNC_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    http_port = int(os.environ.get("GEMINI_SYNC_HTTP_PORT", DEFAULT_HTTP_PORT))
    state_file_env = os.environ.get("GEMINI_SYNC_STATE_FILE", "").strip()
    state_file = Path(state_file_env).expanduser() if state_file_env else default_state_file()
    poll_interval = float(os.environ.get("GEMINI_SYNC_POLL_INTERVAL", DEFAULT_POLL_INTERVAL))
    stable_seconds = float(os.environ.get("GEMINI_SYNC_STABLE_SECONDS", DEFAULT_STABLE_SECONDS))
    max_inline_chars = int(os.environ.get("GEMINI_SYNC_MAX_INLINE_CHARS", DEFAULT_MAX_INLINE_CHARS))
    return WatcherConfig(
        watch_dir=watch_dir,
        imports_dir=imports_dir,
        project_id=project_id,
        model=model,
        state_file=state_file,
        projects_dir=projects_dir,
        brain_dir=Path(os.environ.get("GEMINI_SYNC_BRAIN_DIR", DEFAULT_BRAIN_DIR)).expanduser(),
        http_port=http_port,
        poll_interval=poll_interval,
        stable_seconds=stable_seconds,
        max_inline_chars=max_inline_chars,
    )


def _extract_project_folder(data: dict[str, Any]) -> str:
    resources = (data.get("projectResources") or {}).get("resources") or []
    for item in resources:
        if not isinstance(item, dict):
            continue
        uri = item.get("folderUri") or (item.get("gitFolder") or {}).get("folderUri") or ""
        if isinstance(uri, str) and uri.strip():
            cleaned = uri.strip()
            if cleaned.startswith("file://"):
                return urllib.parse.unquote(cleaned[len("file://") :])
            return cleaned
    return ""


def list_antigravity_projects(projects_dir: Path = DEFAULT_PROJECTS_DIR) -> list[dict[str, str]]:
    """Return user-facing Antigravity projects from ~/.gemini/config/projects/*.json."""
    if not projects_dir.is_dir():
        return []
    projects: list[dict[str, str]] = []
    for path in sorted(projects_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("sidecar"):
            continue
        pid = str(data.get("id", "")).strip()
        name = str(data.get("name", "")).strip()
        if not pid or not name or pid == "default-cli-project":
            continue
        projects.append({
            "id": pid,
            "name": name,
            "folder": _extract_project_folder(data),
        })
    projects.sort(key=lambda item: item["name"].lower())
    return projects


def _clean_title(raw: str) -> str:
    collapsed = re.sub(r"\s+", " ", raw).strip()
    collapsed = re.sub(r"\s*[-–—|]\s*(?:Google\s+)?Gemini\s*$", "", collapsed, flags=re.IGNORECASE).strip()
    if len(collapsed) > 120:
        return collapsed[:120].rstrip()
    return collapsed


def _parse_frontmatter_field(content: str, field_name: str) -> str:
    normalized = content.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return ""
    end_idx = normalized.find("\n---\n", 4)
    if end_idx == -1:
        if normalized.endswith("\n---"):
            end_idx = len(normalized) - 4
        else:
            return ""
    frontmatter = normalized[4:end_idx]
    pattern = re.compile(rf"^\s*{re.escape(field_name)}\s*:\s*(.+?)\s*$")
    for line in frontmatter.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        val = match.group(1).strip()
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            inner = val[1:-1]
            return inner.replace('\\"', '"').replace("\\\\", "\\").strip()
        if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
            return val[1:-1].replace("''", "'").strip()
        return val
    return ""


def _parse_frontmatter_title(content: str) -> str:
    raw = _parse_frontmatter_field(content, "title")
    return _clean_title(raw) if raw else ""


def resolve_target_project_id(content: str, file_path: Path, config: WatcherConfig) -> str:
    """Resolve target Antigravity projectId from frontmatter, subfolder name, or default config."""
    explicit_id = _parse_frontmatter_field(content, "antigravity_project_id")
    if explicit_id:
        return explicit_id

    candidate_names: list[str] = []
    fm_name = _parse_frontmatter_field(content, "antigravity_project_name")
    if fm_name:
        candidate_names.append(fm_name)

    try:
        rel_parent = file_path.resolve().parent.relative_to(config.watch_dir.resolve())
        if len(rel_parent.parts) == 1 and rel_parent.parts[0]:
            candidate_names.append(rel_parent.parts[0])
    except ValueError:
        pass

    if candidate_names:
        projects = list_antigravity_projects(config.projects_dir)
        for cand in candidate_names:
            for proj in projects:
                if proj["name"] == cand:
                    return proj["id"]
        for cand in candidate_names:
            lower_cand = cand.lower()
            for proj in projects:
                if proj["name"].lower() == lower_cand:
                    return proj["id"]

    return config.project_id


def _parse_h1_title(content: str) -> str:
    normalized = content.replace("\r\n", "\n")
    body = normalized
    if normalized.startswith("---\n"):
        end_idx = normalized.find("\n---\n", 4)
        if end_idx != -1:
            body = normalized[end_idx + 5 :]
    for line in body.splitlines():
        match = re.match(r"^\s*#\s+(.+?)\s*#*$", line)
        if match:
            text = re.sub(r"[`*_]", "", match.group(1)).strip()
            if text:
                return _clean_title(text)
    return ""


def extract_title(content: str, file_path: Path) -> str:
    """Extract conversation title from frontmatter, H1 heading, or filename."""
    for candidate in (_parse_frontmatter_title(content), _parse_h1_title(content)):
        if candidate:
            return candidate
    stem = re.sub(r"\s*\(\d+\)$", "", file_path.stem)
    cleaned = _clean_title(stem)
    return cleaned or "Gemini Chat"


def is_eligible_markdown_file(path: Path) -> bool:
    """Return True if path is a visible, non-temporary Markdown file."""
    name = path.name
    if not name or name.startswith("."):
        return False
    lower = name.lower()
    if any(lower.endswith(suffix) for suffix in IGNORED_SUFFIXES):
        return False
    if not lower.endswith(".md"):
        return False
    return path.is_file()


def compute_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def load_state(state_file: Path) -> dict[str, Any]:
    if not state_file.exists():
        return {"processed_hashes": {}}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("processed_hashes"), dict):
            return data
    except (OSError, json.JSONDecodeError) as exc:
        LOGGER.warning("Failed to load state file %s (%s); starting fresh", state_file, exc)
    return {"processed_hashes": {}}


def save_state(state_file: Path, state: dict[str, Any]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_file.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, state_file)


def iter_watch_markdown_files(watch_dir: Path) -> list[Path]:
    """Return eligible Markdown files directly in watch_dir or 1 level inside project subfolders."""
    if not watch_dir.is_dir():
        return []
    results: list[Path] = []
    for entry in sorted(watch_dir.iterdir()):
        if entry.name.startswith("."):
            continue
        if is_eligible_markdown_file(entry):
            results.append(entry)
        elif entry.is_dir():
            for child in sorted(entry.iterdir()):
                if is_eligible_markdown_file(child):
                    results.append(child)
    return results


def copy_to_workspace_imports(
    src_path: Path,
    imports_dir: Path,
    sha256_hex: str,
    watch_dir: Path | None = None,
) -> Path:
    target_dir = imports_dir
    if watch_dir is not None:
        try:
            rel_parent = src_path.resolve().parent.relative_to(watch_dir.resolve())
            if len(rel_parent.parts) == 1 and rel_parent.parts[0]:
                target_dir = imports_dir / rel_parent.parts[0]
        except ValueError:
            pass
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / src_path.name
    if dest.exists():
        if compute_sha256(dest) == sha256_hex:
            return dest
        dest = target_dir / f"{src_path.stem}_{sha256_hex[:8]}{src_path.suffix}"
    shutil.copy2(src_path, dest)
    return dest


def build_initial_prompt(
    title: str,
    source_path: Path,
    workspace_copy_path: Path,
    content: str,
    max_inline_chars: int = DEFAULT_MAX_INLINE_CHARS,
) -> str:
    header = (
        f"这是一个从 Gemini 网页端同步过来的对话历史记录，请接管上下文以便我继续往下聊。\n\n"
        f"- 原 Gemini 对话标题：{title}\n"
        f"- 原始导出文件：{source_path}\n"
        f"- 工作区备份路径：{workspace_copy_path}\n\n"
        f"要求：\n"
        f"1. 不要重复执行历史记录中已经完成的工作。\n"
        f"2. 用 3-5 条要点简要总结之前讨论了什么、目前进展到哪里、以及接下来待继续的部分。\n"
        f"3. 总结最后回复「已接管上下文，请继续」，然后等待我的下一条消息。\n\n"
    )
    if len(content) <= max_inline_chars:
        return (
            f"{header}"
            f"--- 完整对话历史开始 ---\n"
            f"{content}\n"
            f"--- 完整对话历史结束 ---"
        )

    preview_chars = max(2000, max_inline_chars // 2)
    head = content[:preview_chars]
    tail = content[-preview_chars:]
    return (
        f"{header}"
        f"注意：完整对话共 {len(content)} 字符，已超出单次内联上限（{max_inline_chars} 字符）。"
        f"下方提供开头与结尾片段，如需核对中间完整细节，请使用 read_file 读取工作区备份文件：{workspace_copy_path}\n\n"
        f"--- 对话开头片段 ---\n"
        f"{head}\n"
        f"--- 中间省略 {len(content) - 2 * preview_chars} 字符 ---\n"
        f"{tail}\n"
        f"--- 对话结尾片段 ---"
    )


class ConversationServiceClient:
    """Client for Antigravity local Connect HTTP+JSON ConversationService."""

    def __init__(
        self,
        ls_address: str,
        csrf_token: str,
        timeout_seconds: float = 15.0,
        urlopen_fn: Callable[..., Any] = urllib.request.urlopen,
    ) -> None:
        self.ls_address = ls_address.strip()
        self.csrf_token = csrf_token.strip()
        self.timeout_seconds = timeout_seconds
        self.urlopen_fn = urlopen_fn

    @classmethod
    def from_env(cls) -> "ConversationServiceClient":
        ls_address = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
        csrf_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
        if not ls_address or not csrf_token:
            raise RuntimeError(
                "Missing ANTIGRAVITY_LS_ADDRESS or ANTIGRAVITY_CSRF_TOKEN in environment."
            )
        return cls(ls_address=ls_address, csrf_token=csrf_token)

    def _post(self, method: str, payload: dict[str, Any], max_attempts: int = 3) -> dict[str, Any]:
        url = f"http://{self.ls_address}/product.v1.ConversationService/{method}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": self.csrf_token,
        }
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
            try:
                with self.urlopen_fn(req, timeout=self.timeout_seconds) as resp:
                    raw = resp.read().decode("utf-8")
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as exc:
                err_body = ""
                try:
                    err_body = exc.read().decode("utf-8", errors="replace")[:300]
                except Exception:
                    pass
                last_error = RuntimeError(f"{method} HTTP {exc.code}: {err_body}")
                if exc.code < 500 or attempt == max_attempts:
                    raise last_error from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = RuntimeError(f"{method} network error: {exc}")
                if attempt == max_attempts:
                    raise last_error from exc
            time.sleep(attempt)
        raise last_error or RuntimeError(f"{method} failed")

    def list_conversations(self, project_id: str = "", page_size: int = 50) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "pageSize": page_size, "includeArchived": False, "parentConversationId": "",
        }
        if project_id:
            payload["projectId"] = project_id
        return self._post("ListConversations", payload).get("conversations") or []

    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        response = self._post("GetConversation", {"conversationId": conversation_id}, max_attempts=1)
        return response.get("conversation") or response

    def create_and_ensure_title(
        self,
        *,
        project_id: str,
        title: str,
        model: str,
        prompt_text: str,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        create_payload: dict[str, Any] = {
            "title": title,
            "model": model,
            "tags": tags or ["gemini-web-sync"],
            "prompt": [{"text": prompt_text}],
        }
        if project_id:
            create_payload["projectId"] = project_id
        res = self._post("CreateConversation", create_payload)
        conv = res.get("conversation", {})
        conv_id = conv.get("id", "")
        if not conv_id:
            raise RuntimeError(f"CreateConversation response missing conversation.id: {res}")

        current_title = (conv.get("annotations") or {}).get("title", "")
        if current_title != title:
            update_res = self._post(
                "UpdateConversation",
                {
                    "conversationId": conv_id,
                    "annotations": {"title": title},
                },
            )
            conv = update_res.get("conversation") or conv
        return conv


def process_markdown_file(
    file_path: Path,
    config: WatcherConfig,
    state: dict[str, Any],
    client: ConversationServiceClient | None,
    *,
    dry_run: bool = False,
) -> dict[str, Any] | None:
    """Process one Markdown file; return record dict on import, or None if skipped."""
    if not is_eligible_markdown_file(file_path):
        raise ValueError(f"Not an eligible Markdown file: {file_path}")

    sha256_hex = compute_sha256(file_path)
    processed = state.setdefault("processed_hashes", {})
    if sha256_hex in processed:
        LOGGER.info("Skipping already imported file %s (sha256=%s)", file_path.name, sha256_hex[:12])
        return None

    content = file_path.read_text(encoding="utf-8", errors="replace")
    if not content.strip():
        LOGGER.info("Skipping empty file %s", file_path.name)
        return None

    title = extract_title(content, file_path)
    target_project_id = resolve_target_project_id(content, file_path, config)
    if dry_run:
        backup_path = config.imports_dir / file_path.name
        prompt_text = build_initial_prompt(
            title=title,
            source_path=file_path,
            workspace_copy_path=backup_path,
            content=content,
            max_inline_chars=config.max_inline_chars,
        )
        summary = {
            "dryRun": True,
            "projectId": target_project_id,
            "model": config.model,
            "title": title,
            "sha256": sha256_hex,
            "sourcePath": str(file_path),
            "workspaceCopy": str(backup_path),
            "promptChars": len(prompt_text),
            "inlineFullContent": len(content) <= config.max_inline_chars,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return summary

    if client is None:
        client = ConversationServiceClient.from_env()

    backup_path = copy_to_workspace_imports(file_path, config.imports_dir, sha256_hex, config.watch_dir)
    prompt_text = build_initial_prompt(
        title=title,
        source_path=file_path,
        workspace_copy_path=backup_path,
        content=content,
        max_inline_chars=config.max_inline_chars,
    )
    conv = client.create_and_ensure_title(
        project_id=target_project_id,
        title=title,
        model=config.model,
        prompt_text=prompt_text,
        tags=["gemini-web-sync"],
    )
    conv_id = conv.get("id", "")
    record = {
        "conversationId": conv_id,
        "projectId": target_project_id,
        "title": title,
        "filename": file_path.name,
        "sourcePath": str(file_path),
        "workspaceCopy": str(backup_path),
        "importedAt": datetime.now(timezone.utc).isoformat(),
    }
    processed[sha256_hex] = record
    save_state(config.state_file, state)
    LOGGER.info("Imported '%s' -> conversationId=%s projectId=%s", title, conv_id, target_project_id or "(none)")
    return record


class SyncWatcher:
    """Polling watcher with file write-stability guard and failure backoff."""

    def __init__(
        self,
        config: WatcherConfig,
        client_factory: Callable[[], ConversationServiceClient] = ConversationServiceClient.from_env,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.client_factory = client_factory
        self.time_fn = time_fn
        self.candidates: dict[Path, tuple[int, int, float]] = {}
        self.failed_until: dict[tuple[Path, int, int], float] = {}

    def scan_once(self) -> list[dict[str, Any]]:
        self.config.watch_dir.mkdir(parents=True, exist_ok=True)
        now = self.time_fn()
        state = load_state(self.config.state_file)
        processed = state.get("processed_hashes", {})

        seen_paths: set[Path] = set()
        imported: list[dict[str, Any]] = []

        for entry in iter_watch_markdown_files(self.config.watch_dir):
            try:
                stat = entry.stat()
            except OSError:
                continue
            if stat.st_size <= 0:
                continue

            seen_paths.add(entry)
            sig = (stat.st_size, stat.st_mtime_ns)
            prev = self.candidates.get(entry)
            if prev is None or (prev[0], prev[1]) != sig:
                self.candidates[entry] = (stat.st_size, stat.st_mtime_ns, now)
                continue

            if now - prev[2] < self.config.stable_seconds:
                continue

            fail_key = (entry, stat.st_size, stat.st_mtime_ns)
            cooldown_until = self.failed_until.get(fail_key, 0.0)
            if now < cooldown_until:
                continue

            sha256_hex = compute_sha256(entry)
            if sha256_hex in processed:
                continue

            try:
                client = self.client_factory()
                record = process_markdown_file(entry, self.config, state, client, dry_run=False)
                if record:
                    imported.append(record)
                    self.failed_until.pop(fail_key, None)
            except Exception as exc:
                LOGGER.error("Failed to import %s: %s", entry.name, exc)
                self.failed_until[fail_key] = now + self.config.failure_cooldown_seconds

        for tracked in list(self.candidates):
            if tracked not in seen_paths:
                self.candidates.pop(tracked, None)

        return imported


CONVERSATION_ID = re.compile(r"[a-zA-Z0-9_-]{8,128}")


def _transcript_path(brain_dir: Path, conversation_id: str) -> Path | None:
    if not CONVERSATION_ID.fullmatch(conversation_id):
        raise ValueError("Invalid conversation ID")
    logs = brain_dir / conversation_id / ".system_generated" / "logs"
    for name in ("transcript_full.jsonl", "transcript.jsonl"):
        path = logs / name
        if path.is_file() and path.stat().st_size and path.resolve().is_relative_to(brain_dir.resolve()):
            return path
    return None


def _metadata_field(conversation: dict[str, Any], key: str) -> str:
    return (conversation.get("metadata") or {}).get(key) or conversation.get(key) or ""


def _conversation_info(conversation_id: str, metadata: dict[str, Any]) -> dict[str, str]:
    title = ((metadata.get("annotations") or {}).get("title") or metadata.get("title") or "").strip()
    if not title:
        title = ((metadata.get("state") or {}).get("summary") or "").strip()[:80]
    return {
        "id": conversation_id,
        "title": title or conversation_id,
        "projectId": _metadata_field(metadata, "projectId"),
        "createTime": _metadata_field(metadata, "createTime"),
        "projectName": metadata.get("projectName") or "",
    }


def _clean_turn(record: dict[str, Any]) -> str:
    content = record.get("content")
    if not isinstance(content, str):
        return ""
    kind = record.get("source"), record.get("type")
    text = content.strip()
    if kind == ("MODEL", "PLANNER_RESPONSE"):
        return f"## Antigravity\n\n{text}" if text else ""
    if kind != ("USER_EXPLICIT", "USER_INPUT"):
        return ""
    text = re.sub(r"<(ADDITIONAL_METADATA|CONTEXT_SUMMARY)>.*?</\1>", "", text, flags=re.S).strip()
    request = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", text, re.S)
    if request:
        text = request.group(1).strip()
    if not text or re.fullmatch(r"/[\w-]+", text):
        return ""
    return f"## You\n\n{text}"


def export_antigravity_conversation(
    conversation_id: str, brain_dir: Path, metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = _transcript_path(brain_dir, conversation_id)
    if path is None:
        raise FileNotFoundError("Transcript not found")
    turns = []
    with path.open(encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and (turn := _clean_turn(record)):
                turns.append(turn)

    info = _conversation_info(conversation_id, metadata or {})
    title = info["title"]
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", title).strip(" .")
    stem = stem.encode("utf-8")[:240].decode("utf-8", errors="ignore").rstrip(" .") or conversation_id
    frontmatter = (
        "---\n"
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        "source: antigravity\n"
        f"conversation_id: {json.dumps(conversation_id)}\n"
        f"project_name: {json.dumps(info['projectName'], ensure_ascii=False)}\n"
        f"exported_at: {datetime.now(timezone.utc).isoformat()}\n"
        "---"
    )
    return {
        **info,
        "filename": f"{stem}.md",
        "turnCount": len(turns),
        "markdown": "\n\n".join([frontmatter, *turns]) + "\n",
        "handoverPrompt": (
            f"以下是从 Antigravity 同步过来的历史对话记录（标题：「{title}」），完整内容见附件 Markdown 文件。"
            "请你先阅读附件掌握上下文，简短总结当前进展并确认已接管上下文，不需要重复执行已经完成的操作，接下来我们继续往下聊。"
        ),
    }


class _ReuseAddrHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def start_projects_http_server(config: WatcherConfig) -> ThreadingHTTPServer | None:
    """Serve projects and conversation exports on loopback for the Chrome popup."""
    if config.http_port <= 0:
        return None

    class ProjectsHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            request = urllib.parse.urlsplit(self.path)
            path = request.path
            if path == "/projects":
                self._send_json(
                    200,
                    {
                        "defaultProjectId": config.project_id,
                        "projects": list_antigravity_projects(config.projects_dir),
                    },
                )
                return
            if path == "/health":
                self._send_json(200, {"ok": True})
                return
            export = re.fullmatch(r"/conversations/(.*)/export", path)
            if path != "/conversations" and not export:
                self._send_json(404, {"error": "not found"})
                return

            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if host not in (f"127.0.0.1:{config.http_port}", f"localhost:{config.http_port}") or (
                origin and not origin.startswith("chrome-extension://") and origin != f"http://{host}"
            ):
                self._send_json(403, {"error": "forbidden"})
                return
            if export:
                self._export(urllib.parse.unquote(export[1]))
            else:
                self._list(urllib.parse.parse_qs(request.query))

        def _list(self, query: dict[str, list[str]]) -> None:
            try:
                size = int(query.get("pageSize", ["50"])[0])
                if size <= 0:
                    raise ValueError
            except ValueError:
                self._send_json(400, {"error": "Invalid pageSize"})
                return
            try:
                client = ConversationServiceClient.from_env()
                conversations = client.list_conversations(query.get("projectId", [""])[0], size)
            except (RuntimeError, OSError, ValueError, HTTPException):
                self._send_json(502, {"error": "ConversationService unavailable"})
                return

            names = {p["id"]: p["name"] for p in list_antigravity_projects(config.projects_dir)}
            items = []
            for conversation in conversations:
                cid = conversation.get("id") or ""
                if not CONVERSATION_ID.fullmatch(cid):
                    continue
                info = _conversation_info(cid, conversation)
                items.append({
                    **info,
                    "projectName": names.get(info["projectId"], info["projectName"]),
                    "hasTranscript": _transcript_path(config.brain_dir, cid) is not None,
                })
            self._send_json(200, {"conversations": items})

        def _export(self, cid: str) -> None:
            try:
                path = _transcript_path(config.brain_dir, cid)
            except ValueError:
                self._send_json(400, {"error": "Invalid conversation ID"})
                return
            if path is None:
                self._send_json(404, {"error": "Transcript not found"})
                return
            try:
                client = ConversationServiceClient.from_env()
                client.timeout_seconds = 2.0
                metadata = client.get_conversation(cid)
            except (RuntimeError, OSError, ValueError, HTTPException):
                metadata = {}
            project_id = _metadata_field(metadata, "projectId")
            if project_id:
                names = {p["id"]: p["name"] for p in list_antigravity_projects(config.projects_dir)}
                if project_id in names:
                    metadata = {**metadata, "projectName": names[project_id]}
            try:
                result = export_antigravity_conversation(cid, config.brain_dir, metadata)
            except FileNotFoundError:
                self._send_json(404, {"error": "Transcript not found"})
                return
            self._send_json(200, result)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            LOGGER.debug("HTTP %s", format % args)

    try:
        server = _ReuseAddrHTTPServer(("127.0.0.1", config.http_port), ProjectsHandler)
    except OSError as exc:
        LOGGER.warning("Could not bind local projects HTTP server on 127.0.0.1:%d (%s)", config.http_port, exc)
        return None

    thread = threading.Thread(target=server.serve_forever, name="projects-http", daemon=True)
    thread.start()
    LOGGER.info("Projects HTTP endpoint listening on http://127.0.0.1:%d/projects", server.server_address[1])
    return server


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="Gemini Web -> Antigravity Markdown sync watcher")
    parser.add_argument("--file", type=Path, help="Process a single Markdown file and exit")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --file, inspect extracted title and payload without creating a conversation",
    )
    args = parser.parse_args(argv)

    config = load_config_from_env()
    ls_present = bool(os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip())
    csrf_present = bool(os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip())
    LOGGER.info(
        "Starting watcher: watch_dir=%s project_id=%s model=%s http_port=%d ls_env=%s csrf_env=%s",
        config.watch_dir,
        config.project_id,
        config.model,
        config.http_port,
        ls_present,
        csrf_present,
    )

    if args.file:
        target = args.file.expanduser().resolve()
        state = load_state(config.state_file)
        client = None if args.dry_run else ConversationServiceClient.from_env()
        process_markdown_file(target, config, state, client, dry_run=args.dry_run)
        return 0

    config.watch_dir.mkdir(parents=True, exist_ok=True)
    existing_count = len(iter_watch_markdown_files(config.watch_dir))
    LOGGER.info("Initial watch_dir scan: %d eligible .md files present", existing_count)

    http_server = start_projects_http_server(config)
    running = True

    def _stop(_signum: int, _frame: Any) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    watcher = SyncWatcher(config)
    try:
        while running:
            watcher.scan_once()
            time.sleep(config.poll_interval)
    finally:
        if http_server is not None:
            http_server.shutdown()
            http_server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
