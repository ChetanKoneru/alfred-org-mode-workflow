"""Alfred Script Filter that lists org-capture templates dynamically."""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .emacs import (
    CaptureTemplate,
    EmacsError,
    helper_path,
    load_templates_with_cache,
    workflow_directory,
)


def _default_icon(workflow_dir: Path) -> Path:
    for base in (workflow_dir, workflow_dir / "icons"):
        path = base / "icon.png"
        if path.is_file():
            return path
    return workflow_dir / "icon.png"


def _icon_path(workflow_dir: Path, template: CaptureTemplate) -> Path:
    note_like = ("note", "idea", "journal", "book", "inspiration")
    description = template.description.lower()
    preferred = (
        "icon-b.png"
        if template.type != "entry" or any(word in description for word in note_like)
        else "icon-a.png"
    )
    for name in (preferred, "icon.png"):
        for base in (workflow_dir, workflow_dir / "icons"):
            path = base / name
            if path.is_file():
                return path
    return _default_icon(workflow_dir)


def _shorten_target(target: str) -> str:
    home = str(Path.home())
    if target == home or target.startswith(f"{home}/"):
        return f"~{target[len(home) :]}"
    return target


def _template_item(
    template: CaptureTemplate,
    query: str,
    workflow_dir: Path,
) -> dict[str, Any]:
    subtitle_parts = [
        template.keys,
        template.type or "entry",
        _shorten_target(template.target) or "no target",
    ]
    if template.options:
        subtitle_parts.append(", ".join(sorted(template.options)))
    subtitle = " · ".join(part for part in subtitle_parts if part)
    if query:
        subtitle = f"Capture: {query} · {subtitle}"

    item: dict[str, Any] = {
        "uid": f"org-capture-{template.keys}",
        "title": template.description or template.keys,
        "subtitle": subtitle,
        "arg": template.keys,
        "variables": {
            "capture_key": template.keys,
            "capture_description": template.description,
            "capture_text": query,
        },
        "icon": {"path": str(_icon_path(workflow_dir, template))},
        "text": {
            "copy": query or template.description,
            "largetype": template.template or template.description,
        },
    }

    if template.file:
        target = Path(template.file).expanduser()
        if target.exists():
            item["quicklookurl"] = target.resolve().as_uri()

    return item


def build_output(
    templates: Sequence[CaptureTemplate],
    query: str,
    workflow_dir: Path,
    warning: str | None = None,
) -> dict[str, Any]:
    """Build the Alfred Script Filter JSON payload."""
    items: list[dict[str, Any]] = []
    fallback_icon = _default_icon(workflow_dir)

    if not templates:
        title = (
            "Could not read org-capture templates" if warning else "No org-capture templates found"
        )
        subtitle = warning or ("Set org-capture-templates in Emacs, then run the workflow again.")
        items.append(
            {
                "title": title,
                "subtitle": subtitle,
                "valid": False,
                "icon": {"path": str(fallback_icon)},
            }
        )
        return {"items": items}

    if warning:
        items.append(
            {
                "title": "Using cached org-capture templates",
                "subtitle": warning,
                "valid": False,
                "icon": {"path": str(fallback_icon)},
            }
        )

    items.extend(_template_item(template, query, workflow_dir) for template in templates)
    return {"items": items}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Script Filter and print Alfred JSON."""
    args = sys.argv[1:] if argv is None else argv
    query = " ".join(args).strip()
    env = os.environ
    workflow_dir = workflow_directory(env)

    try:
        templates, warning = load_templates_with_cache(
            env,
            helper=helper_path(workflow_dir),
            # Refresh on the empty ``oc`` invocation so template changes show
            # up immediately, then use the cache while the user types text.
            force=not query,
        )
        output = build_output(templates, query, workflow_dir, warning)
    except EmacsError as exc:
        output = build_output([], query, workflow_dir, str(exc))
    except Exception as exc:
        traceback.print_exc()
        output = {
            "items": [
                {
                    "title": "org-mode-capture error",
                    "subtitle": str(exc),
                    "valid": False,
                    "icon": {"path": str(_default_icon(workflow_dir))},
                }
            ]
        }

    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
