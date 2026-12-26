"""`callpath`: the callers and the callees of a routine, and the way between
two addresses.

Its own campaign, on a program small enough to read here.
"""

import json
import shutil
import unittest

from support import KIT, Suite

# $40000  bsr.w $40010
# $40004  jsr 4(a5)          through the slot, to $40020
# $40008  rts
# $4000A  nop                nothing goes here
# $4000C  bsr.s $40010
# $4000E  rts
# $40010  bsr.s $40018
# $40012  bra.s $40020       a call that does not come back
# $40014  rts, nop
# $40018  beq.s $4001C
# $4001A  rts
# $4001C  bsr.s $40010       back to where it comes from
# $4001E  rts
# $40020  rts
# $40022  beq.s $40026       nothing goes here either
# $40024  rts
# $40026  jsr (a0)
# $40028  bsr.s $40020
# $4002A  rts
CODE = bytes.fromhex(
    "6100000E" "4EAD0004" "4E75" "4E71" "6102" "4E75"
    "6106" "600C" "4E75" "4E71" "6702" "4E75" "61F2" "4E75"
    "4E75" "6702" "4E75" "4E90" "61F6" "4E75")
# $50000  the base of the table; $50004  jmp $40020.l
TABLE = bytes.fromhex("4E714E71" "4EF900040020")
# $60000  bsr $60008, bsr $6000E, rts
# $60008  bsr $6000E, rts    two levels down by here, and one by the other
# $6000E  bsr $60014, rts
# $60014  rts
DEEP = bytes.fromhex("6106610A4E754E71" "61044E754E71" "61044E754E71" "4E75")
IMAGES = {"deep.bin": (0x60000, DEEP), "code.bin": (0x40000, CODE),
          "table.bin": (0x50000, TABLE)}


