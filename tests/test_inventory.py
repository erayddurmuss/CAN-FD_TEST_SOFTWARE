"""Offline inventory tests. All identifiers below are synthetic."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/inventory.py"
HEADER = "id,uid,route,gateway\n"
FIRST = "1,01234567 89ABCDEF 00010203,2,1\n"
SECOND = "2,1234567890abcdef00000000,2,0\n"


class InventoryTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.src = Path(work.name) / "input.csv"
        self.dest = self.src.with_suffix(".inc")

    def generate(self, text, ok=True):
        self.src.write_text(text, encoding="utf-8-sig")
        result = subprocess.run([sys.executable, TOOL, self.src, "-o", self.dest],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        if ok:
            return self.dest.read_text(encoding="ascii")

    def test_little_endian_sorted_and_repeatable(self):
        expected = self.generate(HEADER + SECOND + FIRST)
        self.assertEqual(expected, self.generate(HEADER + FIRST + SECOND))
        self.assertEqual(expected.splitlines()[1].strip(),
                         "{{0x67452301u, 0xEFCDAB89u, 0x03020100u}, {1, 2, 1}},")
        self.assertIn("{2, 2, 0}", expected)

    def test_forty(self):
        inventory = HEADER + "".join(f"{n},{n:024x},1,{int(n==40)}\n" for n in range(1, 41))
        self.assertEqual(len(self.generate(inventory).splitlines()), 41)

    def test_invalid_keeps_existing_table(self):
        good = HEADER + FIRST + SECOND
        expected = self.generate(good)
        for text in [
            "", HEADER, HEADER + SECOND, good.replace("id,", "node,"),
            good.replace("2,123", "3,123"), good.replace("2,123", "41,123"),
            good.replace("2,123", "1,123"), good.replace("2,123", "0,123"),
            good.replace("1234567890abcdef00000000", "0123456789abcdef00010203"),
            good.replace("1234567890abcdef00000000", "0" * 24),
            good.replace("1234567890abcdef00000000", "F" * 24),
            good.replace("12345", "1zz45"), good.replace("12345", "123"),
            good.replace(",2,0", ",2,1"), good.replace(",2,1", ",2,0"),
            good.replace(",2,0", ",1,0"), good.replace(",2,0", ",3,0"),
            good.replace(",2,0", ",2,2"), good + "bad,line\n", good + '"oops',
        ]:
            with self.subTest(text=text):
                self.generate(text, False)
                self.assertEqual(expected, self.dest.read_text(encoding="ascii"))

    def test_foreign_file_is_preserved(self):
        self.dest.write_text("private", encoding="ascii")
        self.generate(HEADER + FIRST, False)
        self.assertEqual("private", self.dest.read_text(encoding="ascii"))


if __name__ == "__main__":
    unittest.main()
