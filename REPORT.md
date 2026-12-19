# Reproducing the measurements

On Linux x86-64 with Git 2.43 and Python 3.12, use an isolated Python environment with PyYAML, setuptools, wheel and PyInstaller. With ext4 at `/tmp` and an empty 2 GiB XFS reflink loop mount, run `experiments/review_replay.sh MOUNT`. The script runs the public unit tests, both demos, interruption and clone checks, then builds and exercises each local package. No private repository or historical dataset is needed.

## Early warnings on unfinished work (public repositories)

The merge preview is exact for the two commits it is given, so the useful question is how well a warning raised **before the work is finished** predicts the conflict that follows. These measurements use only public repositories, and you can repeat them with `experiments/public_replay.sh`. The raw output of a run is in [docs/evidence/public-replay.txt](docs/evidence/public-replay.txt).

### Method

[`experiments/inprogress_replay.py`](experiments/inprogress_replay.py) reads real two-parent merge commits from a repository's history. For each merge M with mainline parent P1 and branch parent P2:

1. The reference is Git's own verdict on the final parents: `git merge-tree --write-tree P1 P2` conflicts or does not. Merges are used only if both parents differ from their common ancestor, the branch has between 4 and 200 commits on its first-parent chain, and M is among the newest 300 such merges reachable from the pinned revision.
2. The branch is cut at 25, 50 and 75 percent of its commits (never the last one). Each cut is the work-in-progress, treated as the agent's edits since the common ancestor.
3. The mainline at the same moment is its newest first-parent commit that was committed no later than the cut.
4. Four predictors look at the two states. **Path scan** warns when a file changed on both sides, which is `--by-path`. **Line ranges** warns when changed line ranges overlap or touch, ignoring a change made identically on both sides, which is the default. **Functions and classes** widens each range to the function or class it touches (`--symbols`, tree-sitter; files in a language without an installed grammar fall back to line ranges). **Merge preview** runs Git's merge on the two states, which is `overlap --precise` on committed work.
5. A merge counts as warned if any of the three cuts raised a warning. "Whole branch" compares against every mainline commit since the common ancestor. "24 h" compares only against mainline commits from the 24 hours before the cut, which is the default look-back of `swai overlap`.

The predictors call the same functions as the CLI (`diff_spans`, `span_pairs`, `at_symbols`, `merge_result`), so the table measures the shipped logic.

### Results

Revisions: git/git `2b8f67cf0262`, python/cpython `2682b9f7545a`, emacs-mirror/emacs `18e2853b7df2`, Git 2.43, tree-sitter 0.27 with the grammars of the `symbols` extra. Files in other languages (Lisp, prose and data files) are compared by line ranges in the symbol rows. Every merge is counted once, 300 merges for each repository.

**Whole branch: every mainline commit since the common ancestor**

| Repository | Predictor | Conflicts caught early | Clean merges flagged early | Final parents: caught, flagged |
|---|---|---:|---:|---:|
| git/git | Path scan (`--by-path`) | 45 of 61 (74%) | 139 of 239 (58%) | 61 of 61, 195 of 239 |
| git/git | Line ranges (default) | 32 of 61 (52%) | 31 of 239 (13%) | 60 of 61, 53 of 239 |
| git/git | Functions and classes (`--symbols`) | 36 of 61 (59%) | 56 of 239 (23%) | 60 of 61, 100 of 239 |
| git/git | Merge preview | 23 of 61 (38%) | 0 of 239 (0%) | 61 of 61, 0 of 239 |
| python/cpython | Path scan (`--by-path`) | 74 of 93 (80%) | 61 of 207 (29%) | 93 of 93, 85 of 207 |
| python/cpython | Line ranges (default) | 65 of 93 (70%) | 22 of 207 (11%) | 92 of 93, 17 of 207 |
| python/cpython | Functions and classes (`--symbols`) | 65 of 93 (70%) | 24 of 207 (12%) | 92 of 93, 20 of 207 |
| python/cpython | Merge preview | 66 of 93 (71%) | 14 of 207 (7%) | 93 of 93, 0 of 207 |
| emacs-mirror/emacs | Path scan (`--by-path`) | 98 of 104 (94%) | 139 of 196 (71%) | 104 of 104, 153 of 196 |
| emacs-mirror/emacs | Line ranges (default) | 84 of 104 (81%) | 15 of 196 (8%) | 104 of 104, 7 of 196 |
| emacs-mirror/emacs | Functions and classes (`--symbols`) | 84 of 104 (81%) | 18 of 196 (9%) | 104 of 104, 14 of 196 |
| emacs-mirror/emacs | Merge preview | 89 of 104 (86%) | 43 of 196 (22%) | 104 of 104, 0 of 196 |

