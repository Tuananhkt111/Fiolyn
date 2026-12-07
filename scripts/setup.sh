#!/usr/bin/env bash
# setup.sh — run once per clone. Points git at the versioned hooks in scripts/hooks/: pre-commit (merged
# ADRs, docs-lint, strict build, secret scan) and pre-push (the guard tests; needs Python 3.12+).
#
# Usage: bash scripts/setup.sh

set -euo pipefail
cd "$( dirname "$0" )/.."

git config core.hooksPath scripts/hooks
chmod +x scripts/hooks/* 2> /dev/null || true

printf 'core.hooksPath = %s\n' "$( git config core.hooksPath )"
python -c 'import sys; sys.exit( sys.version_info < ( 3, 12 ) )' 2> /dev/null \
  || python3 -c 'import sys; sys.exit( sys.version_info < ( 3, 12 ) )' 2> /dev/null \
  || printf 'warning: no Python 3.12+ on PATH: the pre-push hook will refuse every push until there is one.\n' >&2
