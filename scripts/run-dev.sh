#!/bin/bash
# Run the capture command from the repository with the uv environment.
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$repo_dir/src${PYTHONPATH:+:$PYTHONPATH}"

exec uv run --project "$repo_dir" python -m org_mode_capture "$@"
