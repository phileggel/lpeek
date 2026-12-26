# templates — the seed for a new campaign

    project.json    the config artefact, into the campaign's re/
    lpeek           runs an instrument outside a session, into re/ too

Copy both into a new project, and edit `project.json`. It is a **starting point and never
a live source**: nothing syncs back, and a campaign is expected to diverge
from it the day it learns something it does not know.

**This is the whole seed.** lpeek holds the instruments, their
configuration and the method (`PLAYBOOK.md`). How a port's work is done —
its prompts, its hooks, its commit rules — is the campaign's own, and
nothing here supplies or expects one.

What always needs editing:

- **`rule_paths` and `comment_sources`** — both are required, and both are
  quiet when partially wrong. `citecheck` prints "no changed rule lines"
  over a diff that carries real divergences; `commentlint` prints `ok` over
  comment files its globs never reached. An unedited copy refuses in
  every tool that reads them. Once a key has one entry that resolves, no
  tool refuses over the rest of that key.
- **`citeaddr_anchors` and `citeaddr_paths`**, if the campaign runs
  `citeaddr`, which is the one tool that reads them.

A campaign that needs a marker for *borrowed, not yet re-derived* names it
in `untraced_markers`. lpeek knows `INVENTED:` without being told,
knows a declared token means untraced too, and knows nothing else about
either — what a campaign's own token obliges is the campaign's to state.
