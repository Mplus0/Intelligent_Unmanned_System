#!/usr/bin/env bash
# One-time setup: point git at the tracked hooks in .githooks/
#
# Run once after cloning:
#   bash scripts/install_hooks.sh
#
# Re-runnable; also removes the now-redundant .git/hooks/pre-commit if present.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

if [ ! -d .githooks ]; then
  echo "error: .githooks/ not found at repo root" >&2
  exit 1
fi

git config core.hooksPath .githooks
chmod +x .githooks/pre-commit

# Clear any stray local pre-commit hook from .git/hooks so it can't shadow ours.
if [ -f .git/hooks/pre-commit ] && ! grep -q "githooks" .git/hooks/pre-commit 2>/dev/null; then
  rm -f .git/hooks/pre-commit
  echo "removed stale .git/hooks/pre-commit"
fi

echo "git hooks installed: core.hooksPath = $(git config --get core.hooksPath)"
echo "pre-commit hook will keep AGENTS.md and CLAUDE.md synced to CODEBUDDY.md."
