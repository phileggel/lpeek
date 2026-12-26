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

    git -C toolkit fetch --tags && git -C toolkit describe --tags

## Unreleased

- **`exectrace.py` is gone.** Act, if a script of yours imports it: `capture_code` of
  [hatarigato](https://github.com/phileggel/hatarigato) gives the addresses that ran, in a
  session or from a Lua script. To keep the script as it is, copy `exectrace.py` from
  v0.2.0 beside your own tools before you take this version, and import it from there.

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
