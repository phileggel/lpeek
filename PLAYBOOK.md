# Reverse-engineering playbook

What the first campaign taught, written for the campaign after it.
The instruments in this repository exist to serve this method; when a tool
here looks arbitrary, the reason is below.

**Read it as method, never as fact.** Each lesson is told with the kind of
thing that went wrong, because a lesson with its example survives being
read once and a maxim does not. No example holds a value of any program:
a campaign finds its own addresses, layouts and constants in its own
binary, and one borrowed from anywhere else is the exact defect this
method exists to prevent.

**Two properties of that campaign shaped conclusions below, and a campaign
that differs on either must re-derive rather than inherit:**

- That title was **undocumented**, so a wrong rule looked wrong. Against a
  title with public technical documentation or an existing reimplementation,
  a wrong rule arrives *looking right* — the borrowed number is usually
  correct, so nothing catches the case where the source described another
  platform or version. A campaign in that position needs a marker for
  borrowed values that it treats as seriously as invented ones, named in
  `project.json`'s `untraced_markers`.
- It **held still between clicks**, which is why the pixel layer in
  point 4 below is described as the workhorse. Against a real-time title a
  frame is evidence only once the state that produced it is pinned to a
  tick and a frame index.

  When this was written that pinning was not available, and the advice was
  to lean on the state layer instead. It is available now:
  `grab_frame(at="VBL = 900")` and `grab_sequence` capture at a chosen
  frame, atomically. So the pixel layer is usable against a moving screen —
  but read the trap about stopping below before trusting any capture taken
  by an older driver, because the three reads it made were up to 24 frames
  apart and a diff against that accuses the port of a defect it does not
  have.

## The method, in the order that worked

1. **Recursive descent first, linear sweep second.** A linear listing
   misaligns around data and produces impossible instructions; recursive
   descent from known entries is ground truth. Measure coverage: tracing
   one interaction (a single click) showed every executed address was
   already known — the "unexplained" percentage was data, not code.
2. **The oracle locates, the asm decides.** Run the original in Hatari to
   find *where* a discrepancy lives, then explain it in the listing before
   changing code. A capture that disagrees with the asm means the state
   was wrong, not the game.
3. **Manufacture state, don't play to it.** Poking a record and its count
   into emulator memory is legitimate and hours cheaper than playing. The
   pokes go through the debugger fifo, which does **not** pause emulation
   unless Hatari's stdin is a tty — see the trap below; a `c` after them is
   harmless and usually a no-op. What that costs you is that the game is
   still running while the pokes land, so it can overwrite them between the
   write and the read. **Read every poke back**: a half-landed or
   overwritten write is silent, and the capture taken on top of it accuses
   the port of a defect the port does not have.
4. **Three verification layers, in rising strength:**
   - *pixel*: compose the port's frame, `grab_frame` the oracle's, diff
     (`framediff.py`). Verifies states; **blind to transitions** — two
     long flows accumulated holes that pixel diffs can never see.
     A capture is one instant and pinnable to a VBL, so a *sequence* of
     them narrows a transition; it still never explains one, and a frame
     that matches proves the screen and nothing behind it.
   - *state*: dump live memory in the save format's own block order
     (a tool of the campaign: only it knows the format), run identical
     actions both sides, byte-diff. Reaches rules no screen displays. A
     long run of the simulation matching in every byte of the game's
     objects certified the whole of it at once.
   - *ear/eye of the owner*: play sessions found what both diffs missed
     — a wrong colour cycle, a constant noise breath, an unassembled
     model. Every vague report ("weird", "too loud", "a breath") traced
     to a specific address. Take descriptions of *qualities* seriously.
5. **Audit call sites, not just engines.** Porting the sound engine
   perfectly still left most of the sites that raise a sound silent.
   Enumerate every
   caller of a ported routine and account for each.
6. **Walk paths end to end.** Unit-tested pieces compose into a flow
   nobody has walked, and a single gate reading the wrong record byte
   makes the whole flow unreachable while every piece passes. One
   scripted walk per major player path, kept as a test.
7. **When something looks like a defect, the question is what the binary
   does** — never how it should work. Bugs of the original are features
   of the port.
