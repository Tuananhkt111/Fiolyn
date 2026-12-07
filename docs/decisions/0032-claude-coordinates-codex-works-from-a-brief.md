# 0032 — Claude coordinates; Codex works a bounded step from a brief

**Date:** 2026-12-07 · **Status:** Accepted

## Context

Codex can already read this repo's setup: `AGENTS.md` points at `.claude/CLAUDE.md`, the skills are linked,
and the guards run through `.codex/hooks.json` ([0027](0027-codex-reads-the-claude-setup.md),
[0028](0028-the-guards-read-codex-apply-patch.md)). Nothing said how the two tools share one change: who
talks to the owner, who commits, who reviews whose code.

The owner's other project runs a change workflow in which Claude hands steps to the Codex CLI. Its first trial
wrote a feature's test scenarios in minutes, in the house style, with both builds and every unit test green.
It also showed the limits: the sandbox could not write the git folder, so the commit fell back to Claude; a
test pipe and the network restore were refused and worked around; a push that the server rejected still ended
with exit 0. What worked there was a brief per step (the files it owns, the evidence due, where to stop), the
effort set on every run, and each run's brief, events and report saved for the reviewer. Approvals stayed with
the owner's own words.

Fiolyn has one owner, one checkout, and no Revit or shared test data, so most of that workflow's machinery
(case trackers, stage cards, ticket reports) has nothing to do here.

## Decision

- **Claude coordinates by default.** Codex coordinates only on the owner's explicit takeover, until the owner
  hands it back. Picking Codex for one step transfers nothing.
- **A worker gets a brief** with its goal, the rules to read, the files it owns, the owner's decisions, the
  evidence due and the stop point; it returns drafts and questions, never a commit or a push.
- **`scripts/codex-run.sh`** runs one step: `codex exec` in the repo root with the brief as the prompt, a
  mandatory effort, a `read-only` or `workspace-write` sandbox and no full-access option, and the brief,
  events, final message and a `run.txt` (command, model, effort, sandbox, times, `HEAD` before and after,
  exit) kept under the git-ignored `.codex-runs/`. Its exit code is Codex's. It is bash with `codex` on PATH
  (or `$CODEX`), since the repo is public and names no machine's paths; `scripts/test_codex_run.py` tests it
  with a fake `codex` and runs with the guard tests ([0030](0030-guards-cover-the-shell-and-their-tests-gate-a-push.md)).
- **Review runs both ways.** Claude reviews every Codex patch. Codex reviews a Claude patch when a named risk
  merits it. `test-writer`, `test-reviewer` and `claims-reviewer` apply whichever tool wrote the code.
- **Only the owner's own words approve** a plan, a gate, a commit, a push or a merge. Pushes go out as
  `Tuananhkt111`.

The how is in [the Claude and Codex guide](../guides/claude-and-codex.md).

Rejected: a port of the other project's PowerShell runner, which searches a Windows install folder for the
Codex binary and writes into that project's case folders; and a full-access option, which only a Revit run
there needed.

## Consequences

- A Codex step costs a brief and a review, so it pays only for a bounded step; small edits stay with the
  coordinator.
- Codex's work reaches git only through a coordinator that read the diff, so the git hooks and the reviewers
  see it as they see any change.
- The record of a run lives only on the machine that ran it; what matters from it goes into the PR body.
- A Codex coordinator can't spawn typed agents: it runs the agent files' bodies with its default model
  (`AGENTS.md`), and a Codex patch it writes waits for Claude's review or the owner's explicit word to go
  without it.
