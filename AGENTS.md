# Fiolyn: for Codex and other agents

This repo's instructions are in [`.claude/CLAUDE.md`](.claude/CLAUDE.md). Read it first and follow it as written,
taking "Claude" to mean you. This file adds only what differs outside Claude Code, so the two can't drift apart. It
replaced a hand-made copy of `CLAUDE.md` whose paths had gone stale
([0027](docs/decisions/0027-codex-reads-the-claude-setup.md)).

- **Skills** live in `.claude/skills/`, the only copy. Codex finds repo skills in `.agents/skills`, which is not
  committed: link it to `.claude/skills` once per clone (below), or read the skill file and follow it. A skill marked
  `disable-model-invocation` is the owner's to type, as in Claude Code.
- **Agents.** `test-writer`, `test-reviewer` and `claims-reviewer` are the files in
  [`.claude/agents/`](.claude/agents/test-writer.md): spawn a fresh agent whose instructions are that file's body.
  A `model:` or `effort:` named in `CLAUDE.md`, a skill or an agent is a Claude setting; use your default.
- **Hooks.** `.codex/hooks.json` runs the same script as Claude Code, `.claude/hooks/fiolyn_hooks.py`. Codex loads it
  only in a trusted project, after you review it in `/hooks`. Under Codex:
  - the docs-lint at turn end works as in Claude Code;
  - the `openapi.json` deny and the `decimal` report work too: the script reads `apply_patch`, the tool Codex
    edits files with ([0028](docs/decisions/0028-the-guards-read-codex-apply-patch.md)), and the shell commands,
    where it also denies a hook bypass such as `git commit --no-verify`
    ([0030](docs/decisions/0030-guards-cover-the-shell-and-their-tests-gate-a-push.md));
  - the push-account check asks, which Codex doesn't support: it reports a hook error and lets the push through.
    Before a push, `gh api user --jq .login` must be `Tuananhkt111`.
- The git pre-commit and pre-push hooks and CI `verify` run the same whatever tool made the change.

**Worker or coordinator** ([guide](docs/guides/claude-and-codex.md),
[0032](docs/decisions/0032-claude-coordinates-codex-works-from-a-brief.md)). Claude coordinates unless the owner
has told you, in this session, to take over.

- **As a worker** (started by `scripts/codex-run.sh`, or given a brief): do only the brief's step, change only
  the files it gives you, and stop where it says. You can't ask the owner: put your questions at the end of your
  final message. Never commit or push; return drafts (the edited files, the commit message as text) and the
  evidence the brief asks for, including what you couldn't run and why.
- **As coordinator**, after the owner's explicit takeover: do what `.claude/CLAUDE.md` asks of Claude, and the
  guide's coordinator part. Run the reviewer agents as above. A patch you wrote waits for Claude's review, or for
  the owner's explicit word to go without it. Plans, commits, pushes and merges go ahead only on the owner's own
  words in this session; pushes as `Tuananhkt111`, checked by hand.

Linking the skills, from the repo root:

```bash
# Windows (PowerShell)
New-Item -ItemType Directory -Force .agents; New-Item -ItemType Junction -Path .agents\skills -Target (Resolve-Path .claude\skills)
# macOS / Linux
mkdir -p .agents && ln -s ../.claude/skills .agents/skills
```
