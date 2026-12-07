# 0029 — Helper agents are typed, with their model and effort pinned

**Date:** 2026-12-07 · **Status:** Accepted

## Context

[0018](0018-pinned-skills-are-owner-typed.md) sends test writing during a change to a fresh agent with
`model: sonnet` that reads `test-gen` as instructions. Its last consequence: a fresh agent can't set its
own effort, so those tests ran at sonnet with the default effort, below the `high` that `test-gen`
pins when the owner types it. The `test-reviewer` agent pinned its model but no effort either.

An agent type does carry both. A file in `.claude/agents/` with `model` and `effort` in its frontmatter
runs every spawn of that type at those settings, whoever spawns it. The owner's other projects run
their reviewers and helpers this way.

The PR body is the other gap. `/pr-create` writes it from the diff and nothing checks it, and Fiolyn
has no code reviewer but the owner, who reads the body to learn what changed.

## Decision

- **`test-writer`** (`.claude/agents/test-writer.md`, sonnet, effort high) writes the tests for a
  logic change. It follows `test-gen` and gets only the requirement and the file paths, as
  [0017](0017-tests-written-and-reviewed-apart-from-the-code.md) requires. Phase 4 of
  `.claude/CLAUDE.md` and `test-gen` spawn it by type instead of a fresh `model: sonnet` agent.
- **`test-reviewer`** pins effort high next to its model.
- **`claims-reviewer`** (`.claude/agents/claims-reviewer.md`, sonnet, effort medium, read-only: Read,
  Grep, Glob, and Bash for read-only git) reads each sentence of the branch's commit messages and the
  PR body draft against the branch's own diff and returns those the diff doesn't bear out.
  `/pr-create` runs it before pushing, and the body is fixed before the PR opens.

This supersedes 0018's last consequence. The rest of 0018 stands: `test-gen` and `impact-analysis`
stay owner-typed.

## Consequences

- Tests written during a change run at the effort the owner chose for them, at the cost of a high
  effort run per logic change.
- A model or effort change for a helper is one frontmatter line, not an edit of every prompt that
  spawns it.
- Every PR costs one more agent run. The check finds claims the diff contradicts or doesn't hold; it
  can't judge whether the code is right, and a sentence about something outside the diff (a manual
  test, a CI result) comes back as unverifiable, resting on the author's word.
- Codex has no agent types: it spawns a fresh agent with the file's body and its own default model
  (`AGENTS.md`).
