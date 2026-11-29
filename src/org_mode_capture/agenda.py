"""Helpers for listing and opening org-agenda commands in Emacs."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .emacs import (
    EmacsError,
    _decoded_string,
    _emacsclient_command,
    find_emacsclient,
    workflow_directory,
)


@dataclass(frozen=True, slots=True)
class AgendaCommand:
    """An org-agenda command exported by the bundled Emacs helper."""

    keys: str
    description: str

    def to_dict(self) -> dict[str, str]:
        return {"keys": self.keys, "description": self.description}


def helper_path(workflow_dir: Path) -> Path:
    """Return the bundled org-agenda helper path."""
    return workflow_dir / "emacs" / "org_agenda_alfred.el"


def cache_path(env: Mapping[str, str] | None = None) -> Path:
    """Return the agenda-command cache location."""
    if env is None:
        env = os.environ
    alfred_cache = env.get("alfred_workflow_cache")
    if alfred_cache:
        return Path(alfred_cache) / "org-agenda-commands.json"
    xdg_cache = env.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(xdg_cache) / "org-mode-capture" / "org-agenda-commands.json"


def cache_ttl_seconds(env: Mapping[str, str] | None = None) -> int:
    """Return the agenda cache lifetime in seconds."""
    if env is None:
        env = os.environ
    raw = (env.get("org_agenda_cache_seconds") or "60").strip()
    try:
        value = int(raw)
    except ValueError:
        value = 60
    return max(value, 0)


def export_expression(helper: Path, output_file: Path) -> str:
    """Build Elisp that writes the agenda command list to ``output_file``."""
    return (
        "(progn (require 'base64) "
        f"(load {_decoded_string(str(helper))} nil t) "
        f"(org-agenda-alfred-export-to-file {_decoded_string(str(output_file))}))"
    )


def agenda_expression(helper: Path, key: str) -> str:
    """Build Elisp that opens the selected agenda command."""
    return (
        "(progn (require 'base64) "
        f"(load {_decoded_string(str(helper))} nil t) "
        f"(org-agenda-alfred-run {_decoded_string(key)}))"
    )


def parse_commands(payload: object) -> list[AgendaCommand]:
    """Parse the JSON list emitted by ``org_agenda_alfred.el``."""
    if payload is None:
        return []
    if not isinstance(payload, list):
        raise EmacsError("Emacs returned an unexpected org-agenda command payload.")

    commands: list[AgendaCommand] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        keys = item.get("keys")
        description = item.get("description")
        # Empty keys are reserved for the dispatcher, which the filter adds itself.
        if isinstance(keys, str) and keys and isinstance(description, str):
            commands.append(AgendaCommand(keys, description))
    return commands


def load_cached_commands(path: Path) -> list[AgendaCommand] | None:
    """Read cached commands, returning ``None`` for absent or malformed data."""
    try:
        payload: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    try:
        return parse_commands(payload)
    except EmacsError:
        return None


def save_commands(path: Path, commands: list[AgendaCommand]) -> None:
    """Atomically write commands to the cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([command.to_dict() for command in commands], ensure_ascii=False, indent=2)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f"{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
        Path(temporary_name).replace(path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def fetch_commands(
    emacsclient: Path,
    helper: Path,
    cache_file: Path,
    *,
    server_name: str = "",
    timeout: float = 5.0,
) -> list[AgendaCommand]:
    """Ask Emacs to export the current org-agenda commands."""
    if not helper.is_file():
        raise EmacsError(f"Emacs helper not found: {helper}")

    descriptor, temporary_name = tempfile.mkstemp(prefix="org-agenda-commands.", suffix=".json")
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        command = _emacsclient_command(
            emacsclient,
            server_name=server_name,
            expression=export_expression(helper, temporary_path),
            no_wait=False,
        )
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise EmacsError(f"Emacs did not answer within {timeout:g} seconds.") from exc
        except OSError as exc:
            raise EmacsError(f"Could not run emacsclient: {exc}") from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise EmacsError(detail or f"emacsclient exited with status {result.returncode}.")
        try:
            payload: object = json.loads(temporary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise EmacsError("Emacs returned invalid org-agenda command JSON.") from exc
        return parse_commands(payload)
    finally:
        temporary_path.unlink(missing_ok=True)


def load_commands_with_cache(
    env: Mapping[str, str] | None = None,
    *,
    helper: Path | None = None,
    force: bool = False,
    timeout: float = 5.0,
) -> tuple[list[AgendaCommand], str | None]:
    """Load commands, using stale cached results when Emacs is unavailable."""
    if env is None:
        env = os.environ
    helper = helper or helper_path(workflow_directory(env))
    path = cache_path(env)
    cached = load_cached_commands(path)

    if (
        not force
        and cached is not None
        and path.exists()
        and time.time() - path.stat().st_mtime <= cache_ttl_seconds(env)
    ):
        return cached, None

    try:
        emacsclient = find_emacsclient(env.get("emacsclient_path"))
    except EmacsError as exc:
        if cached:
            return cached, f"Using cached org-agenda commands: {exc}"
        raise
    if emacsclient is None:
        message = "emacsclient not found. Install Emacs or set the emacsclient path in Alfred."
        if cached:
            return cached, f"Using cached org-agenda commands: {message}"
        raise EmacsError(message)

    try:
        commands = fetch_commands(
            emacsclient,
            helper,
            path,
            server_name=(env.get("emacs_server_name") or "").strip(),
            timeout=timeout,
        )
        with contextlib.suppress(OSError):
            save_commands(path, commands)
        return commands, None
    except EmacsError as exc:
        if cached:
            return cached, f"Using cached org-agenda commands: {exc}"
        raise


def run_agenda(
    key: str,
    *,
    env: Mapping[str, str] | None = None,
    timeout: float = 10.0,
) -> str:
    """Send an agenda request to Emacs; an empty key opens its dispatcher."""
    if env is None:
        env = os.environ
    helper = helper_path(workflow_directory(env))
    if not helper.is_file():
        raise EmacsError(f"Emacs helper not found: {helper}")
    emacsclient = find_emacsclient(env.get("emacsclient_path"))
    if emacsclient is None:
        raise EmacsError(
            "emacsclient not found. Install Emacs or set the emacsclient path in Alfred."
        )

    command = _emacsclient_command(
        emacsclient,
        server_name=(env.get("emacs_server_name") or "").strip(),
        expression=agenda_expression(helper, key),
        no_wait=True,
    )
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise EmacsError("Timed out sending the agenda to Emacs.") from exc
    except OSError as exc:
        raise EmacsError(f"Could not run emacsclient: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise EmacsError(detail or f"emacsclient exited with status {result.returncode}.")

    description = (env.get("agenda_description") or "").strip() or key or "Org agenda"
    return f"Sent {description} to Emacs."
