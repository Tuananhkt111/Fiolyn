#!/usr/bin/env bash
# codex-run.sh — hands one bounded step to the Codex CLI as a worker, and keeps the record of the run.
#
# Runs `codex exec` non-interactively in the repo root, with the brief file as the prompt, and saves the run
# under .codex-runs/<stamp>[-label]/ (git-ignored):
#   brief.md      the prompt given
#   events.jsonl  Codex's event stream (--json, stdout)
#   stderr.log    what Codex printed besides the events
#   report.md     Codex's final message (-o)
#   run.txt       the command, model, effort, sandbox, start/end, HEAD before and after, exit code
# The coordinator reads report.md and the diff, not Codex's word: see docs/guides/claude-and-codex.md and
# ADR 0032. Effort is mandatory. The sandbox is read-only or workspace-write: never full access, and in neither
# can Codex commit or push, so a worker returns drafts.
#
# Usage: bash scripts/codex-run.sh --brief <file> --effort <low|medium|high|xhigh>
#                                  [--model <m>] [--sandbox read-only|workspace-write] [--label <step>] [--dry-run]
#   --sandbox  default workspace-write; read-only for a review or an investigation
#   --label    letters, digits, '.', '_' and '-'; appended to the run folder's name
#   --dry-run  print the command and the run folder; write nothing, start nothing
# Codex is `codex` on PATH, or the binary $CODEX names. The model defaults to Codex's own config (recorded as the
# `model =` line of $CODEX_HOME/config.toml, else ~/.codex/config.toml).
# Exit: Codex's exit code; 2 a bad argument; 127 no Codex found.
# Tests: python -I -X utf8 scripts/test_codex_run.py

set -uo pipefail

usage() {
  sed -n 's/^# \{0,1\}//; /^Usage:/,/^Tests:/p' "$0" >&2
  exit "${1:-2}"
}

fail() { printf 'codex-run: %s\n' "$1" >&2 ; exit 2 ; }

brief="" ; effort="" ; model="" ; sandbox="workspace-write" ; label="" ; dry=0
while [ $# -gt 0 ] ; do
  case "$1" in
    --brief) [ $# -ge 2 ] || usage ; brief="$2" ; shift 2 ;;
    --effort) [ $# -ge 2 ] || usage ; effort="$2" ; shift 2 ;;
    --model) [ $# -ge 2 ] || usage ; model="$2" ; shift 2 ;;
    --sandbox) [ $# -ge 2 ] || usage ; sandbox="$2" ; shift 2 ;;
    --label) [ $# -ge 2 ] || usage ; label="$2" ; shift 2 ;;
    --dry-run) dry=1 ; shift ;;
    -h|--help) usage 0 ;;
    *) fail "unknown argument: $1 (see --help)" ;;
  esac
done

[ -n "$brief" ] || fail "--brief <file> is required"
[ -f "$brief" ] || fail "brief not found: $brief"
case "$effort" in
  low|medium|high|xhigh) ;;
  '') fail "--effort <low|medium|high|xhigh> is required: every run sets its effort" ;;
  *) fail "bad --effort '$effort': low, medium, high or xhigh" ;;
esac
case "$sandbox" in
  read-only|workspace-write) ;;
  *) fail "bad --sandbox '$sandbox': read-only or workspace-write (never full access)" ;;
esac
case "$label" in
  *[!A-Za-z0-9._-]*|.*) fail "bad --label '$label': letters, digits, '.', '_' and '-', not starting with '.'" ;;
esac

# The brief may be relative to the caller's directory: resolve it before moving to the repo root.
brief="$( cd "$( dirname "$brief" )" && pwd )/$( basename "$brief" )" || fail "cannot read the brief"
cd "$( dirname "$0" )/.." || fail "cannot find the repo root"
root="$( pwd )"

codex="${CODEX:-codex}"

if [ -n "$model" ] ; then
  model_label="$model"
else
  model_label="config default"
  config="${CODEX_HOME:-$HOME/.codex}/config.toml"
  if [ -f "$config" ] ; then
    # Only a top-level `model =` line: one under a [profile] table is not the default.
    model_re="^[[:space:]]*model[[:space:]]*=[[:space:]]*[\"']([^\"']+)[\"']"
    while IFS= read -r line || [ -n "$line" ] ; do
      line="${line%$'\r'}"
      [[ "$line" =~ ^[[:space:]]*\[ ]] && break
      if [[ "$line" =~ $model_re ]] ; then model_label="${BASH_REMATCH[1]} (config default)" ; break ; fi
    done < "$config"
  fi
fi

stamp="$( date +%Y%m%d-%H%M%S )${label:+-$label}"
out=".codex-runs/$stamp"
i=1
while [ -e "$out" ] ; do i=$(( i + 1 )) ; out=".codex-runs/$stamp-$i" ; done

args=( exec -C . -s "$sandbox" -c "model_reasoning_effort=\"$effort\"" )
[ -n "$model" ] && args+=( -m "$model" )
args+=( --json -o "$out/report.md" - )

if [ "$dry" -eq 1 ] ; then
  printf 'codex-run: dry run, nothing started or written\n'
  printf 'root:    %s\n' "$root"
  printf 'command: %s' "$codex" ; printf ' %q' "${args[@]}" ; printf ' < %s/brief.md\n' "$out"
  printf 'model:   %s\neffort:  %s\nsandbox: %s\nrun dir: %s\n' "$model_label" "$effort" "$sandbox" "$out"
  exit 0
fi

command -v "$codex" > /dev/null 2>&1 \
  || { printf 'codex-run: Codex not found: put `codex` on PATH or set CODEX to its binary\n' >&2 ; exit 127 ; }

mkdir -p "$out" || fail "cannot create $out"
cp "$brief" "$out/brief.md" || fail "cannot copy the brief into $out"

head_now() { git rev-parse --short HEAD 2> /dev/null || printf 'none' ; }
{
  printf 'root: %s\n' "$root"
  printf 'command:' ; printf ' %q' "$codex" "${args[@]}" ; printf ' < %s/brief.md\n' "$out"
  printf 'model: %s\neffort: %s\nsandbox: %s\n' "$model_label" "$effort" "$sandbox"
  printf 'head before: %s\nstart: %s\n' "$( head_now )" "$( date '+%Y-%m-%dT%H:%M:%S%z' )"
} > "$out/run.txt"

printf 'codex-run: started %s (effort %s, sandbox %s, model %s)\n' "$out" "$effort" "$sandbox" "$model_label"
"$codex" "${args[@]}" < "$out/brief.md" > "$out/events.jsonl" 2> "$out/stderr.log"
code=$?

printf 'end: %s\nhead after: %s\nexit: %s\n' "$( date '+%Y-%m-%dT%H:%M:%S%z' )" "$( head_now )" "$code" \
  >> "$out/run.txt"
[ -f "$out/report.md" ] || printf 'codex-run: Codex wrote no final message\n' > "$out/report.md"
printf 'codex-run: done exit=%s out=%s\n' "$code" "$out"
exit "$code"
