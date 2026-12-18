# Reproducing the measurements

On Linux x86-64 with Git 2.43 and Python 3.12, use an isolated Python environment with PyYAML, setuptools, wheel and PyInstaller. With ext4 at `/tmp` and an empty 2 GiB XFS reflink loop mount, run `experiments/review_replay.sh MOUNT`. The script runs the public unit tests, both demos, interruption and clone checks, then builds and exercises each local package. No private repository or historical dataset is needed.

## Early warnings on unfinished work (public repositories)

The merge preview is exact for the two commits it is given, so the useful question is how well a warning raised **before the work is finished** predicts the conflict that follows. These measurements use only public repositories, and you can repeat them with `experiments/public_replay.sh`.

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


### Reading the numbers

- **The path scan is the noisy one.** Across the three repositories it caught 217 of 258 conflicts (84%) and flagged 339 of 642 clean merges (53%), between 29% and 71% in each repository. That matches the 52% false-alarm rate of the private project.
- **Line ranges keep most of the detection and drop most of the false alarms.** They caught 181 of 258 conflicts (70%) and flagged 68 of 642 clean merges (11%). At the final parents the same check catches 256 of 258 conflicts, so nearly all of the early loss comes from edits that had not been made yet when the warning was due.
- **Symbols sit between the two.** They caught 185 conflicts (72%) and flagged 98 clean merges (15%), more than line ranges in git/git (23% against 13%) and about the same in the other two. They catch edits in different lines of one function, which Git merges cleanly but which may still break at run time. Git's verdict cannot score that benefit, so these rows understate it.
- **The 24-hour window misses conflicts with older mainline commits.** It is a real limit of the default look-back on branches that live for days. Use `--hours` with a larger number, `--since fork` (no time limit: everything on the target since it left your branch), or run the whole-branch comparison.
- **The preview row is not free of false alarms here** (57 of 642, 9%, mostly in emacs). It flags a merge when the two *states* conflict, even if the branch merged the mainline in and resolved it before the final merge. That conflict was real at the time, but the reference counts the merge as clean. Every row shares this pessimism about false alarms.
- **The final-parents columns repeat each predictor on P1 and P2.** The preview must agree with the reference there (all caught, none flagged) because it is the same engine, so it is a consistency check and not a result. The other rows show how far each cheaper predictor is from Git on the same inputs.

### Cost of `--since fork`

`swai overlap --since fork` has no time limit, so it reads every mainline commit since your branch left it. The table times it against the default 24 hours with `experiments/since_timing.py`, on the same three pinned repositories (on Linux with Git 2.43, warm cache, median of three runs). Each run edits up to 15 files that the mainline changed since the fork, appending a line to each (uncommitted), so the edits are synthetic: the last column shows what each window can see, not how often a real edit conflicts.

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

## Measurements on a large game project

These figures come from one large game project worked on by 20 to 30 agents at a time, measured in one private environment on Linux with Git 2.43 and XFS. The project and its history are private, so **you cannot rerun these numbers from this public tree**. The fixtures below and the [demo](examples/demo/README.md) are the reproducible part. Decimal units are used for GB. Your repositories, filesystems and agents will differ.

### Conflict detection

An isolated Git repository replayed 111 two-parent commits from two weeks of history. Default Git merging produced 75 clean merges and 36 conflicting merges.

| Method | Conflicting merges flagged | Clean merges flagged | Conflicts missed |
|---|---:|---:|---:|
| Incoming paths against the target's previous 24 hours | 35 of 36 | 39 of 75 | 1 |
| Merge preview using the final two parents | 36 of 36 | 0 of 75 | 0 |

The first row is the honest estimate of what an agent could see early. The path scan caught 35 of 36 conflicts but also flagged 39 of 75 merges that were clean, a false-alarm rate of 52%. The second row reruns the same merge engine on the same inputs that defined the reference outcomes, so it is a consistency check. It cannot establish performance on unfinished work or time saved. The public-repository results above are the measurement of early warnings, and line-range warnings (the new default) were not rerun on this private history.

Scans of two selected paths across 130 registered checkouts took 0.79, 0.71 and 0.77 seconds. Scans of 20 paths across 131 checkouts took 1.22, 1.27 and 1.42 seconds. That is 0.7 to 1.4 seconds. Repository size, local filters, history divergence and storage latency affect cost.

### Disk space

In an XFS image, three full checkout copies used 5.774 GB before sharing and 2.462 GB after, a 57.4% reduction. The three copies were not identical (11,077, 11,060 and 9,598 tracked files, the third using about a third less disk), and k identical copies can save at most 1 − 1/k, so three can save at most 67% and the measured figure is not a ceiling for larger fleets. Ten live checkouts accounted for 21.36 GB of allocated file data on a shared image using 2.95 GB of host blocks, a difference of 18.41 GB before backup costs (about 18.40 GB after subtracting retained remote backup bytes). The sample excludes editor caches, separate editor copies and untracked content outside the checkouts. A later reading of a live fleet (Unannounced PC game (Unity), 124 agent workspaces on Linux XFS, measured Dec 18, 2026) found 267.7 GB of workspace files (1.43 million files, 2.16 GB each) using 44.3 GB of disk, 83% saved, or 31.0 GB for the workspace files alone, 88%. The disk figure is the volume's used space of 53.8 GB minus 9.5 GB of separate editor copies, and includes the shared base, the objects store, leftover staging copies, 20.8 MB of backup archives, filesystem metadata and about 12 GB in directories that could not be itemized. File extents were read with `FS_IOC_FIEMAP` and shared blocks counted once. Library, Temp, Logs, `obj`, `.vs` and `UserSettings` folders, editor copies and cloud backups are excluded. A second reading is planned for Dec 25.

### Token use in controlled conflict tests (pilot)

This is a pilot, not an established result: 12 trials, four synthetic tasks, one model at low effort, one run each. The README only points here. A larger rerun on real conflicts is needed before it is a claim.

Twelve paired trials used four small synthetic tasks in disposable Git repositories with Codex at low reasoning effort. Only the second agent is counted. Warned sessions used 18.7% fewer total tokens when the agent ran the check itself (117,905 fewer across 8 pairs) and 35.1% fewer when the check output was appended to the prompt (110,787 fewer across 4 pairs). All 12 blind runs hit a real rebase conflict and all 12 warned runs reordered cleanly. These are small tests. They cannot establish savings on large real conflicts, and cache behavior varies between sessions. No dollar saving is inferred.

## Sharing

For just the storage measurement use `TMPDIR=MOUNT examples/demo/run-demo.sh`. The demo writes 50 one-MiB assets and creates three more checkouts. Matching all three additional copies gives 50 × 3 × 1,048,576 = 157,286,400 bytes. A second pass must find zero newly shared bytes. These counts compare physical extents and exclude Git metadata.

In a local run the filesystem reported 1,713 MiB free before sharing and 1,863 MiB after. Subtract the first reading from the second to get 150 MiB net, rounded to whole MiB. Both readings include the same filesystem. The second includes all four backup archives and the common base created during the run. The repeated test content compresses well in Git. Real assets, concurrent writes and filesystem metadata can change the net result. Use the printed backup allocation to see the cost separately.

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