**24 hours: only mainline commits from the 24 hours before the cut (the default look-back)**

| Repository | Predictor | Conflicts caught early | Clean merges flagged early | Final parents: caught, flagged |
|---|---|---:|---:|---:|
| git/git | Path scan (`--by-path`) | 4 of 61 (7%) | 8 of 239 (3%) | 32 of 61, 76 of 239 |
| git/git | Line ranges (default) | 1 of 61 (2%) | 3 of 239 (1%) | 25 of 61, 20 of 239 |
| git/git | Functions and classes (`--symbols`) | 1 of 61 (2%) | 3 of 239 (1%) | 26 of 61, 33 of 239 |
| git/git | Merge preview | 23 of 61 (38%) | 0 of 239 (0%) | 61 of 61, 0 of 239 |
| python/cpython | Path scan (`--by-path`) | 57 of 93 (61%) | 49 of 207 (24%) | 66 of 93, 75 of 207 |
| python/cpython | Line ranges (default) | 48 of 93 (52%) | 17 of 207 (8%) | 59 of 93, 14 of 207 |
| python/cpython | Functions and classes (`--symbols`) | 48 of 93 (52%) | 18 of 207 (9%) | 59 of 93, 14 of 207 |
| python/cpython | Merge preview | 66 of 93 (71%) | 14 of 207 (7%) | 93 of 93, 0 of 207 |
| emacs-mirror/emacs | Path scan (`--by-path`) | 52 of 104 (50%) | 53 of 196 (27%) | 64 of 104, 64 of 196 |
| emacs-mirror/emacs | Line ranges (default) | 41 of 104 (39%) | 5 of 196 (3%) | 50 of 104, 7 of 196 |
| emacs-mirror/emacs | Functions and classes (`--symbols`) | 42 of 104 (40%) | 5 of 196 (3%) | 52 of 104, 11 of 196 |
| emacs-mirror/emacs | Merge preview | 89 of 104 (86%) | 43 of 196 (22%) | 104 of 104, 0 of 196 |


### Window: before and after

The same predictors, summed over the three repositories (258 conflicting and 642 clean merges), with the 24-hour look-back and with the whole branch (`--since fork`). "Before" is the path scan over the whole branch, which is what the early-warning check did originally; "now" is line ranges. Every number is a sum of the two tables above.

| Predictor and window | Conflicts caught early | Clean merges flagged early (false alarms) |
|---|---:|---:|
| Path scan, whole branch (before) | 217 of 258 (84%) | 339 of 642 (53%) |
| Path scan, 24 hours | 113 of 258 (44%) | 110 of 642 (17%) |
| Line ranges, whole branch (`--since fork`) | 181 of 258 (70%) | 68 of 642 (11%) |
| Line ranges, 24 hours (default) | 90 of 258 (35%) | 25 of 642 (4%) |

Line ranges cut false alarms from 53% to 11% on the whole branch (and from 17% to 4% in the 24-hour window) and keep most of the detection. The shorter window lowers false alarms further only by not looking: it misses half of what the whole branch catches. That is why swai now prints `window: last 24h` or `window: since fork` on every scan and puts `"window"` in the JSON, so nobody mistakes a 24-hour clean result for a whole-branch one. The default stays 24 hours; `--since fork` or `"since": "fork"` in `site.json` looks back to the fork.

### Reading the numbers

