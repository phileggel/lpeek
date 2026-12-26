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

Campaigns pin a sha, so a tag is a label on one, not a release process.

    git -C toolkit fetch --tags && git -C toolkit describe --tags

## Unreleased

Nothing a consumer must act on.
