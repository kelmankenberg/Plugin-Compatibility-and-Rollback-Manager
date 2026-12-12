#!/usr/bin/env python3
"""Read-only plugin inventory and explicit local snapshot operations."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import datetime as dt
import errno
import fcntl
import json
import os
import re
import selectors
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterator


PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
REVISION_RE = re.compile(r"^[0-9a-fA-F]{40}$")
SNAPSHOT_RE = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}(?:-[0-9]{1,4})?$")
OWNER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
MAX_PLUGINS = 300
MAX_MANIFEST_BYTES = 64 * 1024
MAX_STATE_BYTES = 512 * 1024
MAX_HTTP_BYTES = 64 * 1024
MAX_TREE_BYTES = 64 * 1024 * 1024
MAX_TREE_ENTRIES = 5000
MAX_TEXT = 240
MAX_SNAPSHOTS = 20
API_ROOT = "https://api.github.com"
USER_AGENT = "Omarchy-Plugin-Compatibility-Manager/0.2.1"


class ManagerError(Exception):
    """An expected, safe-to-display failure."""


def display_text(value: Any, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str):
        return "unknown"
    clean = "".join(" " if ord(char) < 32 or ord(char) == 127 else char for char in value)
    clean = " ".join(clean.split())
    return clean[:limit] if clean else "unknown"


def parse_revision(value: Any) -> str | None:
    if not isinstance(value, str) or not REVISION_RE.fullmatch(value):
        return None
    return value.lower()


def valid_plugin_id(value: Any) -> str:
    if not isinstance(value, str) or not PLUGIN_ID_RE.fullmatch(value) or ".." in value:
        raise ManagerError("invalid_plugin_id")
    return value


def compatibility_declaration(manifest: Any) -> str:
    if not isinstance(manifest, dict):
        return "unknown"
    candidates: list[Any] = []
    for key, value in manifest.items():
        if "compatib" in str(key).lower():
            candidates.append(value)
    omarchy = manifest.get("omarchy")
    if isinstance(omarchy, dict):
        for key, value in omarchy.items():
            if "compatib" in str(key).lower():
                candidates.append(value)
    for candidate in candidates:
        if isinstance(candidate, str):
            return display_text(candidate)
        if isinstance(candidate, list) and candidate and all(isinstance(item, str) for item in candidate[:12]):
            return display_text(", ".join(candidate[:12]))
        if isinstance(candidate, dict) and candidate:
            parts = []
            for key, value in list(candidate.items())[:8]:
                if isinstance(value, (str, int, float)):
                    parts.append(f"{display_text(key, 48)}: {display_text(str(value), 80)}")
            if parts:
                return display_text("; ".join(parts))
    return "unknown"


def github_repository(remote: str) -> tuple[str, str] | None:
    try:
        parsed = urllib.parse.urlsplit(remote)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
    ):
        return None
    pieces = parsed.path.strip("/").split("/")
    if len(pieces) != 2:
        return None
    owner, repository = pieces
    if repository.endswith(".git"):
        repository = repository[:-4]
    if not OWNER_RE.fullmatch(owner) or not REPO_RE.fullmatch(repository):
        return None
    if owner in {".", ".."} or repository in {".", ".."}:
        return None
    return owner, repository


def display_repository(remote: str) -> str:
    github = github_repository(remote)
    if github:
        return f"https://github.com/{github[0]}/{github[1]}"
    scp_remote = re.fullmatch(r"git@github\.com:([A-Za-z0-9][A-Za-z0-9_.-]{0,99})/([A-Za-z0-9][A-Za-z0-9_.-]{0,99})(?:\.git)?", remote)
    if scp_remote:
        repository = scp_remote.group(2).removesuffix(".git")
        return f"git@github.com:{scp_remote.group(1)}/{repository}"
    try:
        parsed = urllib.parse.urlsplit(remote)
        port = parsed.port
    except ValueError:
        return "unknown"
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
        or any(part in {".", ".."} for part in parsed.path.split("/"))
    ):
        return "unknown"
    host = parsed.hostname.lower()
    if not re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        return "unknown"
    path = parsed.path[:300]
    if path.endswith(".git"):
        path = path[:-4]
    return display_text(urllib.parse.urlunsplit(("https", host, path, "", "")), 360)


def user_paths() -> tuple[Path, Path]:
    home = Path.home()
    plugins = home / ".config" / "omarchy" / "plugins"
    state = Path(os.environ.get("XDG_STATE_HOME", str(home / ".local" / "state")))
    if not state.is_absolute():
        state = home / ".local" / "state"
    return plugins, state / "omarchy-plugin-compatibility-manager"


def command_environment() -> dict[str, str]:
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(Path.home()),
        "LANG": "C.UTF-8",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOW_PROTOCOL": "https",
    }
    for name in (
        "OMARCHY_PATH",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
        "WAYLAND_DISPLAY",
        "DBUS_SESSION_BUS_ADDRESS",
        "HYPRLAND_INSTANCE_SIGNATURE",
    ):
        value = os.environ.get(name)
        if value and len(value) <= 4096 and not any(ord(char) < 32 for char in value):
            environment[name] = value
    return environment


def run_command(arguments: list[str], timeout: float = 6.0) -> bytes:
    try:
        process = subprocess.Popen(
            arguments,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=command_environment(),
        )
    except OSError as error:
        raise ManagerError("command_unavailable") from error

    stdout_chunks = bytearray()
    stderr_chunks = bytearray()
    deadline = time.monotonic() + timeout

    def stop_process() -> None:
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=1.0)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def close_streams() -> None:
        if process.stdout is not None:
            process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()

    try:
        with selectors.DefaultSelector() as selector:
            if process.stdout is not None:
                selector.register(process.stdout, selectors.EVENT_READ, ("stdout", stdout_chunks, MAX_STATE_BYTES))
            if process.stderr is not None:
                selector.register(process.stderr, selectors.EVENT_READ, ("stderr", stderr_chunks, 16 * 1024))

            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    stop_process()
                    raise ManagerError("command_timeout")
                events = selector.select(remaining)
                if not events:
                    stop_process()
                    raise ManagerError("command_timeout")
                for key, _ in events:
                    stream = key.fileobj
                    _name, chunks, limit = key.data
                    chunk = os.read(stream.fileno(), 65536)
                    if not chunk:
                        selector.unregister(stream)
                        stream.close()
                        continue
                    if len(chunks) + len(chunk) > limit:
                        stop_process()
                        raise ManagerError("command_output_too_large")
                    chunks.extend(chunk)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            stop_process()
            raise ManagerError("command_timeout")
        try:
            returncode = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired as error:
            stop_process()
            raise ManagerError("command_timeout") from error
    except OSError as error:
        stop_process()
        raise ManagerError("command_failed") from error
    finally:
        close_streams()

    if returncode != 0:
        raise ManagerError("command_failed")
    return bytes(stdout_chunks)


def git_output(plugin_dir: Path, arguments: list[str], timeout: float = 5.0) -> str:
    output = run_command(["git", "-C", str(plugin_dir), *arguments], timeout)
    return output.decode("utf-8", errors="replace").strip()


def plugin_directory(plugins_root: Path, plugin_id: str) -> Path:
    plugin_id = valid_plugin_id(plugin_id)
    root = plugins_root.resolve()
    path = plugins_root / plugin_id
    if path.is_symlink() or not path.is_dir():
        raise ManagerError("plugin_directory_unavailable")
    if path.resolve().parent != root:
        raise ManagerError("plugin_path_invalid")
    return path


def read_manifest(plugin_dir: Path, plugin_id: str) -> dict[str, Any]:
    manifest_path = plugin_dir / "manifest.json"
    try:
        if manifest_path.is_symlink() or manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
            return {}
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict) or data.get("id") != plugin_id:
        return {}
    return data


def git_metadata(plugin_dir: Path) -> dict[str, Any]:
    git_dir = plugin_dir / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        return {
            "repository": "unknown",
            "check_supported": False,
            "commit": "unknown",
            "commit_date": "unknown",
            "checkout_status": "unknown",
        }
    commit = None
    remote = ""
    commit_date = ""
    checkout_status = "unknown"
    try:
        commit = parse_revision(git_output(plugin_dir, ["rev-parse", "--verify", "HEAD"]))
        commit_date = git_output(plugin_dir, ["show", "-s", "--format=%cI", "HEAD"])
    except ManagerError:
        pass
    try:
        remote = git_output(
            plugin_dir,
            ["config", "--no-includes", "--file", str(git_dir / "config"), "--get", "remote.origin.url"],
        )
    except ManagerError:
        pass
    try:
        changes = git_output(plugin_dir, [
            "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
            "status", "--porcelain=v1", "--untracked-files=all",
        ])
        checkout_status = "modified" if changes else "clean"
    except ManagerError:
        pass
    return {
        "repository": display_repository(remote) if remote else "unknown",
        "check_supported": github_repository(remote) is not None,
        "commit": commit or "unknown",
        "commit_date": display_text(commit_date, 40) if commit_date else "unknown",
        "checkout_status": checkout_status,
    }


def read_state(state_root: Path) -> dict[str, Any]:
    path = state_root / "state.json"
    try:
        if path.is_symlink() or path.stat().st_size > MAX_STATE_BYTES:
            return {}
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return state if isinstance(state, dict) else {}


def write_state(state_root: Path, state: dict[str, Any]) -> None:
    state_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(state_root, 0o700)
    data = json.dumps(state, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_STATE_BYTES:
        raise ManagerError("state_too_large")
    fd, temporary = tempfile.mkstemp(prefix=".state-", dir=state_root)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, state_root / "state.json")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def list_snapshots(state_root: Path, plugin_id: str) -> list[dict[str, Any]]:
    folder = state_root / "snapshots" / plugin_id
    if state_root.is_symlink() or (state_root / "snapshots").is_symlink() or folder.is_symlink() or not folder.is_dir():
        return []
    snapshots = []
    for entry in sorted(folder.iterdir(), reverse=True):
        if not SNAPSHOT_RE.fullmatch(entry.name) or entry.is_symlink() or not entry.is_dir():
            continue
        metadata_path = entry / "snapshot.json"
        try:
            if metadata_path.is_symlink() or metadata_path.stat().st_size > 16 * 1024:
                continue
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(metadata, dict) or metadata.get("plugin_id") != plugin_id:
            continue
        size = metadata.get("size_bytes")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size <= MAX_TREE_BYTES:
            size = None
        snapshots.append(
            {
                "id": entry.name,
                "commit": display_text(metadata.get("commit"), 40),
                "created_at": display_text(metadata.get("created_at"), 40),
                "repository": display_text(metadata.get("repository"), 180),
                "size_bytes": size,
                "kind": metadata.get("kind") if metadata.get("kind") == "safety" else "manual",
            }
        )
        if len(snapshots) >= MAX_SNAPSHOTS + 1:
            break
    return snapshots


def inventory() -> dict[str, Any]:
    plugins_root, state_root = user_paths()
    state = read_state(state_root)
    last_checks = state.get("last_checks", {})
    if not isinstance(last_checks, dict):
        last_checks = {}
    try:
        raw = run_command(["omarchy", "plugin", "list", "--json"], timeout=8.0)
        records = json.loads(raw)
    except (ManagerError, json.JSONDecodeError, UnicodeError) as error:
        code = error.args[0] if isinstance(error, ManagerError) else "invalid_plugin_list"
        raise ManagerError(str(code)) from error
    if not isinstance(records, list) or len(records) > MAX_PLUGINS:
        raise ManagerError("invalid_plugin_list")
    output = []
    for record in records:
        if not isinstance(record, dict) or record.get("firstParty") is not False:
            continue
        raw_id = record.get("id")
        if not isinstance(raw_id, str) or not PLUGIN_ID_RE.fullmatch(raw_id) or ".." in raw_id:
            continue
        plugin_id = raw_id
        manifest: dict[str, Any] = {}
        git = {
            "repository": "unknown",
            "check_supported": False,
            "commit": "unknown",
            "commit_date": "unknown",
            "checkout_status": "unknown",
        }
        try:
            plugin_dir = plugin_directory(plugins_root, plugin_id)
            manifest = read_manifest(plugin_dir, plugin_id)
            git = git_metadata(plugin_dir)
        except ManagerError:
            pass
        check_data = last_checks.get(plugin_id, {})
        if not isinstance(check_data, dict):
            check_data = {}
        output.append(
            {
                "id": plugin_id,
                "name": display_text(manifest.get("name") or record.get("name")),
                "enabled": record.get("enabled") is True,
                "version": display_text(manifest.get("version")),
                "compatibility": compatibility_declaration(manifest),
                "repository": git["repository"],
                "check_supported": git["check_supported"],
                "commit": git["commit"],
                "commit_date": git["commit_date"],
                "checkout_status": git["checkout_status"],
                "last_update": "unknown",
                "last_check": display_text(check_data.get("checked_at"), 40),
                "upstream_commit": display_text(check_data.get("upstream_commit"), 40),
                "check_summary": display_text(check_data.get("summary"), 300),
                "check_status": display_text(check_data.get("status"), 32),
                "snapshots": list_snapshots(state_root, plugin_id),
            }
        )
    output.sort(key=lambda item: (item["name"].casefold(), item["id"].casefold()))
    return {"plugins": output, "update_supported": False}


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request: Any, fp: Any, code: int, message: str, headers: Any, new_url: str) -> Any:
        target = urllib.parse.urlsplit(new_url)
        if target.scheme != "https" or target.hostname != "api.github.com" or target.port is not None:
            raise ManagerError("github_redirect_rejected")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def github_json(path: str) -> dict[str, Any]:
    if not path.startswith("/repos/") or len(path) > 1024 or any(ord(char) < 32 for char in path):
        raise ManagerError("invalid_github_request")
    request = urllib.request.Request(
        API_ROOT + path,
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
        method="GET",
    )
    opener = urllib.request.build_opener(SameHostRedirect())
    try:
        with opener.open(request, timeout=8) as response:
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_HTTP_BYTES:
                raise ManagerError("github_response_too_large")
            body = response.read(MAX_HTTP_BYTES + 1)
    except ManagerError:
        raise
    except urllib.error.HTTPError as error:
        raise ManagerError(f"github_http_{error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise ManagerError("github_request_failed") from error
    if len(body) > MAX_HTTP_BYTES:
        raise ManagerError("github_response_too_large")
    try:
        result = json.loads(body)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise ManagerError("invalid_github_response") from error
    if not isinstance(result, dict):
        raise ManagerError("invalid_github_response")
    return result


def check_upstream(plugin_id: str) -> dict[str, Any]:
    plugin_id = valid_plugin_id(plugin_id)
    plugins_root, state_root = user_paths()
    plugin_dir = plugin_directory(plugins_root, plugin_id)
    git = git_metadata(plugin_dir)
    repository = github_repository(git["repository"])
    if repository is None:
        raise ManagerError("unsupported_repository")
    owner, repo = repository
    encoded_repo = f"{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}"
    repo_info = github_json(f"/repos/{encoded_repo}")
    branch = repo_info.get("default_branch")
    if not isinstance(branch, str) or not branch or len(branch) > 200 or branch.startswith("-"):
        raise ManagerError("invalid_default_branch")
    commit_info = github_json(f"/repos/{encoded_repo}/commits/{urllib.parse.quote(branch, safe='')}")
    upstream = parse_revision((commit_info.get("sha") if isinstance(commit_info, dict) else None))
    installed = parse_revision(git["commit"])
    if not upstream or not installed:
        raise ManagerError("revision_unavailable")
    commit_message = ""
    commit_data = commit_info.get("commit")
    if isinstance(commit_data, dict):
        commit_message = display_text(commit_data.get("message"), 120)
    summary = "Change summary unavailable."
    status = "unknown"
    try:
        compare = github_json(f"/repos/{encoded_repo}/compare/{installed}...{upstream}")
        commits = compare.get("commits")
        total = compare.get("total_commits")
        compare_status = compare.get("status")
        if isinstance(commits, list) and isinstance(total, int) and total >= 0:
            subjects = []
            for item in commits[:5]:
                details = item.get("commit") if isinstance(item, dict) else None
                message = details.get("message") if isinstance(details, dict) else None
                if isinstance(message, str):
                    subjects.append(display_text(message.splitlines()[0], 100))
            summary = f"{total} commit(s)"
            if subjects:
                summary += ": " + " | ".join(subjects)
        if compare_status == "identical":
            status = "up_to_date"
        elif compare_status == "ahead":
            status = "newer_upstream"
        elif compare_status == "behind":
            status = "upstream_behind"
        elif compare_status == "diverged":
            status = "diverged"
    except ManagerError:
        if commit_message and commit_message != "unknown":
            summary = f"Latest upstream commit: {commit_message}"
    if installed == upstream:
        status = "up_to_date"
    elif status == "unknown" and commit_message and commit_message != "unknown":
        summary = f"Latest upstream commit: {commit_message}"
    checked_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    state = read_state(state_root)
    last_checks = state.get("last_checks")
    if not isinstance(last_checks, dict):
        last_checks = {}
    result = {
        "checked_at": checked_at,
        "upstream_commit": upstream,
        "status": status,
        "summary": summary,
    }
    last_checks[plugin_id] = result
    state["last_checks"] = last_checks
    write_state(state_root, state)
    return result


def git_is_safe_for_snapshot(plugin_dir: Path) -> None:
    git_dir = plugin_dir / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir() or (git_dir / "config").is_symlink():
        raise ManagerError("not_git_managed")
    try:
        configured_filters = git_output(
            plugin_dir,
            ["config", "--no-includes", "--file", str(git_dir / "config"), "--get-regexp", r"^filter\."],
        )
    except ManagerError as error:
        if str(error) != "command_failed":
            raise
        configured_filters = ""
    if configured_filters:
        raise ManagerError("custom_git_filters_unsupported")
    for directory, subdirs, files in os.walk(plugin_dir, followlinks=False):
        subdirs[:] = [name for name in subdirs if name != ".git"]
        for name in files:
            if name == ".gitattributes":
                attribute_path = Path(directory) / name
                try:
                    if attribute_path.stat().st_size > 32 * 1024:
                        raise ManagerError("attributes_file_too_large")
                    if b"filter=" in attribute_path.read_bytes():
                        raise ManagerError("custom_git_filters_unsupported")
                except OSError as error:
                    raise ManagerError("plugin_file_unreadable") from error
    output = git_output(
        plugin_dir,
        ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "status", "--porcelain=v1", "--untracked-files=all"],
    )
    if output:
        raise ManagerError("plugin_has_local_changes")


def copy_directory(source: Path, destination: Path) -> None:
    """Copy a validated directory without changing destination directory mode."""
    for item in source.iterdir():
        target = destination / item.name
        info = item.lstat()
        if stat.S_ISDIR(info.st_mode):
            os.mkdir(target, 0o700)
            copy_directory(item, target)
            os.chmod(target, stat.S_IMODE(info.st_mode))
        elif stat.S_ISREG(info.st_mode):
            shutil.copy2(item, target, follow_symlinks=False)
        else:
            raise ManagerError("plugin_special_files_unsupported")


def validate_tree(path: Path) -> tuple[int, int]:
    total_bytes = 0
    entries = 0
    for directory, subdirs, files in os.walk(path, followlinks=False):
        entries += len(subdirs) + len(files)
        if entries > MAX_TREE_ENTRIES:
            raise ManagerError("plugin_tree_too_large")
        for name in subdirs + files:
            item = Path(directory) / name
            try:
                info = item.lstat()
            except OSError as error:
                raise ManagerError("plugin_file_unreadable") from error
            if stat.S_ISLNK(info.st_mode):
                raise ManagerError("plugin_symlinks_unsupported")
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise ManagerError("plugin_special_files_unsupported")
            if stat.S_ISREG(info.st_mode):
                total_bytes += info.st_size
                if total_bytes > MAX_TREE_BYTES:
                    raise ManagerError("plugin_tree_too_large")
    return total_bytes, entries


def safe_snapshot_metadata(state_root: Path, plugin_id: str, snapshot_id: str) -> tuple[Path, dict[str, Any]]:
    if not SNAPSHOT_RE.fullmatch(snapshot_id):
        raise ManagerError("invalid_snapshot_id")
    folder = state_root / "snapshots" / plugin_id / snapshot_id
    if (state_root.is_symlink() or (state_root / "snapshots").is_symlink()
            or folder.parent.is_symlink() or folder.is_symlink() or not folder.is_dir()):
        raise ManagerError("snapshot_unavailable")
    payload = folder / "payload"
    metadata_file = folder / "snapshot.json"
    try:
        if payload.is_symlink() or metadata_file.is_symlink() or metadata_file.stat().st_size > 16 * 1024:
            raise ManagerError("snapshot_unavailable")
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ManagerError("snapshot_unavailable") from error
    if not isinstance(metadata, dict) or metadata.get("plugin_id") != plugin_id or not payload.is_dir():
        raise ManagerError("snapshot_unavailable")
    return payload, metadata


@contextlib.contextmanager
def plugin_lock(state_root: Path, plugin_id: str) -> Iterator[None]:
    if state_root.is_symlink() or (state_root / "locks").is_symlink():
        raise ManagerError("snapshot_path_invalid")
    lock_dir = state_root / "locks"
    lock_path = lock_dir / (plugin_id + ".lock")
    try:
        lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(state_root, 0o700)
        os.chmod(lock_dir, 0o700)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError as error:
        raise ManagerError("snapshot_path_invalid") from error
    with os.fdopen(fd, "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ManagerError("operation_in_progress") from error
        yield


def save_snapshot(plugin_id: str, plugins_root: Path | None = None, state_root: Path | None = None) -> dict[str, Any]:
    plugin_id = valid_plugin_id(plugin_id)
    default_plugins, default_state = user_paths()
    plugins_root = plugins_root or default_plugins
    state_root = state_root or default_state
    with plugin_lock(state_root, plugin_id):
        return _save_snapshot(plugin_id, plugins_root, state_root)


def _save_snapshot(plugin_id: str, plugins_root: Path, state_root: Path, *, safety: bool = False) -> dict[str, Any]:
    plugin_dir = plugin_directory(plugins_root, plugin_id)
    tree_bytes, _ = validate_tree(plugin_dir)
    git_is_safe_for_snapshot(plugin_dir)
    if state_root.is_symlink() or (state_root / "snapshots").is_symlink():
        raise ManagerError("snapshot_path_invalid")
    commit = parse_revision(git_output(plugin_dir, ["rev-parse", "--verify", "HEAD"]))
    if not commit:
        raise ManagerError("revision_unavailable")
    git = git_metadata(plugin_dir)
    parent = state_root / "snapshots" / plugin_id
    if parent.is_symlink():
        raise ManagerError("snapshot_path_invalid")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(parent, 0o700)
    limit = MAX_SNAPSHOTS + (1 if safety else 0)
    if len(list_snapshots(state_root, plugin_id)) >= limit:
        raise ManagerError("snapshot_limit_reached")
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot_id = f"{timestamp}-{commit[:12]}"
    suffix = 1
    while (parent / snapshot_id).exists():
        snapshot_id = f"{timestamp}-{commit[:12]}-{suffix}"
        suffix += 1
    destination = parent / snapshot_id
    temporary = parent / f".tmp-{snapshot_id}"
    try:
        shutil.copytree(plugin_dir, temporary / "payload", symlinks=True)
        validate_tree(temporary / "payload")
        git_is_safe_for_snapshot(plugin_dir)
        if parse_revision(git_output(plugin_dir, ["rev-parse", "--verify", "HEAD"])) != commit:
            raise ManagerError("plugin_changed_during_snapshot")
        metadata = {
            "plugin_id": plugin_id,
            "commit": commit,
            "repository": git["repository"],
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "size_bytes": tree_bytes,
            "kind": "safety" if safety else "manual",
        }
        (temporary / "snapshot.json").write_text(json.dumps(metadata), encoding="utf-8")
        os.chmod(temporary / "snapshot.json", 0o600)
        os.replace(temporary, destination)
    except (OSError, ManagerError) as error:
        if temporary.exists():
            try:
                shutil.rmtree(temporary)
            except OSError as cleanup_error:
                raise ManagerError("snapshot_cleanup_failed") from cleanup_error
        if isinstance(error, ManagerError):
            raise
        raise ManagerError("snapshot_write_failed") from error
    return {"id": snapshot_id, "commit": commit, "created_at": metadata["created_at"]}


def exchange_directories(first: Path, second: Path) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        renameat2 = libc.renameat2
    except AttributeError as error:
        raise ManagerError("atomic_restore_unsupported") from error
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    if renameat2(-100, os.fsencode(first), -100, os.fsencode(second), 2) != 0:
        code = ctypes.get_errno()
        if code in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP, errno.EXDEV):
            raise ManagerError("atomic_restore_unsupported")
        raise ManagerError("restore_failed")


def restore_snapshot(
    plugin_id: str,
    snapshot_id: str,
    plugins_root: Path | None = None,
    state_root: Path | None = None,
) -> dict[str, Any]:
    plugin_id = valid_plugin_id(plugin_id)
    default_plugins, default_state = user_paths()
    plugins_root = plugins_root or default_plugins
    state_root = state_root or default_state
    with plugin_lock(state_root, plugin_id):
        return _restore_snapshot(plugin_id, snapshot_id, plugins_root, state_root)


def _restore_snapshot(plugin_id: str, snapshot_id: str, plugins_root: Path, state_root: Path) -> dict[str, Any]:
    plugin_dir = plugin_directory(plugins_root, plugin_id)
    payload, metadata = safe_snapshot_metadata(state_root, plugin_id, snapshot_id)
    validate_tree(plugin_dir)
    git_is_safe_for_snapshot(plugin_dir)
    current_commit = parse_revision(git_output(plugin_dir, ["rev-parse", "--verify", "HEAD"]))
    if not current_commit:
        raise ManagerError("revision_unavailable")
    validate_tree(payload)
    manifest = read_manifest(payload, plugin_id)
    if not manifest:
        raise ManagerError("snapshot_manifest_invalid")
    stage = plugins_root / f".restore-{plugin_id}-{os.getpid()}"
    if stage.exists() or stage.is_symlink():
        raise ManagerError("restore_in_progress")
    try:
        os.mkdir(stage, 0o700)
        os.chmod(stage, 0o700)
        copy_directory(payload, stage)
        validate_tree(stage)
        try:
            run_command(["omarchy", "plugin", "validate", str(stage)], timeout=15.0)
        except ManagerError as error:
            if str(error) == "command_failed":
                raise ManagerError("snapshot_manifest_invalid") from error
            raise
        try:
            git_is_safe_for_snapshot(stage)
            saved_commit = parse_revision(metadata.get("commit"))
            staged_commit = parse_revision(git_output(stage, ["rev-parse", "--verify", "HEAD"]))
        except ManagerError as error:
            raise ManagerError("snapshot_invalid_git") from error
        if not saved_commit or staged_commit != saved_commit:
            raise ManagerError("snapshot_invalid_git")
        _save_snapshot(plugin_id, plugins_root, state_root, safety=True)
        git_is_safe_for_snapshot(plugin_dir)
        if parse_revision(git_output(plugin_dir, ["rev-parse", "--verify", "HEAD"])) != current_commit:
            raise ManagerError("plugin_changed_during_restore")
        exchange_directories(plugin_dir, stage)
    except (OSError, ManagerError) as error:
        if stage.exists():
            try:
                shutil.rmtree(stage)
            except OSError as cleanup_error:
                raise ManagerError("restore_stage_cleanup_failed") from cleanup_error
        if isinstance(error, ManagerError):
            raise
        raise ManagerError("restore_failed") from error
    try:
        shutil.rmtree(stage)
    except OSError:
        return {"id": snapshot_id, "commit": display_text(metadata.get("commit"), 40), "cleanup_pending": True}
    return {"id": snapshot_id, "commit": display_text(metadata.get("commit"), 40), "cleanup_pending": False}


def delete_snapshot(plugin_id: str, snapshot_id: str, state_root: Path | None = None) -> dict[str, Any]:
    plugin_id = valid_plugin_id(plugin_id)
    if not SNAPSHOT_RE.fullmatch(snapshot_id):
        raise ManagerError("invalid_snapshot_id")
    _, default_state = user_paths()
    state_root = state_root or default_state
    with plugin_lock(state_root, plugin_id):
        payload, _ = safe_snapshot_metadata(state_root, plugin_id, snapshot_id)
        folder = payload.parent
        pending = folder.parent / (".delete-" + snapshot_id)
        if pending.exists() or pending.is_symlink():
            raise ManagerError("delete_in_progress")
        try:
            os.rename(folder, pending)
        except OSError as error:
            raise ManagerError("snapshot_delete_failed") from error
        try:
            shutil.rmtree(pending)
        except OSError as error:
            raise ManagerError("snapshot_delete_incomplete") from error
    return {"id": snapshot_id}


def dispatch(arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.action == "list":
        return inventory()
    if arguments.action == "check":
        return check_upstream(arguments.plugin_id)
    if arguments.action == "snapshot":
        return save_snapshot(arguments.plugin_id)
    if arguments.action == "restore":
        return restore_snapshot(arguments.plugin_id, arguments.snapshot_id)
    if arguments.action == "delete":
        return delete_snapshot(arguments.plugin_id, arguments.snapshot_id)
    raise ManagerError("unsupported_action")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("list")
    for action in ("check", "snapshot"):
        subparser = subparsers.add_parser(action)
        subparser.add_argument("plugin_id")
    for action in ("restore", "delete"):
        subparser = subparsers.add_parser(action)
        subparser.add_argument("plugin_id")
        subparser.add_argument("snapshot_id")
    try:
        result = dispatch(parser.parse_args(argv))
    except ManagerError as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 2
    except OSError:
        print(json.dumps({"error": "filesystem_error"}), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