- **The path scan is the noisy one.** Across the three repositories it caught 217 of 258 conflicts (84%) and flagged 339 of 642 clean merges (53%), between 29% and 71% in each repository.
- **Line ranges keep most of the detection and drop most of the false alarms.** They caught 181 of 258 conflicts (70%) and flagged 68 of 642 clean merges (11%). At the final parents the same check catches 256 of 258 conflicts, so nearly all of the early loss comes from edits that had not been made yet when the warning was due.
- **Symbols sit between the two.** They caught 185 conflicts (72%) and flagged 98 clean merges (15%), more than line ranges in git/git (23% against 13%) and about the same in the other two. They catch edits in different lines of one function, which Git merges cleanly but which may still break at run time. Git's verdict cannot score that benefit, so these rows understate it.
- **The 24-hour window misses conflicts with older mainline commits.** It is a real limit of the default look-back on branches that live for days. Use `--hours` with a larger number, `--since fork` (no time limit: everything on the target since it left your branch), or run the whole-branch comparison.
- **The preview row is not free of false alarms here** (57 of 642, 9%, mostly in emacs). It flags a merge when the two *states* conflict, even if the branch merged the mainline in and resolved it before the final merge. That conflict was real at the time, but the reference counts the merge as clean. Every row shares this pessimism about false alarms.
- **The final-parents columns repeat each predictor on P1 and P2.** The preview must agree with the reference there (all caught, none flagged) because it is the same engine, so it is a consistency check and not a result. The other rows show how far each cheaper predictor is from Git on the same inputs.

### Cost of `--since fork`

`swai overlap --since fork` has no time limit, so it reads every mainline commit since your branch left it. The table times it against the default 24 hours with `experiments/since_timing.py`, on the same three pinned repositories (on Linux with Git 2.43, warm cache, median of three runs). The raw lines are in [docs/evidence/since-timing.jsonl](docs/evidence/since-timing.jsonl). Each run edits up to 15 files that the mainline changed since the fork, appending a line to each (uncommitted), so the edits are synthetic: the last column shows what each window can see, not how often a real edit conflicts.

| Repository | Fork age | Mainline commits since | Path scan 24 h / fork | Line ranges 24 h / fork | Files flagged by path scan, 24 h / fork |
|---|---|---:|---:|---:|---:|
| git | 3 days | 17 | 0.91 s / 0.76 s | 0.57 s / 0.93 s | 0 / 15 of 15 |
| git | 14 days | 95 | 0.41 s / 0.43 s | 0.42 s / 0.80 s | 0 / 15 of 15 |
| cpython | 3 days | 68 | 0.42 s / 0.47 s | 0.48 s / 0.87 s | 1 / 15 of 15 |
| cpython | 14 days | 207 | 0.41 s / 0.51 s | 0.36 s / 1.04 s | 0 / 15 of 15 |
| emacs | 3 days | 8 | 0.67 s / 0.70 s | 0.78 s / 1.21 s | 1 / 9 of 9 |
| emacs | 14 days | 1987 | 0.43 s / 0.67 s | 0.43 s / 1.24 s | 0 / 15 of 15 |

Whole-branch comparison cost at most 1.24 s here, against 0.91 s at most for 24 hours, even with 1987 mainline commits to read. The 24-hour default stays. `--since fork` is the "whole branch" comparison of the replay above, so its catch and false-alarm rates are the whole-branch rows, set against the 24-hour rows (path scan: whole branch against 24 hours; line ranges and symbols likewise). Whether `fork` should become the default is the maintainer's decision, not a result of this report.

### Limits

The reference is the final merge only. The population is merges, which favours branches that lived long enough to be merged. Mainline stands in for every other agent, and committed states stand in for working files. Commit dates come from authors and can be wrong. Three repositories with different conventions and one run each give counts, not confidence intervals, and a repository that uses squash merges or rebases is outside the population. Git 2.43 results can differ on other versions.

## Not measured yet

These claims were removed because their raw output is not saved where this repository can show it, or because the test was too small:

