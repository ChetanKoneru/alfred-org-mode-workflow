"""Helpers for reading org-capture templates from a running Emacs server."""

from __future__ import annotations

import base64
import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final


class EmacsError(RuntimeError):
    """Raised when Emacs cannot be queried or returns invalid data."""


@dataclass(frozen=True, slots=True)
class CaptureTemplate:
    """A single org-capture template exported from Emacs."""

    keys: str
    description: str
    type: str = "entry"
    target: str = ""
    file: str = ""
    template: str = ""
    options: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return the template in the JSON schema written by the Emacs helper."""
        return {
            "keys": self.keys,
            "description": self.description,
            "type": self.type,
            "target": self.target,
            "file": self.file,
            "template": self.template,
            "options": self.options,
        }


_EMACSCLIENT_CANDIDATES: Final = (
    Path("/opt/homebrew/bin/emacsclient"),
    Path("/usr/local/bin/emacsclient"),
    Path.home() / ".local/bin/emacsclient",
    Path("/Applications/Emacs.app/Contents/MacOS/bin/emacsclient"),
)

_HELPER_RELATIVE_PATH: Final = Path("emacs") / "org_capture_alfred.el"


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def find_emacsclient(configured: str | None = None) -> Path | None:
    """Locate emacsclient, preferring an explicitly configured path."""
    if configured:
        path = Path(configured).expanduser()
        if not _is_executable(path):
            raise EmacsError(f"emacsclient not found or not executable: {path}")
        return path

    found = shutil.which("emacsclient")
    if found:
        path = Path(found)
        if _is_executable(path):
            return path

    for candidate in _EMACSCLIENT_CANDIDATES:
        if _is_executable(candidate):
            return candidate
    return None


def workflow_directory(env: Mapping[str, str] | None = None) -> Path:
    """Return the workflow root, falling back to the package parent."""
    if env is None:
        env = os.environ
    configured = env.get("alfred_workflow_directory")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[1]


def helper_path(workflow_dir: Path) -> Path:
    """Return the path to the Emacs helper bundled with the workflow."""
    return workflow_dir / _HELPER_RELATIVE_PATH


def cache_path(env: Mapping[str, str] | None = None) -> Path:
    """Return the template cache path used by the Alfred Script Filter."""
    if env is None:
        env = os.environ
    alfred_cache = env.get("alfred_workflow_cache")
    if alfred_cache:
        return Path(alfred_cache) / "org-capture-templates.json"
    xdg_cache = env.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(xdg_cache) / "org-mode-capture" / "org-capture-templates.json"


def cache_ttl_seconds(env: Mapping[str, str] | None = None) -> int:
    """Return the template cache lifetime in seconds."""
    if env is None:
        env = os.environ
    raw = (env.get("org_capture_cache_seconds") or "60").strip()
    try:
        value = int(raw)
    except ValueError:
        value = 60
    return max(value, 0)


def _base64(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _decoded_string(value: str) -> str:
    encoded = _base64(value)
    return f'(decode-coding-string (base64-decode-string "{encoded}") \'utf-8)'


def export_expression(helper: Path, cache_file: Path) -> str:
    """Build the Elisp expression that exports capture templates to JSON."""
    return (
        "(progn (require 'base64) "
        f"(load {_decoded_string(str(helper))} nil t) "
        f"(org-capture-alfred-export-to-file {_decoded_string(str(cache_file))}))"
    )


def capture_expression(
    helper: Path,
    key: str,
    text: str,
    body: str = "",
) -> str:
    """Build the Elisp expression that opens an org-capture buffer."""
    return (
        "(progn (require 'base64) "
        f"(load {_decoded_string(str(helper))} nil t) "
        f"(org-capture-alfred-run {_decoded_string(key)} "
        f"{_decoded_string(text)} {_decoded_string(body)}))"
    )


def parse_templates(payload: object) -> list[CaptureTemplate]:
    """Parse the JSON payload written by the Emacs helper."""
    if payload is None:
        return []
    if not isinstance(payload, list):
        raise EmacsError("Emacs returned an unexpected template payload.")

    templates: list[CaptureTemplate] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        keys = item.get("keys")
        description = item.get("description")
        template_type = item.get("type")
        target = item.get("target")
        if (
            not isinstance(keys, str)
            or not keys
            or not isinstance(description, str)
            or not isinstance(template_type, str)
            or not isinstance(target, str)
        ):
            continue
        options = item.get("options")
        templates.append(
            CaptureTemplate(
                keys=keys,
                description=description,
                type=template_type,
                target=target,
                file=item.get("file") if isinstance(item.get("file"), str) else "",
                template=item.get("template") if isinstance(item.get("template"), str) else "",
                options=dict(options) if isinstance(options, dict) else {},
            )
        )
    return templates


def load_cached_templates(path: Path) -> list[CaptureTemplate] | None:
    """Read cached templates, returning None when the cache is missing or invalid."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    try:
        return parse_templates(payload)
    except EmacsError:
        return None


