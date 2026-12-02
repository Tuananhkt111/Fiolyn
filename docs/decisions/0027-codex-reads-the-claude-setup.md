# 0027 — Codex reads the Claude Code setup; nothing is copied for it

**Date:** 2026-12-02 · **Status:** Accepted · Superseded in part by [0028](0028-the-guards-read-codex-apply-patch.md)

## Context

A port for Codex sat untracked beside the Claude Code setup: an `AGENTS.md` made by copying
`.claude/CLAUDE.md`, the skills copied into `.agents/skills`, and the hook script and its tests
copied into `.codex/hooks`. Within weeks the copies had drifted. `AGENTS.md` and the skill copies
named a `.Codex/` folder that doesn't exist (the skills are in `.agents/`, the hooks in `.codex/`),
`.codex/hooks.json` named the script by an absolute path on one machine, and the copied hook test
built its clone from the `.claude` script, so it could never fail when the Codex copy rotted.
docs-lint read none of these files.

Codex doesn't read `.claude/`: it takes instructions from `AGENTS.md`, skills from `.agents/skills`
(following a symlink or junction) and hooks from `.codex/hooks.json`. It sets no project-directory
variable for a hook command, and runs it in the session's working directory, through PowerShell or
a POSIX shell, or `cmd` when it has no shell of its own.

## Decision

`.claude/` stays the only source. Codex gets pointers, not copies:

- `AGENTS.md` sends the reader to `.claude/CLAUDE.md` and lists only what differs under Codex.
- `.codex/hooks.json` runs `.claude/hooks/fiolyn_hooks.py` itself. Its command is a `python -c`
  line that walks up from the working directory to the first folder holding that script, so it
  works from a subfolder or a worktree, in any of the three shells, and without git. When no
  folder holds it, the command exits 0: a hook that can't start lets the call through
  ([0015](0015-claude-code-guards.md)). The obvious `$(git rev-parse --show-toplevel)` was
  rejected: `cmd` can't expand it, and when git refuses the checkout, Python's "can't open file"
  exit code is 2, which Codex reads as a deny on every tool call.
- `.agents/skills` is a link to `.claude/skills`, made once per clone and git-ignored, like the
  `.claude/worktrees/` Claude Code makes.
- The Codex copy of the `test-reviewer` agent is dropped. A Codex session spawns an agent with
  `.claude/agents/test-reviewer.md` as its instructions.
- docs-lint checks that every repo path named in `AGENTS.md`, `.claude/CLAUDE.md` and both hook
  configs is in git with that exact case, or git-ignored on purpose. The hook's turn-end check
  runs docs-lint when one of those files changes.

## Consequences

- Only one hook test suite remains, and it tests the file both tools run.
- Under Codex only the turn-end docs-lint acts. Codex reports edits as `apply_patch`, which the
  script doesn't read, so the `openapi.json` deny and the `decimal` report never fire; and Codex
  doesn't support the `ask` decision the push check returns. `AGENTS.md` turns those into steps
  done by hand. Reading `apply_patch` would be a change to the script, not to the port.
- Codex runs project hooks only in a trusted project, after the owner reviews them, and again
  after each change to `.codex/hooks.json`.
- A clone has no Codex skills until the link is made; without it, Codex reads the skill files as
  instructions.
