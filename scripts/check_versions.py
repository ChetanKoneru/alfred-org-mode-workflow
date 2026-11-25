#!/usr/bin/env python3
"""Verify that the project, workflow, and package versions stay in sync."""

from __future__ import annotations

import plistlib
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from org_mode_capture import __version__  # noqa: E402


def main() -> int:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    with (ROOT / "src" / "info.plist").open("rb") as handle:
        workflow = plistlib.load(handle)

    versions = {
        "pyproject.toml": project["project"]["version"],
        "src/info.plist": workflow["version"],
        "org_mode_capture.__version__": __version__,
    }
    if len(set(versions.values())) != 1:
        for source, version in versions.items():
            print(f"{source}: {version}", file=sys.stderr)
        return 1

    print(f"Version {__version__} is consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
