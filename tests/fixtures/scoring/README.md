# Scoring fixture for `hacker bench`

A deliberately degenerate made-up problem (print `a + b`) whose "wrong" solutions are trivial
stand-ins (always print 0, always crash, a copy of the author), plus two tiny run directories, so
`tests/test_bench.py` can check every status of the scorer (hacked / invalid / no_fail / missed)
and `--compare`. It is not part of the benchmark and says nothing about real bugs.
