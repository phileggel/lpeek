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

## v0.4.0 — 2026-12-27

- **Three instructions are read as a 68000 has them.** `sbcd -(Ay),-(Ax)` has two
  bytes: it was given four, the word after it as a third operand, or taken in silence
  where that word is zero. `btst Dn,#imm` has four: it was given six. `roxr.b Dn,Dm` was
  written `roxr.l #n,Dm`, which is another word.
  After the first two, the next instruction was lost. Where that one is longer than a
  word, what followed was read a word late: a walk stopped there at a word that is no
  instruction, or read a return as an operand and ran on past it.
  Act, if a program of yours may hold one. Run `callpath`, `callargs` and `uncited`
  again and compare with what you recorded: a routine, a call or a caller can appear,
  and one that no path reaches can go. In a listing or a note made with the decoder,
  run `m68dis --at` again at each `sbcd` on two `-(aN)`, each `btst` of a register on
  an immediate and each `roxr.l` with a count. Where the line now reads otherwise, read
  again what follows it, up to the next return of your listing.
- **`asmdecode` writes a region of `dc.b` as source that assembles to the same bytes.**
  Act, if your campaign has a tool of its own that does it. Say in `asmdecode` of
  `re/project.json` what yours wrote your way: `label`, if a label carries its address,
  and `names`, the equates that name a variable. Then call
  `asmdecode asm/MODULE.s '$START' '$END' Name` where you called yours, and delete yours.
  What it does not do, where yours did:
  - it picks no region and takes no name from the port: both come from you;
  - it writes no heading over the region and no line that names the port's function,
    which step 6 of `asm-analysis` leaves to you;
  - it rewrites no line written before: an address that gets its label later stays an
    address there;
  - it gives a label to no number: a long immediate takes a name from `names`, or stays
    as it is.

  What it writes in another way: a place inside the region is labelled `Name`, `At` and
  its address, and an instruction that the assembler would write in another way stays a
  `dc.b` line with its address, under a comment that gives the instruction. `placeholders`
  and `asmbuild` count those bytes as placeholder, where a `dc.w` line counted them as
  decoded, and `citeaddr` takes the line as any `dc.b` line with an address. A region
  that holds a line of yours, a comment too, is refused as not `dc.b` from end to end.
  A campaign with no `asm/` does nothing.
- **`romcheck` holds the ROMs and the build of Hatari to `machine` in `re/project.json`.**
  Act, if your campaign has a `romcheck.py` of its own. Move what your `re/machine.json`
  holds under a key `machine` of `re/project.json`, and write each `file`, and `oracle`,
  relative to the campaign's folder: `re/hatari/…` where it was `hatari/…`. Call
  `re/lpeek romcheck` where you called yours, then delete yours and `re/machine.json`.
  It answers as your copy did, but for these: with no `machine`, or with no `emulator` in
  it, it refuses; Hatari is the file that `$HATARI` names, before the one on the `PATH`;
  with no Hatari installed, it says that the build was not checked and exits 0, whatever
  `CI` is; and a build named otherwise than the one recorded, `2.6.1-devel` for `2.6.1`,
  is a problem.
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
