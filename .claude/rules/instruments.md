---
paths: "**/*.py"
---

# Writing an instrument, a gate or a test

**An instrument is a file of `instruments/`, and runs from the installed plugin**, which
stands in no campaign:

- The campaign is the one that holds the working directory, at its root or in a folder
  below it, up to a repository nested there. A path in the config is relative to
  `state.root()`, the campaign root, which is not always the git top level.
- `git diff` prints top-level-relative paths unless `diff.relative` is set;
  `git ls-files` lists only the current subtree. Resolve the root once, with
  `git rev-parse --show-toplevel`, and run every read from there.
- Never read this repository's git state to learn a campaign's.
- `campaign()` in `tests/support.py` builds one.

**Configuration**: a `project.json` key every campaign states has no default, and its
absence is a refusal. A key the format leaves optional has a fallback.

**Language**: Python 3.7 or newer. The suite parses every file at that floor, which gates
syntax and not a later stdlib call. This is not a package, by decision: a campaign runs
the files where the plugin is installed, so there is no build backend, `src/` or install
step, and `pyproject.toml` holds `[tool.*]` only.

**A gate** takes the parent of `gates/` as the repository root: rooted at `gates/`, it
would scan only the gates and report clean. `checkgeneric` skips `tests/`, whose fixtures hold
game-shaped strings, and not `gates/`.

**A test**:

- asserts an exit status and a substring, and the verdict token does not appear in its
  own failure message;
- has no step a real caller would not take: needing one is the finding.

The suite is a smoke suite, with no game present. To run an instrument on a real binary,
build a throwaway campaign outside every checkout: the campaign's `re/images.json` and
`re/project.json`, the images the manifest names, at the paths it names, and a
`.claude/settings.json` whose `ref` for the lpeek marketplace is the version in this
checkout's `.claude-plugin/plugin.json`. Then run the instrument of the checkout by its
path, from that campaign.
