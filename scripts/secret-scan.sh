#!/usr/bin/env bash
# secret-scan.sh — refuses a commit that stages a key, token or password. Run by scripts/hooks/pre-commit.
#
# Reads each staged file as staged (`git show :<path>`, not the working tree), so an unstaged fix can't hide
# a staged secret. Binary files are skipped. Patterns:
#   private key          -----BEGIN … PRIVATE KEY-----
#   GitHub token         ghp_ / gho_ / ghu_ / ghs_ / ghr_ …, github_pat_ …
#   Telegram bot token   <bot id>:<35 characters>
#   Google API key       AIza…
#   Notion token         secret_… / ntn_…
#   JWT                  eyJ….eyJ….
#   Bearer literal       Bearer <20+ token characters>  (a ${{ secrets.X }}, $VAR or <PLACEHOLDER> passes)
#   connection password  Password=<value> or Pwd=<value>, or scheme://user:<password>@host  (a placeholder word
#                        such as `password`, `changeme` or `***` passes, as does <...>, $VAR, %VAR%, {...})
# A line holding `secret-scan: allow` is skipped: for a test fixture that must look like a key. Prefer a
# value that doesn't match at all (`Bearer test`, `Password=<password>`).
#
# Prints `<path>:<line>: <pattern>` per finding, never the matched text.
# Usage: bash scripts/secret-scan.sh [--all]   (--all: every tracked file, as staged; for a one-off sweep)
# Exit: 0 clean, 1 a finding, 2 git failed.
# Tests: python -I -X utf8 scripts/test_secret_scan.py

set -uo pipefail
cd "$( git rev-parse --show-toplevel )" || exit 2

# "name<TAB>extended regex". ERE has no \b: the edges are spelled out.
PATTERNS="$( cat << 'EOF'
private key	-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY( BLOCK)?-----
GitHub token	(^|[^A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{36,}
GitHub token	(^|[^A-Za-z0-9_])github_pat_[A-Za-z0-9_]{50,}
Telegram bot token	(^|[^0-9A-Za-z])[0-9]{8,10}:[A-Za-z0-9_-]{35}([^A-Za-z0-9_-]|$)
Google API key	(^|[^A-Za-z0-9_])AIza[0-9A-Za-z_-]{35}
Notion token	(^|[^A-Za-z0-9_])(secret_[A-Za-z0-9]{43}|ntn_[A-Za-z0-9]{40,})
JWT	(^|[^A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.
Bearer literal	[Bb]earer[[:space:]]+[A-Za-z0-9._~+/-]{20,}
connection password	(^|[^A-Za-z])([Pp][Aa][Ss][Ss][Ww][Oo][Rr][Dd]|[Pp][Ww][Dd])[[:space:]]*=[[:space:]]*[^[:space:];"'<>$%{}][^;"'[:space:]]{3,}
connection password	[a-z]+://[^:/@[:space:]"']+:[^@/[:space:]"'<>$%{}][^@/[:space:]"']*@
EOF
)"
# A connection password that is a placeholder word: docs/guides/configuration.md shows the URI shape with
# the word "password" in the password's place.
PLACEHOLDER='(://[^:/@[:space:]]+:|([Pp][Aa][Ss][Ss][Ww][Oo][Rr][Dd]|[Pp][Ww][Dd])[[:space:]]*=[[:space:]]*)(password|pass|pwd|secret|changeme|example|x+|\*+)([@;"'"'"'[:space:]]|$)'

# One "<text|binary> <path>" record per file to read, NUL-separated, from one git call. Git's own text
# detection decides binary: numstat `-` for a staged file, `i/-text` in the index for --all.
files() {
  local info added deleted path
  if [ "${1:-}" = --all ] ; then
    git ls-files --eol -z | while IFS=$'\t' read -r -d '' info path ; do
      case "$info" in i/-text*) printf 'binary %s\0' "$path" ;; *) printf 'text %s\0' "$path" ;; esac
    done
  else
    git diff --cached --numstat --no-renames --diff-filter=ACMR -z \
      | while IFS=$'\t' read -r -d '' added deleted path ; do
          if [ "$added" = - ] ; then printf 'binary %s\0' "$path" ; else printf 'text %s\0' "$path" ; fi
        done
  fi
}

any=()
while IFS=$'\t' read -r _ re ; do [ -n "$re" ] && any+=( -e "$re" ) ; done <<< "$PATTERNS"

TMP="$( mktemp )"
trap 'rm -f "$TMP"' EXIT

found=0
while IFS= read -r -d '' record ; do
  kind="${record%% *}" ; path="${record#* }"
  [ "$kind" = text ] && [ -n "$path" ] || continue
  git show ":$path" > "$TMP" 2> /dev/null || continue
  grep -qE "${any[@]}" "$TMP" || continue   # one pass over the file; the per-pattern pass only on a hit
  while IFS=$'\t' read -r name re ; do
    [ -n "$re" ] || continue
    while IFS= read -r line ; do
      [ -n "$line" ] || continue
      printf 'secret-scan: %s:%s: %s\n' "$path" "$line" "$name" >&2
      found=1
    done < <( grep -nE -- "$re" "$TMP" | grep -v 'secret-scan: allow' \
                | { if [ "$name" = 'connection password' ] ; then grep -vE -- "$PLACEHOLDER" ; else cat ; fi ; } \
                | cut -d: -f1 )
  done <<< "$PATTERNS"
done < <( files "${1:-}" )

if [ "$found" -ne 0 ] ; then
  printf 'secret-scan: a key, token or password is staged. Move it to appsettings.Development.json (gitignored) or an env var; unstage it with git restore --staged <path>.\n' >&2
  exit 1
fi
exit 0
