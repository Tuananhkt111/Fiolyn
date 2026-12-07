# 0031 — The pre-commit scans staged files for secrets

**Date:** 2026-12-07 · **Status:** Accepted

## Context

The repository is public. The app needs a Notion API key, a JWT signing key and a Neon connection
string; registering the webhook needs the Telegram bot token, and the deploy a Northflank API token.
They live in `Fiolyn/appsettings.Development.json` (gitignored), Northflank's environment and
GitHub's secrets ([configuration guide](../guides/configuration.md)), but nothing checked that a
commit didn't carry one: a pasted test value, a connection string in a doc, a token in a script.

## Decision

`scripts/secret-scan.sh` is check 4 of the pre-commit ([0014](0014-versioned-git-hooks.md)). It
reads each staged file as staged (`git show :<path>`), skips binaries, and refuses the commit on a
private key block, a GitHub token, a Telegram bot token, a Google API key, a Notion token, a JWT, a
`Bearer` literal, or a connection string or URI with a password. It prints the file, the line and the
kind of secret, never the value.

A placeholder passes: `<...>`, `$VAR`, `${{ secrets.X }}`, and a password that is a placeholder word
such as `password` or `changeme`. A line holding `secret-scan: allow` is skipped, for a fixture that
has to look like a key. The script is bash with extended regular expressions, like the rest of the
hook, so a commit needs nothing beyond git. `scripts/test_secret_scan.py` covers every pattern and
the placeholders, and runs with the guard tests ([0030](0030-guards-cover-the-shell-and-their-tests-gate-a-push.md)).

A scanner such as gitleaks was not adopted: it is one more binary to install per clone, and the
secrets this app can leak are a known, short list.

## Consequences

- A pattern list misses a secret of a kind it doesn't know (a Northflank token has no fixed shape).
  It catches the common slips, not a determined leak; GitHub's push protection stays the backstop.
- `bash scripts/secret-scan.sh --all` sweeps every tracked file, for a one-off check after a pattern
  is added.
- It reads only the staged content, so an unstaged change can't hide a staged secret, unlike
  docs-lint and the build.
- An allow comment is visible in review, which is the point: a real key with one is still a leak.
