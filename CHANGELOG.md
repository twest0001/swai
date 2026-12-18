# Changelog

## Unreleased

- README: the Roadmap (Shipped and Planned lists) is replaced by a Features section that lists only what ships and is tested. Plastic SCM and Lore are no longer on a plan: open an issue if you use one.
- Windows: `swai store clone` and the other storage commands no longer fail at start-up with `No module named 'fcntl'`. `fcntl` is imported only where it exists (swai-store, the archive code and the core), a missing one means no file lock and "storage sharing unavailable" instead of a crash, and `test_portable.py` runs the commands with `fcntl`, `termios`, `pwd`, `grp` and `resource` hidden so Linux catches this.
- Backups wait while the machine's load average is above 30 (up to 60 s) and then stop with "load guard timed out". `SWAI_LOAD_LIMIT` or `"load_limit"` in `~/.config/swai/site.json` changes the 30.
- [docs/EMBEDDING.md](docs/EMBEDDING.md): how an orchestrator calls swai before it starts an agent and before it marks the work ready, using exit codes and the versioned JSON, with Python and TypeScript examples that `test_embedding.py` runs.
- README: the token-saving figure is no longer stated as a bullet. It stays in the report as a pilot result with its limits (the numbers are unchanged).
- `swai overlap --since 24h|fork`: `--since 36h` is the same as `--hours 36`, and `--since fork` drops the time limit so every commit on the target since it left your branch is compared (Git and Jujutsu). The default stays 24 hours; `"since": "fork"` in `~/.config/swai/site.json` changes it for one machine. `--since` and `--hours` together are an error.
- `experiments/since_timing.py` times `overlap` with a 24 hour window and with `--since fork` on the three public replay repositories; the run times are in docs/PUBLIC-REPORT.md (whole branch cost at most 1.24 s on the largest case). The default window stays 24 hours.
- Warn about files that someone else has opened for edit in Perforce, read-only: `before-write`, `overlap`, the agent hooks and the MCP tools ask `p4 fstat -Ro` and report each other user and client with the change number, plus locks and exclusive (`+l`) checkouts, as `locks` rows with `"kind": "perforce"` and a new `perforce` field (`ok`, `unavailable` or `null`; schema stays 1). It runs only when the checkout has Perforce settings (`P4CLIENT`, `P4PORT`, a `P4CONFIG` file, or `"perforce": true` in `site.json`) and `SWAI_PERFORCE=off` skips it. swai never runs `p4 edit`, `lock`, `submit` or anything else that changes Perforce, and a missing `p4` or server means `unavailable`, not an error. See [docs/PERFORCE.md](docs/PERFORCE.md). Tested with a fake `p4`; not yet against a real server.
- Lock rows now carry `kind` (`lfs` for Git LFS locks).
- JSON output is versioned: `overlap --json`, `before-write --json` and `report --json` now start with `"schema": 1` and `"vcs"` (`git` or `jj`, always present). [docs/JSON.md](docs/JSON.md) lists every field, its type and the exit codes, and `test_json.py` fails if a field is removed, renamed or retyped without a new schema number. Existing fields are unchanged.
- The storage code now lives only in `swai-store`. The `swai` program, the `swai-worktree` wheel and sdist and `swai.pyz` ship without it (backups, restore, clone, dedupe, the writing half of `swai warm`), and run the preview, claims, hooks, MCP server and read-only checks on their own. `swai-store` is its own package (`store/`, wheel `swai_store-VERSION`, needs `swai-worktree` of the same version) and release file (`swai-store.pyz`). Commands and JSON are unchanged: `swai backup`, `restore`, `clone`, `dedupe`, `store ...` and `warm --apply` run swai-store when it is installed (beside the script, as a module, on `PATH` or named by `SWAI_STORE`) and otherwise say to install it and exit 1.
- The Homebrew formula installs both zipapps. The release carries 10 files instead of 8, and the release and publish workflows check that the program has no storage code. The workflow can publish the add-on to PyPI when the maintainer turns it on.
- README roadmap: declared intent (`swai claim`) and Git LFS lock awareness moved to Shipped.
- Publish to PyPI as `swai-worktree` (`pip install swai-worktree`; the command stays `swai`) with a trusted-publishing workflow that runs when a release is published. The source distribution now builds on its own.
- Warn before editing a binary file that another worktree already changed, with or without planned lines: Git cannot merge binaries.
- Warn about files locked in Git LFS by someone else, using `git lfs locks` when a server is configured. Works without a server (local worktree comparison only). Shown by `overlap`, `before-write`, the agent hook and the MCP tools; `SWAI_LFS_LOCKS=off` skips the query.
- The release workflow now starts only for version tags such as `v0.1.0`, not for the moving `v0` tag.

## 0.1.19

- README: Features replaces the Roadmap

