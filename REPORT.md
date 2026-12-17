# Reproducing the measurements

On Linux x86-64 with Git 2.43 and Python 3.12, use an isolated Python environment with PyYAML, setuptools, wheel and PyInstaller. With ext4 at `/tmp` and an empty 2 GiB XFS reflink loop mount, run `experiments/review_replay.sh MOUNT`. The script runs the public unit tests, both demos, interruption and clone checks, then builds and exercises each local package. No private repository or historical dataset is needed.

## Measurements on a large game project

These figures come from one large Unity project worked on by 20 to 30 agents at a time, measured in one private environment on Linux with Git 2.43 and XFS. The project and its history are private, so **you cannot rerun these numbers from this public tree**. The fixtures below and the [demo](examples/demo/README.md) are the reproducible part. Decimal units are used for GB. Your repositories, filesystems and agents will differ.

### Conflict detection

An isolated Git repository replayed 111 two-parent commits from two weeks of history. Default Git merging produced 75 clean merges and 36 conflicting merges.

| Method | Conflicting merges flagged | Clean merges flagged | Conflicts missed |
|---|---:|---:|---:|
| Incoming paths against the target's previous 24 hours | 35 of 36 | 39 of 75 | 1 |
| Merge preview using the final two parents | 36 of 36 | 0 of 75 | 0 |

The merge preview flagged all 36 past conflicts with no false alarms. The second row reruns the same merge engine on the same inputs that defined the reference outcomes, so it checks consistency. It cannot establish performance on unfinished work or time saved. The path scan is the honest estimate of what an agent could see early: it caught 35 of 36 but also flagged 39 of 75 merges that were clean.

Scans of two selected paths across 130 registered checkouts took 0.79, 0.71 and 0.77 seconds. Scans of 20 paths across 131 checkouts took 1.22, 1.27 and 1.42 seconds. That is 0.7 to 1.4 seconds. Repository size, local filters, history divergence and storage latency affect cost.

### Disk space

In an XFS image, three full checkout copies used 5.774 GB before sharing and 2.462 GB after, a 57.4% reduction. Ten live checkouts accounted for 21.36 GB of allocated file data on a shared image using 2.95 GB of host blocks, a difference of 18.41 GB before backup costs (about 18.40 GB after subtracting retained remote backup bytes). The sample excludes editor caches, separate editor copies and untracked content outside the checkouts.

### Token use in controlled conflict tests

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
