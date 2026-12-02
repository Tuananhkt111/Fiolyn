# Fiolyn: for Codex and other agents

This repo's instructions are in [`.claude/CLAUDE.md`](.claude/CLAUDE.md). Read it first and follow it as written,
taking "Claude" to mean you. This file adds only what differs outside Claude Code, so the two can't drift apart. It
replaced a hand-made copy of `CLAUDE.md` whose paths had gone stale
([0027](docs/decisions/0027-codex-reads-the-claude-setup.md)).

- **Skills** live in `.claude/skills/`, the only copy. Codex finds repo skills in `.agents/skills`, which is not
  committed: link it to `.claude/skills` once per clone (below), or read the skill file and follow it. A skill marked
  `disable-model-invocation` is the owner's to type, as in Claude Code.
- **Agents.** `test-reviewer` is [`.claude/agents/test-reviewer.md`](.claude/agents/test-reviewer.md): spawn a fresh
  agent whose instructions are that file's body. A `model:` named in `CLAUDE.md`, a skill or an agent is a Claude
  model; use your default.
- **Hooks.** `.codex/hooks.json` runs the same script as Claude Code, `.claude/hooks/fiolyn_hooks.py`. Codex loads it
  only in a trusted project, after you review it in `/hooks`. Under Codex only part of it acts:
  - the docs-lint at turn end works as in Claude Code;
  - the `openapi.json` deny and the `decimal` report never fire, because Codex edits through `apply_patch`, which
    the script doesn't read. Never hand-edit `docs/reference/openapi.json`, and keep money and quantities `long`;
  - the push-account check asks, which Codex doesn't support: it reports a hook error and lets the push through.
    Before a push, `gh api user --jq .login` must be `Tuananhkt111`.
- The git pre-commit hook and CI `verify` run the same whatever tool made the change.

Linking the skills, from the repo root:

```bash
# Windows (PowerShell)
New-Item -ItemType Directory -Force .agents; New-Item -ItemType Junction -Path .agents\skills -Target (Resolve-Path .claude\skills)
# macOS / Linux
mkdir -p .agents && ln -s ../.claude/skills .agents/skills
```
