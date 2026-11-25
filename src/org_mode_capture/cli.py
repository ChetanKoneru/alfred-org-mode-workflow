"""Command-line entry point used by the Alfred workflow."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence

from . import __version__
from .emacs import EmacsError, run_capture
from .org_mode_entry import OrgmodeEntry
from .settings import MODES, CaptureSettings, SettingsError

_STATIC_INBOX_VARS = {
    "todo": "todos_inbox",
    "note": "notes_inbox",
    "inspiration": "inspirations_inbox",
}
_STATIC_TEMPLATE_KEYS = {"todo": "t", "note": "n", "inspiration": "i"}
_STATIC_TEMPLATE_KEY_ENV = {
    "todo": "todos_template_key",
    "note": "notes_template_key",
    "inspiration": "inspirations_template_key",
}
_STATIC_LABELS = {"todo": "Todo", "note": "Note", "inspiration": "Idea"}


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the capture command."""
    parser = argparse.ArgumentParser(
        prog="org-mode-capture",
        description="Append a TODO, note, or inspiration to an org-mode file.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "mode",
        choices=MODES,
        help="capture type (todo, note, or inspiration)",
    )
    parser.add_argument(
        "text",
        nargs="*",
        help="heading and optional body, separated by the configured delimiter",
    )
    return parser


def create_entry(settings: CaptureSettings, text: str) -> str:
    """Apply settings to an OrgmodeEntry and append the text to the inbox."""
    entry = OrgmodeEntry()
    entry.inbox_file = settings.inbox
    entry.delimiter = settings.delimiter
    entry.heading_suffix = "\n" + "*" * settings.heading_level + " "
    entry.use_priority_tags = settings.use_priority_tags
    entry.priority_tag = settings.priority_tag
    entry.add_creation_date = settings.add_creation_date
    entry.replace_absolute_dates = settings.replace_absolute_dates
    entry.replace_relative_dates = settings.replace_relative_dates
    entry.convert_scheduled = settings.convert_scheduled
    entry.scheduled_pattern = settings.scheduled_pattern
    entry.convert_deadlines = settings.convert_deadlines
    entry.deadline_pattern = settings.deadline_pattern
    entry.smart_line_break = settings.smart_line_break
    entry.line_break_pattern = settings.line_break_pattern
    entry.cleanup_spaces = settings.cleanup_spaces

    if settings.mode == "todo" and not re.match(r"^TODO\b", text, re.IGNORECASE):
        text = f"TODO {text}"

    return entry.add_entry(text)


def _normalize_argv(argv: Sequence[str]) -> list[str]:
    """Keep capture text that starts with a dash from being parsed as a flag."""
    args = list(argv)
    if args and args[0] in MODES:
        rest = args[1:]
        if rest and rest[0] == "--":
            return args
        return [args[0], "--", *rest]
    return args


def _inbox_is_configured(mode: str) -> bool:
    """Return whether the static keyword has an inbox configured."""
    return bool((os.environ.get(_STATIC_INBOX_VARS[mode]) or "").strip())


def _fallback_capture(mode: str, text: str) -> int:
    """Use the matching org-capture template when a static inbox is blank."""
    key = os.environ.get(_STATIC_TEMPLATE_KEY_ENV[mode], "").strip() or _STATIC_TEMPLATE_KEYS[mode]
    # Alfred exports user-configuration variables in lowercase.
    delimiter = os.environ.get("delimiter", "::") or "::"  # noqa: SIM112
    title, separator, body = text.partition(delimiter)
    title = title.strip()
    body = body.strip() if separator else ""
    if not title:
        print("The entry heading is empty.", file=sys.stderr)
        return 1

    env = dict(os.environ)
    env["capture_description"] = _STATIC_LABELS[mode]
    try:
        message = run_capture(key, title, body=body, env=env)
    except (EmacsError, OSError) as exc:
        print(
            f"org-mode-capture: {_STATIC_INBOX_VARS[mode]} is not configured "
            f"and the org-capture fallback failed: {exc}",
            file=sys.stderr,
        )
        return 1
    print(message)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the capture command and return a shell exit code."""
    raw_args = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(_normalize_argv(raw_args))

    text = " ".join(args.text).strip()
    if not text:
        print("No text provided.", file=sys.stderr)
        return 2

    if not _inbox_is_configured(args.mode):
        return _fallback_capture(args.mode, text)

    try:
        settings = CaptureSettings.from_env(args.mode)
        message = create_entry(settings, text)
    except (SettingsError, OSError, ValueError, re.error) as exc:
        print(f"org-mode-capture: {exc}", file=sys.stderr)
        return 1

    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
