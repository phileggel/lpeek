# lpeek

lpeek gives an AI agent, such as Claude Code, the method and the instruments to port
an **Atari ST** game from its binary, and to prove that the port says what the original
does. Every rule of the port cites the address it comes from, and what was not read in
the binary is marked as invented.

The name is `LPEEK`, the command of GFA BASIC that reads a long word: the size of an
address.

## What it does

- **Read the binary**, with no emulator: disassemble it, find every reference to an
  address, walk the program from its entry points, list its system calls.
- **Hold the port to the binary**: a cited address exists and says what the code
  claims, what is invented is counted, what the port cites nowhere is listed, and the
  modules that were decoded assemble back to the same bytes.
- **Judge a frame or a state**: compare two screens, or two snapshots of the memory,
  taken on the original and on the port.
- **Read a floppy**: the files of an image, and a protected capture as plain sectors.
- **The method**: [`PLAYBOOK.md`](PLAYBOOK.md) is the order of the work and the traps
  that cost time.

A tool that cannot establish where it works, or what it was asked to read, refuses: an
answer that is wrong never reads like a clean one.

## What it covers

Programs of the Atari ST and STE, on the 68000. It does not read what a TT or a Falcon
adds to the processor, and it serves no other machine.

- It knows no game: titles, addresses, record layouts and paths are the campaign's, in
  its configuration.
