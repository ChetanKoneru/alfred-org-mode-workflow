from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest

from org_mode_capture import agenda, emacs_agenda
from org_mode_capture.agenda import AgendaCommand
from org_mode_capture.agenda_filter import build_output
from org_mode_capture.agenda_filter import main as filter_main
from org_mode_capture.emacs import EmacsError


def _command(**overrides: str) -> AgendaCommand:
    values = {"keys": "a", "description": "Agenda for today"}
    values.update(overrides)
    return AgendaCommand(**values)


def test_command_json_cache_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "commands.json"

    agenda.save_commands(path, [_command()])

    assert agenda.load_cached_commands(path) == [_command()]
    assert json.loads(path.read_text(encoding="utf-8")) == [
        {"keys": "a", "description": "Agenda for today"}
    ]


def test_fresh_cache_avoids_emacs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = {"alfred_workflow_cache": str(tmp_path), "org_agenda_cache_seconds": "60"}
    agenda.save_commands(agenda.cache_path(env), [_command()])
    monkeypatch.setattr(
        agenda,
        "find_emacsclient",
        lambda _configured: (_ for _ in ()).throw(AssertionError("fresh cache should be used")),
    )

    assert agenda.load_commands_with_cache(env, helper=tmp_path / "helper.el") == (
        [_command()],
        None,
    )


@pytest.mark.parametrize(
    ("force", "ttl"),
    [(True, "60"), (False, "0")],
    ids=["force", "zero-ttl"],
)
def test_force_or_zero_ttl_refreshes_cached_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, force: bool, ttl: str
) -> None:
    env = {"alfred_workflow_cache": str(tmp_path), "org_agenda_cache_seconds": ttl}
    path = agenda.cache_path(env)
    agenda.save_commands(path, [_command(description="Old")])
    monkeypatch.setattr(agenda, "find_emacsclient", lambda _configured: Path("/fake/emacsclient"))
    monkeypatch.setattr(
        agenda, "fetch_commands", lambda *_args, **_kwargs: [_command(description="Updated")]
    )

    commands, warning = agenda.load_commands_with_cache(
        env, helper=tmp_path / "helper.el", force=force
    )

    assert commands == [_command(description="Updated")]
    assert warning is None
    assert agenda.load_cached_commands(path) == [_command(description="Updated")]


def test_stale_cache_is_used_when_emacs_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = {"alfred_workflow_cache": str(tmp_path), "org_agenda_cache_seconds": "0"}
    path = agenda.cache_path(env)
    agenda.save_commands(path, [_command()])
    old = time.time() - 10
    os.utime(path, (old, old))
    monkeypatch.setattr(
        agenda,
        "find_emacsclient",
        lambda _configured: (_ for _ in ()).throw(EmacsError("no server")),
    )

    commands, warning = agenda.load_commands_with_cache(env, helper=tmp_path / "helper.el")

    assert commands == [_command()]
    assert warning is not None and "no server" in warning


def test_fetch_commands_uses_helper_and_parses_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = tmp_path / "helper.el"
    helper.write_text("", encoding="utf-8")

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        expression = command[-1]
        encoded_paths = re.findall(r'base64-decode-string "([^"]+)"', expression)
        export_path = Path(base64.b64decode(encoded_paths[-1]).decode())
        export_path.write_text('[{"keys":"w","description":"Week"}]', encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(agenda.subprocess, "run", fake_run)

    assert agenda.fetch_commands(Path("/fake/emacsclient"), helper, tmp_path / "cache.json") == [
        _command(keys="w", description="Week")
    ]


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (subprocess.CompletedProcess([], 1, "", "no server"), "no server"),
        (subprocess.TimeoutExpired(["emacsclient"], 2), "did not answer within 2 seconds"),
    ],
    ids=["failure", "timeout"],
)
def test_fetch_command_errors_remove_temporary_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    result: subprocess.CompletedProcess[str] | subprocess.TimeoutExpired,
    expected: str,
) -> None:
    helper = tmp_path / "helper.el"
    helper.write_text("", encoding="utf-8")
    temporary_path = tmp_path / "temporary-export.json"

    def fake_mkstemp(**_kwargs: object) -> tuple[int, str]:
        return os.open(temporary_path, os.O_CREAT | os.O_RDWR), str(temporary_path)

    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if isinstance(result, subprocess.TimeoutExpired):
            raise result
        return result

    monkeypatch.setattr(agenda.tempfile, "mkstemp", fake_mkstemp)
    monkeypatch.setattr(agenda.subprocess, "run", fake_run)

    with pytest.raises(EmacsError, match=expected):
        agenda.fetch_commands(Path("/fake/emacsclient"), helper, tmp_path / "cache.json", timeout=2)
    assert not temporary_path.exists()


