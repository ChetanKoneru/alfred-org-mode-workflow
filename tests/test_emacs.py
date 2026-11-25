from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import pytest

from org_mode_capture import emacs_capture
from org_mode_capture.emacs import (
    CaptureTemplate,
    EmacsError,
    cache_path,
    cache_ttl_seconds,
    capture_expression,
    find_emacsclient,
    load_cached_templates,
    load_templates_with_cache,
    parse_templates,
    run_capture,
    save_templates,
)
from org_mode_capture.script_filter import _shorten_target, build_output
from org_mode_capture.script_filter import main as filter_main


def _template(**overrides: object) -> CaptureTemplate:
    values = {
        "keys": "t",
        "description": "Todo",
        "type": "entry",
        "target": "/tmp/gtd.org",
        "file": "/tmp/gtd.org",
        "template": "* TODO %?",
        "options": {"clock-in": True},
    }
    values.update(overrides)
    return CaptureTemplate(**values)


def test_parse_templates_accepts_valid_entries() -> None:
    payload = [
        {
            "keys": "t",
            "description": "Todo",
            "type": "entry",
            "target": "/tmp/gtd.org",
            "file": "/tmp/gtd.org",
            "template": "* TODO %?",
            "options": {"clock-in": True},
        },
        {"keys": "group", "description": "A group"},
        "not a template",
    ]

    templates = parse_templates(payload)

    assert len(templates) == 1
    assert templates[0].keys == "t"
    assert templates[0].options == {"clock-in": True}


def test_parse_templates_rejects_non_list_payload() -> None:
    with pytest.raises(EmacsError):
        parse_templates({"keys": "t"})


def test_cache_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "templates.json"

    save_templates(path, [_template()])

    assert load_cached_templates(path) == [_template()]


def test_fresh_cache_does_not_query_emacs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = {
        "alfred_workflow_cache": str(tmp_path),
        "org_capture_cache_seconds": "60",
    }
    save_templates(cache_path(env), [_template()])

    def fail(_configured: str | None) -> Path:
        raise AssertionError("cache should have been used")

    monkeypatch.setattr("org_mode_capture.emacs.find_emacsclient", fail)

    templates, warning = load_templates_with_cache(env, helper=tmp_path / "helper.el")

    assert templates == [_template()]
    assert warning is None


def test_stale_cache_is_used_when_emacs_is_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = {
        "alfred_workflow_cache": str(tmp_path),
        "org_capture_cache_seconds": "60",
        "emacsclient_path": "/missing/emacsclient",
    }
    path = cache_path(env)
    save_templates(path, [_template()])
    old = time.time() - 120
    os.utime(path, (old, old))

    monkeypatch.setattr(
        "org_mode_capture.emacs.find_emacsclient",
        lambda _configured: (_ for _ in ()).throw(EmacsError("no server")),
    )

    templates, warning = load_templates_with_cache(env, helper=tmp_path / "helper.el")

    assert templates == [_template()]
    assert warning is not None
    assert "no server" in warning


def test_stale_cache_is_refreshed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = {
        "alfred_workflow_cache": str(tmp_path),
        "org_capture_cache_seconds": "0",
    }
    path = cache_path(env)
    save_templates(path, [_template(description="Old")])

    monkeypatch.setattr(
        "org_mode_capture.emacs.find_emacsclient",
        lambda _configured: Path("/fake/emacsclient"),
    )
    monkeypatch.setattr(
        "org_mode_capture.emacs.fetch_templates",
        lambda *_args, **_kwargs: [_template(description="New")],
    )

    templates, warning = load_templates_with_cache(env, helper=tmp_path / "helper.el")

    assert templates == [_template(description="New")]
    assert warning is None
    assert load_cached_templates(path) == [_template(description="New")]


def test_cache_ttl_invalid_value_falls_back() -> None:
    assert cache_ttl_seconds({"org_capture_cache_seconds": "nope"}) == 60
    assert cache_ttl_seconds({"org_capture_cache_seconds": "-5"}) == 0


def test_find_emacsclient_uses_configured_executable(tmp_path: Path) -> None:
    executable = tmp_path / "emacsclient"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    executable.chmod(0o755)

    assert find_emacsclient(str(executable)) == executable


def test_find_emacsclient_rejects_invalid_configured_path(tmp_path: Path) -> None:
    with pytest.raises(EmacsError, match="not found or not executable"):
        find_emacsclient(str(tmp_path / "missing"))


def test_capture_expression_encodes_values() -> None:
    expression = capture_expression(
        Path("/tmp/helper.el"),
        "t",
        'Hello "world" %',
        "Body % text",
    )

    assert "base64-decode-string" in expression
    assert "Hello" not in expression
    assert base64.b64encode(b"t").decode() in expression
    assert base64.b64encode(b"Body % text").decode() in expression


