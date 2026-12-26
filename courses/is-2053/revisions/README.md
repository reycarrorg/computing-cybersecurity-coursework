# IS 2053 input validation revisions

These are post-course updates to the two portfolio examples in [projects](../projects/).
The source manifest describes the unchanged imports. The programs in this directory
are later revisions for issue #2 and require Python 3.10 or newer.

## Run from this directory

```sh
python golf_scores.py --file scores.csv add "Alex" 82
python golf_scores.py --file scores.csv list
python retail.py 25 40 50
python -m unittest discover -v
```

The score tracker checks the header and every existing row before appending.
It preserves the existing bytes and inserts a separator if the last record
lacks a line ending. A malformed file needs correction before another score
can be added. Use one writer at a time.

The calculator rejects non-finite prices, thresholds and discount rates.
A total that exceeds the decimal context's precision at cent rounding produces
a validation error. Both command-line programs return exit code 2 on invalid input.