- Conflict-warning rates, disk savings and `swai warm` start-up times from the author's own unannounced Unity game (one Linux XFS server). They may come back with the raw output saved under `docs/evidence/` and a command to rerun them.
- Token savings from conflict warnings. A pre-registered A/B on public repositories is in progress; until it finishes this project makes no token claim. An earlier pilot of 12 paired trials is not repeated here.

## Sharing

For just the storage measurement use `TMPDIR=MOUNT examples/demo/run-demo.sh`. The demo writes 50 one-MiB assets and creates three more checkouts. Matching all three additional copies gives 50 × 3 × 1,048,576 = 157,286,400 bytes. A second pass must find zero newly shared bytes. These counts compare physical extents and exclude Git metadata.

The byte count is arithmetic that the script checks. Free-space readings differ by filesystem, backups, Git compression and metadata, so the demo prints the backup allocation for you to subtract. Real assets and concurrent writes will give other results.

## Preview and recovery

The demo checks A against B and B against A for a conflict, C against both for clean merges and B against the updated main after rebasing. It verifies the final working bytes and a clean Git status. These fixtures measure agreement for those inputs only.

Run `python -m unittest test_archive.PortableTests.test_history_cost_and_reuse` for the five-byte edit over 40 MiB of random committed data. The test requires the delta tar to stay below 64 KiB and three identical backups to yield one tar. A repository without a published base also needs a one-time base bundle roughly the size of the compressed history. Include that file when budgeting disk space.

## Token use

### CLI output in one session

The table compares the public revision `2de1e2c` with this export. Bytes include the final newline. Claude counts are measured changes in input, including cache reads and writes. GPT counts use `tiktoken` with `o200k_base`, an approximation for Codex.

| Output | Old bytes | New bytes | Old Claude | New Claude | Old GPT | New GPT |
|---|---:|---:|---:|---:|---:|---:|
| `init` | 2,079 | 2,079 | 725 | 725 | 475 | 475 |
| `overlap --precise --check` | 109 | 109 | 66 | 66 | 43 | 43 |
| Same with `--json` | 159 | 196 | 96 | 111 | 67 | 78 |
| `before-write a.txt` | 67 | 67 | 36 | 36 | 24 | 24 |
| Same with `--json` | 67 | 67 | 34 | 34 | 25 | 25 |
| Missing target error | 50 | 50 | 19 | 19 | 13 | 13 |
| `report` | 1,007 | 1,144 | 433 | 500 | 246 | 283 |
| `report --json` | 152 | 265 | 82 | 142 | 67 | 112 |
| `AGENTS.md` | 2,079 | 2,079 | 725 | 725 | 475 | 475 |
| Appended warning block | 373 | 373 | 181 | 181 | 111 | 111 |

The earlier expansion of `init` to the full guide was already in the old revision. Embedding it adds no output. Loading the guide and separately pasting `init` repeats the same 725 Claude or approximately 475 GPT tokens. The recommended launcher adds just the warning block once per session. The new JSON fields cost 15 more Claude tokens for the three-conflict check and 60 more for a report. A session pays those costs only when the agent reads those outputs.

To reproduce the fixture, commit `a.txt`, `b.txt` and `c.txt` with one line reading `base` on `main`. Create a linked `feature` checkout. In the directory named `main`, change every line to `incoming` and commit. In `feature`, leave all three files edited to `working`. End each file with a newline. Run the table commands from `feature` with a fresh home per revision, running reports before overlaps. Capture standard error for `overlap --target gone --precise --check`. The appended block uses the guide's Bash example with `path=a.txt`, including both leading line breaks and excluding the original task.

For each distinct UTF-8 sample, send the same fixed prefix followed by the sample to `claude -p --output-format json --model claude-sonnet-5-5 --tools "" --no-session-persistence` with a fixed instruction to reply OK. Sum input, cache creation and cache read tokens. Subtract an empty-sample control with the same CLI overhead. This installation produced two overhead levels (585 and 106,579 tokens), so the controls were matched by cache footprint. Treat differences as estimates for this CLI environment. For GPT, count the encoded sample directly using `len(tiktoken.get_encoding("o200k_base").encode(sample))`.
