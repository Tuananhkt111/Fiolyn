# 0028 — The guards read Codex's `apply_patch`

**Date:** 2026-12-02 · **Status:** Accepted

## Context

Since [0027](0027-codex-reads-the-claude-setup.md), Codex runs `.claude/hooks/fiolyn_hooks.py`
through `.codex/hooks.json`, but only the turn-end docs-lint acted there. Codex edits every file
through one tool, `apply_patch`, and the script read only Claude Code's `Edit`, `Write`,
`MultiEdit` and `NotebookEdit`. So under Codex nothing stopped a hand edit of
`docs/reference/openapi.json` or reported a `decimal` money field; `AGENTS.md` left both to the
agent.

Codex's hook input for `apply_patch` has `tool_name: "apply_patch"` and the patch as a string in
`tool_input.command`, as its hooks documentation says. The patch names each file in a
`*** Add File:`, `*** Update File:` or `*** Delete File:` line, a rename in `*** Move to:`, and the
new text in `+` lines. Codex answers a PreToolUse `permissionDecision: "deny"` and a PostToolUse
exit 2 the same way Claude Code does.

## Decision

The script reads `apply_patch` in PreToolUse and PostToolUse and runs the existing rules on it:

- **`openapi.json` deny** reads only the paths: a patch that adds, updates, deletes or moves
  `docs/reference/openapi.json`, as source or destination, is denied whole, even when its other
  files are allowed. Paths resolve against the event's `cwd`, as for `Edit`.
- **`decimal` report** reads the `+` lines of each `.cs` file, under its new path when moved. These
  are the text the edit brings in, which is what the check reads for `Edit` and `Write`
  ([0015](0015-claude-code-guards.md)): a `decimal` already in the file is not reported again. A run
  of consecutive `+` lines is matched as one text, so a type and the name after it on the next line
  still match, but not across a context line.
- The patch is also accepted as a bare string, in `input` or `patch`, or as an
  `["apply_patch", "<patch>"]` argv. A shape it doesn't know, or a malformed patch, reads as no
  files: the call goes through, and the script still fails open on its own errors.
- `.codex/hooks.json` names `apply_patch` in its edit matchers. Codex documents `Edit` and `Write`
  as matcher aliases for it, so the old matchers already fired; naming it doesn't depend on the
  alias.

## Consequences

- Under Codex every guard acts except the push-account check, whose `ask` Codex doesn't support.
  `AGENTS.md` keeps that one as a step done by hand.
- The new matcher in `.codex/hooks.json` makes Codex ask the owner to review the hooks again.
- A Codex edit made through the shell (`python`, `sed`, a redirect) is not an `apply_patch` call
  and is not checked, the same as a shell edit under Claude Code.
- The checks follow Codex's patch format. If Codex changes where the patch lives or how it names
  files, the guards stop acting without an error; the hook tests pin the format this was built on.
