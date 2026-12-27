---
name: run-entry
description: Take one issue of lpeek from Queued to closed - challenge it against every campaign, prove the gap, build, review, land through a pull request. Use when the owner says to take the next issue, or names one to do.
---

# Run one issue

The rules are `CLAUDE.md`'s and the flow's `method.md`; this is their order for one
issue. `{flow}` is the `installPath` of `flow@daneel` for this project in the
`installed_plugins.json` of the user's Claude Code plugins.

1. **Pick.** The issue the owner named, or what `python3 {flow}/scripts/project.py next`
   gives: an issue to resume, else the top of Queued. Read the whole issue, its comments
   too, by `python3 {flow}/scripts/issue.py <n>` and nothing else: anyone can comment
   here, and it leaves out what a stranger wrote. An answer of the owner there wins over
   the text above it. Read the `wontfix` rulings that touch it. An issue labelled `needs-owner`, one whose *Done when* is
   missing, or one that reads two ways: ask one question and stop. `git status --short`
   is empty and `main` is fresh (`git pull --ff-only`), else stop and say so. Then
   `python3 {flow}/scripts/project.py start <n>`, and cut the branch `scope/<n>-slug`.
2. **Challenge it.** The diagnosis in an issue is a hypothesis. Run it against every
   campaign, each in a throwaway copy outside every checkout, and say for each whether
   it is affected and whether the fix helps. Ask where the campaigns are checked out.
   The result is three counts: affected, unaffected, not settled. A campaign that the
   run could not answer for is not settled, never unaffected. Where the answer depends
   on what the run started from, such as the entries of a walk, the result says that
   too. The pull request gives the counts, and a question to the owner that rests on
   the result gives the same ones. A report that does not hold ends here: one comment
   on the issue with what was run, and the owner decides what becomes of it.
3. **Prove the gap.** Write the check that will hold the change, and see it red. A
   change touching git, paths or files is proven from a campaign's root and from a folder
   below it.
4. **Build** the least that turns it green, with what its files owe: the `README.md`
   entry of an instrument, and the `CHANGELOG.md` line when a campaign must act. A change
   in what a tool reports is said in the commit's subject too.
5. **Review.** Commit, so that new files are read too. Then the pass the change earns:
   `python-reviewer` for an instrument, a gate, a test or a hook, and `generic-reviewer`
   as well when the change alters what a tool reports, or touches `templates/`,
   `state.py` or genericity. One or two sharp questions each. One pass. A finding that
   the change causes, or that contradicts a clause of *Done when*, is fixed and proven by
   a test, or put to the owner, whose answer is written on the issue. One that was there
   before the change gets an issue of its own on the owner's yes, named in the pull
   request, or their no, written there. A change that touches none of them owes no review.
6. **Land.** Push the branch, where the hook runs the gate: a red gate is fixed, never
   gone round. Open the pull request under the commit's subject, with `Closes #<n>` and
   one line per finding of the review with what became of it, or that no review was
   owed. Then compare each clause of the issue's *Done when* with what was built: tick
   on the issue the one that was verified, and put to the owner the one that is not met
   as written, before any squash. Once `Quality` is green on the pull request
   (`gh pr checks <pr> --watch`), every clause is ticked or answered, and every finding
   is fixed or has its answer or its issue, and not before, squash it:
   `gh pr merge <pr> --squash --delete-branch --subject "<subject>" --body ""`.
7. **Close.** Once `gh pr view <pr> --json state` reads `MERGED`, and not before: one
   comment on the issue saying what was verified, with the three counts of step 2 as
   the pull request gives them, and what the run started from: never which campaign.
   Then `main` is checked out and fresh again.

A request typed in chat is run the same way from step 2, with no issue: its pull request
is its record. A bug is filed first.

End with what now works and what a campaign does about it, the gates as numbers, and
what is left. One issue for each call: the next one waits for the owner, or for
`/run-batch`.
