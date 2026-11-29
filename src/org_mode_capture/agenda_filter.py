"""Alfred Script Filter for org-agenda commands."""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .agenda import AgendaCommand, load_commands_with_cache
from .emacs import EmacsError, workflow_directory


def _icon_path(workflow_dir: Path) -> Path:
    for base in (workflow_dir, workflow_dir / "icons"):
        path = base / "icon.png"
        if path.is_file():
            return path
    return workflow_dir / "icon.png"


def _dispatcher_item(workflow_dir: Path) -> dict[str, Any]:
    return {
        "uid": "org-agenda-dispatcher",
        "title": "Org agenda dispatcher",
        "subtitle": "Open the org-agenda dispatcher",
        "arg": "",
        "variables": {"agenda_key": "", "agenda_description": "Org agenda"},
        "icon": {"path": str(_icon_path(workflow_dir))},
    }


def _command_item(command: AgendaCommand, workflow_dir: Path) -> dict[str, Any]:
    return {
        "uid": f"org-agenda-{command.keys}",
        "title": command.description or command.keys,
        "subtitle": f"Org agenda: {command.keys}",
        "arg": command.keys,
        "variables": {"agenda_key": command.keys, "agenda_description": command.description},
        "icon": {"path": str(_icon_path(workflow_dir))},
    }


def build_output(
    commands: Sequence[AgendaCommand],
    query: str,
    workflow_dir: Path,
    warning: str | None = None,
) -> dict[str, Any]:
    """Build Alfred Script Filter JSON, retaining the dispatcher for every query."""
    icon = _icon_path(workflow_dir)
    items: list[dict[str, Any]] = []
    if warning:
        items.append(
            {
                "title": "Using cached org-agenda commands",
                "subtitle": warning,
                "valid": False,
                "icon": {"path": str(icon)},
            }
        )
    items.append(_dispatcher_item(workflow_dir))
    needle = query.casefold()
    items.extend(
        _command_item(command, workflow_dir)
        for command in commands
        if not needle
        or needle in command.keys.casefold()
        or needle in command.description.casefold()
    )
    return {"items": items}


def _error_output(workflow_dir: Path, error: str) -> dict[str, Any]:
    return {
        "items": [
            {
                "title": "Could not read org-agenda commands",
                "subtitle": error,
                "valid": False,
                "icon": {"path": str(_icon_path(workflow_dir))},
            },
            _dispatcher_item(workflow_dir),
        ]
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Print Alfred Script Filter JSON for agenda commands."""
    query = " ".join(sys.argv[1:] if argv is None else argv).strip()
    env = os.environ
    workflow_dir = workflow_directory(env)
    try:
        commands, warning = load_commands_with_cache(env, force=not query)
        output = build_output(commands, query, workflow_dir, warning)
    except EmacsError as exc:
        output = _error_output(workflow_dir, str(exc))
    except Exception as exc:
        traceback.print_exc()
        output = _error_output(workflow_dir, str(exc))
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
