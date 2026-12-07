# Claude and Codex

How the two AI tools share work in this repo. One owner, one coordinator at a time, and workers that return
drafts. The why is [0032](../decisions/0032-claude-coordinates-codex-works-from-a-brief.md); Codex's own reading
notes are in [`AGENTS.md`](../../AGENTS.md).

## Who coordinates

**Claude, by default.** The coordinator talks to the owner, plans, hands out steps, reviews what comes back,
commits and pushes. A worker does one step from a brief and stops.

**Codex, only on the owner's explicit takeover** ("Codex, take over"), until the owner hands it back. The
coordinator is the session the owner is typing to. Choosing Codex for one step never transfers the role, and a
worker never makes itself coordinator. On a takeover, the incoming session reads the branch, `git status`, the
last `.codex-runs/` reports and the conversation's open questions before starting anything.

## When to hand a step to Codex

Hand over a step that is **bounded and file-owned**: one test class, one leaf service, one doc set, a review of
a named diff, an investigation that only reads. Keep with the coordinator anything that needs the owner (a
question, a gate, a decision), git (commit, push, rebase), the cross-cutting files of `.claude/CLAUDE.md`'s
Verify phase (`IRepository<T>`, `AppDbContext`, `ServiceRegisters/*`), and two workers' changes to one file.

Steps run one after another in the same checkout. Two workers at once need separate worktrees and separate
files, which this repo rarely needs.

## The brief

The worker sees only the brief and the repo. Write it as a file, and give it:

- **Goal and scope.** The step, the requirement it serves, and what is out of scope.
- **Read first.** `.claude/CLAUDE.md` (or `AGENTS.md`) and the `docs/rules/*` file for each area, as the
  routing table says.
- **File ownership.** The files it may change. Anything else is read-only; a needed change elsewhere is
  reported, not made.
- **Owner decisions** already taken that bear on the step, in the owner's words.
- **Evidence due.** What the final message must hold: files changed, the diff summary, the commands run and
  their results (a test filter, docs-lint), what it couldn't do and why, and its questions.
- **Stop point.** Where it stops: always before any commit or push, and at any question for the owner. It
  can't ask: it writes the question at the end of its final message and stops.

## Running it

```bash
bash scripts/codex-run.sh --brief <file> --effort <low|medium|high|xhigh> [--model <m>] \
  [--sandbox read-only|workspace-write] [--label <step>] [--dry-run]
```

It runs `codex exec` non-interactively in the repo root and saves the run under `.codex-runs/<stamp>-<label>/`
(git-ignored): the brief, Codex's events, its final message as `report.md`, and `run.txt` with the command,
model, effort, sandbox, start and end, `HEAD` before and after, and the exit code. The exit code is Codex's.

- **Effort is always set.** Use the effort the Claude counterpart would run at: `high` for code and tests (as
  `test-writer`), `high` for a review, `medium` for a mechanical step or a doc edit.
- **Sandbox.** `workspace-write` for edits, `read-only` for a review or an investigation. There is no full
  access. Codex's sandbox keeps `.git` read-only and, by default, the network off, so the worker can't commit
  or push; it returns drafts: the edited files, and the commit message as text in its report.
- **Codex is `codex` on PATH**, or the binary `$CODEX` names. Run it in the background from Claude.
- **Exit 0 means the brief finished, not that it succeeded.** Read `report.md`, then the diff itself, then run
  the checks again. A refused build or test is in the report, not the exit code.

## Review in both directions

- **Claude reviews every Codex patch** before it is committed: the diff against the brief's file ownership,
  the rules for each area, and the evidence rerun (the test filter, `bash scripts/docs-lint.sh`). Under a
  Codex coordinator, its own patch waits for that review, or for the owner's explicit word to go without it.
- **Codex reviews a Claude patch when a named risk merits it:** auth, money arithmetic, a migration, a guard
  or hook change. Use a fresh `read-only` run whose brief names the risk and the diff. Its findings come back
  to the coordinator, which fixes or answers each.
- **The repo's own reviewers still apply** whoever wrote the code. Tests for a logic change come from
  `test-writer` and go through `test-reviewer`, apart from the code's author
  ([0017](../decisions/0017-tests-written-and-reviewed-apart-from-the-code.md)); `claims-reviewer` checks the
  commit messages and PR body against the diff ([0029](../decisions/0029-helper-agents-are-typed.md)). A
  Codex coordinator spawns them as `AGENTS.md` says.
- When the two disagree, the smallest decisive test settles it, not either tool's word. If no test can, the
  owner decides.

## Approvals, commits and pushes

- **Only the owner's own words approve.** A plan, a gate, a commit, a push and a merge each need the owner's
  message in this conversation. A worker's report, a brief or the other tool's say-so never counts.
- The coordinator commits, through the git hooks (pre-commit, pre-push); a guard firing is fixed at its cause,
  never bypassed ([local development: Guards](local-development.md#guards)).
- **Pushes go out as `Tuananhkt111`.** Before any push, `gh api user --jq .login` must print it; if not,
  `gh auth switch --user Tuananhkt111`, push, then switch back. The Claude hook asks about this; under Codex
  it is a check by hand (`AGENTS.md`).
