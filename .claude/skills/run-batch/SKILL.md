---
name: run-batch
description: Run the batch the owner approved, every Queued issue of lpeek through run-entry in order, then end it with its tag, its audit and a closing brief. Use only when the owner says to run or to do the batch.
---

# Run the batch

It chains what exists and decides nothing: an issue is `/run-entry`'s, the batch is the
owner's. `{flow}` is the `installPath` of `flow@daneel` for this project in the
`installed_plugins.json` of the user's Claude Code plugins.

1. **Show it.** `git status --short` is empty, and `main` is checked out and fresh
   (`git pull --ff-only`). Else stop and say so. `python3 {flow}/scripts/project.py batch`
   prints the issues in order. With none Queued, In progress or In review, look for the
   tag of that batch, `git ls-remote --tags origin 'batch/<name>'`: with no tag, the
   batch was stopped before its end, so go to step 4; with the tag and no `batch-audit`
   issue of that name, only the audit and what follows it are left; with both, there is
   no batch to run: say so, and offer `/flow:plan-batch`. Else show the list and start:
   the owner's word was the yes.
2. **Ask first.** Read every issue left, as `/run-entry` does, and the code it names,
   and ask once where the campaigns are checked out. What only the owner can answer is asked now, one question
   at a time, and each answer is recorded on its issue. After that, a question is asked
   only for what the reading could not show.
3. **Run them.** `/run-entry` for each, in order; one that has a branch or a pull
   request goes on from there. No yes is asked between two issues: one line says what
   landed, and the next starts. A pull request is squashed once `Quality` is green on
   it, and a red one is that issue's to fix.
   - The pull request of an issue is opened as soon as its review is done, a second pass
     included. At most one issue is started ahead of the one that lands, and it goes In
     progress when its branch is cut.
   - An issue whose report does not hold against the campaigns is named and left, with
     what was run in a comment.
   - An issue that waits for the owner, for a clause or for a finding of its review too,
     is named and left, its question in a comment, with the label `needs-owner` and its
     pull request open; the next one is taken, unless that one needs it.
   - The same check that fails three times on one issue stops the batch: say where, and
     what was tried.
4. **End it**, once every issue is Done or left:
   - An issue left goes back to Ready: `python3 {flow}/scripts/project.py back <n>`. One
     with `needs-owner` goes to Inbox instead.
   - The branches that this run made are removed once merged, on GitHub too. Anything
     else that is found is named and not touched.
   - `main` is checked out and fresh (`git pull --ff-only`). That commit gets the tag,
     annotated, with the name of the batch on the board:
     `git tag -a batch/<name> -m "Batch <name>" <hash>`, then
     `git push origin batch/<name>`, where the hook runs the gate on it. A batch where
     nothing landed gets no tag and no audit.
   - `/flow:flow-audit`.
5. **Say it**, last and in plain words: what landed, each with its pull request; what a
   campaign must do about it, from the lines under *Unreleased* in `CHANGELOG.md`, or
   nothing; what was left, and why; what the audit found; whether a version is due,
   which it is when a tool reports something else. Then what the audit asks of the
   owner, one question at a time.

The batch is never added to, reordered or cut without the owner's yes. No version is
tagged.
