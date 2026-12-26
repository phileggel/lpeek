---
name: init
description: Sets up what a port with lpeek needs - the programs of this machine (Hatari, hatarigato, vasm, a ROM image) and the project of the port (the instruments mounted at toolkit/, re/project.json) - proposing one step at a time and doing none without a yes. Run again, it checks and changes nothing. Use when a port starts, on a new machine, or when a tool says that something is missing.
---

# Set up a port

It looks first, and proposes after. Nothing is installed, downloaded, written or
committed before the owner's yes to that step, and no step uses `sudo` by itself: a
command that needs it is given to the owner to run.

## 1. Where

The project of the port is the git repository the session is in:
`git rev-parse --show-toplevel`. With none, stop and say so: lpeek reads what git
tracks, and a folder that is no repository has nothing for it to read.

## 2. Look

Run each check and keep its answer. A program that is missing is a finding, not an
error.

| What | How it is found | It serves |
|---|---|---|
| Python 3.7 or later | `python3 --version` | every instrument |
| git | `git --version` | every instrument that reads the project |
| Hatari | `"${HATARI:-hatari}" --version` | the original, running. hatarigato needs 2.6.1 or later; the instruments that drive it themselves need 2.3.0 |
| hatarigato | a tool named `mcp__hatarigato__start` in this session, or `claude mcp get hatarigato` | driving Hatari: starting it, freezing it, reading its memory, capturing what a program does |
| vasm | `command -v "${VASM:-vasmm68k_mot}"`. It is not run to ask its version: with no source it still writes an `a.out` where it stands | `asmbuild.py`: a decoded module assembles back to the same bytes. Without it that check is skipped, and says so |
| A ROM image | ask the owner where it is | starting the machine. It is never committed to a repository that is public |
| Capstone | `python3 -c "import sys; sys.path.insert(0, 'toolkit/pylib'); import capstone"`, once the instruments are mounted | `m68dis.py`, and what is built on it. The copy in `toolkit/pylib/` is a Linux x86-64 build |
| The instruments | `git submodule status toolkit`, or `re/toolkit` | everything below |
| The project's configuration | `re/project.json`, `re/images.json` | every instrument that asks the project something |

## 3. Say what was found

One line for each: what is there and at which version, what is missing, what is too
old. Then the steps that would set up the rest, in the order below, each with the
command it would run. Ask for the yes to each step alone.

## 4. The steps

Only those a finding calls for.

- **Hatari**: the distribution's package, or its source from
  <https://www.hatari-emu.org/>. Say which version the package would give before it
  is installed: a distribution may carry one older than 2.6.1.
- **hatarigato**: the archive of its latest release, from
  <https://github.com/phileggel/hatarigato/releases/latest>, unpacked where the owner
  says. Then, in the project: `claude mcp add --scope project hatarigato -- <path>`.
- **vasm**: its source from <http://sun.hasenbraten.de/vasm/>, built with
  `make CPU=m68k SYNTAX=mot`, which gives `vasmm68k_mot`. Its licence allows a use
  that is not commercial: say so, and let the owner decide.
- **A ROM image**: [EmuTOS](https://emutos.sourceforge.io/) is free, and is
  downloaded on a yes. A ROM of the Atari's own system is never downloaded: the owner
  provides the one they have a right to.
- **Capstone on another architecture**: `pip install --upgrade --target toolkit/pylib capstone`. Without `--upgrade`, pip leaves the folder that is there.
- **The instruments**: `git submodule add https://github.com/phileggel/lpeek toolkit`.
- **The configuration**: copy `toolkit/templates/project.json` to `re/project.json`.
  It is a starting point: `toolkit/templates/README.md` says what always needs
  editing, and an unedited copy refuses in every tool that reads it, which is what it
  is for. `re/images.json` is the project's to write: it says which file is loaded at
  which address.

Never write a title, an address or a path of the game into anything of `toolkit/`:
what the project knows goes in its `re/`.

## 5. Check, and say what is left

Run the checks of step 2 again and give the same table, with what changed. Then what
only the owner can do: the ROM image, the keys of `re/project.json`, a program that
needed `sudo`.

Run on a project that is already set up, the skill ends at step 3: it says that each
piece is there, and changes nothing. A file that exists is never written again.