class TestCallpath(Suite):

    def built(self, mount="flat", **project):
        camp = self.campaign(
            mount, project=json.dumps(project or
                                      {"register_values": {"a5": "$50000"}}),
            images=json.dumps({"images": [
                "%s@%#x" % (n, load) for n, (load, _) in IMAGES.items()]}))
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        for name, (_, data) in IMAGES.items():
            (camp.root / name).write_bytes(data)
        return camp

    def says(self, what, args, want, status=0, mount="flat", **project):
        got, out = self.built(mount, **project).tool("callpath.py", *args)
        self.check(what, want, out, 0 if got.returncode == status else 1)

    def test_what_it_calls(self):
        for mount in ("flat", "nested", "plugin"):
            self.says(f"callpath goes down the calls ({mount})",
                      ("$40000", "--callees", "3"),
                      "$00040000\n"
                      "    $00040010  at $00040000\n"
                      "        $00040018  at $00040010\n"
                      "            $00040010  at $0004001C  (opened elsewhere)\n"
                      "        $00040020  at $00040012\n"
                      "    $00040020  at $00040004\n"
                      "; 0 stop(s) in the 4 routine(s)", mount=mount)
        self.says("...as far as asked", ("$40000", "--callees", "1"),
                  "$00040000\n    $00040010  at $00040000\n"
                  "    $00040020  at $00040004\n;")
        self.says("...opening each where it is the nearest",
                  ("$60000", "--callees", "2"),
                  "$00060000\n"
                  "    $00060008  at $00060000\n"
                  "        $0006000E  at $00060008  (opened elsewhere)\n"
                  "    $0006000E  at $00060002\n"
                  "        $00060014  at $0006000E\n;")
        self.says("...and names what it cannot follow",
                  ("$40022", "--callees", "1"), "$00040026  jsr (a0)")

    def test_who_calls_it(self):
        self.says("callpath goes up the calls", ("$40018", "--callers", "2"),
                  "$00040018\n"
                  "    $00040010  at $00040010\n"
                  "        $00040018  at $0004001C  (opened elsewhere)\n"
                  "        code from $00040000, which the walk does "
                  "not reach,  at $00040000\n"
                  "        code from $0004000A, which the walk does "
                  "not reach,  at $0004000C\n"
                  "; 1 call(s) and jump(s) whose target the program computes: "
                  "any may lead there\n;   $00040026  jsr (a0)\n")
        self.says("...says that one may be data",
                  ("$40018", "--callers", "2"),
                  "a caller above may be text or\n;   a table")
        self.says("...and that one further up may be missing",
                  ("$40018", "--callers", "2"),
                  "NOT seen, where neither the walk nor the decoding comes "
                  "to it: a call through a\n;   slot of a jump table, and "
                  "any call to another address than $00040018\n")
        self.says("...through a table, and past a branch",
                  ("$40020", "--callers", "1"),
                  "$00040020\n"
                  "    $00040010  at $00040012\n"
                  "    code from $00040000, which the walk does not reach,  "
                  "at $00040004\n"
                  "    code from $00040022, which the walk does not reach,  "
                  "at $00040028\n;")
        self.says("...from the entry points", ("$40020", "--callers", "1"),
                  "    $00040000  at $00040004\n",
                  entry_points=["$40000"], register_values={"a5": "$50000"})
        self.says("...and from inside a routine",
                  ("$4001A", "--callers", "1"),
                  "$0004001A is in $00040018\n$00040018\n    $00040010")

    def test_the_way_from_one_to_another(self):
        self.says("callpath gives the way", ("$40000", "$4001A"),
                  "$00040000\n    at $00040000, to $00040010\n"
                  "    at $00040010, to $00040018\n"
                  "; $0004001A is in the last of these. No way takes fewer "
                  "calls: there may be others.\n; Each call and each `trap` on "
                  "it is taken to come back")
        self.says("...says none where every call is resolved",
                  ("$40010", "$40000"),
                  "none by a call, a jump or a branch: from $00040010 "
                  "they reach 2 routine(s)",
                  1)
        self.says("...which is not to say that nothing leads there",
                  ("$40010", "$40000"), "NOT seen: a routine whose address is "
                  "put in a vector", 1)
        self.says("...and UNKNOWN where one is not", ("$40022", "$40000"),
                  "UNKNOWN: no path from $00040022 to $00040000", 1)
        self.says("...which a table without its register is",
                  ("$40000", "$40022"), "$00040004  jsr d16(a5)", 1,
                  rule_paths=[])

    def test_a_slot_of_a_table_is_the_routine_it_leads_to(self):
        self.says("callpath gives a slot the callers of its routine",
                  ("$50004", "--callers", "1"),
                  "; $00050004 is a slot of a table, to $00040020\n"
                  "$00040020\n"
                  "    $00040010  at")
        self.says("...and the way to a slot", ("$40000", "$50004"),
                  "at $00040004, to $00040020\n")
        self.says("...or from one", ("$50004", "$40020"),
                  "$00050004\n; $00040020 is in the last of these.")
        # $40004 jmp $4000A; $4000A jsr 4(a5); bsr $40012; rts; $40012 rts
        self.alone("...and what a slot calls, itself too",
                   "4E714E714EF90004000A4EAD000461024E754E75",
                   ("$40004", "--callees", "1"),
                   "$0004000A\n    $0004000A  at $0004000A  (opened "
                   "elsewhere)\n"
                   "    $00040012  at $0004000E\n;",
                   register_values={"a5": "$40000"})
        # $40000 jsr 8(a5); $40008 jmp 12(a5); $4000C jmp $40012; $40012 rts
        self.alone("...and a slot that leads to another",
                   "4EAD00084E754E714EED000C4EF9000400124E75",
                   ("$40008", "--callers", "1"),
                   "; $0004000C is a slot of a table, to $00040012\n"
                   "$00040012\n    code from $00040000",
                   register_values={"a5": "$40000"})

    def lone(self, code, args, **project):
        """One program at $40000, and the run on it."""
        camp = self.campaign(
            project=json.dumps(project),
            images='{"images": ["a.bin@0x40000"]}')
        shutil.copytree(str(KIT / "pylib"), str(camp.kit / "pylib"))
        (camp.root / "a.bin").write_bytes(bytes.fromhex(code))
        return camp.tool("callpath.py", *args)

    def alone(self, what, code, args, want, status=0, **project):
        got, out = self.lone(code, args, **project)
        self.check(what, want, out, 0 if got.returncode == status else 1)

    def test_a_routine_that_is_entered_past_its_start(self):
        # $40000 bra $40006; $40002 nop, nop; $40006 bsr $4000A; rts
        # $4000A bsr $40002; rts
        code = "60044E714E7161024E7561F64E75"
        self.alone("callpath finds a way through the middle of a routine",
                   code, ("$40000", "$4000A"),
                   "    at $00040000, to $00040006\n"
                   "    at $00040006, to $0004000A\n")
        self.alone("...lists what is called from there", code,
                   ("$40000", "--callees", "2"),
                   "$00040000\n    $00040002  at $00040000\n"
                   "        $0004000A  at $00040006\n")
        self.alone("...and who enters there", code,
                   ("$40008", "--callers", "1"),
                   "$00040002\n    $00040000  at $00040000\n"
                   "    $0004000A  at $0004000A\n;", 0,
                   entry_points=["$40000"])

    def test_a_routine_that_is_run_into(self):
        # $40000 nop; $40002 jmp $4000C; $40008 bsr $40002; rts; $4000C rts
        self.alone("callpath keeps what runs into a jmp that is called",
                   "4E714EF90004000C61F84E754E75",
                   ("$4000C", "--callers", "2"),
                   "$0004000C\n    $00040002  at $00040002\n"
                   "        $00040000  at $00040000\n"
                   "        $00040008  at $00040008\n;", 0,
                   entry_points=["$40000", "$40008"])
        self.alone("...which alone goes on to its target",
                   "4E714EF90004000C61F84E754E75",
                   ("$4000C", "--callers", "1"),
                   "$0004000C\n    $00040002  at $00040002\n;")
        # $40000 moveq; $40002 rts; $40004 bsr $40002; rts
        self.alone("...and what runs into a routine with no call to it",
                   "70014E7561FC4E75", ("$40002", "--callers", "1"),
                   "    code from $00040000, which the walk does not reach,  "
                   "at $00040000\n")

    def test_a_way_with_fewer_calls_and_not_fewer_steps(self):
        # $40000 bsr $4000A; nop, nop, nop; $40008 bsr $40010
        # $4000A bsr $40010; rts, rts; $40010 rts
        self.alone("callpath gives the way with the fewest calls",
                   "61084E714E714E71610661044E754E754E75",
                   ("$40000", "$40010"),
                   "$00040000\n    at $00040008, to $00040010\n;")

    def test_where_code_starts_that_is_not_reached(self):
        # $40000 beq $40006; rts; $40004 rts; $40006 bsr $4000E; rts
        # $4000A bsr $40004; rts; $4000E rts
        self.alone("callpath leaves a routine out of the code after it",
                   "67044E754E7561064E7561F84E754E75",
                   ("$4000E", "--callers", "1"), "$0004000E\n    code from "
                   "$00040006, which the walk does not reach,  at $00040006"
                   "\n;")
        # $40000 nop, rts; $40004 bsr $40010; dbra d0,$40004; rts
        # $4000C nop, rts; $40010 rts
        self.alone("...and what a loop does not go over",
                   "4E714E75610A51C8FFFC4E754E714E754E75",
                   ("$40010", "--callers", "1"),
                   "$00040010\n    code from $00040004, which the walk does "
                   "not reach,  at $00040004\n;")
        # $40000 bsr $40006; rts; data; $40006 move.w $a64.l,d0
        # $4000C bsr $40010; rts; $40010 rts; $40012 data: bsr $40008; rts
        self.alone("...and does not split a routine where data calls into it",
                   "61044E75FFFF303900000A6461024E754E7561F44E75",
                   ("$40010", "--callers", "2"),
                   "$00040010\n    $00040006  at $0004000C\n"
                   "        $00040000  at $00040000\n;", 0,
                   entry_points=["$40000"])
        # $40002 a word of data, then $40004 bsr $4000A
        self.alone("...and names a call that the decoding passes over",
                   "4E75203961044E754E714E7561FC4E75",
                   ("$4000A", "--callers", "1"),
                   "$00040004 looks like bsr to $0004000A")
        # $40000 bsr $40010; rts; $40004 data over bsr $40010; rts
        # $40010 nop; nop; rts
        self.alone("...to the routine that holds the address too",
                   "610E4E752039610861064E754E754E754E714E714E75",
                   ("$40012", "--callers", "1"),
                   "looks like bsr to $00040010")
        self.alone("...and excepts both addresses from what is not seen",
                   "610E4E752039610861064E754E754E754E714E714E75",
                   ("$40012", "--callers", "1"),
                   "another address than $00040010 or $00040012\n")
        # $40000 bra $40006, over data that swallows $40006 bsr $40010; rts
        got, out = self.lone("60044E71203961084E754E714E714E714E75",
                             ("$40010", "--callers", "1"),
                             entry_points=["$40000"])
        self.check("...a call that the walk reaches is a caller",
                   "$00040000  at $00040006", out, got.returncode)
        self.check("...and is not named again as data", "0",
                   str(out.count("looks like")), got.returncode)
        self.alone("...and refuses where no instruction stands",
                   "4E75FFFF4E75", ("$40002", "--callers", "1"),
                   "holds no instruction", 1)

    def test_what_it_refuses(self):
        for args, want in ((("$40001", "--callers", "1"), "odd address"),
                           (("$40000", "$90000"), "in no image"),
                           (("$40000",), "give one of"),
                           (("$40000", "$40010", "--callers", "1"),
                            "give one of"),
                           (("$40000", "--callees", "0"), "one level")):
            got, out = self.built().tool("callpath.py", *args)
            self.check("callpath refuses " + " ".join(args), want, out,
                       0 if got.returncode else 1)


if __name__ == "__main__":
    unittest.main()
