"""`statediff.py`: the record and the offset it names are the right ones."""

import contextlib
import io
import sys
import unittest

from support import TOOLS, Suite

sys.path.insert(0, str(TOOLS))
import statediff  # noqa: E402


class TestStatediff(Suite):
    """statediff takes two byte strings and nothing else. What it carries
    is arithmetic: which record a byte belongs to, which offset inside it,
    and which spans are excluded — and "record 3, offset $1A" sends
    somebody to a field, so a wrong one is a wrong instruction."""

    def test_statediff(self):
        # A failed assertion is this check's FAIL, and not an error with no
        # name: `gates/checkparity.py` reads the names.
        try:
            self.body()
            said, status = "statediff ok", 0
        except AssertionError as why:
            said, status = str(why) or "assertion failed", 1
        self.check("statediff reports the record and offset a reader "
                   "acts on", "statediff ok", said, status)

    def body(self):
        a = bytes([0, 1, 2, 3, 10, 11, 12, 13, 20, 21, 22, 23])
        b = bytes([0, 1, 9, 3, 10, 99, 12, 13, 20, 21, 22, 98])

        # Offsets are per record, not per file: byte 5 of the buffer is
        # offset 1 of record 1, and reporting it as 5 sends a reader to
        # the wrong field.
        assert statediff.records(a, b, 4) == [
            ("0", 2, 2, 9), ("1", 1, 11, 99), ("2", 3, 23, 98)]

        # The label is the caller's name where there is one and the index
        # where there is not — a names list shorter than the record count
        # must not drop the records past its end.
        assert statediff.records(a, b, 4, names=["globals"]) == [
            ("globals", 2, 2, 9), ("1", 1, 11, 99), ("2", 3, 23, 98)]

        # skip is (offset, length) within EVERY record, not an absolute
        # span.
        assert statediff.records(a, b, 4, skip=[(1, 2)]) == [("2", 3, 23, 98)]
        assert statediff.records(a, b, 4, skip=[(3, 1)]) == [
            ("0", 2, 2, 9), ("1", 1, 11, 99)]

        # A trailing partial record is not compared: a shorter side would
        # otherwise index past its own end.
        assert statediff.records(a, b[:10], 4) == [
            ("0", 2, 2, 9), ("1", 1, 11, 99)]
        assert statediff.records(a, b, 5) == [("0", 2, 2, 9), ("1", 0, 11, 99)]

        # flat reports absolute offsets, biased by base, for a region with
        # no record structure.
        assert statediff.flat(a, b) == [(2, 2, 9), (5, 11, 99), (11, 23, 98)]
        assert statediff.flat(a, b, base=0x1000) == [
            (0x1002, 2, 9), (0x1005, 11, 99), (0x100B, 23, 98)]
        assert statediff.flat(a, b, skip=[(5, 1)]) == [(2, 2, 9), (11, 23, 98)]
        assert statediff.flat(a, a) == []

        # report returns the count it printed a header for, and says
        # "identical" rather than nothing when there is no difference. It
        # reads both shapes: `flat`'s rows are one field shorter than
        # `records`', so a reader that unpacks a fixed four raises
        # ValueError on every flat diff ever passed to it.
        assert statediff.report("empty", []) == 0
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            assert statediff.report("three", statediff.records(a, b, 4)) == 3
            assert statediff.report(
                "flat", statediff.flat(a, b, base=0x1000)) == 3
            assert statediff.report(
                "capped", statediff.flat(a, b), limit=1) == 3
        shown = said.getvalue()
        assert "record      0  +$02" in shown, shown
        assert "offset $001002" in shown, shown
        assert "... 2 more" in shown, shown


if __name__ == "__main__":
    unittest.main()
