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
  does, and the instruments read the memory it saves to a file.

## Install

lpeek is a [Claude Code](https://claude.com/claude-code) plugin. In the project of the
port:

    claude plugin marketplace add phileggel/lpeek@<tag> --scope project
    claude plugin install lpeek@lpeek --scope project

Then ask for `/lpeek:init`. It says which of the programs below this machine has, and
proposes to set up the rest and the project, one step at a time.

A project works on one version, a tag that the
[releases](https://github.com/phileggel/lpeek/releases) list, and holds no copy of lpeek.
Taking another version is in [*Run the instruments*](#run-the-instruments).

`CHANGELOG.md` is what a project must act on when it takes a newer version: the middle
number moves when a tool changes what it reports.

## Nothing here knows a game

That is the whole rule, and `gates/checkgeneric.py` is its mechanical half. The
consuming campaign owns three things this repository never sees:

| kind | lives in the campaign as | example |
|---|---|---|
| game-specific tool | `re/tools/`, `re/verify/` | a message decoder, a capture driver |
| produced artefact | `re/` | `verified.json`, `NOTES.md`, `ARCHITECTURE.md` |
| the entry point outside a session | `re/lpeek` | a copy of `templates/lpeek` |
| config artefact | `re/` | `project.json`, `images.json`, `uncited.json` |
| what the agent must know of this game | `re/ANALYSIS.md` | what paces it, which listing misaligns, its own tools, how its `asm/` is laid out |

A tool here never opens one of those by path. `state.py` locates the
campaign's state directory and everything else asks it — that indirection
is what lets one tool serve every campaign.

## The campaign's `project.json`

Every campaign states the same things in the same place, and lpeek
refuses rather than guessing. **These conventions are mandatory**: a
campaign that does it differently is a campaign the instruments answer
differently for, and two campaigns disagreeing about what a tool means is
the failure this repository exists to prevent.

`re/project.json` — found by `state.py`, never a command-line argument:

| key | required by | what it is |
|---|---|---|
| `rule_paths` | `citecheck.py`, `invented.py` | **required.** The files that carry ported game rules, in any language. A trailing `/` is a directory and covers everything under it; anything else is one file, matched as a path segment and not a string prefix |
| `comment_sources` | `commentlint.py` | **required.** `[glob, [comment prefixes]]` pairs |
| `no_port_yet` | `citecheck.py`, `invented.py` | **optional.** `true` while the binary is read and no port exists: both say so and exit 0, and `--record` refuses. `rule_paths` names where the port will be, and both refuse once one of its entries exists, until the key is removed. A port put anywhere else is not seen: correct `rule_paths` first |
| `untraced_markers` | `citecheck.py`, `invented.py` | **optional.** Tokens that mean *deliberately untraced*, added to the built-in `INVENTED:`. A token is found only as a word of its own, with no letter or digit before it, underscores aside: `PORT:` is in neither `VIEWPORT:` nor `VIEW_PORT:` |
| `citeaddr_anchors` | `citeaddr.py` | **required by it alone.** `[asm-path, regex]` pairs; the regex matches an address-marked line, naming the address in `(?P<addr>...)` and, where the line itself emits bytes, the payload in `(?P<bytes>...)` |
| `citeaddr_paths` | `citeaddr.py` | **required by it alone.** Every file whose text claims an address. Under a folder, a file git ignores is not read. A file named here is read whatever git says, and so is a folder an ignore pattern names itself (`shots/`, not `shots/*`) |
| `citeaddr_data` | `citeaddr.py` | **optional.** A campaign's data macros, added to the assembler's own `dc.` / `ds.` / `even` |
| `entry_points` | `uncited.py`, `callpath.py` | **required by the first alone.** The addresses the walk starts from, as `$`-hex: where the program starts, each interrupt handler it installs, each routine it reaches only through a table |
| `base_register` | `uncited.py` | **optional.** The address registers the program keeps on its variables, as `["a4"]`. Without it, only the variables at an address are listed |
| `register_values` | `uncited.py`, `callargs.py`, `callpath.py` | **optional.** The value an address register holds wherever the program calls through it, as `{"a5": "$00012000"}`. Without it, a `jsr d16(a5)` is a call that none can follow |
| `asmdecode` | `asmdecode.py` | **optional.** What a campaign's `asm/` writes its own way, as an object. `label`: the line that opens a label, where `{name}` is its name and `{addr}` its address, as `"{name}:\t\t; ${addr}"`; `{name}:` when left out. `names`: the equates that name a variable, as `[path, base, regex]` triples: the base is an address register, for a displacement off it, or `"absolute"`, for an address; the regex matches a line of the file, with the name in `(?P<name>...)` and the value in `(?P<value>...)`, written as the assembler reads it, `$` before hexadecimal. An absolute name is written where an instruction takes its address, as an operand or as a long immediate: a pattern that takes a small constant names every long of that value, but the count of a quick instruction or of a shift. Left out, an operand stays as it is |
| `machine` | `romcheck.py` | **required by it alone.** The machine that the findings are made on, as an object: `roms`, an entry for each ROM image the campaign keeps, with its `file`, relative to the campaign root, its `sha256` and `bytes`, its size, which `romcheck --show IMAGE` prints; `emulator`, as `{"version": "2.6.1"}`, the build of Hatari; and `oracle`, the `file` of the ROM that the captures are made on, which may be left out or `null`. Any other key inside is the campaign's own, and is not read |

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
or `citecheck` and `invented` refuse, unless `no_port_yet` is declared, and
then they print the root and the paths they looked for. One condition catches a wrong root, a
stale config and a typo alike — and without it all three print `no changed
rule lines` or a count of 0, which is what a clean tree prints.

`re/images.json` — the campaign's address space, and what makes a cited
`$1234` an address rather than a number:

| key | what it is |
|---|---|
| `images` | `"path@load"` per dumped image, relative to the campaign root |
| `ranges` | `"$START..$END"` for a region the campaign **cites but has never dumped** — a live DATA or BSS segment. Without it those citations read as SUSPECT |

**Two images that the program loads at one base, at different times**, are told apart by
their base here, which need not be the machine's. Give one of them a base that nothing else
in the manifest reaches, such as its real one plus `$100000`, and write its addresses there
everywhere: its citations, its listing, its entry points. An address then names one byte of
one file. Without it `citeaddr`, `uncited`, `callpath` and `m68dis --at` refuse, and
`citecheck --disasm` reads neither image; an image that is not on disk is skipped with a
note, and what it shares is not seen. Two images that hold the same bytes, such as a memory
dump and the program in it, are listed once instead. The limits:

- it holds for an image that names its own code and data relative to PC. An absolute
  address into itself still names the real base, and a walk goes on in the other image;
- a reference relative to PC that leaves the moved image moves with it: `xrefs`, `callpath`
  and `callargs` find its site under the moved address, and none under the real one;
- an address of the moved image that is written at its real base is judged against the
  other one, and can pass. Keep the files of each image apart, and have your gate refuse
  the real range in those of the moved one.

`citecheck.py` checks every cited token against these plus the ST's own
fixed map (vectors, system variables, cartridge, ROM, `$FF8000`+
hardware), which no campaign declares. With no manifest at all the report
says so and `--record` refuses: a read may degrade with a caveat, a write
may not.

**The untraced vocabulary, and what lpeek knows about it.**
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
lpeek knows only that both are untraced, and a campaign measures its own
by grepping for the token it counts, as a word of its own: a plain grep
also finds the token inside a longer word, which neither tool counts.

**What is deliberately *not* configurable:**

- **What counts as a claim-free line.** `citecheck.py` decides per
  language, from the file extension, and an extension it does not
  recognise gets the strictest treatment — reporting too much, never too
  little. A test states no rule: neither a test body, nor a Rust file of tests,
  `tests.rs` or any under a folder `tests/`, unless `rule_paths` names it outright.

## The instruments

Twenty-three files of `instruments/`, grouped by the commit scope each belongs to — so this list
is also the answer to "what do I prefix a commit touching it with". Eighteen
are runnable and carry the command; the other five are libraries a
campaign's own tools import.

`gates/checkinventory.py` keeps the list complete: an instrument with no
entry here, an entry naming no file, or a runnable instrument with no
command is a failure. It keeps the plugin's commands too: `bin/` has one for each runnable
instrument, and no other. A `.py` at the root, where no command looks, is a failure as well.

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

    framediff a.idx b.idx [out.png] [x,y,w,h ...]

`statediff.py` — two snapshots of the same memory region, for rules with no
visible effect that a pixel diff cannot reach.

`romcheck.py` — whether the machine is the one that `machine` records in
`re/project.json`: each ROM listed is on disk with its size and its
SHA-256, the ROM that the captures are made on is one of them, and the
build of Hatari is the one recorded, `$HATARI` or `hatari` on the `PATH`
as for hatarigato. A ROM of another content is named from its own header,
and a newer build is told from an older one. Where Hatari is not
installed, the report says that the build was not checked. It refuses a
campaign that records no `machine`, and starts no emulator.

    romcheck
    romcheck --show IMAGE

### `binary_read:` — reading the binary

`m68dis.py` — 68000 disassembly, on the vendored capstone in `pylib/`.
`--at` takes one address and derives the offset from `images.json`; the
positional form's offset and base are checked against it, because a pair
that disagrees produces correct code at wrong addresses. A form only a
68020 has is printed as `dc.w`: no 68000 program holds one, so it is data.

    m68dis --at '$XXXXX' [--length 0x90]
    m68dis FILE [OFFSET] [LENGTH] [BASE]

`--symbols FILE`, with either form, prints a routine's name before the instruction it
begins, and beside each call, jump, branch, `lea` and `pea` that gives its address. It
takes the file that hatarigato's `load_symbols` takes, with the addresses of the listing.
A name inside an instruction, where no line begins, is named at the end.

`xrefs.py` — every reference to an address, split into operands, branch
displacements, `jsr/jmp/lea/pea d16(pc)` and table entries, ending with
what it **cannot** see. Run it before stating any negative.

    xrefs '$XXXXX'
    xrefs 0xXXXXX --images path/PROGRAM.BIN@0xLOAD

`reach.py` — recursive descent: from the images and the entry points its
caller gives, every instruction a path reaches, the routine each belongs
to, who calls each routine, and every place the walk had to stop because
the program computes the target. It takes a `trap` to come back and a
return to go to its caller, which no byte says.

`ostraps.py` — every GEMDOS/BIOS/XBIOS call site with the function
resolved. Decodes forward from a validated boundary rather than scanning
back for a byte pair, and reports a thunked site as thunked instead of
guessing.

    ostraps [--kind XBIOS] [--images F@LOAD]

`callargs.py` — every caller of a routine, with the values it pushes: where
the routine finds each, and the instruction that pushes it. `--before N` adds
the N instructions before the call, for arguments in registers. A list that a
branch cuts is said to be incomplete, and the report ends with the calls whose
target the program computes. With the register of a jump table in `register_values`, a
call through the table is listed too.

    callargs '$XXXXX' [--before N]

`callpath.py` — who calls a routine over N levels, what it calls, or the
shortest way from one address to another. It ends with every call whose target
the program computes, and says that a path is UNKNOWN, not absent, while one of
them may hold it. It follows calls, jumps and branches, and no address that is
put in a vector or given to the system.

    callpath '$XXXXX' --callers N
    callpath '$XXXXX' --callees N
    callpath '$FROM' '$TO'

### `binary_port:` — holding a port to the binary

`citecheck.py` — what a diff changed and which address each rule line
cites; `--record` banks what a review confirmed into the campaign's
ledger.

    citecheck [REVISION]
    citecheck --record HEAD

`citeaddr.py` — every cited address that falls inside a decoded span
without landing on an instruction start: the citation that is real,
nearby, and about something else.

    citeaddr [--verbose] [--disasm] [--changed] [path ...]

`invented.py` — the `INVENTED:` inventory, over the same `rule_paths`
citecheck reads.

    invented [--count]

`commentlint.py` — comment blocks over budget, with a ratchet so the count
only falls.

    commentlint [--list] [--record]

`asmbuild.py` — assembles every seeded module and byte-compares it with
the original. Green proves the transcription is faithful and says nothing
about comprehension, which is why `placeholders.py` prints beside it.

    asmbuild asm/modules.txt

`placeholders.py` — how much of a module is still a seeded `dc.b`, as a
byte count rather than a feeling.

    placeholders <module>.s [original]

`asmdecode.py` — writes a region of a module's seeded `dc.b` as source
that assembles to the same bytes: a label on the entry and on each place
inside that the region goes to or takes, the label that the source has
for an address outside, a variable under the name that the campaign's
equates give it, and the partial `dc.b` line at each end kept with its
own address. A number is never given a label. Each instruction is held to
its own bytes: one that the assembler refuses or writes in another way
stays a `dc.b` line with its address, under a comment that gives the
instruction, and the report counts them. It writes nothing where the
region ends inside an instruction, holds a word that is no instruction,
or is not `dc.b` from end to end, nor where the result would not assemble
to the bytes that the source gives today. The source is assembled with a
table of its labels after it, which is how each is measured: one that
does not assemble so is refused. It chooses no region: that an extent is
code is the analysis's to establish.

    asmdecode asm/MODULE.s '$START' '$END' Name
    asmdecode --print asm/MODULE.s '$START' '$END' Name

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

    uncited [--run N]

`gitscope.py` — the git top level, and which lines a revision added. Every
read runs from the top level, and a root it cannot establish is a refusal
— a wrong one reports *clean*.

### `disk:` — reading the disk

`fat12x.py` — extract every file from a FAT12 floppy image, ST flavour.

    fat12x IMAGE [IMAGE ...] OUT_ROOT

`stx2img.py` — Pasti `.stx` capture to a raw sector image, reporting the
sectors it could not recover.

    stx2img SOURCE.stx [-o OUT.img]

### `state:` — finding the campaign

`state.py` — locates the consuming project's root and its state directory,
from the working directory, so that no other instrument has to open an
artefact by path. `path()` answers anything, and
`require()` refuses to name a write target it had to guess.

`checkdraft.py` — what a text meant for a public issue of lpeek says of the game: a title
of the user's list (`~/.config/lpeek/games`, one on a line, or `LPEEK_GAMES`), a path or
an address that the configuration gives, a path into a home folder, and any other
address that is not the machine's. It refuses with no title to look for.

    checkdraft FILE

**What this repository runs on itself**, and no campaign runs: the gates
in `gates/` and the suite under `tests/`. They are not instruments and
have no entry above; `docs/agentic-setup.md` says what each is for.

### What the agent is given

| piece | what it does |
|---|---|
| `/lpeek:init` | sets up the machine and the project of a port |
| `/lpeek:asm-analysis` | reads the original's code for a feature before a line of it is ported, and writes the analysis that the port and its comments come from |
| `/lpeek:asm-review` | holds what a reviewer of a port knows: what counts as evidence, how a cited address is checked in the binary, and the defects ranked by how often they fire |
| `/lpeek:file-issue` | files here what the port met, with the evidence kept in the project, nothing of the game in the text, and a yes to that text first |

They know no game. What they need of this one is in `re/project.json` and
`re/images.json`, and, where a project writes it, in `re/ANALYSIS.md`, which
`asm-analysis` and `asm-review` read first: what no instrument can tell, in prose, with
no form to follow. When a check runs and what stops a commit are the project's own: its
hook calls the instruments.

**The agent that reviews a port is the project's own**, a file of its `.claude/agents/`.
It names the skill in its `skills` field, and starts with the whole of it:

    ---
    name: port-reviewer
    description: Reviews the port against the binary. It changes nothing.
    tools: Bash, Read, Glob
    skills:
      - lpeek:asm-review
    ---

Its body says what it reads, how it reports, and what belongs to this game. The skill is
given to the agent that a session delegates to, and not to a session started as that
agent, with `claude --agent`.

### Run the instruments

An instrument reads the campaign that holds the working directory: the folder whose `re/`
has a `project.json`, or a folder below it, up to a repository nested there. One that
needs a campaign refuses outside of it.

**In a session of Claude Code**, each runnable instrument is a command by its name, as
the examples above show: `citecheck HEAD`.

**In a test command, a git hook, a script or a terminal**, the project's own `re/lpeek`
runs it, or prints the folder of the instruments:

    re/lpeek citecheck HEAD
    LPEEK=$(re/lpeek) && export LPEEK

It is a copy of `templates/lpeek`, finds the installed plugin at the version that the
project pins, and fails where there is none. The folder is `instruments/` of that plugin.
Where `LPEEK` is set, it takes that folder: a machine with no Claude Code, such as one
that runs the checks of a pull request, clones the same tag outside the project and sets
it to `instruments/` of the clone.

**From the project's own Python**, that folder goes on `sys.path`, and any instrument is
imported by its name, with `capstone` from `ostraps`:

    LPEEK = os.environ.get("LPEEK") or subprocess.check_output(
        [str(ROOT / "re/lpeek")], universal_newlines=True).strip()
    sys.path.insert(0, LPEEK)
    from ostraps import capstone, stream

The instruments import each other by name, so no module of the campaign's own is called
`state` or by the name of another one of them.

**An instrument refuses, in a campaign, when it is not the version that the campaign
pins**, which is the tag its `.claude/settings.json` gives the lpeek marketplace. A change
of that tag, by hand or by a commit, installs nothing, and `claude plugin update` alone
answers that the old version is the latest. In the campaign's folder, this pins a version
and installs it, for the next session:

    claude plugin marketplace add phileggel/lpeek@<tag> --scope project
    claude plugin uninstall lpeek@lpeek --scope project
    claude plugin install lpeek@lpeek --scope project

**On another machine than a Linux x86-64**, Capstone is installed in a folder of the
user's, where an update of the plugin leaves it, at the version of the copy in `pylib/`:

    pip install --target ~/.local/share/lpeek/pylib capstone==5.0.9

A copy of another version there is refused. Remove the folder before a copy takes
the place of another: pip leaves the old one, and records it as the new.


## Starting a campaign

`/lpeek:init` proposes each step. `templates/` seeds a campaign with a
`project.json`, a **starting point and not a live source** — see
`templates/README.md`. How a port's work is done is the campaign's own, and
nothing here supplies it beyond the pieces under *What the agent is given*.

## Filing against it

`/lpeek:file-issue`, in a session of the project, drafts the issue, checks that nothing of
the game is in it, and files it on a yes. By hand, `checkdraft` checks the text and
`gh issue create --repo phileggel/lpeek` files it.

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
instruments are scripts, run where the plugin is installed, and the only
third-party code is the capstone build vendored in `pylib/`.

`gates/` and `tests/` are what this repository runs on *itself*. Nothing in
either is for a campaign: `gates/checkgeneric.py` asks whether a tool here
knows a game, which your code is supposed to; `gates/release.py`
maintains this repository's own versions.

The suite runs `ruff` over the instruments as its lint step, configured by
`pyproject.toml` — ruff's default rules, which catch what is wrong rather than
what is unfashionable, plus E501 for line length. It is the one optional
dependency: without it the suite prints `SKIP` and counts it, rather than
quietly passing.

    pipx install ruff        # or pip install ruff

## Vendored capstone

`pylib/` holds the capstone build `m68dis.py` imports, committed rather than
ignored so a fresh clone can disassemble. It is a Linux x86-64 build, and
*Run the instruments* says what another machine does. `ostraps.py`, `reach.py`,
`citeaddr.py`, `uncited.py` and `citecheck.py --disasm` import it too.

`requirements.txt` declares its version, for Dependabot to open a pull request
when another is out. That pull request changes the one line, and the suite is
red until the copy follows it. On its branch:

1. disassemble every image of every campaign with `m68dis.py`, and run
   `ostraps.py` on each, keeping what they print;
2. `rm -r pylib`, then `pip install --no-deps --only-binary :all: --platform
   manylinux2014_x86_64 --target pylib -r requirements.txt`;
3. give the new version in the commands of this file and of `/lpeek:init`;
4. run the same as in 1 and compare. A listing that differs is a change in what
   a tool reports: a line of `CHANGELOG.md` says which instructions, and what a
   campaign does about it.

The suite compares each file of `pylib/` with the hash that the wheel's own
`RECORD` gives it. That holds against a mistake, and not against a change that
rewrites `RECORD` too.

## Credits

lpeek rests on the work of others, and includes only the first of them:

- [Capstone](https://www.capstone-engine.org/), the disassembly engine, vendored in
  `pylib/` under its BSD licence.
- [Hatari](https://www.hatari-emu.org/), the emulator of the Atari ST, STE, TT and
  Falcon, in which the original runs.
- [hatarigato](https://github.com/phileggel/hatarigato), which lets an agent use Hatari.
- [EmuTOS](https://emutos.sourceforge.io/), the free system of the Atari: a ROM image
  that the machine can start with.
- [vasm](http://sun.hasenbraten.de/vasm/), the assembler `asmbuild.py` calls.
- [Pasti](http://pasti.fxatari.com/), whose `.stx` format `stx2img.py` reads.
- [ruff](https://docs.astral.sh/ruff/), which lints the instruments.
- [Claude Code](https://claude.com/claude-code), which lpeek is a plugin of, and
  [daneel](https://github.com/phileggel/daneel), whose flow its development follows.

## Licence

[MIT](LICENSE). What is listed above keeps its own licence. Hatari, EmuTOS, vasm and
ruff are separate programs that lpeek starts or reads the output of, and none is
included here.