def test_malformed_export_removes_temporary_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = tmp_path / "helper.el"
    helper.write_text("", encoding="utf-8")
    temporary_path = tmp_path / "temporary-export.json"

    def fake_mkstemp(**_kwargs: object) -> tuple[int, str]:
        return os.open(temporary_path, os.O_CREAT | os.O_RDWR), str(temporary_path)

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        temporary_path.write_text("not json", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(agenda.tempfile, "mkstemp", fake_mkstemp)
    monkeypatch.setattr(agenda.subprocess, "run", fake_run)

    with pytest.raises(EmacsError, match="invalid org-agenda command JSON"):
        agenda.fetch_commands(Path("/fake/emacsclient"), helper, tmp_path / "cache.json")
    assert not temporary_path.exists()


def test_agenda_expression_base64_encodes_quoted_unicode_key() -> None:
    key = 'work" café\\n'

    expression = agenda.agenda_expression(Path("/tmp/helper file.el"), key)

    assert key not in expression
    assert base64.b64encode(key.encode("utf-8")).decode() in expression


def test_run_agenda_allows_empty_key_and_uses_no_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = tmp_path / "org_agenda_alfred.el"
    helper.write_text("", encoding="utf-8")
    executable = tmp_path / "emacsclient"
    args_file = tmp_path / "args.txt"
    executable.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$FAKE_EMACSCLIENT_ARGS"\n', encoding="utf-8"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("FAKE_EMACSCLIENT_ARGS", str(args_file))
    monkeypatch.setattr(agenda, "helper_path", lambda _directory: helper)

    message = agenda.run_agenda(
        "",
        env={
            "emacsclient_path": str(executable),
            "emacs_server_name": "agenda-server",
            "agenda_description": "",
        },
    )

    invoked = args_file.read_text(encoding="utf-8")
    assert "--no-wait" in invoked
    assert "--socket-name\nagenda-server" in invoked
    assert "org-agenda-alfred-run" in invoked
    assert message == "Sent Org agenda to Emacs."


def test_filter_always_includes_dispatcher_and_filters_commands(tmp_path: Path) -> None:
    output = build_output(
        [_command(), _command(keys="W", description="Weekly review")], "week", tmp_path
    )

    assert [item["arg"] for item in output["items"]] == ["", "W"]
    assert output["items"][0]["title"] == "Org agenda dispatcher"
    assert output["items"][0]["variables"]["agenda_key"] == ""


def test_filter_main_returns_invalid_error_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("alfred_workflow_directory", str(tmp_path))
    monkeypatch.setattr(
        "org_mode_capture.agenda_filter.load_commands_with_cache",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(EmacsError("no server")),
    )

    assert filter_main([]) == 0

    items = json.loads(capsys.readouterr().out)["items"]
    assert items[0]["valid"] is False
    assert "no server" in items[0]["subtitle"]
    assert items[1]["arg"] == ""


def test_agenda_cli_defaults_to_dispatcher_and_reports_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(
        emacs_agenda, "run_agenda", lambda key, **_kwargs: sent.append(key) or "Sent"
    )
    assert emacs_agenda.main([]) == 0
    assert sent == [""]

    monkeypatch.setattr(
        emacs_agenda,
        "run_agenda",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(EmacsError("boom")),
    )
    monkeypatch.setattr(emacs_agenda, "_notify_error", lambda: None)
    assert emacs_agenda.main([""]) == 1
    assert "boom" in capsys.readouterr().err
