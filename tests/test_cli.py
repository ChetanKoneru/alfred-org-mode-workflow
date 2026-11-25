from __future__ import annotations

from pathlib import Path

import pytest

from org_mode_capture.cli import main
from org_mode_capture.emacs import EmacsError


def test_todo_capture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inbox = tmp_path / "todos.org"
    monkeypatch.setenv("todos_inbox", str(inbox))
    monkeypatch.setenv("todos_heading_level", "1")

    assert main(["todo", "#b", "Buy", "milk"]) == 0

    content = inbox.read_text(encoding="utf-8")
    assert content.startswith("* TODO [#B] Buy milk")


def test_note_capture_does_not_add_todo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inbox = tmp_path / "notes.org"
    monkeypatch.setenv("notes_inbox", str(inbox))
    monkeypatch.setenv("notes_heading_level", "2")

    assert main(["note", "A", "note"]) == 0

    content = inbox.read_text(encoding="utf-8")
    assert content.startswith("** A note")
    assert "TODO" not in content


def test_inspiration_capture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inbox = tmp_path / "inspirations.org"
    monkeypatch.setenv("inspirations_inbox", str(inbox))

    assert main(["inspiration", "A", "reference"]) == 0

    content = inbox.read_text(encoding="utf-8")
    assert content.startswith("* A reference")
    assert "TODO" not in content


def test_text_starting_with_a_dash_is_treated_as_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inbox = tmp_path / "notes.org"
    monkeypatch.setenv("notes_inbox", str(inbox))

    assert main(["note", "-", "literal"]) == 0

    content = inbox.read_text(encoding="utf-8")
    assert content.startswith("* - literal")


def test_missing_text_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["note"]) == 2
    assert "No text provided." in capsys.readouterr().err


@pytest.mark.parametrize(
    ("mode", "inbox_var", "template_key", "label"),
    [
        ("todo", "todos_inbox", "t", "Todo"),
        ("note", "notes_inbox", "n", "Note"),
        ("inspiration", "inspirations_inbox", "i", "Idea"),
    ],
)
def test_static_keyword_falls_back_to_org_capture_template(
    mode: str,
    inbox_var: str,
    template_key: str,
    label: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(inbox_var, raising=False)
    calls: dict[str, object] = {}

    def fake_run_capture(
        key: str,
        text: str,
        *,
        body: str = "",
        env: dict[str, str] | None = None,
        timeout: float = 10.0,
    ) -> str:
        calls.update(key=key, text=text, body=body, env=env)
        return f"Sent {label} to Emacs."

    monkeypatch.setattr("org_mode_capture.cli.run_capture", fake_run_capture)

    assert main([mode, "Buy", "milk"]) == 0
    assert calls["key"] == template_key
    assert calls["text"] == "Buy milk"
    assert calls["body"] == ""
    fallback_env = calls["env"]
    assert isinstance(fallback_env, dict)
    assert fallback_env["capture_description"] == label


def test_static_fallback_splits_delimiter_into_title_and_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("todos_inbox", raising=False)
    monkeypatch.setenv("delimiter", "::")
    calls: dict[str, object] = {}

    def fake_run_capture(
        key: str,
        text: str,
        *,
        body: str = "",
        env: dict[str, str] | None = None,
        timeout: float = 10.0,
    ) -> str:
        calls.update(key=key, text=text, body=body)
        return "Sent Todo to Emacs."

    monkeypatch.setattr("org_mode_capture.cli.run_capture", fake_run_capture)

    assert main(["todo", "Buy milk:: 2 liters"]) == 0
    assert calls["key"] == "t"
    assert calls["text"] == "Buy milk"
    assert calls["body"] == "2 liters"


def test_static_keyword_fallback_failure_is_reported(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("todos_inbox", raising=False)
    monkeypatch.setattr(
        "org_mode_capture.cli.run_capture",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(EmacsError("no server")),
    )

    assert main(["todo", "Buy milk"]) == 1

    error = capsys.readouterr().err
    assert "todos_inbox is not configured" in error
    assert "no server" in error