8. **Never let the owner's eye close a fix.** The senses are the best
   instrument for *finding* a discrepancy and the worst for confirming
   one. Tuning code until a vague report ("it looks weird", "not rightly
   assembled") goes away converges on whatever happens to look right —
   and what looks right is often several errors cancelling. One 3D view
   ran for a whole campaign on three of them: a value kept in one unit
   where the original stores it in another, an argument invented where
   the original passes a constant, and a transform applied forward where
   the original inverts it. Each was individually
   wrong; together they looked perfect, and *fixing one alone would have
   made the picture worse*. Every change that answers an eye report must
   still close with an address — or carry `INVENTED:` saying it did not.
   A citation on the routine is not a citation on the line: a diverging
   line sits under a comment naming the very routine it diverges from,
   which is what makes it invisible.
9. **Before a port is called finished, go through the public list of the
   original's known bugs**, when one exists. It is a list of questions,
   and the binary alone answers them: each entry is read again in the
   listing, then looked for in the port. A bug of the original that the
   port lacks is a departure like any other (7).

## Traps that cost real time (check these first next time)

- **Jump tables and computed dispatch**: an index scaled, added to a
  table's address and jumped through — the listing shows dead ends where
  the game shows screens. Find every pointer table early; a table of
  screen regions that carries handler addresses *proves* which handler
  serves which screen — don't infer it.
- **An ST with an empty drive never reaches the desktop, and the capture
  looks broken rather than empty.** TOS sits in its boot-sector retry —
  `$FC1548` loads a timeout counter, `$FC1566`–`$FC1572` spins on MFP GPIP
  bit 5 waiting for an FDC interrupt that never comes — and the screen
  stays uniformly colour 0. Every capture is then 32000 zero bytes, which
  is exactly what a broken capture looks like, so the day is spent on the
  pixel layer instead of on the drive. `--drive-a off` does not help.

  Boot a **blank formatted floppy**. It need not be bootable and need hold
  nothing; it only has to answer the FDC. `toolkit/tests/contract.py`
  builds one and proves the chain end to end against the GEM desktop, so
  run it first on a machine that has never launched Hatari — a desktop
  that captures cleanly says the instruments work and says nothing
  whatever about the game.

- **Whether the emulator stops depends on its stdin, and the answer is
  probably "no".** A debugger command drops Hatari into its prompt and
  holds it there only when Hatari's **stdin is a tty**. A driver run by
  hand from a terminal gets that; the same driver run from a script or a
  harness does not, because a debugger with nowhere to prompt never halts.
  Two campaigns can report opposite behaviour honestly, and the difference
  is the tty.

  Detached, measured on Hatari 2.4.1 and 2.6.1 and on two ROMs: the 200 Hz
  counter at $4BA keeps advancing after `r` and after `savebin` with no
  `c` sent, `c` makes no measurable difference, and a breakpoint counts
  its matches and carries on rather than stopping. Attached, it halts —
  and then the FIFO is not serviced at all, so break → poke → run one
  frame is undrivable from outside. **Neither mode gives you a stopped
  machine you can still talk to**, which is the trap; check liveness
  against $4BA before believing either.

  The way out is neither: a breakpoint that carries **its own command
  file**. `b <cond> :once :trace :file <cmds>` runs the file on hit and
  continues *without* entering the debugger, so it needs no terminal, and
  the machine is stopped for the whole file. Measured across a
  32000-byte dump: zero ticks, against 97 for the same reads sent down
  the FIFO. That is what makes a capture atomic, and `VBL`, `HBL` and
  `LineCycles` are breakpoint variables, so it also pins *when* — which
  is what §4 above asks for. `toolkit/hatari.py`'s `grab_frame` and
  `grab_sequence` do this; `toolkit/tests/liveness.py` re-measures the
  whole claim against whatever emulator you have. Needs Hatari ≥ 2.3.0,
  for the debugger's `screenshot` command — the `:file` breakpoint option
  itself is 1.5.0.
- **Never infer control flow from a memory byte after the fact.** A byte
  that changed may be written by several paths, and a byte that "already
  holds the expected value" may simply ship that way — one such byte
  shipped already holding exactly what the routine under test writes. Poke a
  sentinel first, or profile; three conclusions in a row were wrong here
  before a sentinel settled it in one run.
- **Embedded variables inside code space.** Position-independent modules
  keep their globals between routines; a listing decodes them as
  instructions. If offsets off a base register land inside "code", they
  are variables. Their *file bytes are the initial state* — never assume
  zero.
- **Read-modify-write shared registers.** A "constant" read from code
  space may be the output image itself (a sound mixer did this). If a merge
  makes no sense with the file byte, ask what wrote it last frame.
- **Parallel arrays vs records.** Coordinates lived in one array for each
  axis, walked in step; reading them as packed records scrambled every
  model. Find the walking pointer's increment before assuming a layout.
- **One constant can be the whole bug.** Two routines that looked alike
  each loaded a focal length of its own — every formula was right and the
  picture wrong.
  Read every data word a routine loads; never reuse a constant because
  it worked elsewhere.
- **Half-pixel x conventions**: plot routines that halve x (`lsr` on the
  way to the screen) make correct coordinates look doubly wrong.
- **Sign-magnitude numbers**: a top bit that is a sign flag, and not
  two's complement, at a width that can change from one table to the
  next. Unsigned compares that "run while smaller"
  wrap intentionally — port the wrap.
- **Original off-by-ones are load-bearing** (a copy loop that runs past
  its block saves one record more than the structure holds).
  Byte-compatibility means keeping them.
- **Interface state vs simulation state.** A field of the interface, such
  as which screen is shown, is saved with the game; the port need not
  model it, but the save
  format must carry it byte-perfectly.

The next four pass the tests, the citation checks and the reviews: the
routine is cited, and a line under the citation still departs from it.

- **A state worked out again instead of kept.** The original saves a
  value in one place and restores it later; a port that derives it from
  another word agrees everywhere but in the one corner where the two
  part. Read every variable that is stored in one routine and read back
  in another, and keep what the original keeps.
- **A test that checks the side effect, not what is seen.** A routine
  that draws a picture half-way through and waits for the screen can be
  ported with the picture drawn where nobody sees it, and a test that
  checks only that the random seed has moved passes over that. List
  every call that shows a picture, and test the picture.
- **A limit proved on the data as shipped.** "This chain is never longer
  than that, because no shipped record holds more" is a fact about the
  disk and not about the game: play can make the chain longer, and the
  port stops where the original carries on. A departure justified by the
  data must also hold for everything play can do to that data.
- **A guard added after half of the work.** Where the original has no
  bounds check, a port that stops on one has already departed; a port
  that stops after it has changed two tables leaves a state the original
  never had. A guard the original lacks goes before the first write.

## The reusable kit and what it is for

- `hatari.py` — launch (grab/sound switches), fifo writes (**one command
  per open**: seven `w` lines in a batch landed six, four landed two, and
  always in silence — a record poked half-old/half-new reads as a port
  defect, once as hundreds of differing pixels that were really a
  record's zeroed fields; >64-arg debugger writes silently drop, chunk at
  32),
  keypress, disk insert, `grab_frame` (.idx = 64000 indices + palette),
  savebin, symbols/tracing. Execution coverage is `exectrace.py`: the
  profiler *enables* over the FIFO but cannot be *read back* over it — a
  `profile save` sent that way reports "0 (of active 0)" and writes a
  well-formed header with an empty body, which reads as
  measured-and-clean rather than as a failure. Any `hatari-debug` command
  also discards what has been collected so far, keypress, shortcut and
  option commands do not, and whether that is what the read reports is
  undetermined. A breakpoint carrying its own `:file` does
  record — its disassembly goes to Hatari's stdout, and the file it saves
  holds only the header and gap markers.
- `memory.py` — dump/peek with the savebin race handled.
- `framediff.py` — indexed-frame diff with text-row summaries.
- Hatari's own AVI recorder (fifo `hatari-shortcut recanim`) captures
  frames *and* YM sound in sync — the single most valuable artefact of
  the campaign: play sessions became scrubbable, measurable references
  (frame-rate measurement, palette flashes, firing frames, pitch checks
  by zero-crossing).

## Worth building before the next game

- **A module mapper**: given a base register and a blob, separate code
  from embedded variables by tracing offset accesses; emit a field map.
  (One music driver's decode was mostly this, done by hand.)
- **A pointer-table walker**: name each table's targets and seed them as
  entries of the walk (tables of screen regions, of screens and of
  commands, and jump tables, were all found by grep and resolved by
  hand).
- **A generic YM renderer** (one port's sound-chip model): register-image in,
  samples out — lift it here for listening to any recovered
  driver before porting the game around it.
- **An end-to-end walker harness**: player paths as scripted click
  sequences runnable against both the oracle and the port.

A want is not a task. Each of these becomes an issue when
a campaign states what it was doing when it hit the limit, and an issue
closed as `wontfix` is one ruled out. The dump of live memory in a save
format's order stays a campaign's tool: a campaign that reads its spans
from the basepage at run time cannot declare them as data.

## The one-line summary

Read the data words, trust the binary over every inference, verify with
the original running beside you, and let the owner's senses find what
the diffs cannot.
