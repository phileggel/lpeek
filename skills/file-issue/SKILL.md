---
name: file-issue
description: Files an issue on lpeek's public repository for what a port met - an instrument that answers falsely or crashes, or something no instrument can do - with the evidence kept in the project and nothing of the game in the text. Files nothing without a yes to the exact text. Use when an instrument of lpeek is wrong, missing or misleading. Not for what only one game needs: that is a tool of the project's own.
---

# File an issue on lpeek

The repository `phileggel/lpeek` is public. An issue there names no game and no project,
and holds no address, byte, count or layout of one. Whatever is sent stays readable even
once deleted, so the text is checked before, and a search is made of words that
`README.md` of lpeek holds.

## 1. Is it one?

- Run the instrument again. An answer that the binary contradicts, or a crash, is a bug.
  One that is right, and only surprising or awkward, is a feature or nothing.
- Would another Atari ST game want it? If not, it is a tool of the project, in its
  `re/tools/`.
- Is it there already? `gh issue list --repo phileggel/lpeek --state all --search
  "<the instrument's name, and a word of its entry in lpeek's README>"`. An open issue gets a comment, by the
  steps below; one labelled `wontfix` is a ruling, and names what reopens it.

## 2. Keep the evidence in the project

What the issue leaves out goes in `re/issues/<slug>.md`, in the project: the command, its
whole output, the addresses, the bytes that prove the right answer, and the version
of lpeek that `.claude/settings.json` pins. It is what a later question on the issue is
answered from.

## 3. Draft

In a file outside the project: the title on the first line, an empty line, then the body.
The body has the fields of the form, in its order, each as `### <label>`:
`${CLAUDE_SKILL_DIR}/../../.github/ISSUE_TEMPLATE/bug.yml`, or `feature.yml` beside it.
Read the form for its labels and what each asks for: a choice is written as its value,
and the last box is ticked, `- [x]`, once step 4 is done.

Say what kind of program shows it ("a program whose variables hang on an address
register"), and on how many projects it was seen. Show an output with every address as
`$XXXXX`, and only the lines that matter. *Done when* is a clause that can be checked with
no game at hand.

## 4. Check it

From the project's folder, whose configuration it reads:

    checkdraft <file>

It refuses a listed title, a path or an address that the project's configuration gives,
and any other address that is not the machine's. Rewrite what it names, and run it
again. Where it says that it has no title to look for, or where the owner has not said
that this game's title is in the list, ask for that first: the list is theirs to write.

Then read the draft once for what has no shape: a count, a size, the layout of a record, a
byte, an address written as four digits alone, a file's name with no extension, a name out
of the game's text, a feature that only one game has.

## 5. Show it, and ask

Show the owner the whole text, title included, as it will be sent, and ask for their yes
to that text. A change after the yes is checked, shown and asked for again.

## 6. File it

On the yes, from the same file, and only if it still passes:

    checkdraft <file> && tail -n +3 <file> | gh issue create --repo phileggel/lpeek \
      --title "$(head -n 1 <file>)" --body-file - --label <bug or feature>

A comment has no title line, and goes the same way:

    checkdraft <file> && gh issue comment <n> --repo phileggel/lpeek --body-file <file>

Then write the issue's address into `re/issues/<slug>.md`, and give it to the
owner.
