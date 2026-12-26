"""The `Quality` workflow runs the hook, and holds no list of its own.

A pull request is merged on what the workflow says, and a push leaves on
what the hook says. Two lists would be two gates, and the one that lags
is the one a change lands through. So the workflow's gate is one step,
the hook itself.

Held to the line. A workflow can stop running the hook in more ways than
a pattern can name: a filter under a trigger, a condition on a step, a
step that may fail, a second job. So every line that is not a comment is
compared with the text held here, and a change to the workflow is a
change to this file too, where a reader sees what it lets through.

An action is held to its name and to being pinned by a full commit, and not to
which one: a tag can be moved, and Dependabot moves the commit.
"""

import re
import unittest

from support import KIT, Suite

WORKFLOW = KIT / ".github" / "workflows" / "quality.yml"
HOOK = ".githooks/pre-push"

HELD = """\
name: Quality
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  gate:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@COMMIT # v1.2.3
      - uses: actions/setup-python@COMMIT # v1.2.3
        with:
          python-version: "3.14"
      - run: pip install ruff==0.17.0
      - run: sh .githooks/pre-push
        env:
          LPEEK_GAMES: ${{ secrets.LPEEK_GAMES }}
""".replace("COMMIT", "0123456789" * 4)

PINNED = re.compile(r"@[0-9a-f]{40} # v\d+(\.\d+)*$")


def said(text):
    """The lines of a workflow that say something: no comment, no blank.
    A full commit and its version read as a line break, which no line holds.
    Only a space or a tab comes before a comment: YAML takes any other blank
    for text."""
    return [PINNED.sub("\n", line) for line in text.split("\n")
            if line.strip(" \t") and not line.lstrip(" \t").startswith("#")]


def verdict(text):
    """The first line that is not the one held, or `runs the hook alone`."""
    got, held = said(text), said(HELD)
    for n, (a, b) in enumerate(zip(got, held), 1):
        if a != b:
            return "line %d says %r, not %r" % (n, a, b)
    if len(got) > len(held):
        return "line %d says %r, past the end" % (len(held) + 1,
                                                  got[len(held)])
    if len(got) < len(held):
        return "it stops before %r" % held[len(got)]
    return "runs the hook alone"


def after(line, more):
    """The held text with `more` put after the line that reads `line`."""
    assert HELD.count(line + "\n") == 1, line
    return HELD.replace(line + "\n", line + "\n" + more + "\n")


class TestTheWorkflowRunsTheHook(Suite):

    def test_the_workflow_runs_the_hook_alone(self):
        name = "Quality runs the hook, on a pull request and on main"
        if not WORKFLOW.exists():
            self.check(name, "runs the hook alone",
                       "no workflow at %s" % WORKFLOW, 1)
            return
        got = verdict(WORKFLOW.read_text())
        self.check(name, "runs the hook alone", got,
                   0 if got == "runs the hook alone" else 1)

    def test_the_hook_it_runs_is_there(self):
        hook = KIT / HOOK
        self.check("the hook Quality runs is in the repository",
                   "is a file", "%s %s" % (HOOK, "is a file" if hook.is_file()
                                           else "is missing"),
                   0 if hook.is_file() else 1)

    def test_comments_and_blank_lines_are_free(self):
        got = verdict("# why\n\n" + HELD.replace("jobs:", "\n  # more\njobs:"))
        self.check("a comment or a blank line changes nothing",
                   "runs the hook alone", got)

    def test_each_way_out_of_the_hook_is_caught(self):
        hook = "      - run: sh " + HOOK
        for name, text, want in (
            ("a step of its own",
             HELD + "      - run: ruff check .\n", "past the end"),
            ("a second job",
             HELD + "  second:\n", "past the end"),
            ("a hook step that may fail",
             after(hook, "        continue-on-error: true"), "line 19 says"),
            ("a hook step under a condition",
             HELD.replace(hook, "      - if: false\n        run: sh " + HOOK),
             "line 18 says"),
            ("a job under a condition",
             after("  gate:", "    if: false"), "line 10 says"),
            ("a step before the hook",
             HELD.replace(hook, "      - run: true\n" + hook),
             "line 18 says"),
            ("no hook step",
             HELD.replace(hook + "\n", ""), "line 18 says"),
            ("a pull request trigger with a filter",
             after("  pull_request:", "    paths: [docs/**]"),
             "line 4 says"),
            ("a push trigger with a second filter",
             after("    branches: [main]", "    paths-ignore: ['**']"),
             "line 6 says"),
            ("triggers that sit under another key",
             HELD.replace("on:\n", "on: workflow_dispatch\nenv:\n"),
             "line 2 says"),
            ("an action at a tag",
             HELD.replace("checkout@" + "0123456789" * 4, "checkout@v7"),
             "line 13 says"),
            ("an action at a short commit",
             HELD.replace("checkout@" + "0123456789" * 4, "checkout@0123456"),
             "line 13 says"),
            ("an action of another owner",
             HELD.replace("actions/checkout@", "action/checkout@"),
             "line 13 says"),
            ("a hook step that a hidden blank goes on with",
             after(hook, "          \u00a0# || true"), "line 19 says"),
            ("another name", HELD.replace("name: Quality", "name: Gate"),
             "line 1 says"),
        ):
            got = verdict(text)
            self.check("Quality with %s is caught" % name, want, got,
                       1 if got == "runs the hook alone" else 0)


if __name__ == "__main__":
    unittest.main()
