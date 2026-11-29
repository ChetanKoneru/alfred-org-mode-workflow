"""Send the selected org-agenda command to Emacs."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from collections.abc import Sequence

from .agenda import run_agenda
from .emacs import EmacsError


def _notify_error() -> None:
    """Show a short notification; details are printed to stderr."""
    with contextlib.suppress(OSError):
        subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                'display notification "Could not send the agenda to Emacs. '
                'Check the Alfred debugger." with title "org-mode-capture"',
            ],
            check=False,
            capture_output=True,
        )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the selected command, defaulting to the org-agenda dispatcher."""
    args = list(sys.argv[1:] if argv is None else argv)
    key = args[0] if args else ""
    try:
        message = run_agenda(key, env=os.environ)
    except (EmacsError, OSError) as exc:
        print(f"org-mode-capture: {exc}", file=sys.stderr)
        _notify_error()
        return 1
    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
