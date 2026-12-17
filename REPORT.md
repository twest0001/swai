# Reproducing the measurements

On Linux x86-64 with Git 2.43 and Python 3.12, use an isolated Python environment with PyYAML, setuptools, wheel and PyInstaller. With ext4 at `/tmp` and an empty 2 GiB XFS reflink loop mount, run `experiments/review_replay.sh MOUNT`. The script runs the public unit tests, both demos, interruption and clone checks, then builds and exercises each local package. No private repository or historical dataset is needed.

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
