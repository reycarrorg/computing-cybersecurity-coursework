# IS 2053 input validation revisions

These are post-course updates to the two portfolio examples in [projects](../projects/).
The source manifest describes the unchanged imports. The programs in this directory
are later revisions for issue #2 and require Python 3.10 or newer.

## Run from this directory with synthetic data

```sh
python golf_scores.py --file "$HOME/.is2053-golf-scores/demo.csv" add "Synthetic Player" 82
python golf_scores.py --file "$HOME/.is2053-golf-scores/demo.csv" list
python retail.py 25 40 50
python -m unittest discover -v
```

Without `--file`, the revised tracker uses `~/.is2053-golf-scores/golf-scores.csv`.
Choose a private folder outside Git checkouts for any real records. The tracker
refuses to save within a checkout, including when a link points into one. If
you already have a local CSV in the checkout, move it to a private folder and
give the new path with `--file`. Existing files are not moved by the program.
Do not commit score CSVs or use real records in demos or tests.

The score tracker checks the header and every existing row before appending.
It preserves the existing bytes and inserts a separator if the last record
lacks a line ending. A malformed file needs correction before another score
can be added. Save to an ordinary file in a writable private directory. The tracker
stages updates in that directory and replaces the CSV only after the new contents
have been written. A failed save leaves the old CSV unchanged; address the error
and retry. Use one writer at a time. On POSIX, a new default directory is
owner-only, and successful saves make the CSV readable and writable by its owner only.

The calculator rejects non-finite prices, thresholds and discount rates.
A total that exceeds the decimal context's precision at cent rounding produces
a validation error. Both command-line programs return exit code 2 on invalid input.
