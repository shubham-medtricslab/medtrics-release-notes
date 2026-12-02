"""0.27.1 KB fix, from run kb-20261201-1919 (0.27.0, OCR on, tesseract 5.5.4):

The second, tight OCR read asked tesseract for one block of text (--psm 6). From a
one-line button with an icon ("Approve", "View") it returned nothing, so the ring was
dropped: the Approve button was not offered to the writer and M1-1245 ended `drafted`
instead of `needs-manual-screenshot`. The tight read now tries one block, then one line
(--psm 7), and stops at the first read that finds the label.
Hermetic: no browser, no network; OCR is a fake pytesseract module.
"""

import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb_fixtures import has_module

import kb_capture as C

HAVE_PIL = has_module("PIL")
BOX = (1410, 304, 84, 30)


class LineOnly(types.ModuleType):
    """Reads the label only when asked for a single line."""

    def __init__(self, line="“approve", block=""):
        super().__init__("pytesseract")
        self.line, self.block, self.calls = line, block, []

    def image_to_string(self, img, config="", **kw):
        self.calls.append(config)
        if "--psm 7" in config:
            return self.line
        return self.block if "--psm 6" in config else ""


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class TightReadAsOneLine(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.img = Image.new("RGB", (1536, 639), "white")
        self.img.paste((25, 135, 84), (BOX[0], BOX[1], BOX[0] + BOX[2], BOX[1] + BOX[3]))   # the green button
        self.old = sys.modules.get("pytesseract")
        self.addCleanup(lambda: sys.modules.pop("pytesseract", None) if self.old is None
                        else sys.modules.__setitem__("pytesseract", self.old))

    def test_block_read_empty_then_line_read_finds_it(self):
        fake = sys.modules["pytesseract"] = LineOnly()
        r = C.Q.verify_crop(self.img, BOX, ["Approve"])[0]
        self.assertEqual((r["verdict"], r["read"]), ("EXACT", "tight"))
        self.assertEqual(fake.calls, ["", "--psm 6", "--psm 7"])

    def test_block_read_of_noise_still_gets_the_line_read(self):
        sys.modules["pytesseract"] = LineOnly(line="© View:", block="eon")
        r = C.Q.verify_crop(self.img, BOX, ["View"])[0]
        self.assertEqual((r["verdict"], r["read"]), ("EXACT", "tight"))

    def test_both_reads_miss_stays_a_miss(self):
        fake = sys.modules["pytesseract"] = LineOnly(line="z=")
        r = C.Q.verify_crop(self.img, BOX, ["Approve"])[0]
        self.assertEqual(r["verdict"], "MISS")
        self.assertEqual(len(fake.calls), 3)

    def test_a_block_hit_needs_no_line_read(self):
        fake = sys.modules["pytesseract"] = LineOnly(block="approve")
        self.assertEqual(C.Q.verify_crop(self.img, BOX, ["Approve"])[0]["verdict"], "EXACT")
        self.assertEqual(fake.calls, ["", "--psm 6"])


if __name__ == "__main__":
    unittest.main()
