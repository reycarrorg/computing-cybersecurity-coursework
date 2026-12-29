"""Store, display, and summarize golf tournament scores.

Post-course revision of the IS 2053 portfolio edition.
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass
from io import TextIOWrapper
from pathlib import Path
from statistics import mean
from typing import Iterable, Sequence


DEFAULT_SCORE_FILE = Path(".is2053-golf-scores") / "golf-scores.csv"


@dataclass(frozen=True)
class GolfScore:
    """A validated player name and score."""

    player: str
    score: int

    def __post_init__(self) -> None:
        normalized_name = self.player.strip()
        if not normalized_name:
            raise ValueError("player name cannot be empty")
        if not 0 <= self.score <= 300:
            raise ValueError("score must be between 0 and 300")
        object.__setattr__(self, "player", normalized_name)


@dataclass(frozen=True)
class TournamentSummary:
    """Summary statistics for a set of golf scores."""

    player_count: int
    lowest_score: int
    highest_score: int
    average_score: float


def _expanded_score_path(path: Path) -> Path:
    try:
        return path.expanduser()
    except RuntimeError as exc:
        raise ValueError("could not expand the score path") from exc


def _score_output_path(path: Path) -> Path:
    """Reject both checkout paths and links that resolve into a checkout."""

    expanded = _expanded_score_path(path)
    lexical = Path(os.path.abspath(expanded))
    try:
        resolved = expanded.resolve()
    except RuntimeError as exc:
        raise ValueError("could not resolve the score path") from exc
    if any(
        (parent / ".git").exists()
        for candidate in (lexical, resolved)
        for parent in candidate.parents
    ):
        raise ValueError("choose a score file outside Git checkouts with --file")
    return resolved


def _regular_score_stat(path: Path) -> os.stat_result | None:
    try:
        metadata = path.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError("score path must refer to a regular file")
    return metadata


def write_scores(path: Path, scores: Iterable[GolfScore], *, append: bool = False) -> None:
    """Save validated scores with one atomic replacement; use one writer at a time."""

    path = _score_output_path(path)
    existing = _regular_score_stat(path)
    needs_header = not append or existing is None or existing.st_size == 0
    if not needs_header:
        # Validate before staging a single byte. A last record can have no terminator.
        read_scores(path)
    if existing is not None:
        # A writable directory alone must not override an unwritable existing file.
        os.close(os.open(path, os.O_WRONLY | getattr(os, "O_NONBLOCK", 0)))

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w+b", prefix=".golf-scores-", suffix=".tmp", dir=path.parent, delete=False
        ) as staging:
            temporary = Path(staging.name)
            needs_separator = False
            if not needs_header:
                with path.open("rb") as original:
                    shutil.copyfileobj(original, staging)
                    original.seek(-1, os.SEEK_END)
                    needs_separator = original.read(1) not in (b"\r", b"\n")
            with TextIOWrapper(staging, encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["player", "score"])
                if needs_header:
                    writer.writeheader()
                for entry in scores:
                    if needs_separator:
                        stream.write("\r\n")
                        needs_separator = False
                    writer.writerow({"player": entry.player, "score": entry.score})
                stream.flush()
                os.fsync(staging.fileno())
        # Close the staging handle before replace for Windows compatibility.
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_scores(path: Path) -> list[GolfScore]:
    """Read scores from CSV and reject malformed rows."""

    path = _expanded_score_path(path)
    if _regular_score_stat(path) is None:
        raise FileNotFoundError(f"score file not found: {path}")

    entries: list[GolfScore] = []
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            if next(reader, None) != ["player", "score"]:
                raise ValueError("score file must contain player and score columns")
            for row in reader:
                if not row:  # Match the original DictReader on empty lines.
                    continue
                try:
                    player, score = row
                    entries.append(GolfScore(player, int(score)))
                except ValueError as exc:
                    raise ValueError(f"invalid score data on line {reader.line_num}") from exc
        except csv.Error as exc:
            raise ValueError(f"malformed CSV near line {reader.line_num}") from exc
    return entries


def summarize_scores(scores: Iterable[GolfScore]) -> TournamentSummary:
    """Calculate summary statistics for one or more scores."""

    entries = tuple(scores)
    if not entries:
        raise ValueError("at least one score is required")
    values = [entry.score for entry in entries]
    return TournamentSummary(
        player_count=len(entries),
        lowest_score=min(values),
        highest_score=max(values),
        average_score=mean(values),
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--file", type=Path, help=f"CSV path (default: ~/{DEFAULT_SCORE_FILE.as_posix()})"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    add_parser = commands.add_parser("add", help="append a player's score")
    add_parser.add_argument("player")
    add_parser.add_argument("score", type=int)
    commands.add_parser("list", help="display all scores")
    commands.add_parser("summary", help="display tournament statistics")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command-line application."""

    args = build_parser().parse_args(argv)
    try:
        score_path = args.file if args.file is not None else Path.home() / DEFAULT_SCORE_FILE
        if args.command == "add":
            entry = GolfScore(args.player, args.score)
            write_scores(score_path, [entry], append=True)
            print(f"Saved {entry.player}: {entry.score}")
            return 0

        entries = read_scores(score_path.expanduser())
        if args.command == "list":
            for entry in entries:
                print(f"{entry.player}: {entry.score}")
            return 0

        summary = summarize_scores(entries)
        print(f"Players: {summary.player_count}")
        print(f"Lowest score: {summary.lowest_score}")
        print(f"Highest score: {summary.highest_score}")
        print(f"Average score: {summary.average_score:.2f}")
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
