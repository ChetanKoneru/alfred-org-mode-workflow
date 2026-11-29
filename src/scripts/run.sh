#!/bin/bash
# Alfred entry point for org-mode-capture.
#
# Alfred starts scripts with a minimal PATH, so uv is located explicitly and
# the Python environment is kept outside the (replaceable) workflow bundle.
set -euo pipefail

if [[ $# -gt 0 ]]; then
  mode="$1"
  shift
else
  mode=""
fi

case "$mode" in
  todo|note|inspiration|filter|emacs-capture|agenda-filter|emacs-agenda) ;;
  *)
    echo "usage: $0 {todo|note|inspiration|filter|emacs-capture|agenda-filter|emacs-agenda} [text]" >&2
    exit 64
    ;;
esac

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
workflow_dir="$(cd -- "$script_dir/.." && pwd)"

# In this repository the workflow assets live in src/, while pyproject.toml is
# at the repository root. In an installed workflow both are the same folder.
if [[ -f "$workflow_dir/pyproject.toml" ]]; then
  project_dir="$workflow_dir"
else
  project_dir="$(cd -- "$workflow_dir/.." && pwd)"
fi

export PATH="$HOME/.local/share/mise/shims:$HOME/.asdf/shims:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin${PATH:+:$PATH}"

uv_bin=""
if command -v uv >/dev/null 2>&1; then
  uv_bin="$(command -v uv)"
else
  for candidate in \
    "$HOME/.local/share/mise/shims/uv" \
    "$HOME/.asdf/shims/uv" \
    "$HOME/.cargo/bin/uv" \
    "$HOME/.local/bin/uv" \
    /opt/homebrew/bin/uv \
    /usr/local/bin/uv; do
    if [[ -x "$candidate" ]]; then
      uv_bin="$candidate"
      break
    fi
  done
fi

if [[ -z "$uv_bin" ]]; then
  echo "org-mode-capture requires uv. Install it with: brew install uv" >&2
  osascript -e 'display notification "Install uv with: brew install uv" with title "org-mode-capture"' >/dev/null 2>&1 || true
  exit 127
fi

python_version="${python_version:-3.15}"

if [[ -n "${alfred_workflow_cache:-}" ]]; then
  environment_dir="$alfred_workflow_cache/venv"
else
  environment_dir="$HOME/.cache/org-mode-capture/venv"
fi
export UV_PROJECT_ENVIRONMENT="$environment_dir"
mkdir -p -- "$(dirname -- "$environment_dir")"

# Make the bundled package importable regardless of the working directory.
export PYTHONPATH="$workflow_dir${PYTHONPATH:+:$PYTHONPATH}"

run_module() {
  exec "$uv_bin" run --frozen --no-dev --quiet --python "$python_version" \
    python -m "$@"
}

cd -- "$project_dir"
case "$mode" in
  todo|note|inspiration)
    run_module org_mode_capture "$mode" "$@"
    ;;
  filter)
    run_module org_mode_capture.script_filter "$@"
    ;;
  agenda-filter)
    run_module org_mode_capture.agenda_filter "$@"
    ;;
  emacs-agenda)
    run_module org_mode_capture.emacs_agenda "$@"
    ;;
  emacs-capture)
    run_module org_mode_capture.emacs_capture "$@"
    ;;
esac
