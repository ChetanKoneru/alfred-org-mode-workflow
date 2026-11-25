"""Send the selected org-capture template and Alfred text to Emacs."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from collections.abc import Sequence

from .emacs import EmacsError, run_capture


def _notify_error() -> None:
    """Show a short notification; details are printed to stderr."""
    with contextlib.suppress(OSError):
        subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                'display notification "Could not send the capture to Emacs. '
                'Check the Alfred debugger." with title "org-mode-capture"',
            ],
            check=False,
            capture_output=True,
        )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the capture action and print a notification message."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("No org-capture template selected.", file=sys.stderr)
        return 64

    key = args[0]
    env = os.environ
    text = env.get("capture_text", "")
    if not text:
        text = " ".join(args[1:])

    try:
        message = run_capture(key, text, env=env)
    except (EmacsError, OSError) as exc:
        print(f"org-mode-capture: {exc}", file=sys.stderr)
        _notify_error()
        return 1

    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
