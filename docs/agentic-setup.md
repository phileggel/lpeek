# The agentic setup

What each piece of the setup is for, in one line, and what it must never do. The
content of a piece differs from one repository to another; its responsibility does not.
This document is complete on its own: no command reads a second repository.

`gates/checksetup.py` fails when a gate, a skill or an agent prompt exists without a
line here, or when a line names a path that is gone. A piece is a list item opened by
its path.

## Generic

Written to read the same in every repository that works this way.

### Documents

- `CLAUDE.md` — what the agent reads every turn: authority, forbidden actions, and
  the rules of the process. Never: states a rule that has a home elsewhere.
- `.claude/rules/instruments.md` — how an instrument, a gate or a test is written,
  loaded when a Python file is read. Never: a rule of the process.
- `.claude/settings.json` — which plugins the project enables. Never: edited by the
  agent.
- `.claude/daneel.json` — what the flow's pieces read of this project: its board, the
  size of its backlog, its commit scopes, the paths its audit checks. Never: a rule of
  the process.
- `.githooks/pre-push` — the suite and the gates, before a push leaves. Never: skipped
  to land something red.
- `.github/workflows/quality.yml` — runs the hook on every pull request and on `main`.
  Never: a list of its own.

### Gates

- `gates/publish.py` — publishes the drafts, a yes for each, behind
  `just publish-release`. Never: run by the agent.
- `gates/checksetup.py` — one line here per piece. Never: judges what a line says.
- `gates/release.py` — prepares a version on a branch, then tags its commit on
  `main` and drafts the release, once the owner has approved. Never: decides the
  version, tags a commit that `main` lacks, nor publishes.

## This project

The pieces only this repository has: the skills that run its issues, the reviewers of
its one rule, the gates of its inventory.

- `.claude-plugin/` — what makes this repository a plugin and its own marketplace: the
  manifest and the list that names it. Never: a version written by hand.
- `skills/init/` — the plugin's skill that sets up a port: the programs of the machine
  and the project. Never: a step without the owner's yes, nor a file written twice.
- `skills/asm-analysis/` — the plugin's skill that reads the original's code before a rule
  is ported. Never: what only one game needs, nor an address of one.
- `skills/asm-review/` — the plugin's skill that holds what a reviewer of a port knows:
  the evidence, the check of a cited address, the defects. Never: what is reviewed, when,
  on what budget or in what report, nor what only one game needs.
- `skills/file-issue/` — the plugin's skill that files here what a campaign met. Never:
  files without a yes to the text, nor passes a draft that `checkdraft` refuses.
- `.claude/skills/run-entry/` — takes one issue from Queued to closed. Never: a second
  issue in the same call, nor a guess where a question is owed.
- `.claude/skills/run-batch/` — runs the batch the owner approved, then ends it with its
  tag and its audit. Never: adds to the batch, reorders it or cuts it.
- `.claude/agents/python-reviewer.md` — the defects in a Python diff that give a wrong
  answer or a crash. Never: genericity, output semantics or prose.
- `.claude/agents/generic-reviewer.md` — the one rule, and an output change that could
  invalidate what a campaign concluded. Never: a question it was not asked.
- `gates/checkgeneric.py` — sorts what may name a game, a host path or a state file.
  Never: judges what it sorted.
- `gates/checkinventory.py` — every instrument of `instruments/` has a `README.md`
  entry, and every entry an instrument; none stands at the root. Never: grades the
  wording.
- `gates/checkparity.py` — runs the suite, and no check name disappears from it. Never:
  refuses one that was added.
