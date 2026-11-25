from __future__ import annotations

import plistlib
import tomllib
from pathlib import Path

from org_mode_capture import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_versions_are_in_sync() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    with (ROOT / "src" / "info.plist").open("rb") as handle:
        workflow = plistlib.load(handle)

    assert project["project"]["version"] == __version__
    assert workflow["version"] == __version__
