#!/bin/bash
# Run checks and build the distributable Alfred workflow.
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir"

staging_dir="$repo_dir/.build/org-mode-capture"
output="$repo_dir/org-mode-capture.alfredworkflow"

uv sync --frozen
uv run --frozen ruff format --check .
uv run --frozen ruff check .
uv run --frozen pytest
uv run --frozen python scripts/check_versions.py
uv lock --check
plutil -lint src/info.plist

rm -rf -- "$staging_dir"
mkdir -p -- "$staging_dir/org_mode_capture" "$staging_dir/scripts" "$staging_dir/emacs"

cp src/info.plist "$staging_dir/info.plist"
cp pyproject.toml uv.lock README.org LICENSE "$staging_dir/"
cp -R src/org_mode_capture/. "$staging_dir/org_mode_capture/"
cp -R src/scripts/. "$staging_dir/scripts/"
cp -R src/emacs/. "$staging_dir/emacs/"

# Alfred displays <object-uid>.png next to the workflow icon.
cp src/icons/icon.png "$staging_dir/icon.png"
cp src/icons/icon-a.png "$staging_dir/icon-a.png"
cp src/icons/icon-b.png "$staging_dir/icon-b.png"
cp src/icons/icon-a.png "$staging_dir/CE89D9D3-5DCC-4C5A-B4CC-F2AA48E8B2E9.png"
cp src/icons/icon-b.png "$staging_dir/D2503E7B-4999-4C88-A9B8-608E89260D03.png"
cp src/icons/icon-b.png "$staging_dir/193C870C-CF4F-48D0-914D-E5C211044E7F.png"
cp src/icons/icon-b.png "$staging_dir/9DF12514-97BE-495F-80C0-6874A29C7158.png"

chmod +x "$staging_dir"/scripts/*.sh
find "$staging_dir" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$staging_dir" -name '*.pyc' -delete
find "$staging_dir" -name '.DS_Store' -delete

rm -f -- "$output"
(
  cd -- "$staging_dir"
  zip -rX -q "$output" .
)

if unzip -l "$output" | grep -q '__pycache__'; then
  echo "Refusing to build a workflow containing __pycache__." >&2
  exit 1
fi

echo "Built $output"
ls -lh "$output"
