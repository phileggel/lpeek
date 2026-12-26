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

Nothing a consumer must act on.

## v0.1.0 — 2026-12-26

- **The first version.** Act: mount this repository at `toolkit/`, at this version's tag,
  and run the campaign's own checks against it. `README.md` says how, under *Install*.
