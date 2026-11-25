"""Workflow settings read from Alfred's user configuration environment."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

MODES: Final = ("todo", "note", "inspiration")

_MODE_ENV_VARS: Final = {
    "todo": ("todos_inbox", "todos_heading_level"),
    "note": ("notes_inbox", "notes_heading_level"),
    "inspiration": ("inspirations_inbox", "inspirations_heading_level"),
}

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})


class SettingsError(ValueError):
    """Raised when the workflow configuration is invalid."""


def _as_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in _TRUE_VALUES


def _as_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be an integer (got {raw!r}).") from exc
    if not 1 <= value <= 20:
        raise SettingsError(f"{name} must be between 1 and 20 (got {value}).")
    return value


def _as_text(env: Mapping[str, str], name: str, default: str) -> str:
    raw = env.get(name)
    return raw if raw else default


@dataclass(frozen=True, slots=True)
class CaptureSettings:
    """Validated settings for one capture action."""

    mode: str
    inbox: Path
    heading_level: int = 1
    delimiter: str = "::"
    use_priority_tags: bool = True
    priority_tag: str = "#"
    add_creation_date: bool = True
    replace_absolute_dates: bool = True
    replace_relative_dates: bool = True
    convert_scheduled: bool = True
    scheduled_pattern: str = "S:"
    convert_deadlines: bool = True
    deadline_pattern: str = "DL:"
    smart_line_break: bool = True
    line_break_pattern: str = r"\s\s"
    cleanup_spaces: bool = True

    @classmethod
    def from_env(
        cls,
        mode: str,
        env: Mapping[str, str] | None = None,
    ) -> CaptureSettings:
        """Build settings for ``mode`` from Alfred's environment variables."""
        if env is None:
            env = os.environ
        try:
            inbox_var, heading_var = _MODE_ENV_VARS[mode]
        except KeyError as exc:
            raise SettingsError(f"Unknown capture mode: {mode!r}.") from exc

        raw_inbox = (env.get(inbox_var) or "").strip()
        if not raw_inbox:
            raise SettingsError(
                f"{inbox_var} is not configured. Set it in Alfred's workflow configuration."
            )

        inbox = Path(os.path.expandvars(raw_inbox)).expanduser()

        return cls(
            mode=mode,
            inbox=inbox,
            heading_level=_as_int(env, heading_var, 1),
            delimiter=_as_text(env, "delimiter", "::"),
            use_priority_tags=_as_bool(env, "use_priority_tags", True),
            priority_tag=_as_text(env, "priority_tag", "#"),
            add_creation_date=_as_bool(env, "add_creation_date", True),
            replace_absolute_dates=_as_bool(env, "replace_absolute_dates", True),
            replace_relative_dates=_as_bool(env, "replace_relative_dates", True),
            convert_scheduled=_as_bool(env, "convert_scheduled", True),
            scheduled_pattern=_as_text(env, "scheduled_pattern", "S:"),
            convert_deadlines=_as_bool(env, "convert_deadlines", True),
            deadline_pattern=_as_text(env, "deadline_pattern", "DL:"),
            smart_line_break=_as_bool(env, "smart_line_break", True),
            line_break_pattern=_as_text(env, "line_break_pattern", r"\s\s"),
            cleanup_spaces=_as_bool(env, "cleanup_spaces", True),
        )
