---
name: asm-review
description: What a reviewer of a ported Atari ST game knows - what counts as evidence, how a cited address is checked against the binary, the defects of a port ranked by how often they fire, and how reachability weighs a finding. For whoever reads ported rules, or a region decoded in asm/, against the original. Not for porting a rule, which is asm-analysis. What is reviewed and how it is reported are the project's own.
---

# Review a port against its binary

A review of a port confirms that every cited address says what the code claims, finds
the rules that cite nothing, and catches values borrowed rather than read, and guards
and simplifications that the 68000 does not have. It also judges the naming of a region
decoded in `asm/`, which a byte-compare cannot.

The addresses below are invented.

## What counts as evidence

Every ported rule traces to an address, anything untraced carries `INVENTED:` or another
marker of the project's `untraced_markers`, and behaviour is reproduced exactly,
**including bugs**. "This matches what is publicly known" is no evidence: a wrong rule
arrives looking right.

The rules are in the project's `rule_paths` (`re/project.json`), and the decoded regions
in its `asm/`. The project's `CLAUDE.md`, each rules document that it names, and
`re/ANALYSIS.md` where there is one, bind a review: read them whole, before anything
else.

## Ground truth

- The binary: `re/images.json` names each image with its base.
- `m68dis --at '$41A20' --length 0x90` pads its window, so anything that *starts* inside
  it decodes with its real operands. Single-quote the address.
- `xrefs '$41A20'` before any negative, with `--base aN=$ADDR` for `d16(aN)`. Quote its
  "cannot see" line rather than calling a list complete.
- `ostraps` for the calls to the system.
- A listing kept in the project is derived, and the binary wins. Its notes are a prior
  that can be wrong.

A command that is not found is a review that did not run, never one that found nothing.

## Checking a change

1. **List what changed**: `citecheck <rev>` sorts the rule lines that a commit changed
   into CITED, MARKED and UNCITED, and never reads the binary: it is a worklist, not
   evidence. An address it reports as SETTLED was closed by a review against this exact
   claim: open it only if the new code contradicts it. `citecheck --record <rev>` banks
   every CITED address of the commit as settled, so a listed address that a review did
   not open is named as not opened.
2. **Verify each other CITED address, once.** Disassemble it, and check that:
   - it says what the comment claims;
   - the code does what it says **step for step**: masks, signs, the order of tests,
     which record each offset belongs to;
   - nothing else at that site was missed;
   - the function that the line calls is the port of the routine that the cited
     instruction calls.
3. **Is the change complete within itself?** A mask fixed on one arm and not on the
   sibling arm two lines down is a finding. A sibling that the change does not touch is
   not one.
4. **Where the change touches `asm/`**, this is the only check on it: a byte-compare
   proves transcription and never naming.
   - Does the routine do what the comment says, and is the label defensible?
   - Do the region's edges match its comment, and are the partial `dc.b` lines at each
     end the right bytes?
   - Is each new offset in the equates namespaced to its record?
   - Does the symbol it names exist, and port that routine?

   **A region that was not decoded is never a finding**: leaving one as `dc.b` is often
   right.
5. **Judge every UNCITED line.** An address exists and should be cited, or the value was
   made up, or it was borrowed. There is no fourth state, and "it is obviously right" is
   the borrowed case in disguise.
6. **Derive again, never relay.** A claim from the notes, a comment, the request, another
   agent or a public source is checked against the bytes.

## The defects of a port

Ranked by what actually fires.

1. **A citation that is real, nearby and about something else**, the commonest defect by
   count. Disassemble every cited address rather than judging it plausible.
2. **Code that drops part of what the cited address does**: a mask omitted, a sign
   dropped, a table lookup reduced to its arithmetic, a derived value written where the
   asm writes its source.
3. **A guard the 68000 does not have**: a saturating or a checked operation, an `if`
   before a divide, an original off-by-one "corrected". The original wraps, and divides
   by zero: port it or mark it.
4. **A decoded label or comment that claims more than the bytes**, or an offset not
   namespaced to its record. Nothing else sees either.
5. **A rule ported without its timing**, where the game is paced in real time. The right
   arithmetic at the wrong rate is not ported.
6. **A changed rule line with no address and no marker**, an `INVENTED:` that does not
   name what was made up and why, or a marker for what belongs to the host put on a rule
   that was only not read: it never falls due, so the debt is hidden.
7. **A bare negative**, "nothing writes X". Ask by what method, and whether it covers a
   block copy through `(a6)+` or a table-driven transfer.

## Reachability

Every finding names the address or the code path that reaches it.

- *No route you can name*: the finding is **undetermined**. Say so, rather than promote
  it to be safe.
- *A route that the original has and the port does not yet*: **latent**, and no less a
  defect for it.
- *A route reached today*: name the input that reaches it.

Some errors cancel, and correcting one alone makes it worse: a finding that must be
fixed together with another says which.
