# 0030 — The guards cover the shell, and their tests gate a push

**Date:** 2026-12-07 · **Status:** Accepted

## Context

The Claude Code guards ([0015](0015-claude-code-guards.md)) left three gaps.

- **`openapi.json` through the shell.** The deny read only the edit tools and `apply_patch`
  ([0028](0028-the-guards-read-codex-apply-patch.md)). A Bash `echo {} > docs/reference/openapi.json`
  or a PowerShell `Set-Content` on it went through. 0015 accepted this on purpose, so that the curl
  regeneration in `docs/README.md` kept working.
- **Hook bypass.** "Never bypass the pre-commit with `--no-verify`" was text in the hook's own output
  and in the `commit` skill. Nothing stopped `git commit --no-verify`, `-n`, or
  `git -c core.hooksPath=…`.
- **Nobody ran the guard tests.** `.claude/hooks/test_fiolyn_hooks.py` covered every rule, but CI ran
  only the .NET suite and docs-lint, and no git hook ran it. A broken guard would have shown no
  signal. It also failed on a clone owned by another account: its scratch `git clone` met git's
  "dubious ownership" check before any case ran.

## Decision

- **Shell writes onto `openapi.json` are denied:** a redirection, `Set-Content`, `Add-Content`,
  `Out-File`, `Tee-Object`, `New-Item`, `tee`, `sed -i` / `perl -i`, a copy or move onto the file or
  into its folder, a move or delete of it, and `curl -o` / `wget -O` / `-OutFile`. Paths resolve
  against the event's cwd and the command's own `cd` / `Set-Location`. A read passes, and so does a
  heredoc body or here-string, which is data.
- **The regeneration still passes:** a statement that fetches the running app's
  `/swagger/…/swagger.json` (curl, wget, `Invoke-WebRequest`, `Invoke-RestMethod`) may write the file,
  piped through `jq` or `ConvertTo-Json` too. This supersedes 0015's last consequence ("only the edit
  tools are denied").
- **A hook bypass is denied:** `git commit --no-verify` or `-n` (alone or in a cluster like `-an`),
  `git push --no-verify`, and `git -c core.hooksPath=…` on a commit or push. Quoted text and heredoc
  bodies are blanked first, so a commit message that mentions `-n` passes.
- **The guard tests run where they can't be skipped:** CI's `verify` job, after docs-lint, and a new
  `scripts/hooks/pre-push`. Both run `.claude/hooks/test_fiolyn_hooks.py` and every
  `scripts/test_*.py`. The test file clones with `-c safe.directory=*`, so it runs on any checkout.

## Consequences

- A push waits for the guard tests, about a minute on the owner's machine. The .NET suite stays in CI
  only ([0014](0014-versioned-git-hooks.md)).
- The pre-push hook needs Python 3.12 or later on `PATH`; without it every push is refused.
  `setup.sh` warns.
- The shell check reads the command text. A path held in a variable, a glob, or a script that writes
  the file (Python, a `.ps1`) is not seen; `/fiolyn-run` regenerates the file that way on purpose.
- A statement that fetches swagger.json may write `openapi.json` with anything piped in between. That
  is the price of keeping the documented curl working.
- Bypassing a hook now takes the owner, by hand, outside Claude Code and Codex.