## 0.1.18

- test_portable: use the address the export scan allows
- Windows: import fcntl only where it exists; test the programs with POSIX-only modules hidden

## 0.1.17

- test_jj: Git runs report vcs git now; a real jj check for --since fork
- Embedding guide for orchestrators, with tested Python and TypeScript examples
- README: the token figure is a pilot result and lives in the report
- Time overlap --since fork against 24h on git, cpython and emacs; add the timing script
- overlap --since 24h|fork: a time window or everything since the branch point

## 0.1.16

- Read-only Perforce awareness: warn when someone else has a file opened or locked

## 0.1.15

- JSON output carries a schema number and the version control system

## 0.1.14

- Split storage out of swai: the program ships without it, swai-store is its own package and release file
- README roadmap: Declared intent (swai claim) and Git LFS lock awareness are shipped

## 0.1.13

- test_formula: spell the permission so the export scan does not read it as a secret
- Publish to PyPI as swai-worktree; owner's name on public commits

## 0.1.12

- Homebrew test block: File.write instead of Pathname#write for the second edit of a file; the replay refuses to overwrite like Homebrew

## 0.1.11

- Homebrew test block: create the repository and its first commit before swai init; replay the block in a clean directory in the unit tests

## 0.1.10

- Homebrew: use formula_opt_bin, trust the local tap in CI and style-check the formula file; guard the formula against known brew style rules

## 0.1.9

- ci: keep the Homebrew formula API on so brew style finds shellcheck

## 0.1.8

- test_lfs: neutralise the LFS filter so a system-wide git-lfs setting cannot change the fixture
- Unity awareness in the preview: .meta pairs, GUID clashes, orphans, UnityYAMLMerge verdicts
- jj: init finds the main bookmark; hook text points at swai worktrees
- Read Jujutsu (jj) workspaces: list them with Git worktrees and compare workspaces and changes
- Claims: declare intent with swai claim add/list/release; before-write, the hooks and the MCP server warn on another agent's claim
- Add a Homebrew formula, a macOS source-build CI job and a formula renderer; only full version tags start a draft release
- Warn on binaries changed elsewhere and on Git LFS locks held by others

## 0.1.7

- main: keep the restore/adopt dispatch line the public export rewrites
- README: warm start range matches the measurements
- warm: accept a few generated imports, record real-project measurements, run tests in CI
- Add a measured 124-workspace storage result with its method and footnote to the README
- warm: find open editors started through a symlinked project path
- warm: clone serially with raw descriptors, verify by shared extents, opt-in --measure
- Warn on overlapping line ranges by default and move storage into swai-store, with the old command names still working
- Publish early-warning measurements on three public repositories and rerun instructions

## 0.1.6

- Add anonymized large-project measurements to the public report and README

## 0.1.5

- Rewrite README opening with badges, results and quick start

## 0.1.4

- Add help text, command descriptions and examples to swai --help

## 0.1.3

- Add issue forms, pull request template, CONTRIBUTING and SECURITY policy

## 0.1.2

- Reset SIGINT before the replay's interruption check so backgrounded runs still test it
- Run replay scripts with python3 when python is not installed

## 0.1.1

- Preview only selected cherry-picks in integration order
- Score exact integration pairs, suppress repeated alerts and label speculative train checks

## 0.1.0

Tested on Linux x86-64 with ext4 and XFS. macOS, Windows, Btrfs and ARM64 support is experimental. Other platform builds come from CI. Those platforms and Btrfs have no independent verification.

- Preview Git merges with local edits and compare planned paths with peer changes. Export checks and reports as JSON.
- Unity projects: an asset and its `.meta` file count as one unit. The preview flags duplicate GUIDs across worktrees and in the merged result, merges that leave an asset or `.meta` without its partner, and `.meta` conflicts, and runs UnityYAMLMerge (when installed) to say whether a conflicted scene, prefab or asset would resolve. `--no-unity` skips it.
- Run a trusted command on clean merged trees. With `--check`, a match exits 2 and an error exits 1.
- Save unpublished work with a verified trial restore, per-checkout retention and reusable history bases. Keep the required base and shared `objects/` directory with the archive.
- Restore offline by default. Use `--base` for another local clone or `--fetch-base` to allow a trusted archive’s recorded remote.
- Collect orphaned backup objects with `backup --prune`, repair damaged objects from matching source files and identify edits made during backup.
- Restore to a new checkout, clone eligible working files and deduplicate existing files on Linux x86-64 XFS or Btrfs.
- Read Jujutsu (jj) workspaces: list them with Git worktrees (`swai worktrees`) and compare workspaces and changes with `overlap` and `before-write`. Git stays the default and jj is optional.
- Install the `swai-worktree` wheel or use the standalone command or zipapp. The command is `swai`.