def test_build_output_includes_query_and_variables(tmp_path: Path) -> None:
    (tmp_path / "icon.png").write_bytes(b"")

    output = build_output([_template()], "Buy milk", tmp_path)

    item = output["items"][0]
    assert item["title"] == "Todo"
    assert item["arg"] == "t"
    assert item["variables"] == {
        "capture_key": "t",
        "capture_description": "Todo",
        "capture_text": "Buy milk",
    }
    assert "Buy milk" in item["subtitle"]
    assert item["icon"]["path"].endswith("icon.png")


def test_build_output_reports_errors(tmp_path: Path) -> None:
    (tmp_path / "icon.png").write_bytes(b"")

    output = build_output([], "", tmp_path, "Emacs is not running")

    item = output["items"][0]
    assert item["valid"] is False
    assert "Emacs is not running" in item["subtitle"]


def test_empty_cache_does_not_mask_emacs_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = {
        "alfred_workflow_cache": str(tmp_path),
        "org_capture_cache_seconds": "60",
    }
    path = cache_path(env)
    save_templates(path, [])
    old = time.time() - 120
    os.utime(path, (old, old))
    monkeypatch.setattr(
        "org_mode_capture.emacs.find_emacsclient",
        lambda _configured: (_ for _ in ()).throw(EmacsError("no server")),
    )

    with pytest.raises(EmacsError, match="no server"):
        load_templates_with_cache(env, helper=tmp_path / "helper.el")


def test_filter_main_handles_emacs_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("alfred_workflow_directory", str(tmp_path))
    monkeypatch.setattr(
        "org_mode_capture.script_filter.load_templates_with_cache",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(EmacsError("no server")),
    )
    (tmp_path / "icon.png").write_bytes(b"")

    assert filter_main([]) == 0

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    item = payload["items"][0]
    assert item["title"] == "Could not read org-capture templates"
    assert "no server" in item["subtitle"]
    assert "Traceback" not in captured.err


def test_shorten_target_only_shortens_exact_home_prefix() -> None:
    home = str(Path.home())

    assert _shorten_target(f"{home}/org/gtd.org") == "~/org/gtd.org"
    assert _shorten_target(f"{home}2/org/gtd.org") == f"{home}2/org/gtd.org"


def test_filter_main_outputs_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("alfred_workflow_directory", str(tmp_path))
    monkeypatch.setattr(
        "org_mode_capture.script_filter.load_templates_with_cache",
        lambda *_args, **_kwargs: ([_template()], None),
    )
    (tmp_path / "icon.png").write_bytes(b"")

    assert filter_main(["Buy", "milk"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["items"][0]["variables"]["capture_text"] == "Buy milk"


def test_run_capture_invokes_emacsclient(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executable = tmp_path / "emacsclient"
    args_file = tmp_path / "args.txt"
    executable.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$FAKE_EMACSCLIENT_ARGS"\n',
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setenv("FAKE_EMACSCLIENT_ARGS", str(args_file))
    monkeypatch.setenv("alfred_workflow_directory", str(Path(__file__).parents[1] / "src"))
    monkeypatch.setenv("capture_description", "Todo")

    message = run_capture(
        "t",
        "Buy milk",
        body="2 liters",
        env={
            "alfred_workflow_directory": str(Path(__file__).parents[1] / "src"),
            "emacsclient_path": str(executable),
            "capture_description": "Todo",
        },
    )

    invoked = args_file.read_text(encoding="utf-8")
    assert "--no-wait" in invoked
    assert "--eval" in invoked
    assert base64.b64encode(b"Buy milk").decode() in invoked
    assert base64.b64encode(b"2 liters").decode() in invoked
    assert message == "Sent Todo to Emacs."


def test_run_capture_reports_emacsclient_failure(tmp_path: Path) -> None:
    executable = tmp_path / "emacsclient"
    executable.write_text(
        "#!/bin/sh\necho 'no server' >&2\nexit 1\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)

    with pytest.raises(EmacsError, match="no server"):
        run_capture(
            "t",
            "",
            env={
                "alfred_workflow_directory": str(Path(__file__).parents[1] / "src"),
                "emacsclient_path": str(executable),
            },
        )


def test_emacs_capture_requires_a_key() -> None:
    assert emacs_capture.main([]) == 64


def test_emacs_capture_reports_errors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        emacs_capture,
        "run_capture",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(EmacsError("boom")),
    )
    monkeypatch.setattr(emacs_capture, "_notify_error", lambda: None)

    assert emacs_capture.main(["t"]) == 1
    assert "boom" in capsys.readouterr().err
