# Changelog

## Unreleased

## 0.3.0

- Every overlap scan names its look-back window (window: last 24h or window: since fork, and "window" in the JSON); the 24-hour default is unchanged and REPORT.md has the before/after table.
- The README leads with the pull request conflict matrix (the GitHub Action); storage and warm caches come second.
- SECURITY.md is current: supported versions, what swai executes, no network by default, hooks and the MCP server, files it writes and their permissions, how to report.
- New docs/SPLIT-PLAN.md: when and how the repository would split into the conflict preview and the swai-store add-on. No code moved.
- The swai-store PyPI step of the release workflow prints the server's full answer so an upload failure names its reason.

## 0.2.0

- The one behaviour change: JSON from `overlap`, `before-write` and `report` now always starts with `"schema": 1` and `"vcs"` (`git` or `jj`); Git runs had no `vcs` field before. Nothing is removed or renamed, and new fields (`perforce`, a `kind` on lock rows) only add ([docs/JSON.md](docs/JSON.md)).
- Storage code lives only in the separate `swai-store` add-on (package, zipapp, Homebrew); the `swai` program, wheel and zipapp ship without it, and the commands and their JSON are unchanged.
- Read-only Perforce awareness: files that someone else has opened or locked are reported by `before-write`, `overlap`, the hooks and the MCP tools. Tested against a real Helix Core server ([docs/PERFORCE.md](docs/PERFORCE.md)).
- `swai overlap --since 24h|fork` and a `since` key in `site.json`; the default stays 24 hours.
- The GitHub Action is published on the GitHub Marketplace as "swai PR conflict matrix"; the README has a "Use as a GitHub Action" section and a Features list in place of the Roadmap. Plastic SCM and Lore: open an issue if you use one.
- The README is now about one screen: storage and warm caches first, conflict warnings second. Every number that could not be rerun with saved raw output was removed (numbers from the author's own game project, the token pilot and the promised second fleet reading); the public replay's raw output is in `docs/evidence/`. No token or time savings are claimed until the A/B on public repositories is finished.
- Releases carry GitHub build provenance attestations for every file (`gh attestation verify FILE --repo twest0001/swai`) next to `SHA256SUMS`. The site file is parsed once per process.
- New [docs/EMBEDDING.md](docs/EMBEDDING.md) for orchestrators, and fixes for `swai store clone` on Windows (no `fcntl`) and for slow or dead Perforce servers.
- Also new since 0.1.0: the PyPI package `swai-worktree`, warnings for binaries that two sides changed and for files locked in Git LFS, and a release workflow that starts only on version tags.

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
