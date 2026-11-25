"""Allow running the workflow with ``python -m org_mode_capture``."""

from __future__ import annotations

from .cli import main

raise SystemExit(main())