- It holds nothing of a game: no ROM, no disk image, no memory dump.
- It does not drive the emulator. [hatarigato](https://github.com/phileggel/hatarigato)
  does, and the instruments read the memory it saves to a file. The three instruments under `oracle:` below
  still drive Hatari themselves.

## Install

lpeek is a [Claude Code](https://claude.com/claude-code) plugin. In the project of the
port:

    claude plugin marketplace add phileggel/lpeek --scope project
    claude plugin install lpeek@lpeek --scope project

Then ask for `/lpeek:init`. It says which of the programs below this machine has, and
proposes to set up the rest and the project, one step at a time.

The instruments are scripts, and a project runs them from a copy of this repository
mounted at `toolkit/`, which `/lpeek:init` proposes:

    git submodule add https://github.com/phileggel/lpeek toolkit

A project works on one version, a tag that the
[releases](https://github.com/phileggel/lpeek/releases) list. The plugin and the copy
are set to the same one, the copy's commit being the project's to commit:

    claude plugin marketplace add phileggel/lpeek@<tag> --scope project
    git -C toolkit fetch --tags && git -C toolkit checkout <tag>

`CHANGELOG.md` is what a project must act on when it takes a newer version: the middle
number moves when a tool changes what it reports.

## Nothing here knows a game

That is the whole rule, and `gates/checkgeneric.py` is its mechanical half. The
consuming campaign owns three things this repository never sees:

| kind | lives in the campaign as | example |
|---|---|---|
| game-specific tool | `re/tools/`, `re/verify/` | a message decoder, a capture driver |
| produced artefact | `re/` | `verified.json`, `NOTES.md`, `ARCHITECTURE.md` |
| config artefact | `re/` | `project.json`, `images.json`, `uncited.json` |

A tool here never opens one of those by path. `state.py` locates the
campaign's state directory and everything else asks it — that indirection
is what makes a file copyable, so removing it is removing the feature.

## The campaign's `project.json`

Every campaign states the same things in the same place, and the toolkit
refuses rather than guessing. **These conventions are mandatory**: a
campaign that does it differently is a campaign the instruments answer
differently for, and two campaigns disagreeing about what a tool means is
the failure this repository exists to prevent.

`re/project.json` — found by `state.py`, never a command-line argument:

| key | required by | what it is |
|---|---|---|
| `rule_paths` | `citecheck.py`, `invented.py` | **required.** The files that carry ported game rules, in any language. A trailing `/` is a directory and covers everything under it; anything else is one file, matched as a path segment and not a string prefix |
| `comment_sources` | `commentlint.py` | **required.** `[glob, [comment prefixes]]` pairs |
| `untraced_markers` | `citecheck.py`, `invented.py` | **optional.** Tokens that mean *deliberately untraced*, added to the built-in `INVENTED:`. A token is found only as a word of its own, with no letter or digit before it, underscores aside: `PORT:` is in neither `VIEWPORT:` nor `VIEW_PORT:` |
| `citeaddr_anchors` | `citeaddr.py` | **required by it alone.** `[asm-path, regex]` pairs; the regex matches an address-marked line, naming the address in `(?P<addr>...)` and, where the line itself emits bytes, the payload in `(?P<bytes>...)` |
| `citeaddr_paths` | `citeaddr.py` | **required by it alone.** Every file whose text claims an address. Under a folder, a file git ignores is not read. A file named here is read whatever git says, and so is a folder an ignore pattern names itself (`shots/`, not `shots/*`) |
| `citeaddr_data` | `citeaddr.py` | **optional.** A campaign's data macros, added to the assembler's own `dc.` / `ds.` / `even` |
| `entry_points` | `uncited.py` | **required by it alone.** The addresses the walk starts from, as `$`-hex: where the program starts, each interrupt handler it installs, each routine it reaches only through a table |
| `base_register` | `uncited.py` | **optional.** The address registers the program keeps on its variables, as `["a4"]`. Without it, only the variables at an address are listed |
| `register_values` | `uncited.py` | **optional.** The value an address register holds wherever the program calls through it, as `{"a5": "$00012000"}`. Without it, a `jsr d16(a5)` is a call the walk cannot follow |

**A required key has no default.** A missing file, or a missing key, is a
refusal naming what to add. A default there would name a layout *inside a
consuming project*, in the repository whose one rule is that nothing here
may know a game — and it would be a branch with no consumer besides, since
every campaign states these keys, so a fallback could only ever be
untested code waiting to be wrong.

**An optional key is the other case, and only where the format makes it
one.** A campaign that borrows no value leaves `untraced_markers` out, so
its empty case is one that runs, rather than one untested by construction. Absent is an answer; present and
malformed is still a refusal.

**At least one `rule_paths` entry must exist under the campaign root**,
or `citecheck` and `invented` refuse. One condition catches a wrong root, a
stale config and a typo alike — and without it all three print `no changed
rule lines` or a count of 0, which is what a clean tree prints.

`re/images.json` — the campaign's address space, and what makes a cited
`$1234` an address rather than a number:

| key | what it is |
|---|---|
| `images` | `"path@load"` per dumped image, relative to the campaign root |
| `ranges` | `"$START..$END"` for a region the campaign **cites but has never dumped** — a live DATA or BSS segment. Without it those citations read as SUSPECT |

`citecheck.py` checks every cited token against these plus the ST's own
fixed map (vectors, system variables, cartridge, ROM, `$FF8000`+
hardware), which no campaign declares. With no manifest at all the report
says so and `--record` refuses: a read may degrade with a caveat, a write
may not.

**The untraced vocabulary, and what the toolkit knows about it.**
`INVENTED:` is built in: it is the method's, every campaign has it, and a
campaign with nothing to add declares nothing. `untraced_markers` adds to
it, and both tools read the one key, so the two cannot report different
untraced sets.

A second token exists to separate things that behave oppositely. A
stand-in for a rule nobody has read yet is debt and falls to zero as the
rules land; a port's own host layer — a headless driver, a debug toggle, an
IPC surface — is untraced permanently and never falls. Sharing one token
puts an unwritten floor under the count, so a campaign measuring the debt
cannot reach zero. **Which token means which is the campaign's**: the
toolkit knows only that both are untraced, and a campaign measures its own
by grepping for the token it counts, as a word of its own: a plain grep
also finds the token inside a longer word, which neither tool counts.

**What is deliberately *not* configurable:**

- **What counts as a claim-free line.** `citecheck.py` decides per
  language, from the file extension, and an extension it does not
  recognise gets the strictest treatment — reporting too much, never too
  little.

## The instruments

Twenty-one files, grouped by the commit scope each belongs to — so this list
is also the answer to "what do I prefix a commit touching it with". Thirteen
are runnable and carry the command; the other eight are libraries a
campaign's own tools import.

`gates/checkinventory.py` keeps the list complete: an instrument with no
entry here, an entry naming no file, or a runnable instrument with no
command is a failure.

### `oracle:` — driving the emulator

`hatari.py` — one Hatari process over the command FIFO: launch options,
debugger commands (breakpoints, memory read/write, `savebin`, state
save/load), screenshots, and exact framebuffer capture through the video
base registers. `$HATARI` or `exe=` picks a build, and the log records
which one answered. `send` refuses a FIFO nothing is reading rather than
waiting for a reader that is not coming; `quit` reaps what `launch`
started.

`memory.py` — reading emulated memory back out. `savebin` is asynchronous,
so a naive read races the debugger.

`exectrace.py` — execution coverage from Hatari's instruction trace, for
when the profiler cannot be read back over the FIFO.

### `frame:` — judging a frame

`screen.py` — ST planar conversion: framebuffer plus palette registers to
an indexed frame (`.idx` is 64000 indices and 16 RGB triplets), and PNG
previews. The `.idx` format is the contract between the two sides.

`framediff.py` — index-level comparison of two `.idx` frames, with mask
boxes for regions that are allowed to differ. Palette-cycling slots
compare equal by construction. Either frame may be a PNG that hatarigato's `capture`
wrote, which keeps the same colour numbers. Give it as it is: a program that writes a PNG
again may number the colours anew. Another form of PNG is refused, and the report says
when the palettes of the two frames differ.

    python3 toolkit/framediff.py a.idx b.idx [out.png] [x,y,w,h ...]

`statediff.py` — two snapshots of the same memory region, for rules with no
visible effect that a pixel diff cannot reach.

### `binary_read:` — reading the binary

`m68dis.py` — 68000 disassembly, on the vendored capstone in `pylib/`.
`--at` takes one address and derives the offset from `images.json`; the
positional form's offset and base are checked against it, because a pair
that disagrees produces correct code at wrong addresses. A form only a
68020 has is printed as `dc.w`: no 68000 program holds one, so it is data.

    python3 toolkit/m68dis.py --at '$XXXXX' [--length 0x90]
    python3 toolkit/m68dis.py FILE [OFFSET] [LENGTH] [BASE]

`--symbols FILE`, with either form, prints a routine's name before the instruction it
begins, and beside each call, jump, branch, `lea` and `pea` that gives its address. It
takes the file that hatarigato's `load_symbols` takes, with the addresses of the listing.
A name inside an instruction, where no line begins, is named at the end.

`xrefs.py` — every reference to an address, split into operands, branch
displacements, `jsr/jmp/lea/pea d16(pc)` and table entries, ending with
what it **cannot** see. Run it before stating any negative.

    python3 toolkit/xrefs.py '$XXXXX'
    python3 toolkit/xrefs.py 0xXXXXX --images path/PROGRAM.BIN@0xLOAD

`reach.py` — recursive descent: from the images and the entry points its
caller gives, every instruction a path reaches, the routine each belongs
to, who calls each routine, and every place the walk had to stop because
the program computes the target. It takes a `trap` to come back and a
return to go to its caller, which no byte says.

`ostraps.py` — every GEMDOS/BIOS/XBIOS call site with the function
resolved. Decodes forward from a validated boundary rather than scanning
back for a byte pair, and reports a thunked site as thunked instead of
guessing.

    python3 toolkit/ostraps.py [--kind XBIOS] [--images F@LOAD]

### `binary_port:` — holding a port to the binary

`citecheck.py` — what a diff changed and which address each rule line
cites; `--record` banks what a review confirmed into the campaign's
ledger.

    python3 toolkit/citecheck.py [REVISION]
    python3 toolkit/citecheck.py --record HEAD

`citeaddr.py` — every cited address that falls inside a decoded span
without landing on an instruction start: the citation that is real,
nearby, and about something else.

    python3 toolkit/citeaddr.py [--verbose] [--disasm] [--changed] [path ...]

`invented.py` — the `INVENTED:` inventory, over the same `rule_paths`
citecheck reads.

    python3 toolkit/invented.py [--count]

`commentlint.py` — comment blocks over budget, with a ratchet so the count
only falls.

    python3 toolkit/commentlint.py [--list] [--record]

`asmbuild.py` — assembles every seeded module and byte-compares it with
the original. Green proves the transcription is faithful and says nothing
about comprehension, which is why `placeholders.py` prints beside it.

    python3 toolkit/asmbuild.py asm/modules.txt

`placeholders.py` — how much of a module is still a seeded `dc.b`, as a
byte count rather than a feeling.

    python3 toolkit/placeholders.py <module>.s [original]

`uncited.py` — what a walk of the program reaches and no file of
`rule_paths` cites: each routine, with its size and its callers; each
variable the walked code both stores and reads back, with the
instructions that do; and each run of `--run` instructions or more,
thirty-two unless said, that holds no citation inside a routine that is
cited. A run goes on over bytes the walk never read and nothing cites,
and ends at a cited address or at another routine's code. A variable at an address is cited as that address, in four to
eight digits; one through a `base_register` is cited as the original
writes it, `-$10(a4)`, or as its sixteen bits, `$FFF0(a4)`, and in no
other spelling. It goes from the binary to the port, where the citation
checks go from a citation to the binary.

What a campaign leaves out on purpose it classes in `uncited.json`,
beside `project.json`, each entry named as the report prints it and
given its reason: `{"routines": {"$00300060": "dead: ..."}, "variables":
{"-$10(a4)": "system: ..."}, "runs": {"$00300100-$0030013E":
"protection"}}`. A run is named by its first and last instruction, so
one that has grown or shrunk since it was classed is listed again. A
classed entry is not listed, and the verdict counts, by kind, those it
would have listed. An entry with no reason, a name written twice, and a
name that is no address, displacement or run are refused; an entry that
classes nothing the walk found is named.

**The list is of what the walk reached, never of the program**: the
verdict gives the share of the images the walk covered from
`entry_points`, which an image's data keeps under a hundred, and the
report ends with that share for each image, with the calls whose target
the program computes, with the operands through a register that is no
base, and with the variables it saw only stored or only read. What only
those calls reach is missing from the list until its address is an entry
point. A program that calls through a jump table has nearly all its calls
there: with the table's register in `register_values`, a `jsr d16(aN)` or
`jmp d16(aN)` through it is followed. Where it reaches a slot, a `jmp` to a
routine, the routine is listed with the slot's callers, and the slot is
not; a citation of the slot cites the routine. A slot that no call the walk
followed goes through is still reached only as an entry point. The value is taken on trust,
and the report says on how many calls. It refuses images that share addresses, and an image that is
listed and not on disk.

    python3 toolkit/uncited.py [--run N]

`gitscope.py` — the git top level, and which lines a revision added. Every
read runs from the top level, and a root it cannot establish is a refusal
— a wrong one reports *clean*.

### `disk:` — reading the disk

`fat12x.py` — extract every file from a FAT12 floppy image, ST flavour.

    python3 toolkit/fat12x.py IMAGE [IMAGE ...] OUT_ROOT

`stx2img.py` — Pasti `.stx` capture to a raw sector image, reporting the
sectors it could not recover.

    python3 toolkit/stx2img.py SOURCE.stx [-o OUT.img]

### `state:` — finding the campaign

`state.py` — locates the consuming project's root and its state directory,
in either mount, so that no other instrument has to open an artefact by
path. That indirection is what
makes a file copyable between campaigns; `path()` answers anything, and
`require()` refuses to name a write target it had to guess.

**What this repository runs on itself**, and no campaign runs: the gates
in `gates/` and the suite under `tests/`. They are not instruments and
have no entry above; `docs/agentic-setup.md` says what each is for.

### Capturing a frame that actually existed

`grab_frame` takes its three reads at one breakpoint. Three separate
`savebin`s down the command fifo do not work: the machine does not stop
for a fifo command — `tests/liveness.py` measures this — so the reads land
up to **97 ticks apart, about 24 frames at 50 Hz**. On a screen that holds
still every read returns the same thing, which is what hides it for a
campaign; on a moving screen the result is a frame that never existed, and
diffing against it accuses the port of a defect it does not have.

The reads now go in a breakpoint's own command file. `:trace :file` runs it
on hit and continues *without* entering the debugger, so it needs no
terminal — and the machine is stopped for the whole file. Measured delta
across the 32000-byte dump: **zero ticks**.

    emu.grab_frame("title")                     atomic, not pinned
    emu.grab_frame("title", at="VBL = 900")     a chosen frame
    emu.grab_sequence("walk", range(900, 910))  consecutive frames

`grab_sequence` arms every breakpoint **before any of them fires**, which
is the only way consecutive frames work: arming one costs about half a
second and the machine runs 25 VBLs in that time.

This is what makes a capture evidence — `PLAYBOOK.md` asks for exactly it
and assumed it unavailable: *"a frame is evidence only once the state that
produced it is pinned to a tick and a frame index"*.

**It is not a recording.** Each frame costs a round trip. For watching a
sequence at speed to find *where* something diverges, use Hatari's AVI
recorder; its frames are 832x552 with borders, so they are for looking,
not for diffing. The oracle locates, and this pins what it located.

Needs Hatari 2.3.0 or later, for the debugger's `screenshot` command —
the `:file` breakpoint option itself is 1.5.0, and the command FIFO 2.2.0,
so the screenshot command is what sets the floor.

## Starting a campaign

`/lpeek:init` proposes each step. `templates/` seeds a campaign with a
`project.json`, a **starting point and not a live source** — see
`templates/README.md`. How a port's work is done is the campaign's own, and
nothing here supplies it.

## Filing against it

    gh issue create --repo phileggel/lpeek

Say what you were doing when you hit the limit, not only what you want. A
request with no evidence produces a tool shaped like the request rather
than like the problem.

The issues are public. Name no game and no project, and paste no address,
byte, count or layout of a game: a tool that names one has to be edited to
serve the next.

## Developing lpeek

`CLAUDE.md` is the project's own guidance, and `docs/agentic-setup.md` says
what each piece of its setup is for.

    python3 -m unittest discover -s tests -t tests
                                   smoke suite — every tool, no game present
    python3 gates/checkgeneric.py  the genericity gate

**Python 3.7 or newer.** Measured, not assumed: every file parses under
3.7's grammar and `subprocess.run(capture_output=)` sets the number. There
is nothing to install — no package, no `src/`, no build step. The
instruments are scripts you run out of the submodule, and the only
third-party code is the capstone build vendored in `pylib/`.

`gates/` and `tests/` are what this repository runs on *itself*. Nothing in
either is for a campaign: `gates/checkgeneric.py` asks whether a tool here
knows a game, which your code is supposed to; `gates/release.py`
maintains this repository's own versions.

Give the suite a TOS image and it also runs `tests/liveness.py`, which asks
the emulator whether a debugger command actually stops it. It does not,
unless Hatari's stdin is a tty — so a driver run by hand halts and the same
driver run from a script does not, and a detached capture spans ~97 ticks
of emulated time rather than being atomic. Skipped, visibly, without a ROM.

    TOS=/path/to/tos.rom python3 -m unittest discover -s tests -t tests

The suite runs `ruff` over the instruments as its lint step, configured by
`pyproject.toml` — ruff's default rules, which catch what is wrong rather than
what is unfashionable, plus E501 for line length. It is the one optional
dependency: without it the suite prints `SKIP` and counts it, rather than
quietly passing.

    pipx install ruff        # or pip install ruff

## Vendored capstone

`pylib/` holds the capstone build `m68dis.py` imports, committed rather than
ignored so a fresh clone can disassemble. It is a Linux x86-64 build: on
another architecture, replace `pylib/capstone/lib/libcapstone.so` (or `pip
install --upgrade --target pylib capstone`: without `--upgrade`, pip leaves
the folder that is there). The rest of the tools do not need it.

## Credits

lpeek rests on the work of others, and includes only the first of them:

- [Capstone](https://www.capstone-engine.org/), the disassembly engine, vendored in
  `pylib/` under its BSD licence.
- [Hatari](https://www.hatari-emu.org/), the emulator of the Atari ST, STE, TT and
  Falcon, in which the original runs.
- [hatarigato](https://github.com/phileggel/hatarigato), which lets an agent use Hatari.
- [EmuTOS](https://emutos.sourceforge.io/), the free system of the Atari: a ROM image
  that the tests of the emulator's behaviour can start the machine with.
- [vasm](http://sun.hasenbraten.de/vasm/), the assembler `asmbuild.py` calls.
- [Pasti](http://pasti.fxatari.com/), whose `.stx` format `stx2img.py` reads.
- [ruff](https://docs.astral.sh/ruff/), which lints the instruments.
- [Claude Code](https://claude.com/claude-code), which lpeek is a plugin of, and
  [daneel](https://github.com/phileggel/daneel), whose flow its development follows.

## Licence

[MIT](LICENSE). What is listed above keeps its own licence. Hatari, EmuTOS, vasm and
ruff are separate programs that lpeek starts or reads the output of, and none is
included here.