def save_templates(path: Path, templates: list[CaptureTemplate]) -> None:
    """Atomically write templates to the Alfred cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        [template.to_dict() for template in templates],
        ensure_ascii=False,
        indent=2,
    )
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=f"{path.name}.",
        dir=path.parent,
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
        Path(temporary_name).replace(path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _emacsclient_command(
    emacsclient: Path,
    *,
    server_name: str,
    expression: str,
    no_wait: bool,
) -> list[str]:
    command = [str(emacsclient)]
    if server_name:
        command.extend(["--socket-name", server_name])
    if no_wait:
        command.append("--no-wait")
    command.extend(["--eval", expression])
    return command


def fetch_templates(
    emacsclient: Path,
    helper: Path,
    cache_file: Path,
    *,
    server_name: str = "",
    timeout: float = 5.0,
) -> list[CaptureTemplate]:
    """Ask Emacs for the current templates and return them."""
    if not helper.is_file():
        raise EmacsError(f"Emacs helper not found: {helper}")

    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix="org-capture-templates.",
        suffix=".json",
    )
    os.close(file_descriptor)
    temporary_path = Path(temporary_name)
    try:
        expression = export_expression(helper, temporary_path)
        command = _emacsclient_command(
            emacsclient,
            server_name=server_name,
            expression=expression,
            no_wait=False,
        )
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise EmacsError(f"Emacs did not answer within {timeout:g} seconds.") from exc
        except OSError as exc:
            raise EmacsError(f"Could not run emacsclient: {exc}") from exc

        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise EmacsError(detail or f"emacsclient exited with status {result.returncode}.")

        try:
            payload = json.loads(temporary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise EmacsError("Emacs returned invalid org-capture template JSON.") from exc
        return parse_templates(payload)
    finally:
        temporary_path.unlink(missing_ok=True)


def load_templates_with_cache(
    env: Mapping[str, str] | None = None,
    *,
    helper: Path | None = None,
    force: bool = False,
    timeout: float = 5.0,
) -> tuple[list[CaptureTemplate], str | None]:
    """Return templates from cache or Emacs, with a warning when using stale data."""
    if env is None:
        env = os.environ

    workflow_dir = workflow_directory(env)
    helper = helper or helper_path(workflow_dir)
    path = cache_path(env)
    cached = load_cached_templates(path)
    ttl = cache_ttl_seconds(env)

    if (
        not force
        and cached is not None
        and path.exists()
        and time.time() - path.stat().st_mtime <= ttl
    ):
        return cached, None

    try:
        emacsclient = find_emacsclient(env.get("emacsclient_path"))
    except EmacsError as exc:
        if cached:
            return cached, f"Using cached templates: {exc}"
        raise

    if emacsclient is None:
        message = "emacsclient not found. Install Emacs or set the emacsclient path in Alfred."
        if cached:
            return cached, f"Using cached templates: {message}"
        raise EmacsError(message)

    try:
        templates = fetch_templates(
            emacsclient,
            helper,
            path,
            server_name=(env.get("emacs_server_name") or "").strip(),
            timeout=timeout,
        )
        # A read-only cache should not prevent the fresh list from showing.
        with contextlib.suppress(OSError):
            save_templates(path, templates)
        return templates, None
    except EmacsError as exc:
        if cached:
            return cached, f"Using cached templates: {exc}"
        raise


def run_capture(
    key: str,
    text: str,
    *,
    body: str = "",
    env: Mapping[str, str] | None = None,
    timeout: float = 10.0,
) -> str:
    """Send a capture request to Emacs and return a user-facing message."""
    if env is None:
        env = os.environ
    if not key:
        raise EmacsError("No org-capture template selected.")

    workflow_dir = workflow_directory(env)
    helper = helper_path(workflow_dir)
    if not helper.is_file():
        raise EmacsError(f"Emacs helper not found: {helper}")

    emacsclient = find_emacsclient(env.get("emacsclient_path"))
    if emacsclient is None:
        raise EmacsError(
            "emacsclient not found. Install Emacs or set the emacsclient path in Alfred."
        )

    expression = capture_expression(helper, key, text, body)
    command = _emacsclient_command(
        emacsclient,
        server_name=(env.get("emacs_server_name") or "").strip(),
        expression=expression,
        no_wait=True,
    )
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise EmacsError("Timed out sending the capture to Emacs.") from exc
    except OSError as exc:
        raise EmacsError(f"Could not run emacsclient: {exc}") from exc

    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise EmacsError(detail or f"emacsclient exited with status {result.returncode}.")

    description = (env.get("capture_description") or "").strip() or key
    return f"Sent {description} to Emacs."
