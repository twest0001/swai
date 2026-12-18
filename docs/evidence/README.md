# Evidence

Raw output behind the numbers this project publishes, with the command that reproduces each file.

| File | What it backs | Rerun |
|---|---|---|
| [public-replay.txt](public-replay.txt) | The early-warning tables in [REPORT.md](../../REPORT.md): 900 merges from git/git, python/cpython and emacs-mirror/emacs, every predictor, window and stage. The README quotes two of its rows (line ranges, all three repositories: 181 of 258 conflicts caught, 68 of 642 clean merges flagged). | `experiments/public_replay.sh CACHE_DIR 300` (about 40 minutes and 1 GB of clones; needs Git 2.38 or newer and tree-sitter for the symbol rows) |
| [since-timing.jsonl](since-timing.jsonl) | The run times of a 24 hour and a whole-branch look-back in [REPORT.md](../../REPORT.md#cost-of---since-fork), one JSON line per repository and fork age (median of three runs, 2026-12-18, Linux, Git 2.43) | `experiments/since_timing.py WORKDIR CACHE_DIR` after `experiments/public_replay.sh` has made the clones |

Anything that is not in this table has no saved raw output and is not claimed anywhere in this repository. In particular, the author's own game-project measurements, the token pilot and the `swai warm` timings were removed for that reason ([REPORT.md](../../REPORT.md#not-measured-yet)).
