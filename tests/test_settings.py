from __future__ import annotations

from pathlib import Path

import pytest

from org_mode_capture.settings import CaptureSettings, SettingsError


def test_from_env_maps_todo_settings() -> None:
    env = {
        "todos_inbox": "/tmp/todos.org",
        "todos_heading_level": "3",
        "delimiter": " -- ",
        "use_priority_tags": "0",
        "priority_tag": "!",
        "add_creation_date": "false",
        "replace_absolute_dates": "yes",
        "replace_relative_dates": "on",
        "convert_scheduled": "1",
        "scheduled_pattern": "SCHED:",
        "convert_deadlines": "0",
        "deadline_pattern": "DUE:",
        "smart_line_break": "true",
        "line_break_pattern": r" {2}",
        "cleanup_spaces": "0",
    }

    settings = CaptureSettings.from_env("todo", env)

    assert settings.mode == "todo"
    assert settings.inbox == Path("/tmp/todos.org")
    assert settings.heading_level == 3
    assert settings.delimiter == " -- "
    assert settings.use_priority_tags is False
    assert settings.priority_tag == "!"
    assert settings.add_creation_date is False
    assert settings.replace_absolute_dates is True
    assert settings.replace_relative_dates is True
    assert settings.convert_scheduled is True
    assert settings.scheduled_pattern == "SCHED:"
    assert settings.convert_deadlines is False
    assert settings.deadline_pattern == "DUE:"
    assert settings.smart_line_break is True
    assert settings.line_break_pattern == r" {2}"
    assert settings.cleanup_spaces is False


def test_missing_inbox_raises() -> None:
    with pytest.raises(SettingsError, match="todos_inbox is not configured"):
        CaptureSettings.from_env("todo", {})


def test_invalid_heading_level_raises() -> None:
    with pytest.raises(SettingsError, match="todos_heading_level must be an integer"):
        CaptureSettings.from_env(
            "todo",
            {"todos_inbox": "/tmp/todos.org", "todos_heading_level": "two"},
        )


def test_out_of_range_heading_level_raises() -> None:
    with pytest.raises(SettingsError, match="between 1 and 20"):
        CaptureSettings.from_env(
            "todo",
            {"todos_inbox": "/tmp/todos.org", "todos_heading_level": "0"},
        )


def test_empty_values_use_defaults() -> None:
    settings = CaptureSettings.from_env(
        "todo",
        {"todos_inbox": "/tmp/todos.org", "add_creation_date": ""},
    )

    assert settings.heading_level == 1
    assert settings.delimiter == "::"
    assert settings.add_creation_date is True


def test_inbox_expands_user() -> None:
    settings = CaptureSettings.from_env("note", {"notes_inbox": "~/notes.org"})

    assert settings.inbox == Path.home() / "notes.org"


def test_unknown_mode_raises() -> None:
    with pytest.raises(SettingsError, match="Unknown capture mode"):
        CaptureSettings.from_env("calendar", {})
