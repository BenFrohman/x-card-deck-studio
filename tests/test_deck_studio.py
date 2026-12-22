#!/usr/bin/env python3
"""Unit tests for X Card Deck Studio (stdlib unittest; Pillow only for rendering)."""
import contextlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import verify_deck  # noqa: E402

STUDIO = os.path.join(SCRIPTS, "deck_studio.py")
VERIFIER = os.path.join(SCRIPTS, "verify_deck.py")
SPEC = os.path.join(ROOT, "examples", "playbook06-deck.json")
CARDS = os.path.join(ROOT, "cards")
EXPECTED = ["card_01_cover.png", "card_02_why.png", "card_03_spec.png",
            "card_04_verify.png", "card_05_quickstart.png"]


def png_bytes(width, height, pad=0):
    """Minimal valid-enough PNG: signature + IHDR (+ optional padding chunk)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    out = verify_deck.PNG_SIGNATURE + chunk(b"IHDR", ihdr)
    if pad:
        out += chunk(b"tEXt", b"pad\x00" + b"x" * pad)
    return out + chunk(b"IEND", b"")


def run(args):
    p = subprocess.run([sys.executable] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, cwd=ROOT)
    return p.returncode, p.stdout, p.stderr


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deckstudio-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def good_deck(self):
        for n in EXPECTED:
            self.write(n, png_bytes(1600, 1050))


class TestPngHeaderParsing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="deckstudio-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_reads_dimensions(self):
        p = os.path.join(self.tmp, "a.png")
        with open(p, "wb") as fh:
            fh.write(png_bytes(1600, 1050))
        self.assertEqual(verify_deck.read_png_header(p)[:2], (1600, 1050))

    def test_big_endian_dimensions(self):
        p = os.path.join(self.tmp, "a.png")
        with open(p, "wb") as fh:
            fh.write(png_bytes(0x0102, 0x0304))
        self.assertEqual(verify_deck.read_png_header(p)[:2], (258, 772))

    def test_rejects_non_png(self):
        p = os.path.join(self.tmp, "a.png")
        with open(p, "wb") as fh:
            fh.write(b"GIF89a" + b"\x00" * 40)
        with self.assertRaises(ValueError):
            verify_deck.read_png_header(p)

    def test_rejects_truncated(self):
        p = os.path.join(self.tmp, "a.png")
        with open(p, "wb") as fh:
            fh.write(verify_deck.PNG_SIGNATURE + b"\x00\x00")
        with self.assertRaises(ValueError):
            verify_deck.read_png_header(p)

    def test_rejects_missing_ihdr(self):
        p = os.path.join(self.tmp, "a.png")
        with open(p, "wb") as fh:
            fh.write(verify_deck.PNG_SIGNATURE + struct.pack(">I4s", 13, b"IDAT") + b"\x00" * 17)
        with self.assertRaises(ValueError):
            verify_deck.read_png_header(p)

    def test_reads_real_committed_cover(self):
        w, h = verify_deck.read_png_header(os.path.join(CARDS, "card_01_cover.png"))[:2]
        self.assertEqual((w, h), (1600, 1050))

    def test_verifier_is_stdlib_only(self):
        with open(VERIFIER, encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("PIL", src.replace("without Pillow", ""))
        code, out, err = run(["-S", VERIFIER, CARDS])
        self.assertEqual(code, 0, out + err)


class TestVerifyDeck(TempDirCase):
    def test_valid_deck_passes(self):
        self.good_deck()
        rep = verify_deck.verify([self.tmp])
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["found_cards"], 5)
        code, out, _ = run([VERIFIER, self.tmp])
        self.assertEqual(code, 0)
        self.assertIn("status: PASS", out)

    def test_wrong_dimensions_fail(self):
        self.good_deck()
        self.write("card_03_spec.png", png_bytes(1200, 675))
        rep = verify_deck.verify([self.tmp])
        self.assertFalse(rep["ok"])
        bad = [c for c in rep["cards"] if c["file"] == "card_03_spec.png"][0]
        self.assertFalse(bad["checks"]["dimensions"])
        self.assertIn("1200x675", " ".join(bad["errors"]))
        code, out, _ = run([VERIFIER, self.tmp])
        self.assertEqual(code, 1)

    def test_same_aspect_wrong_size_fails(self):
        self.good_deck()
        self.write("card_02_why.png", png_bytes(3200, 2100))
        self.assertFalse(verify_deck.verify([self.tmp])["ok"])

    def test_non_png_fails(self):
        self.good_deck()
        self.write("card_04_verify.png", b"not a png at all" * 4)
        rep = verify_deck.verify([self.tmp])
        self.assertFalse(rep["ok"])
        bad = [c for c in rep["cards"] if c["file"] == "card_04_verify.png"][0]
        self.assertIn("not a PNG", " ".join(bad["errors"]))

    def test_oversize_file_fails(self):
        self.good_deck()
        self.write("card_01_cover.png", png_bytes(1600, 1050, pad=5 * 1024 * 1024))
        rep = verify_deck.verify([self.tmp])
        self.assertFalse(rep["ok"])
        bad = [c for c in rep["cards"] if c["file"] == "card_01_cover.png"][0]
        self.assertFalse(bad["checks"]["size_limit"])
        self.assertTrue(bad["checks"]["dimensions"])

    def test_custom_size_limit(self):
        self.good_deck()
        rep = verify_deck.verify([self.tmp], max_bytes=10)
        self.assertFalse(rep["ok"])

    def test_missing_card_fails_count(self):
        self.good_deck()
        os.remove(os.path.join(self.tmp, "card_05_quickstart.png"))
        rep = verify_deck.verify([self.tmp])
        self.assertFalse(rep["ok"])
        self.assertIn("expected 5", " ".join(rep["deck_errors"]))

    def test_gap_in_numbering_fails(self):
        self.good_deck()
        os.rename(os.path.join(self.tmp, "card_05_quickstart.png"), os.path.join(self.tmp, "card_06_quickstart.png"))
        rep = verify_deck.verify([self.tmp])
        self.assertFalse(rep["ok"])
        self.assertIn("sequential", " ".join(rep["deck_errors"]))

    def test_missing_explicit_file_fails(self):
        self.good_deck()
        rep = verify_deck.verify([os.path.join(self.tmp, n) for n in EXPECTED] + [os.path.join(self.tmp, "nope.png")])
        self.assertFalse(rep["ok"])

    def test_json_output(self):
        self.good_deck()
        code, out, _ = run([VERIFIER, self.tmp, "--json"])
        self.assertEqual(code, 0)
        rep = json.loads(out)
        self.assertTrue(rep["ok"])
        self.assertEqual(len(rep["cards"]), 5)
        self.assertEqual(rep["expected_size"], [1600, 1050])
        self.assertEqual(rep["max_bytes"], 5 * 1024 * 1024)

    def test_json_output_on_failure(self):
        self.good_deck()
        self.write("card_02_why.png", png_bytes(800, 600))
        code, out, _ = run([VERIFIER, self.tmp, "--json"])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["ok"])

    def test_missing_path_exit_2(self):
        code, _, err = run([VERIFIER, os.path.join(self.tmp, "does-not-exist")])
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_expect_override(self):
        self.write("card_01_cover.png", png_bytes(1600, 1050))
        code, _, _ = run([VERIFIER, self.tmp, "--expect", "1"])
        self.assertEqual(code, 0)


class TestCommittedCards(unittest.TestCase):
    def test_committed_cards_verify(self):
        rep = verify_deck.verify([CARDS])
        self.assertTrue(rep["ok"], rep)
        self.assertEqual([c["file"] for c in rep["cards"]], EXPECTED)

    def test_committed_cards_cli(self):
        code, out, err = run([VERIFIER, "cards/"])
        self.assertEqual(code, 0, out + err)

    def test_hero_asset_vendored(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "assets", "sven_avatar.png")))

    def test_spec_is_valid_json_with_five_cards(self):
        with open(SPEC, encoding="utf-8") as fh:
            spec = json.load(fh)
        self.assertEqual(len(spec["cards"]), 5)
        self.assertEqual(spec["size"], [1600, 1050])


class TestDeckStudio(TempDirCase):
    @classmethod
    def setUpClass(cls):
        import deck_studio
        cls.ds = deck_studio

    def test_render_example_end_to_end(self):
        out = os.path.join(self.tmp, "out")
        code, stdout, err = run([STUDIO, SPEC, "--out", out])
        self.assertEqual(code, 0, stdout + err)
        self.assertEqual(sorted(os.listdir(out)), EXPECTED)
        rep = verify_deck.verify([out])
        self.assertTrue(rep["ok"], rep)

    def test_render_json_report(self):
        out = os.path.join(self.tmp, "out")
        code, stdout, err = run([STUDIO, SPEC, "--out", out, "--json"])
        self.assertEqual(code, 0, stdout + err)
        rep = json.loads(stdout)
        self.assertEqual(rep["cards"], EXPECTED)
        self.assertEqual(rep["warnings"], [])

    def test_render_is_deterministic(self):
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        self.ds.render(SPEC, a)
        self.ds.render(SPEC, b)
        for n in EXPECTED:
            with open(os.path.join(a, n), "rb") as fa, open(os.path.join(b, n), "rb") as fb:
                self.assertEqual(fa.read(), fb.read(), n)

    def test_filenames_follow_pattern(self):
        self.assertEqual(self.ds.card_filename(3, {"slug": "Spec Card!"}), "card_03_spec_card.png")

    def test_wrap_breaks_long_text(self):
        from PIL import Image, ImageDraw
        d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        font = self.ds.Fonts().get("sans", "regular", 30)
        lines = self.ds.wrap(d, "one two three four five six seven eight nine ten", font, 150)
        self.assertGreater(len(lines), 1)
        for ln in lines:
            self.assertLessEqual(d.textlength(ln, font=font), 150)
        long_token = self.ds.wrap(d, "x" * 200, font, 150)
        self.assertGreater(len(long_token), 1)

    def test_theme_override(self):
        with open(SPEC, encoding="utf-8") as fh:
            spec = json.load(fh)
        spec["theme"] = {"bg": "#101820"}
        p = os.path.join(self.tmp, "deck.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(spec, fh)
        shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(self.tmp, "assets"))
        out = os.path.join(self.tmp, "out")
        paths, ctx = self.ds.render(p, out)
        from PIL import Image
        self.assertEqual(Image.open(paths[1]).convert("RGB").getpixel((5, 500)), (16, 24, 32))
        self.assertEqual(ctx.warnings, [])

    def test_overflow_is_reported(self):
        with open(SPEC, encoding="utf-8") as fh:
            spec = json.load(fh)
        spec["cards"][4]["blocks"][0]["lines"] = ["$ " + "x" * 300]
        p = os.path.join(self.tmp, "deck.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(spec, fh)
        shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(self.tmp, "assets"))
        code, stdout, err = run([STUDIO, p, "--out", os.path.join(self.tmp, "out")])
        self.assertEqual(code, 1, stdout + err)
        self.assertIn("too wide", stdout)

    def test_bad_spec_exit_2(self):
        p = os.path.join(self.tmp, "bad.json")
        with open(p, "w") as fh:
            fh.write("{not json")
        code, _, err = run([STUDIO, p, "--out", self.tmp])
        self.assertEqual(code, 2)
        code, _, err = run([STUDIO, os.path.join(self.tmp, "missing.json")])
        self.assertEqual(code, 2)

    def test_unknown_layout_exit_2(self):
        p = os.path.join(self.tmp, "deck.json")
        with open(p, "w") as fh:
            json.dump({"cards": [{"layout": "hologram"}]}, fh)
        code, _, err = run([STUDIO, p, "--out", self.tmp])
        self.assertEqual(code, 2)
        self.assertIn("unknown layout", err)

    def test_wrong_size_rejected(self):
        p = os.path.join(self.tmp, "deck.json")
        with open(p, "w") as fh:
            json.dump({"size": [1080, 1080], "cards": [{"layout": "grid"}]}, fh)
        with self.assertRaises(self.ds.SpecError):
            self.ds.load_spec(p)

    def test_font_fallback_never_crashes(self):
        f = self.ds.Fonts({"sans": "/nonexistent/font.ttf"})
        self.assertIsNotNone(f.get("sans", "bold", 40))
        self.assertIsNotNone(f.get("mono", "regular", 20))

    def test_list_fonts(self):
        code, out, err = run([STUDIO, "--list-fonts"])
        self.assertEqual(code, 0, err)
        self.assertIn("sans", out)


if __name__ == "__main__":
    unittest.main()
