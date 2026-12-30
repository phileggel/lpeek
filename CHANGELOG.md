# Changelog

What a consuming campaign has to **act on** — not everything that changed.
A commit subject says what happened; this says what it costs you. If an
entry does not ask the reader to do or re-check something, it does not
belong here.

The version answers the only question asked at bump time. **The middle
number moves when a tool changes what it reports**, and that means:
re-read any negative you recorded with the old reader, and re-check the
`verified.json` entries the tool now claims differently. A last-number
bump never changes what a tool reports.

A version is a tag on `main`, and a campaign pins the commit it names.

    git ls-remote --tags https://github.com/phileggel/lpeek 'v*'

## Unreleased

Nothing a consumer must act on.

## v0.6.0 — 2026-12-30

- **`m68dis`, `xrefs` and `ostraps` read the images of every `--images` of a command.**
  They read those of the last one alone. Act, if you ran one of them with `--images`
  written more than once: run it again, and keep no negative, count or address it gave.
- **`citecheck REVISION` asks for no address in the subject of a commit whose rule lines
  cite none.** Act, if your gate holds an exception for that ANCHOR: remove it.

## v0.5.0 — 2026-12-29

- **`citeaddr` refuses a manifest whose images share addresses, and `citecheck --disasm`
  reads neither of two images that hold an address.** Both read the first one listed.
  Act, if your `re/images.json` holds two such images: list them once where they hold the
  same bytes, else give one a base of its own, as `README.md` says under
  `re/images.json`. Then check again what the old report said of either.
- **`citeaddr` takes the address mark that ends a data row for no citation of another
  module.** Such a mark outside the spans of its own listing is no longer reported, a
  mistyped one included. Act, if you list the files of `asm/` one by one in
  `citeaddr_paths` to go round it: name the folder again. Where the comment of a data row
  is a target and nothing else, put a word beside the address, and it is judged.
- **`citecheck` reads no rule line in a Rust file of tests**, `tests.rs` or any file under a
  folder `tests/`, and says how many it left out. Act, if a file of rules has such a name:
  name it in `rule_paths`. An address banked from a commit where a rule and such a file both
  cite it comes back CHANGED: bank that commit again with `--record`.

## v0.4.1 — 2026-12-27

- **The agent `lpeek:reviewer-asm` is gone, and what it knew is the skill
  `lpeek:asm-review`.** Act, if your project calls it: write an agent of your own in
  `.claude/agents/`, as `README.md` shows, with `lpeek:asm-review` in its `skills`, and
  call that one. Its body says what it reads and how it reports, which
  `agents/reviewer-asm.md` at v0.4.0 held, and what is your game's.
- **The instruments are in `instruments/`, and the root of lpeek holds none.** Act: copy
  `templates/lpeek` over your `re/lpeek`, whose old copy refuses this version. Where a
  machine sets `LPEEK` to a clone, set it to `instruments/` of the clone. A path written
  by hand, to an instrument or for `sys.path`, takes `instruments/` too: a caller that
  reads only what the instrument prints gets nothing, and no error.

## v0.4.0 — 2026-12-27

- **`sbcd -(Ay),-(Ax)`, `btst Dn,#imm` and `roxr.b Dn,Dm` are read as a 68000 has them.**
  The first two took the word after them, so the next instruction was lost and a walk
  went on from the wrong word; the third was written `roxr.l #n,Dm`.
  Act, if a program of yours may hold one: run `callpath`, `callargs` and `uncited`
  again and compare. In a listing, run `m68dis --at` again at each `sbcd`, each `btst` of
  a register on an immediate and each `roxr.l` with a count, and read on to the next
  return where the line changed.
- **`asmdecode` writes a region of `dc.b` as source that assembles to the same bytes.**
  Act, if your campaign has a tool of its own that does it: say in `asmdecode` of
  `re/project.json` what yours wrote your way (`label`, `names`), call
  `asmdecode asm/MODULE.s '$START' '$END' Name` where you called yours, and delete yours.
  It leaves to you what yours may have done: it picks no region, takes no name from the
  port, writes no heading and no line that names the port's function, rewrites no line
  written before, and gives a label to no number.
  A place inside the region is labelled `Name`, `At` and its address. An instruction
  that the assembler would write in another way stays a `dc.b` line under a comment,
  which `placeholders` and `asmbuild` count as placeholder. A region that holds a line
  of yours, a comment too, is refused.
