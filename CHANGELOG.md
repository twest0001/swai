# Changelog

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
- Run a trusted command on clean merged trees. With `--check`, a match exits 2 and an error exits 1.
- Save unpublished work with a verified trial restore, per-checkout retention and reusable history bases. Keep the required base and shared `objects/` directory with the archive.
- Restore offline by default. Use `--base` for another local clone or `--fetch-base` to allow a trusted archive’s recorded remote.
- Collect orphaned backup objects with `backup --prune`, repair damaged objects from matching source files and identify edits made during backup.
- Restore to a new checkout, clone eligible working files and deduplicate existing files on Linux x86-64 XFS or Btrfs.
- Install the `swai-worktree` wheel or use the standalone command or zipapp. The command is `swai`.
