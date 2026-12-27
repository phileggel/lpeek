---
name: asm-analysis
description: Read the original's asm for a feature BEFORE porting it - locate the routine, walk it step for step, establish which record every pointer holds, and write the analysis the port and its comments are then written from. Use whenever a rule, screen or behaviour of a ported Atari ST game is about to be implemented or changed. Not for justifying code that already exists.
---

# Analyse before you port

The recurring defect of a port is not bad code, it is code written from belief and then
decorated with an address that fits: a citation that is real, nearby and about something
else. Produce a written analysis first, and port from that, so that the implementation
and its comments come *from* the asm rather than being checked against it afterwards.

**The belief often arrives pre-formed.** Where a game is documented or reimplemented in
public, the wrong number about to be cited sounds right, and will often *be* right, which
is why nothing catches it. A public source is no evidence: not for a value, an offset, a
table size or a formula, nor for where to look.

The addresses below are invented.

## Ground truth

- **`re/ANALYSIS.md`, where the project has it, is read first**: it holds what is this
  game's own, such as what paces it, which of its listings misalign, its own tools, and
  how its `asm/` is laid out. The project's `CLAUDE.md`, and each rules document that it
  names, bind too.
- **The binary is what `re/images.json` names**, each image with its base. A listing kept
  in the project is derived from it, and the binary wins.
- `m68dis --at '$41A20' --length 0x90` disassembles an address. It pads its window, so an
  instruction that starts inside it decodes with its real operands.
- **`xrefs '$41A20'` before stating any negative.** It separates operands, branch
  displacements and table entries, and prints what it cannot reach: a fall-through, a
  computed target, a block copy. A game that keeps its variables behind an address
  register needs `--base aN='$ADDR'` for them to be seen.
- `ostraps` for the calls to the system, rather than a guess at a `trap`.
- The project's notes are a strong prior that can be wrong: derive again what a rule will
  rest on.

## Step 1 — Locate, and know what your locator proves

**If the effect is visible, look at it early**, and not as a check at the end. A capture
of the original in the state under analysis is the one instrument that cannot be argued
into agreeing with a wrong reading. It says which answer is to be explained; it decides
nothing, because the asm does.

**Where the game runs in real time**, a capture is comparable only if its state is
pinned: run to a condition or a counted number of frames, then capture the frozen
machine. Unpinned, an animated screen is evidence about timing and not about the rule.

- A dispatch table or a table of screen regions carries handler addresses, so it *proves*
  a screen-to-routine mapping.
- A tool that lists the sites touching a record offset **locates a field and never
  justifies a rule**: it does not say which record the pointer held.
- Callers: `xrefs`, never a grep of a listing, then read each site in the binary.
  `callargs` lists what each one pushes, and with `--before 6` what it loads.
  `callpath` goes up or down several levels, and from one address to another.

## Step 2 — Establish the pointer before reading any offset

The same offset means different things in different records. Walk back to where the
address register was loaded, and say in the analysis which record it holds. Skipping this
is how a citation ends up naming the wrong record.

## Step 3 — Walk it step for step

Masks, signs, the order of tests, which field each offset is, which branch each refusal
takes. The ones easy to get backwards: `cmpi.b #$1` is an equality and not a `tst`;
`bcs` is unsigned; a compare placed *before* a step lets the value overshoot its cap.

**Tabulate every arm before writing a sentence about any of them**: one row for each arm,
with the test, its address, what the arm does, and the instruction that makes it so.
Prose about a branch hides the arm that differs, such as a load that sits above the
branch that skips it:

    arm       test     reaches $41AC4?     why
    full      $41A2C   yes, d1 stale       $41A30 jumps the load
    paused    $41A38   no                  $41A3C -> $41AE0
    active    $41A46   yes, d1 loaded      $41A40 runs first
    empty     fall     yes, d1 = 0         $41A4C clears it

Four arms, four outcomes, three different reasons. A sentence that covers all of them is
almost always wrong.

**An arm has as many effects as it has instructions, not one.** Name it by what it is
*for*, and you will port that and drop the rest: a `jsr` or a store inside an arm is an
effect even when the point of the arm is the instruction after it. Where an arm is six
instructions and its port is one statement, that gap is the question. A byte-compare
cannot catch it: `asm/` can transcribe what the port omits, and still build identical.

## Step 4 — Ask the three questions that catch the rest

- **What else is in this class?** What holds for one address is a question about each of
  its siblings.
- **Is the negative actually proven?** "Nothing writes X" needs a method that covers a
  block copy through `(a6)+` and a table-driven transfer. If it cannot, report what was
  found instead.
- **What is observable?** A rule is ported only when its *effect* is. A routine that
  prints a message and also closes the menu is not ported by printing the message.

## Step 5 — Write the analysis

Before any code:

    ## <feature> — anchor $XXXXX
    Entry:      who calls it, and with what in which register
    Extent:     first and last address the routine occupies
    Preconditions: each test, its address, and the refusal it takes
    Effect:     step for step, with the address of each step
    Registers:  what each address register holds, and where it was loaded
    Fields:     offset -> meaning -> which record
    Timing:     what paces it, if anything
    Observable: what a player or a frame sees
    Not ported: anything deliberately left, and why
    Open:       what is still unread

`Extent` and `Registers` cost nothing now, with the disassembly on screen, and the
register contract is the one field that nothing recovers afterwards.

## Step 6 — Decode the region in `asm/`, where the project has one

The extent is known exactly once: now. Skip this step for a routine already decoded, or
for a change that touches no asm.

1. Find the region: a placeholder line is a `dc.b` tagged with the address it starts at.
2. Replace the lines that the region covers: `asmdecode asm/MODULE.s '$41A20' '$41AE2'
   Name`, the second address being the one after the last instruction. A region rarely
   starts on a sixteen-byte boundary, so the partial line at each end stays `dc.b`, with
   its own marker. It holds each instruction to its own bytes, and one that the
   assembler would write in another way stays a `dc.b` line under a comment that gives
   the instruction. It refuses a region that ends inside an instruction or holds a word
   that is none: then the extent is not what step 5 wrote, and that is the finding.
3. Add to the project's equates the names that this analysis established, **namespaced
   by record**.
4. Carry the citations that the port carries, and name the symbol that ports the
   routine. That link back exists nowhere else.
5. Build it, and compare: `asmbuild`. Not identical, and a name or a citation added
   since changed a byte.

**Leave it `dc.b` when the extent is not established, when the bytes might be data, or
when the module has no known load address.** An undecoded region still assembles; a
guessed one is a wrong citation with a build to vouch for it.

## Step 7 — Port from it

Every comment cites an address read during the analysis. What was not read in the binary
carries `INVENTED:`, or another marker that the project declares, naming what was made up
and why. Then have the `lpeek:reviewer-asm` agent read the commits before they are
pushed: it exists to catch what this missed, not to do this. If the request to it is
about to ask it to derive something, that belongs here instead.
