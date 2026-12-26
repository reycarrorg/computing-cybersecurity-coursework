"""Regression checks for the post-course revisions. All data is synthetic."""
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from golf_scores import GolfScore, main as golf, read_scores, write_scores
from retail import calculate_transaction, main as retail


class ScoreInputTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "scores.csv"

    def test_append_preserves_last_record(self):
        for ending in (b"", b"\n", b"\r", b"\r\n", b"\n\n"):
            with self.subTest(ending=ending):
                old = b'player,score\r\n"One, Alex",80' + ending
                self.file.write_bytes(old)
                write_scores(self.file, [GolfScore("Ben", 75)], append=True)
                self.assertTrue(self.file.read_bytes().startswith(old))
                self.assertEqual(read_scores(self.file),
                                 [GolfScore("One, Alex", 80), GolfScore("Ben", 75)])

    def test_header_without_line_ending(self):
        self.file.write_bytes(b"player,score")
        write_scores(self.file, [GolfScore("Alex", 80)], append=True)
        self.assertEqual(read_scores(self.file), [GolfScore("Alex", 80)])

    def test_bad_input_is_never_extended(self):
        for data in (b"player,score\nAlex,80,unexpected", b'player,score\nAlex,"80',
                     b"player,score\nAlex", b"player,score\nAlex,301",
                     b"player,score\nAlex,-1", b"player,score\n,80", b"who,score\nA,80",
                     b"player,score\n\xff,90"):
            with self.subTest(data=data):
                self.file.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_scores(self.file)
                with self.assertRaises(ValueError):
                    write_scores(self.file, [GolfScore("Ben", 75)], append=True)
                self.assertEqual(self.file.read_bytes(), data)

    def test_cli_does_not_report_a_failed_save_as_success(self):
        data = b'player,score\nAlex,"80'
        self.file.write_bytes(data)
        output = StringIO()
        with redirect_stdout(output):
            status = golf(["--file", str(self.file), "add", "Ben", "75"])
        self.assertEqual(status, 2)
        self.assertNotIn("Saved", output.getvalue())
        self.assertEqual(self.file.read_bytes(), data)

    def test_empty_file_and_quoted_name(self):
        self.file.touch()
        entry = GolfScore('J. "Jay", Jr.', 0)
        write_scores(self.file, [entry], append=True)
        self.assertEqual(read_scores(self.file), [entry])


class DecimalInputTests(unittest.TestCase):
    def test_all_decimal_inputs_must_be_finite(self):
        for raw in ("NaN", "sNaN", "Infinity", "-Infinity"):
            value = Decimal(raw)
            for key in ("prices", "discount_threshold", "discount_rate"):
                args = {"prices": [Decimal("150")]}
                args[key] = [value] if key == "prices" else value
                with self.subTest(raw=raw, key=key), self.assertRaisesRegex(ValueError, "finite"):
                    calculate_transaction(**args)

    def test_cli_error_instead_of_decimal_traceback(self):
        for args in (["1e9999999"], ["1e28"], ["NaN"], ["90", "--threshold", "Infinity"],
                     ["90", "--discount-rate", "sNaN"], ["2", "--discount-rate", "1.01"]):
            output = StringIO()
            with self.subTest(args=args), redirect_stdout(output):
                self.assertEqual(retail(args), 2)
                self.assertIn("Error", output.getvalue())
                self.assertNotIn("Total", output.getvalue())

    def test_valid_rounding_and_discount_endpoints(self):
        for rate, expected in (("1", "0.00"), ("0", "100.01")):
            result = calculate_transaction([Decimal("100.005")], discount_rate=Decimal(rate))
            self.assertEqual(result.total, Decimal(expected))
