<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/swai-logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/swai-logo-light.svg">
  <img src="assets/swai-logo.svg" width="300" alt="swai fish logo">
</picture>

# swai · Shared Worktree AI

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/twest0001/swai)](https://github.com/twest0001/swai/releases/latest)
[![CI](https://github.com/twest0001/swai/actions/workflows/ci.yml/badge.svg)](https://github.com/twest0001/swai/actions/workflows/ci.yml)

swai lets several AI coding agents work in one Git repository safely. It warns when their edits clash before merging, keeps verified backups of local work, and lets workspaces share disk space with copy-on-write clones.

Preview a Git merge before submitting a branch, including your uncommitted edits and non-ignored untracked files, and run a trusted test command against the merged result before integration.

## Results

Measured in one environment (Linux x86-64, Git 2.43, XFS with reflinks). All figures are from the [report](REPORT.md). The first four come from one large Unity project with 20 to 30 agents in a private environment and cannot be rerun from this repository. The demo figures can. Your repositories, filesystems and agents will differ.

- **Conflicts caught.** In a replay of 111 past merges, the merge preview flagged all 36 conflicts with 0 false alarms. A cheaper path scan caught 35 of 36 but also flagged 39 of 75 clean merges.
- **Disk space.** Three checkout copies shrank from 5.77 GB to 2.46 GB (57%) on XFS. Across 10 live checkouts 18.4 GB was saved.
- **Speed.** Overlap scans across 130 checkouts took 0.7 to 1.4 seconds.
- **Tokens.** Agents given a conflict warning used 18.7% to 35.1% fewer tokens in small controlled tests.
- **Demo: shared disk space.** The offline demo adds three checkouts of 50 one-MiB assets. All 157,286,400 bytes (150 MiB) were matched for sharing, and a second pass found nothing more to share. Free space rose from 1,713 MiB to 1,863 MiB, a net gain of 150 MiB with all four backup archives and the common base already counted.
- **Demo: cheap repeat backups.** A five-byte edit to 40 MiB of committed data produces a backup tar under 64 KiB. Three identical backups produce one tar.
- **Demo: small agent output.** `overlap --precise --check` prints 109 bytes (66 Claude tokens, 43 GPT tokens) and `before-write` prints 67 bytes (36 Claude, 24 GPT tokens).

## Quick start

1. **Download** the binary for your system from [Releases](https://github.com/twest0001/swai/releases), compare it with `SHA256SUMS`, rename it to `swai` and run `chmod +x swai`. Git must be installed.
2. **Set up your repo.** Run `swai init` inside your Git repository. It writes nothing and prints instructions for Claude Code, Codex and Cursor. Paste them into `CLAUDE.md`, `AGENTS.md` or a Cursor rule.
3. **Check before merging.** Run `swai overlap --target main --precise --check`. It exits 0 when the merge is clean and 2 on a conflict, and lists the files affected.

Run `swai --help` for every command with examples. The [offline demo](examples/demo/README.md) walks three agents through a conflict, recovery and a clean merge.

Questions and ideas are welcome in [Discussions](https://github.com/twest0001/swai/discussions). See [CONTRIBUTING.md](CONTRIBUTING.md) to help, and [SECURITY.md](SECURITY.md) to report a vulnerability privately.

## Who it is for

Teams running several agents on a large Git repository can catch competing edits before integration. Warnings and local backups work without admin rights on ordinary filesystems including ext4 and NTFS.

## When you do not need it

Small repositories and single-agent sessions often have little overlap. Cloud-only agents with separate repositories cannot see each other's uncommitted edits. Perforce is unsupported.

## Install

**0.1.6 is tested on Linux x86-64 with ext4 and XFS.** macOS, Windows, Btrfs and ARM64 support is experimental. Builds for other platforms come from CI. We have no independent verification of those platforms or Btrfs.

Compare a download with SHA256SUMS before use. Git must be installed separately.

| System | Artifact | Run |
|---|---|---|
| Linux x86-64 or ARM64 | `swai-linux-x86_64` or `swai-linux-arm64` | Rename to `swai`, then `chmod +x swai` and `./swai --version` |
| macOS Apple silicon or Intel | `swai-macos-arm64` or `swai-macos-x86_64` | Rename to `swai`, then `chmod +x swai` and `./swai --version` |
| Windows x86-64 | `swai-windows-x86_64.exe` | Rename to `swai.exe` and run `.\swai.exe --version` in PowerShell |
| Python 3.10+ | `swai.pyz` or the wheel | `python swai.pyz --version` or `python -m pip install swai_worktree-0.1.6-py3-none-any.whl` |

The distribution name is `swai-worktree`. `swai-worktree` is not on PyPI yet, so install the wheel from Releases in a dedicated environment. Do not run `pip install swai`: another distribution installs a command with that name. For a source install run `python -m pip install .` inside a virtual environment. From a Git checkout run `swai init` to validate the target and print ready-to-use instructions for Claude Code, Codex and Cursor. The standalone script embeds the [agent guide](AGENTS.md). `swai init` works without adjacent files and writes nothing. Use `--target trunk` if needed.

## Try it from source

Start with Python 3.10+ and Git with `merge-tree --write-tree` support. When using the source scripts, keep `swai-archive` beside `swai` for backup, restore, clone and applied deduplication. Run it from a checkout or select one with `-C`. On Windows use `python swai`. The [offline demo](examples/demo/README.md) walks three agents through a conflict, recovery and a clean merge on Linux.

```sh
./swai -C ../feature overlap --target main --peer
./swai -C ../feature overlap --peer --precise -- src/math.py
./swai -C ../feature before-write src/math.py --lines 12-18 --check
./swai -C ../feature overlap --target main --precise
./swai -C ../feature overlap --target main --semantic python -m unittest
./swai -C ../feature report --since 24h
```

- **Before an edit** use the path scan for a quick heads-up about recent commits and local edits in registered sibling worktrees. It reads local refs only. Use `--peer -- path` for planned work. Combining `--peer --precise` prints a separate advisory scan. The precise preview merges your existing edits against **committed** target history. Peer working files never enter that merge. Use `--target peer-branch` to preview a peer's commits. `before-write` checks committed changes since the common ancestor as well as local edits. The line check compares proposed lines with changed hunks. Line numbers can shift.
- **Before integration** use the precise preview. It snapshots local changes, including non-ignored untracked files, in a temporary Git repository. Use `--head branch` for a committed revision alone. Ranges are positions in the merged file including Git conflict markers. They do not refer to lines on either input side. Binary conflicts may have no ranges. With `--check`, clean exits 0, a match exits 2 and a command error exits 1. Without it, scans are advisory. A semantic check also gates on conflicts. A command that runs and fails exits 3. Failure to launch it exits 1. Use `--json` on overlap, before-write or report for machine-readable results.
- **Before testing** review the combined code. The optional semantic command runs in a temporary checkout only if Git can merge the changes. It executes with your account's permissions. Use only trusted commands and repositories. Custom filters, merge drivers, LFS and local settings can change results.

## Safety

The CLI never

- deletes a workspace or overwrites an existing restore destination
- pushes commits, installs hooks or chooses conflict resolutions
- uploads backups unless you explicitly configure a remote

Cloud backup is off by default. Local backups need no administrator privileges. Restore, clone and in-place deduplication default to a preview. Clone and deduplication require verified backups before applying changes. Keep checkouts idle during storage operations. Restore stages beside the destination and renames a complete checkout. Sharing can stop partway through. Keep the source.

```sh
archive=$(./swai -C ../feature backup)
./swai restore "$archive" ../recovered --apply
./swai -C ../feature clone ../independent --apply
./swai -C ../feature dedupe ../another-checkout
```

**Archives are unencrypted and include ignored files such as `.env`.** Protect the backup directory and any copies. Encryption requires encrypted storage or an encrypted rclone destination. Encrypting the destination leaves local files unencrypted.

**Keep the backup directory together.** The SHA-256 named tar stores a manifest, tracked edits, a staged patch and unpublished commits. Regular untracked and ignored files are stored once per distinct SHA-256 under `objects/` beside the tar. Copy that directory and any `base-*.bundle` files along with the tar. Restore verifies file contents before publishing the new checkout.

**Restore works offline by default.** A clone's archive relies on its published base commit. Restore first looks in the recorded local repository. To use a different local copy, run `swai restore --base /path/to/another/clone ARCHIVE DEST --apply`.

Only use `swai restore --fetch-base ARCHIVE DEST --apply` if you trust the archive and its recorded remote. This allows Git to fetch the missing commit from the address in the archive and may use your credentials or SSH keys. Deleted branches, rewritten history, access changes or server policy can prevent recovery. Keep an independent copy of the base. Without usable remote-tracking history, the first backup saves a reusable base bundle locally.

**Disk cost.** Budget for the base if needed, retained tar files, each distinct untracked or ignored file version and temporary space for a trial checkout. Changing one byte of a large file stores another full version. In a local test with one 180 MiB untracked file and two different tracked edits, both archives shared 180 MiB of file data. Peak backup space was about 360 MiB during the trial, compared with about 720 MiB on the second backup using the prior format. Repository history, tracked edits and LFS data can require more space.

An unchanged checkout reuses the latest verified archive after hashing current files and validating dependencies. Each backup keeps the latest five archives per checkout. Use `backup --keep N` to change this for a run or `backup --prune --keep N` to trim without creating a backup. Explicit pruning also removes unreferenced objects left by interrupted backups. A new backup repairs missing or corrupt objects when the matching source bytes are still available. Shared bases and remote copies are retained separately.

The default location is `~/.local/share/swai/backups`. Set `SWAI_BACKUP_DIR` to a private directory outside the checkout. Set `SWAI_RCLONE_REMOTE` only for an additional rclone upload. Restore only trusted archives and verify hashes independently. Review [exclusions and recovery](docs/TECHNICAL-DISCLOSURE.md) before relying on a backup.

## Local logs and configuration

Each overlap appends repository and worktree locations, branch, revision IDs, matched paths, timestamps, duration and results to `~/.local/share/swai/swai-log.jsonl`. At 10 MiB the next write rotates it to `.1`, replacing the previous generation. Reports read both. Keep these records private.

The optional `~/.config/swai/site.json` is a trusted JSON object. `log` overrides the log path, `repo` sets the default report checkout and `published` can select its history repository. `reserve` sets minimum free bytes on the backup volume on all platforms. On Linux, `guard_timeout` limits the wait when the one-minute load average exceeds 30 (default wait of 60 seconds). `git_timeout` sets the subprocess timeout in seconds. **A `semantic` argument array can run programs as you** when you pass `--semantic` without a command. `semantic_timeout` limits that configured job in seconds. Review configuration and local Git filters and drivers before use.

## Comparison with disk sharing tools

For plain cloning and disk sharing, `cp --reflink` and `duperemove` are much faster on supported filesystems. Choose swai when you also need a pre-merge preview with uncommitted files, inexpensive repeat backups or a semantic test gate. Clone and deduplication verify backups before sharing working file data.

## Optional storage setup

Existing capable volumes require ordinary file permissions. An administrator may need to provision or mount a reflink-enabled filesystem first. The CLI never formats or mounts disks. Keep independent backups outside the shared device.

Linux x86-64 XFS sharing and ext4 fallback were tested locally. In-place `dedupe --apply` requires Linux x86-64 on XFS or Btrfs with reflinks. The Linux ARM64 build does not support in-place apply. Fresh clones have experimental APFS and ReFS support. Clone creates an independent repository with a full copy of the required Git history in `.git`. Only eligible working files share blocks. See the [CI workflow](.github/workflows/ci.yml) for platform checks. When cloning is unsupported the restored checkout remains usable with independent copies. No hard links are substituted.

## Evidence

The [reproduction guide](REPORT.md) measures free space with backup costs included and checks the preview against specific merge fixtures. Local configuration and later edits can change real merge outcomes.

## Related work

Clash inspired pre-write checks and Grove informed hunk comparison. See also worktree-clash, amux, Worktrunk, Graft and cowtree for parallel development and checkout management. The cmux worktree-care proposal informed the use of a bundle plus a manifest. ConE and Crystal explore early conflict detection.

[Apache License 2.0](LICENSE)
