"""Regression checks for the post-course revisions. All data is synthetic."""
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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


class ScoreOutputPrivacyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        (self.checkout / ".git").mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.checkout)

    def run_golf(self, *args):
        output = StringIO()
        with redirect_stdout(output):
            status = golf(args)
        return status, output.getvalue()

    def test_default_round_trip_stays_outside_checkout(self):
        home = self.root / "home"
        with patch.object(Path, "home", return_value=home):
            self.assertEqual(self.run_golf("add", "Synthetic Player", "82")[0], 0)
            self.assertEqual(self.run_golf("list"), (0, "Synthetic Player: 82\n"))
            status, output = self.run_golf("summary")
            self.assertEqual(status, 0)
            self.assertIn("Players: 1", output)

        score_file = home / ".is2053-golf-scores" / "golf-scores.csv"
        self.assertEqual(read_scores(score_file), [GolfScore("Synthetic Player", 82)])
        self.assertEqual({path.name for path in self.checkout.iterdir()}, {".git"})

    def test_default_fails_safely_if_home_is_a_checkout(self):
        with patch.object(Path, "home", return_value=self.checkout):
            status, output = self.run_golf("add", "Synthetic Player", "82")
        self.assertEqual(status, 2)
        self.assertIn("outside Git checkouts", output)
        self.assertFalse((self.checkout / ".is2053-golf-scores").exists())

    def test_checkout_output_does_not_create_or_modify_files(self):
        score_file = self.checkout / "new-folder" / "arbitrary.csv"
        status, output = self.run_golf("--file", str(score_file), "add", "Synthetic Player", "82")
        self.assertEqual(status, 2)
        self.assertIn("outside Git checkouts", output)
        self.assertFalse(score_file.parent.exists())

        legacy = self.checkout / "scores.csv"
        old = b"player,score\nSynthetic Player,82\n"
        legacy.write_bytes(old)
        with self.assertRaisesRegex(ValueError, "outside Git checkouts"):
            write_scores(legacy, [GolfScore("Another Synthetic Player", 79)])
        self.assertEqual(legacy.read_bytes(), old)
        self.assertEqual(self.run_golf("--file", str(legacy), "list"),
                         (0, "Synthetic Player: 82\n"))

    def test_linked_worktree_rejected_but_parent_relative_output_works(self):
        other = self.root / "linked-worktree"
        other.mkdir()
        (other / ".git").write_text("gitdir: ../synthetic-gitdir\n", encoding="utf-8")
        score_file = other / "arbitrary.csv"
        with self.assertRaisesRegex(ValueError, "outside Git checkouts"):
            write_scores(score_file, [GolfScore("Synthetic Player", 82)], append=True)
        self.assertFalse(score_file.exists())

        self.assertEqual(
            self.run_golf("--file", "../external.csv", "add", "Synthetic Player", "82")[0],
            0,
        )
        self.assertEqual(read_scores(self.root / "external.csv"),
                         [GolfScore("Synthetic Player", 82)])

    def test_rejects_links_into_and_paths_with_links_out_of_checkout(self):
        inward = self.root / "inside-link"
        outward = self.checkout / "outside-link"
        outside = self.root / "outside"
        outside.mkdir()
        try:
            inward.symlink_to(self.checkout, target_is_directory=True)
            outward.symlink_to(outside, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"directory symlinks unavailable: {exc}")
        for folder in (inward, outward):
            with self.subTest(folder=folder), self.assertRaisesRegex(
                ValueError, "outside Git checkouts"
            ):
                write_scores(folder / "synthetic.csv", [GolfScore("Synthetic Player", 82)])
        self.assertFalse((outside / "synthetic.csv").exists())
        self.assertFalse((self.checkout / "synthetic.csv").exists())


class ScoreCommitTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root / "private.csv"
        self.old = b'player,score\n"Synthetic, Anchor",80'
        self.entry = GolfScore("Synthetic Retry", 70)

    def failing_entries(self):
        yield self.entry
        raise OSError("synthetic failure after a valid entry")

    def assert_no_staging(self):
        self.assertEqual(list(self.root.glob(".golf-scores-*.tmp")), [])

    def test_failed_append_and_overwrite_preserve_the_original_bytes(self):
        for append in (True, False):
            with self.subTest(append=append):
                self.file.write_bytes(self.old)
                with self.assertRaisesRegex(OSError, "synthetic failure"):
                    write_scores(self.file, self.failing_entries(), append=append)
                self.assertEqual(self.file.read_bytes(), self.old)
                self.assert_no_staging()

    def test_failed_first_save_leaves_no_output(self):
        with self.assertRaisesRegex(OSError, "synthetic failure"):
            write_scores(self.file, self.failing_entries(), append=True)
        self.assertFalse(self.file.exists())
        self.assert_no_staging()

    def test_replace_error_leaves_original_and_retry_appends_exactly_once(self):
        self.file.write_bytes(self.old)
        with patch("golf_scores.os.replace", side_effect=PermissionError("synthetic lock")):
            with self.assertRaisesRegex(PermissionError, "synthetic lock"):
                write_scores(self.file, [self.entry], append=True)
        self.assertEqual(self.file.read_bytes(), self.old)
        self.assert_no_staging()
        write_scores(self.file, [self.entry], append=True)
        self.assertTrue(self.file.read_bytes().startswith(self.old))
        self.assertEqual(read_scores(self.file), [GolfScore("Synthetic, Anchor", 80), self.entry])

    def test_successful_explicit_overwrite_replaces_all_records(self):
        self.file.write_bytes(self.old)
        write_scores(self.file, [self.entry])
        self.assertEqual(read_scores(self.file), [self.entry])
        self.assert_no_staging()

    def test_directory_is_not_a_valid_destination_or_input(self):
        with self.assertRaisesRegex(ValueError, "regular file"):
            write_scores(self.root, [self.entry])
        with self.assertRaisesRegex(ValueError, "regular file"):
            read_scores(self.root)

    def test_quoted_tilde_uses_the_same_file_for_read_and_write(self):
        with patch.dict(os.environ, {"HOME": str(self.root), "USERPROFILE": str(self.root)}):
            write_scores(Path("~/private.csv"), [self.entry])
            self.assertEqual(read_scores(Path("~/private.csv")), [self.entry])
        self.assertEqual(read_scores(self.file), [self.entry])

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits")
    def test_private_directory_and_file_modes_with_normal_umask(self):
        previous_umask = os.umask(0o022)
        try:
            home = self.root / "home"
            home.mkdir(mode=0o755)
            with patch.object(Path, "home", return_value=home), redirect_stdout(StringIO()):
                self.assertEqual(golf(["add", "Synthetic Player", "82"]), 0)
            default = home / ".is2053-golf-scores" / "golf-scores.csv"
            self.assertEqual(stat.S_IMODE(default.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(default.stat().st_mode), 0o600)
        finally:
            os.umask(previous_umask)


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