- **`romcheck` holds the ROMs and the build of Hatari to `machine` in `re/project.json`.**
  Act, if your campaign has a `romcheck.py` of its own: move what `re/machine.json` holds
  under a key `machine` of `re/project.json`, each `file`, and `oracle`, relative to the
  campaign's folder (`re/hatari/…` where it was `hatari/…`), call `re/lpeek romcheck`
  where you called yours, and delete yours and `re/machine.json`.
  It differs from your copy in four answers: it refuses with no `machine` or no
  `emulator`; Hatari is the file that `$HATARI` names; with no Hatari it exits 0,
  whatever `CI` is; and a build named otherwise, `2.6.1-devel` for `2.6.1`, is a problem.
- **`citecheck` and `invented` exit 0 for a campaign that declares it has no port yet.**
  Act, if your commit hook looks for the port's folder before it calls one of them: put
  `"no_port_yet": true` in `re/project.json`, with `rule_paths` naming where the port will
  be, and call the tool directly. Both refuse once an entry of `rule_paths` exists, until
  you remove the key; a port put anywhere else is not seen.
  A campaign that has a port does nothing.
- **An instrument runs from the installed plugin alone.** Act, if your campaign mounts a
  copy of lpeek, at `toolkit/` or `re/toolkit/`: leave the mount first, at v0.3.0. The steps
  are in that version's
  [README, *Leave a mounted copy*](https://github.com/phileggel/lpeek/blob/v0.3.0/README.md#leave-a-mounted-copy).
  Take this version after them.
- **`RE_STATE` is read no more, and nothing says so where it is still set.** Act, if you set
  it: move the state files that it names into the campaign's `re/`, remove it, and run the
  instrument from the campaign's folder. Left set, the instrument reads that `re/` instead.

## v0.3.0 — 2026-12-26

- **`hatari.py`, `memory.py` and `exectrace.py` are gone: hatarigato drives Hatari.** Act,
  if a script of yours imports one. [hatarigato](https://github.com/phileggel/hatarigato)
  starts the machine, freezes it, reads and writes its memory, captures a frame, and gives
  the addresses that ran (`capture_code`), in a session or from a Lua script that one
  command runs. `framediff.py` compares the PNG that its `capture` writes. To keep a script
  as it is, copy the file it imports from v0.2.0 beside your own tools before you take this
  version, with `screen.py`, which `hatari.py` imports, and import it from there.
  `tests/contract.py` and `tests/liveness.py` are gone with them.
- **An instrument runs from the installed plugin's folder**, and reads the campaign that
  holds the working directory. Nothing changes in a mount, and a project needs none: act,
  to leave yours, by the steps of `README.md`, *Leave a mounted copy*. `templates/lpeek` is
  what a test command, a hook or a script then calls.
- **In a session, each runnable instrument is a command by its name**, and an instrument of
  the plugin refuses when it is not the version that the campaign's `.claude/settings.json`
  pins. Act, once you run it from the plugin: after each change of the tag there, run the
  commands that the refusal gives.
- **`/lpeek:asm-analysis` and the agent `lpeek:reviewer-asm` come with the plugin.** Act,
  if you keep a skill or a reviewer of your own for this: move what they say of your game
  to `re/ANALYSIS.md`, then remove them.
- **`/lpeek:file-issue` files an issue here**, and `checkdraft` refuses a text that holds a
  title, a path or an address of the game. Act, before the first one: write your game's
  title in `~/.config/lpeek/games`, one on a line.
- **`citecheck.py`, `citeaddr.py` and `asmbuild.py` read their campaign's repository where
  `GIT_DIR`, `GIT_WORK_TREE` or `GIT_INDEX_FILE` names another.** They read that one, and
  could say that nothing had changed. Act, if you ran one from a hook or a script that sets
  one of these for another repository: run it again.
- **A Capstone of your own in `~/.local/share/lpeek/pylib` is refused where it is not the
  version that lpeek carries.** Act, if you have one: the refusal gives the two commands
  that replace it.
- **`callargs` lists what each caller of a routine passes to it.** Act, if you keep a tool
  of your own for this: compare the two on the routines your notes name, then remove yours.
  To have a call through a jump table listed, give its register in `register_values` of
  `project.json`.

## v0.2.0 — 2026-12-26

- **`uncited.py` follows `jsr d16(aN)` and `jmp d16(aN)` through a register whose value
  `project.json` gives, in `register_values`.** Nothing changes without the key. Act, in a
  campaign whose program calls through a jump table: give the register, and leave in
  `entry_points` the table's slots that are there: one that the program calls is reported
  as its routine, and one that nothing calls is the only way to what stands behind it.
  Class again what `uncited.json` named by a slot, and read again each reason there that
  says nothing calls a routine.

## v0.1.0 — 2026-12-26

- **The first version.** Act: mount this repository at `toolkit/`, at this version's tag,
  and run the campaign's own checks against it. `README.md` says how, under *Install*.
