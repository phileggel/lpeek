#!/usr/bin/env python3
"""Lists what a walk of the program reaches and the port never cites.

    uncited [--run N]

The citation checks go from a citation to the binary and say whether
what is cited is right. This one goes the other way: it walks the
program from its entry points and lists what no file of `rule_paths`
cites:

    each routine, with its size and its callers. A routine is cited when
    an address anywhere inside one of its instructions is.

    each variable the walked code both stores and reads back, with the
    instructions that do. A variable is an address an instruction names
    outright, cited as that address in the four to eight digits the
    citation checks read, or a displacement off a base register, cited
    as the original writes it: `-$10(a4)`.

    each run of `--run` instructions or more, thirty-two unless said,
    that holds no cited address inside a routine that is cited: the part
    of a routine a port can skip while citing its entry. A run goes on
    over bytes the walk never read and nothing cites.

What is left out on purpose is classed in the campaign's `uncited.json`,
found through `state.py`, each entry with its reason:

    {"routines":  {"$00300060": "dead: nothing calls it after the loader"},
     "variables": {"-$10(a4)": "system: the disk retry count"},
     "runs":      {"$00300100-$0030013E": "protection"}}

An entry is named as the report prints it, a run by its first and last
instruction: one that has grown or shrunk since it was classed is
another run, and is listed. A classed entry is not listed, and the
verdict counts those it would have listed. One with no reason, and one
named twice, is refused; one that classes nothing the walk found is
named at the end.

The campaign's `project.json` supplies what varies per game:

    entry_points   the addresses the walk starts from, as `$`-hex: where
                   the program starts, each interrupt handler it installs,
                   each routine it reaches only through a table. The walk
                   follows calls and jumps whose target the bytes state,
                   so what it lists is only as complete as this list.
    base_register  optional: the address registers the program keeps on
                   its variables, as `["a4"]`, each taken to hold one
                   value in every image. Without it only the variables
                   at an address are listed, and the report says the
                   others were not looked for.
    register_values
                   optional: the value an address register holds wherever
                   the program calls through it, as `{"a5": "$00012000"}`.
                   Each `jsr d16(a5)` and `jmp d16(a5)` is then followed
                   as a call. Where it reaches a `jmp` to a routine, a slot
                   of a table, the routine is what is called, and what an
                   entry point or a citation there names. Without it those
                   calls are among the ones the program computes.
    rule_paths     the port, as `citecheck` and `invented` read it.

**The list is of what the walk reached, never of the program.** The
verdict says how many bytes of the images the walk covered. An image
holds data too, so the share never reaches a hundred, and a low one is
the warning: a program that calls through a table is walked a
few routines deep from its start, and everything behind the table is
missing from the list, cited or not, until its addresses are entry
points. The report ends with what it cannot see: the share of each
image it covered, the calls whose target the program computes, counted
by form, the spelling in which a variable through a base register
counts as cited, the operands through a register that is no base, and
the variables it saw only stored or only read.

A `$`-hex number in the port that is a value and happens to fall inside
a routine, or on a variable, cites it. `citeaddr:value` beside the
number says it is no address, as it does for `citecheck`.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reach  # noqa: E402
import state  # noqa: E402
from citecheck import check_rule_paths, cited  # noqa: E402
from invented import sources  # noqa: E402
from xrefs import (DATA_EA, MANIFEST, _ea_words, _forms,  # noqa: E402
                   load_images, parse_addr)

# What the walk stops at because the program computes the target, told
# from where it stops because the bytes are wrong for it.
COMPUTED = ("jsr ", "jmp ")
# A displacement off a register, as the original writes it: its sign,
# its digits and the register's number.
DISPLACED = r"\$([0-9A-Fa-f]{1,4})\([aA]([%s])\)"
SECTIONS = ("routines", "variables", "runs")


def _direct():
    """`{opword: [(mode, words before the operand, direction)]}` for the
    operands that state their address: absolute short, absolute long and
    `d16(pc)`.

    Built from the description of the opcode map that `xrefs` holds, so a
    family it knows for one mode is known here for these. That description
    gives the program counter forms a 68000 lacks, a destination among
    them. They are never met: only an instruction the walk decoded is
    looked up here.
    """
    table = {}
    for mode, ea in (("w", 0o70), ("l", 0o71), ("pc", 0o72)):
        for word, ext, how, _ in _forms(ea):
            table.setdefault(word, []).append((mode, ext, how))
    # MOVE to an absolute address: the source's own words come first.
    for op, size in ((1, "b"), (3, "w"), (2, "l")):
        for smode in range(8):
            for sreg in range(8):
                if (smode == 1 and size == "b") or (smode == 7 and sreg > 4):
                    continue
                for mode, dreg in (("w", 0), ("l", 1)):
                    table.setdefault(
                        op << 12 | dreg << 9 | 7 << 6 | smode << 3 | sreg,
                        []).append((mode, _ea_words(smode, sreg, size),
                                    "WRITE"))
    return table


DIRECT = _direct()


def listed():
    """`[(load, bytes, name)]`, every image of the manifest: one that is
    listed and not on disk is a part of the program that no report made
    from the rest would name."""
    found = sorted((load, data, path.name)
                   for path, load, data in load_images(None))
    named = len(json.loads(MANIFEST.read_text())["images"])
    if len(found) != named:
        raise SystemExit(
            f"{MANIFEST.name} lists {named} image(s) and {len(found)} "
            "could be read.\n  Refusing to walk part of the program: the "
            "routines of the rest would be\n  missing from the list, and "
            "nothing in it would say so.")
    for _, data, name in found:
        if not data:
            raise SystemExit(f"{name} holds no byte.\n  Refusing to walk: "
                             "an image with nothing in it is no part of a "
                             "program,\n  and the manifest says it is one.")
    return found


def images():
    """The images `listed` gives, no two sharing an address. Overlays share
    addresses by construction, and an entry point in a shared range would
    be walked in whichever image came first."""
    found = listed()
    for (lo, data, a), (hi, _, b) in zip(found, found[1:]):
        if hi < lo + len(data):
            raise SystemExit(
                f"{a} and {b} share addresses from ${hi:08X}.\n"
                "  Refusing to walk: an address there is in two programs, "
                "and nothing here\n  can say which one an entry point means.")
    return found


def entries(held):
    """`entry_points` as addresses, each one even and inside an image."""
    out = []
    for text in state.config("entry_points"):
        try:
            addr = parse_addr(text)
        except (AttributeError, ValueError):
            raise SystemExit(f"entry_points: {text!r} is not an address.")
        if addr & 1:
            raise SystemExit(f"entry_points: ${addr:08X} is odd, and no "
                             "instruction starts at an odd address.")
        if reach.image_of(held, addr) is None:
            raise SystemExit(f"entry_points: ${addr:08X} is in no image of "
                             "images.json, so nothing can be walked from it.")
        out.append(addr)
    if not out:
        raise SystemExit("entry_points is empty, so nothing would be walked "
                         "and nothing listed.")
    return out


def bases():
    """The registers `base_register` names, as their numbers."""
    found = set()
    for text in state.optional("base_register"):
        if not re.fullmatch("[aA][0-7]", str(text)):
            raise SystemExit(f"base_register: {text!r} is not an address "
                             "register, a0 to a7.")
        found.add(int(text[1]))
    return found


def register_values(held):
    """`register_values` as `{number: address}`, each address in an image
    or near enough for a displacement to reach one."""
    found = {}
    for name, text in state.optional("register_values", dict).items():
        if not re.fullmatch("[aA][0-7]", name):
            raise SystemExit(f"register_values: {name!r} is not an address "
                             "register, a0 to a7.")
        try:
            value = parse_addr(text)
        except (AttributeError, ValueError):
            raise SystemExit(f"register_values: {name} holds {text!r}, "
                             "which is not an address.")
        if int(name[1]) in found:
            raise SystemExit(f"register_values: {name} is given twice.")
        if not any(load - 0x7FFF <= value < load + len(data) + 0x8000
                   for load, data in held):
            raise SystemExit(f"register_values: from ${value:08X} in {name}, "
                             "no displacement reaches an image.")
        found[int(name[1])] = value
    return found


def displacement(match):
    """`(register, displacement)` from a match of a sign and `DISPLACED`."""
    disp = int(match.group(2), 16)
    if match.group(1):
        disp = -disp
    elif disp > 0x7FFF:
        disp -= 0x10000
    return int(match.group(3)), disp


def citations(based):
    """What the files of `rule_paths` cite: addresses, and displacements
    off a base register as `(register, displacement)`.

    An address is the `$`-hex token the citation checks read. One above
    `$FFFF7FFF` is a short address as a listing prints it, its top
    sixteen bits filled, and is the twenty-four bits the bus carries. No
    other token is folded: eight digits are a constant far more often
    than an address with bits the bus drops.

    A displacement is written as the original writes it, `-$10(a4)`, or
    as the sixteen bits it is, `$FFF0(a4)`. It is no address: read as one,
    the second would cite whatever stands at `$FFF0`. A dash after a word
    or a bracket joins two things and is no sign.
    """
    through = re.compile(r"((?<![0-9A-Za-z)])-)?" + DISPLACED
                         % "".join(map(str, sorted(based)))) if based else None
    found, off = set(), set()

    def displaced(match):
        off.add(displacement(match))
        # What is left stands between a value marker and the token before
        # it, as the displacement did.
        return "(a)"

    for path in sources():
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            print(f"; not read: {path}", file=sys.stderr)
            continue
        if through:
            text = through.sub(displaced, text)
        for token in cited(text):
            value = int(token[1:], 16)
            found.add(value & 0xFFFFFF if value > 0xFFFF7FFF else value)
    return found, off


def operands(programs, walked, based):
    """What the walked instructions store and read, as `(sites, unseen)`.

    `sites` is `{variable: (stores, reads)}`, a variable being an address
    or a `(register, displacement)`. `unseen` counts the `d16(aN)`
    operands through a register that is no base: what they reach depends
    on a value no byte holds.

    Direction is the opcode's: an instruction that changes what is there
    both stores and reads. `lea` and `pea` take an address and touch
    nothing, so they are neither.
    """
    sites, unseen = {}, Counter()
    for addr in sorted(walked.owner):
        load, data = reach.image_of(programs, addr)
        code = data[addr - load:addr - load + walked.steps[addr].size]
        op = int.from_bytes(code[:2], "big")
        met = []
        for reg, ext, how, _ in DATA_EA.get(op, ()):
            if how in ("READ", "WRITE", "RMW"):
                if reg not in based:
                    unseen[reg] += 1
                elif len(code) >= 4 + ext * 2:
                    met.append(((reg, int.from_bytes(
                        code[2 + ext * 2:4 + ext * 2], "big", signed=True)),
                        how))
        for mode, ext, how in DIRECT.get(op, ()):
            at, wide = 2 + ext * 2, 4 if mode == "l" else 2
            if how in ("READ", "WRITE", "RMW") and len(code) >= at + wide:
                value = int.from_bytes(code[at:at + wide], "big",
                                       signed=mode != "l")
                if mode == "pc":
                    value += addr + at
                # A 68000 puts twenty-four bits on the bus.
                met.append((value & 0xFFFFFF, how))
        for variable, how in met:
            stores, reads = sites.setdefault(variable, ([], []))
            if how != "READ":
                stores.append(addr)
            if how != "WRITE":
                reads.append(addr)
    return sites, unseen


def spelled(variable):
    """A variable as a port cites it."""
    if isinstance(variable, tuple):
        reg, disp = variable
        return "%s$%X(a%d)" % ("-" if disp < 0 else "", abs(disp), reg)
    return "$%08X" % variable


def once(pairs):
    """A JSON object as a dict, refused where a name is written twice:
    read as the last one, the first would never be looked at."""
    names = [name for name, _ in pairs]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"{name!r} is written twice")
    return dict(pairs)


# How each section names an entry: what the report prints is one such name.
ADDRESS = r"\$([0-9A-Fa-f]{1,8})"
NAMED = {
    "routines": (ADDRESS, "an address"),
    "variables": ("(-?)" + DISPLACED % "0-7" + "|" + ADDRESS,
                  "an address or a displacement off a register"),
    "runs": (ADDRESS + "-" + ADDRESS,
             "a run, its first and last instruction as $first-$last"),
}


def entry_of(section, name):
    """The entry a name stands for, or None where it is no such name."""
    match = re.fullmatch(NAMED[section][0], name)
    if not match:
        return None
    if section == "runs":
        return int(match.group(1), 16), int(match.group(2), 16)
    if section == "variables" and match.group(2):
        return displacement(match)
    return int(match.group(match.lastindex), 16)


def shown(section, entry):
    """An entry as the report prints it."""
    if section == "runs":
        return "$%08X-$%08X" % entry
    return spelled(entry)


def classes():
    """`{section: {entry: reason}}` from the campaign's `uncited.json`,
    every section present, or a refusal.

    No file is nothing classed. A file that is there is held to its
    shape: an entry under a section this does not know, or named so that
    it matches nothing, would class nothing and say nothing.
    """
    where = state.path("uncited.json")
    try:
        doc = json.loads(where.read_text(), object_pairs_hook=once)
    except FileNotFoundError:
        doc = {}
    except (OSError, ValueError) as why:
        raise SystemExit(f"cannot read {where}:\n  {why}")
    found = {section: {} for section in SECTIONS}
    if not isinstance(doc, dict):
        raise SystemExit(f"{where} must be an object of "
                         f"{', '.join(SECTIONS)}.")
    for section, entries in doc.items():
        if section not in found:
            raise SystemExit(f"{where}: {section!r} is not one of "
                             f"{', '.join(SECTIONS)}.")
        if not isinstance(entries, dict):
            raise SystemExit(f"{where}: {section!r} must be an object of "
                             "entries, each with its reason.")
        for name, reason in entries.items():
            entry = entry_of(section, name)
            if entry is None:
                raise SystemExit(f"{where}: {section} {name!r} is not "
                                 f"{NAMED[section][1]}.")
            if not isinstance(reason, str) or not reason.strip():
                raise SystemExit(f"{where}: {section} {name!r} has no "
                                 "reason.\n  An entry is left out for a "
                                 "reason somebody can read.")
            if entry in found[section]:
                raise SystemExit(f"{where}: {section} {name!r} names an "
                                 "entry that is already there.")
            found[section][entry] = reason
    return found


def runs(walked, quoted, addresses, held_by):
    """`{(first, last): (instructions, routine)}`: each stretch of
    instructions, in a cited routine, with no cited address inside any
    of them.

    A run goes on over bytes the walk never read and nothing cites, a
    table in the middle of a routine. It ends where a cited address
    stands, or an instruction of another routine: what a routine reaches
    is not always in one piece.
    """
    bodies = {}
    for addr, entry in walked.owner.items():
        if entry in quoted:
            bodies.setdefault(entry, []).append(addr)
    found = {}
    for entry, body in bodies.items():
        run, after = [], None
        # A cited instruction is in no run. Its bytes end one, as do those
        # of another routine, even inside an instruction of this one:
        # two instructions may share theirs.
        free = [addr for addr in sorted(body) if addresses.isdisjoint(
            range(addr, addr + walked.steps[addr].size))]
        for addr in free + [None]:
            if addr is None or any(
                    byte in addresses or held_by.get(byte, {entry}) != {entry}
                    for byte in range(after or addr, addr)):
                if run:
                    found[run[0], run[-1]] = (len(run), entry)
                run = []
            if addr is not None:
                run.append(addr)
                after = addr + walked.steps[addr].size
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", type=int, default=32, metavar="N",
                        help="the instructions without a citation that "
                             "make a run worth listing (32)")
    least = parser.parse_args().run
    if least < 1:
        parser.error("--run takes a number of instructions, one or more")
    check_rule_paths(state.root())
    held = images()
    programs = [(load, data) for load, data, _ in held]
    starts = entries(programs)
    based = bases()
    values = register_values(programs)
    left = classes()
    walked = reach.walk(programs, starts, values)
    held_by = reach.spans(walked)
    addresses, displacements = citations(based)
    quoted = set().union(*(held_by.get(addr, ()) for addr in addresses))
    sizes, covered = Counter(), Counter()
    for byte, routines in held_by.items():
        sizes.update(routines)
        covered[reach.image_of(programs, byte)[0]] += 1
    # A slot is walked, and in no routine: it adds nothing to the size of
    # the one behind it, and its address is another name of it.
    apart = set()
    for slot, routine in walked.slots.items():
        held_here = set(range(slot, slot + walked.steps[slot].size))
        if held_here & addresses:
            quoted.add(routine)
        apart |= held_here - held_by.keys()
    for byte in apart:
        covered[reach.image_of(programs, byte)[0]] += 1
    # What nothing cites, by section, before the campaign's classes.
    sites, unseen = operands(programs, walked, based)
    # A variable is what the program keeps: stored somewhere and read back.
    kept = sorted((v for v, (stores, reads) in sites.items()
                   if stores and reads),
                  key=lambda v: (isinstance(v, int), v))
    stretches = runs(walked, quoted, addresses, held_by)
    uncited = {
        "routines": [r for r in sorted(walked.callers) if r not in quoted],
        "variables": [v for v in kept
                      if v not in (displacements if isinstance(v, tuple)
                                   else addresses)],
        "runs": sorted(run for run, (count, _) in stretches.items()
                       if count >= least),
    }
    listed = {section: [e for e in found if e not in left[section]]
              for section, found in uncited.items()}
    # A classed run shorter than `--run` is there, and only not asked for.
    idle = [(section, entry) for section in SECTIONS
            for entry in left[section]
            if entry not in (stretches if section == "runs"
                             else uncited[section])]

    for entry in listed["routines"]:
        callers = walked.callers[entry]
        print("  $%08X  %5d bytes  %s" % (
            entry, sizes[entry],
            "called from " + ", ".join("$%08X" % c for c in callers)
            if callers else "an entry point, with no call the walk followed"))
    for variable in listed["variables"]:
        stores, reads = sites[variable]
        print("  %-12s  stored at %s; read at %s" % (
            spelled(variable), ", ".join("$%08X" % a for a in stores),
            ", ".join("$%08X" % a for a in reads)))
    for run in listed["runs"]:
        print("  %s  %5d instructions, in the routine at $%08X"
              % ((shown("runs", run),) + stretches[run]))

    total = sum(len(data) for _, data, _ in held)
    print("uncited: %d of %d routine(s) and %d of %d variable(s) the walk "
          "reached are cited nowhere\n  under rule_paths, and %d run(s) of "
          "%d instructions or more hold no citation in a cited\n  routine, "
          "over %d of %d bytes of the images (%.1f%%)"
          % (len(listed["routines"]), len(walked.callers),
             len(listed["variables"]), len(kept), len(listed["runs"]), least,
             sum(covered.values()), total,
             100.0 * sum(covered.values()) / total))
    hidden = [len(uncited[s]) - len(listed[s]) for s in SECTIONS]
    if any(hidden):
        print("  %d more are classed in uncited.json, and not listed: %d "
              "routine(s), %d variable(s), %d run(s)"
              % ((sum(hidden),) + tuple(hidden)))

    print("\nWhat this cannot see:")
    print("  Whatever the walk did not reach, from %d entry point(s). It "
          "covered:" % len(starts))
    for load, data, name in held:
        print("  %6.1f%%  %s" % (100.0 * covered[load] / len(data), name))
    for reg, value in sorted(values.items()):
        through = [here for here in walked.steps.values()
                   if here.through == reg]
        print("  %d call(s) or jump(s) go through a%d, taken to hold "
              "$%08X at each." % (len(through), reg, value))
    computed = Counter(why for _, why in walked.blind
                       if why.startswith(COMPUTED))
    if computed:
        print("  %d call(s) or jump(s) whose target the program computes. "
              "What only they reach is\n  not in the list above, cited or "
              "not, until its address is an entry point:"
              % sum(computed.values()))
        for why, n in sorted(computed.items()):
            print("  %7d  %s" % (n, why))
    for at, why in walked.blind:
        if not why.startswith(COMPUTED):
            # The walker names the word it could not read, and the
            # instruction whose target or whose end it could not take.
            print("  $%08X %s %s, and the walk stopped there" % (
                at, "is" if why in (reach.DATA, reach.CUT) else "leads to",
                why))
    if based:
        print("  A variable through a base register counts as cited only "
              "as -$10(aN) or $FFF0(aN):\n  one the port names by a "
              "symbol, by its address or in another spelling is listed.")
    else:
        print("  project.json has no base_register: a variable through "
              "a register was not looked for.")
    if unseen:
        print("  %d operand(s) through a register that is no base, and "
              "whatever they keep:" % sum(unseen.values()))
        for reg, n in sorted(unseen.items()):
            print("  %7d  d16(a%d)" % (n, reg))
    print("  Half a variable: %d stored and never read, %d read and never "
          "stored. The other\n  half may stand in code the walk did not "
          "reach." % (
              sum(1 for stores, reads in sites.values() if not reads),
              sum(1 for stores, reads in sites.values() if not stores)))
    print("  A variable reached through (an), an index, or a register its "
          "base was copied to.")
    print("  A trap is taken to come back and a return to go to its "
          "caller, which no byte says.")
    if idle:
        print("  %d entr(ies) of uncited.json class nothing listed: %s"
              % (len(idle), ", ".join(
                  "%s %s" % (section, shown(section, entry))
                  for section, entry in idle)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
