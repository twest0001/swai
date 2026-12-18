<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/swai-logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/swai-logo-light.svg">
  <img src="assets/swai-logo.svg" width="300" alt="swai fish logo">
</picture>

# swai · Shared Worktree AI

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/twest0001/swai)](https://github.com/twest0001/swai/releases/latest)
[![CI](https://github.com/twest0001/swai/actions/workflows/ci.yml/badge.svg)](https://github.com/twest0001/swai/actions/workflows/ci.yml)

**Know before your coding agents collide.** swai warns when two agents, branches or pull requests are about to edit the same code, and previews the Git merge before anyone integrates. It is meant to be the conflict-awareness layer for anyone running more than one agent, wherever those agents run.

- **Local agents in worktrees.** A CLI, plus hooks for Claude Code, Cursor and Codex and an MCP server, warn before an edit and preview the merge before a branch is reported ready.
- **Cloud and CI agents.** A GitHub Action and GitLab template preview every open pull request against the base branch and against each other, post one conflict matrix and suggest a merge order.
- **Storage add-on.** `swai-store` adds verified backups and copy-on-write clones for teams that run many large checkouts on one machine. It is optional and separate from the preview.

## Who it is for

It helps most today when **many agents work in one large Git repository**, especially game projects with big assets, and when you run on **Linux**. Competing edits are common there, and a conflict found at merge time costs a rebase, a re-run of the tests and a lot of tokens.

It helps less with one to three agents on a small repository, where overlap is rare. Agents in fully separate clones cannot see each other's uncommitted edits, so they only get the pushed-branch checks (the Action covers those). Perforce is supported only for the read-only opened-by-others warning ([docs](docs/PERFORCE.md)); swai does not preview merges there.

## Results

Measured on real Git histories, in one environment (Linux x86-64, Git 2.43). The first group comes from one private game project that cannot be rerun. The second group comes from public repositories and **you can rerun it** with one script. Your repositories, filesystems and agents will differ.

### How often a cheap warning is right

In a replay of 111 past merges from one large game project, a path scan caught **35 of 36 conflicts** but also flagged **39 of 75 clean merges**, a 52% false-alarm rate. Git's merge preview flagged all 36 conflicts and none of the clean merges (36/36, 0/75), but that run applies the same merge engine to the same final inputs that defined the reference answers. Treat it as a consistency check. It cannot show how well swai predicts conflicts in unfinished work.

### Cutting the false alarms

The pre-edit warning now compares **changed line ranges, not whole files** (`--by-path` brings back the old behaviour, and `--symbols` compares functions and classes). To measure it on unfinished work, [`experiments/inprogress_replay.py`](experiments/inprogress_replay.py) takes real merge commits from public repositories, cuts each branch at 25, 50 and 75 percent of its commits, and sets each cut against the mainline of that moment. Git's verdict on the final two parents is the reference. The table counts a merge as warned if any of the three cuts raised a warning.

Each cell is **conflicts caught early · clean merges flagged early**, comparing against every mainline commit since the fork.

| Repository (merges, conflicted) | Path scan | Line ranges (default) | Functions and classes | Merge preview |
|---|---|---|---|---|
| git/git (300, 61) | 45 of 61 (74%) · 139 of 239 (58%) | 32 of 61 (52%) · 31 of 239 (13%) | 36 of 61 (59%) · 56 of 239 (23%) | 23 of 61 (38%) · 0 of 239 (0%) |
| python/cpython (300, 93) | 74 of 93 (80%) · 61 of 207 (29%) | 65 of 93 (70%) · 22 of 207 (11%) | 65 of 93 (70%) · 24 of 207 (12%) | 66 of 93 (71%) · 14 of 207 (7%) |
| emacs-mirror/emacs (300, 104) | 98 of 104 (94%) · 139 of 196 (71%) | 84 of 104 (81%) · 15 of 196 (8%) | 84 of 104 (81%) · 18 of 196 (9%) | 89 of 104 (86%) · 43 of 196 (22%) |
| **All three** | **217 of 258 (84%) · 339 of 642 (53%)** | **181 of 258 (70%) · 68 of 642 (11%)** | **185 of 258 (72%) · 98 of 642 (15%)** | **178 of 258 (69%) · 57 of 642 (9%)** |

Across the three repositories line ranges caught 181 of 258 conflicts (70%) and flagged 68 of 642 clean merges (11%). The path scan caught 217 (84%) but flagged 339 (53%), close to the 52% seen on the private project. The merge preview is exact on the two states it is given: its misses are conflicts that only appear when later edits arrive.

How to read it: "caught" is the share of merges that finally conflicted and were warned about earlier. "False alarm" is the share of merges that finally merged cleanly but were warned anyway. A warning that led someone to merge the mainline into the branch early counts as a false alarm here, so every row is pessimistic about false alarms, and the merge preview row shows how large that effect is. The table compares against every mainline commit since the fork. The default look-back of `swai overlap` is 24 hours, which catches far fewer conflicts on long-lived branches (the 24-hour rows are in the report). Rerun with `experiments/public_replay.sh`; [REPORT.md](REPORT.md) has the method, the exact revisions and the limits.

### Storage, speed and tokens

- **Disk space.** Three checkout copies shrank from 5.77 GB to 2.46 GB (57%) on XFS. That figure is for three checkouts that were not identical, one of them using about a third less disk than the others. Savings grow with the number of copies that share content: for k identical copies the ceiling is 1 − 1/k, which is 67% for three and 98% for sixty. Across 10 live checkouts 18.4 GB was saved.
- **A live fleet, measured Dec 18, 2026.** Unannounced PC game (Unity), 124 agent workspaces on Linux XFS, measured Dec 18, 2026: 268 GB of workspace files stored in 44 GB of disk, including swai's backups (83% saved¹). Library and editor caches excluded. Switch took 2.2 hours. A second reading is planned for Dec 25 and will be added to this line.
  - **Why it is higher than the 57% above.** These workspaces started from the same repository state, so they share most of their content (about 2.16 GB of files each, about 357 MB of disk each). Three copies cannot pass 67%, and the ceiling rises with the number of copies.
  - **How it was measured.** From file extent data (`FS_IOC_FIEMAP`), file by file, counting each shared block once, on the workspaces only. It is not a free-space before and after comparison. The 124 workspaces are 77 converted in that switch plus 47 older clones already on swai; none failed.
  - **What is counted.** "Workspace files" is the sum of file sizes (267.7 GB, 1.43 million files). "Disk" is the volume's used space (53.8 GB) minus 9.5 GB of separate editor copies kept on the same volume: 44.3 GB. It includes the shared base, the `objects/` store, leftover staging copies, 20.8 MB of backup archives and filesystem metadata, and about 12 GB in directories the measurement could not itemize. Excluded: Library, Temp, Logs, `obj`, `.vs` and `UserSettings` folders, the editor copies, and cloud backups.
  - **One site, one run.** This is a single machine and not a controlled test. Your saving depends on how much your checkouts share.

¹ 83% is the conservative figure. Counting workspace files alone (31.0 GB, 250 MB each) it is up to 88%.
- **Speed.** Overlap scans across 130 checkouts took 0.7 to 1.4 seconds.
- **Tokens.** Only a small pilot so far (12 paired trials, synthetic tasks). It is not a claim; the numbers and limits are in [REPORT.md](REPORT.md).
- **Demos you can rerun.** The offline demo adds three checkouts of 50 one-MiB assets: all 157,286,400 bytes (150 MiB) were matched for sharing, and free space rose by 150 MiB with all backups counted. `overlap --precise --check` prints 109 bytes and `before-write` prints 67 bytes.

## Quick start

1. **Download** the binary for your system from [Releases](https://github.com/twest0001/swai/releases), compare it with `SHA256SUMS`, rename it to `swai` and run `chmod +x swai`. Git 2.38 or newer must be installed.
2. **Set up your repo.** Run `swai init` inside your Git repository. It writes nothing and prints instructions for Claude Code, Codex and Cursor. Paste them into `CLAUDE.md`, `AGENTS.md` or a Cursor rule. To install a pre-edit hook and the MCP server instead, run `swai init --agent claude` (or `cursor`, `codex`); see [docs/AGENT-INTEGRATIONS.md](docs/AGENT-INTEGRATIONS.md).
3. **Check before merging.** Run `swai overlap --target main --precise --check`. It exits 0 when the merge is clean and 2 on a conflict, and lists the files affected.
4. **For cloud and CI agents**, add the Action in [docs/PR-MATRIX.md](docs/PR-MATRIX.md) so every open pull request is previewed against `main` and against the others.

Run `swai --help` for every command with examples. The [offline demo](examples/demo/README.md) walks three agents through a conflict, recovery and a clean merge. Questions and ideas are welcome in [Discussions](https://github.com/twest0001/swai/discussions). See [CONTRIBUTING.md](CONTRIBUTING.md) to help, and [SECURITY.md](SECURITY.md) to report a vulnerability privately.

## How the warnings work

```sh
swai overlap --target main --peer                      # lines you and a peer both changed
swai overlap --target main --peer -- src/a.py:12-18    # plan lines you have not edited yet
swai before-write src/a.py --lines 12-18 --check       # just before editing
swai overlap --target main --precise --check           # before reporting ready
swai overlap --target main --peer --symbols            # same function or class, needs tree-sitter
swai overlap --target main --peer --by-path            # any shared file (more false alarms)
swai claim add src/a.py:12-18 src/b.py::parse --ttl 2h # tell other agents what you are about to edit
swai claim list; swai claim release --all              # who claimed what; drop yours when done
```

- **Before an edit** swai compares the lines each side changed since the common ancestor, in your files and in sibling worktrees and recent commits. Two changes that touch or overlap count, because Git reports touching edits as a conflict. One change made on both sides, such as a cherry-pick, does not. A planned file with no line range is shown as a **note** with the other side's changed lines and does not fail `--check`; give a range as `path:START-END` to compare it. Predictions of this kind agree with Git's own result on random single-hunk edits in the test suite.
- **Binary files and Git LFS locks.** Git cannot merge a binary, so a second change to one is always a conflict, whatever lines you plan. `before-write` and `overlap` treat a file as binary when `.gitattributes` says so (`binary`, `-diff`, `merge=binary`, `filter=lfs`) or when its first 8000 bytes hold a NUL byte, and report it as changed in a peer worktree even if you give lines (`"binary": true` in the JSON). For files under Git LFS or marked `lockable`, swai also asks `git lfs locks` and reports locks held by someone else as `locks` (exit 2 with `--check`). That needs `git-lfs` and a configured server; without one the check is skipped (`"lfs": "unavailable"`) and only the local worktree comparison runs. Set `SWAI_LFS_LOCKS=off`, or `"lfs_locks": false` in `~/.config/swai/site.json`, to skip the server query. The agent hook and the MCP tools show both.
- **With `--symbols`** both sides are widened to the function or class they touch, so two edits in different lines of one function warn. It needs `tree-sitter` and the grammar of the language (`python -m pip install 'swai-worktree[symbols]'`, or install `tree-sitter` and the `tree-sitter-*` grammars yourself). Languages without a grammar are compared by lines. Set `"symbols": true` in the site file to make it the default.
- **Declared intent.** `swai claim add` announces the files, lines or symbols you are about to edit. Claims live in the shared git directory, expire on their own, and `before-write`, the hooks and the MCP server warn when another worktree claimed what you are about to edit. They never lock or change a file. See [docs/CLAIMS.md](docs/CLAIMS.md).
- **Before integration** use the precise preview. It snapshots local changes, including non-ignored untracked files, in a temporary Git repository and merges them against **committed** target history. Use `--head branch` for a committed revision alone. Ranges are positions in the merged file including Git conflict markers. Binary conflicts may have no ranges. With `--check`, clean exits 0, a match exits 2 and a command error exits 1. A semantic check also gates on conflicts, and a command that runs and fails exits 3. Use `--json` on overlap, before-write or report for machine-readable results.
- **Before testing** the optional semantic command runs in a temporary checkout of the merged result, only if Git can merge the changes. **It executes with your account's permissions.** See [Safety](#safety-and-secrets).

- **In a Unity project** an asset and its `.meta` file count as one unit. The preview flags GUIDs used by two assets, assets left without a `.meta` (or the reverse) by a merge, and tells you whether UnityYAMLMerge would resolve a conflicted `.unity`, `.prefab` or `.asset` file. See [Unity projects](docs/UNITY.md).

Each overlap appends a record to a local log, and `swai report --since 24h` summarizes warnings against the merges that followed.

## Platforms

| Platform | Preview commands, hooks and MCP | Storage add-on |
|---|---|---|
| Linux x86-64 | Full unit suite in CI (Python 3.10 to 3.12) | `backup`, `restore`, `clone`; `dedupe --apply` on XFS or Btrfs with reflinks |
| Linux ARM64 | Release build smoke-tested on an ARM runner | `backup`, `restore`; no in-place `dedupe --apply` |
| macOS (Apple silicon, Intel) | Portable preview tests run in CI on macOS; release builds smoke-tested on both CPUs | `backup`, `restore`; `clone` on APFS is experimental; no `dedupe` |
| Windows x86-64 | Portable preview tests run in CI on Windows; release build smoke-tested | `backup`, `restore`; `clone` on ReFS or a Dev Drive is experimental; no `dedupe` |

The conflict preview needs no reflinks and works on any filesystem Git runs on. **Storage features that share disk blocks are Linux-first.** See the [CI workflow](.github/workflows/ci.yml) for exactly what runs where. Btrfs has no independent verification.

## Install

| System | Artifact | Run |
|---|---|---|
| Linux x86-64 or ARM64 | `swai-linux-x86_64` or `swai-linux-arm64` | Rename to `swai`, then `chmod +x swai` and `./swai --version` |
| macOS Apple silicon or Intel | `swai-macos-arm64` or `swai-macos-x86_64` | Rename to `swai`, then `chmod +x swai` and `./swai --version` |
| Windows x86-64 | `swai-windows-x86_64.exe` | Rename to `swai.exe` and run `.\swai.exe --version` in PowerShell |
| macOS or Linux with Homebrew | the `swai.pyz` release asset, via the tap | `brew install twest0001/swai/swai` |
| Python 3.10+ | `swai.pyz` or the wheel | `python swai.pyz --version` or `python -m pip install swai-worktree` |

Homebrew installs the release `swai.pyz` with Homebrew's Python and Git and checks its checksum. It installs both `swai` and `swai-store`, from two release files (`swai.pyz` and `swai-store.pyz`). The formula lives in [packaging/homebrew](packaging/homebrew); each release also carries it as the `swai.rb` asset. Compare a download with `SHA256SUMS` before use. Git must be installed separately, except with Homebrew. Install from PyPI with `pip install swai-worktree` (in a virtual environment or with `pipx install swai-worktree`). The PyPI name is `swai-worktree`; the command stays `swai`. Do not run `pip install swai`: that is a different package on PyPI that installs a command with the same name. The `swai-worktree` wheel, the zipapp and the native programs carry the preview, claims, hooks and MCP server and **no storage code**: backups, restore, clones and dedupe are the separate `swai-store` add-on (the `swai_store-VERSION` wheel and `swai-store.pyz` of each release, installed next to `swai`). Without it, `swai backup` and the other storage commands print what to install and exit 1. For a source install run `python -m pip install .` inside a virtual environment. The standalone script embeds the [agent guide](AGENTS.md), and `swai init` works without adjacent files.

From source, keep `swai-agent` beside `swai` (and `swai-store` with `swai-archive` for the storage commands), run it from a checkout or select one with `-C`, and on Windows use `python swai`. Python 3.10 or newer and Git with `merge-tree --write-tree` support are required.

## swai-store: the storage add-on

`swai-store` is a separate program and package for teams that keep many large checkouts on one machine. `swai` itself holds none of its code. When `swai-store` is installed (beside the script, in the same Python environment, on `PATH` or named by `SWAI_STORE`), `swai store ...`, the old `swai backup`, `restore`, `clone` and `dedupe`, and `swai warm --apply` run it; the old names print a deprecation note on standard error. Set `SWAI_NO_DEPRECATION_NOTE=1` to silence it. Without it they exit 1 and say to install it.

- **More agents on the same machine.** Checkouts that share file blocks cost little extra disk, so a new agent workspace can be ready in seconds instead of a full copy. In the measurements a fourth reflink copy of a 2 GB checkout took 1.4 seconds and added about 7 MB.
- **Safe to try.** Every backup is verified by a trial restore before anything is shared, and clone and dedupe refuse to proceed without a verified backup. Without `--apply` they only preview.
- **What it adds over `cp --reflink` and `duperemove`.** Those are faster and simpler for plain copying and block sharing, and you should use them if that is all you need. swai-store adds verified backups before sharing, sharing that understands Git checkouts (it keeps each checkout independent and restorable), and the conflict preview in the same tool.

```sh
archive=$(swai-store backup)
swai-store restore "$archive" ../recovered --apply
swai-store clone ../independent --apply
swai-store dedupe ../another-checkout
```

Details are in [docs/STORAGE.md](docs/STORAGE.md): archive layout, disk cost, retention, restore and the optional rclone upload.

## Safety and secrets

The CLI never deletes a workspace, overwrites an existing restore destination, pushes commits, installs hooks without `--apply` or chooses conflict resolutions. Cloud backup is off by default.

- **Backups include `.env`.** Archives and the `objects/` store beside them hold untracked and ignored files such as `.env`, keys and local configuration, unencrypted. **Treat the backup directory as a secret store.** swai creates it private (mode 700) and refuses to back up into a directory other users can read. Protect any copy you make, and use disk encryption or an encrypted rclone destination for off-machine copies.
- **`--semantic` runs commands.** A command after `--semantic`, or the `semantic` array in the site file when you pass `--semantic` alone, runs with your permissions in a checkout of the merged result, which contains the other branch's code. Use only trusted commands and branches, and keep the site file writable by you alone.
- **`restore --fetch-base` uses your Git credentials.** It lets Git fetch a missing base commit from the remote recorded in the archive, with your credential helpers and SSH keys. Use it only for archives you trust, and prefer `--base` with a local clone.
- **Local log.** Each overlap records repository and worktree locations, branch names, revisions and matched paths in `~/.local/share/swai/swai-log.jsonl`. Keep it private.

[SECURITY.md](SECURITY.md) has the full notes and how to report a vulnerability.

## Features

What swai does today. Everything listed here ships in the release and has tests; the [CHANGELOG](CHANGELOG.md) says which version added it.

**Conflict warnings**

- Hunk-level overlap warnings by default, `--by-path` for any shared file and `--symbols` for the same function or class (needs tree-sitter), checked against sibling worktrees and recent commits on the target.
- A look-back window: 24 hours by default, `--since 36h` or `--hours 36` to change it, and `--since fork` for everything on the target since your branch left it (`"since"` in `site.json` sets it per machine).
- Merge preview with `--precise`: a real Git merge of your working files, including local edits and untracked files, with the conflicting paths and line ranges. `--check` gives exit codes for scripts, and `--semantic` runs your own trusted command on the merged result.
- `before-write` for one file or line range before an edit, and `swai claim` to announce the files, lines or symbols you are about to edit so other worktrees are warned. Claims expire on their own and never change a file ([docs](docs/CLAIMS.md)).
- Binary files that two sides changed are reported whatever the lines, and files locked in Git LFS by someone else are reported when a server is configured ([how the warnings work](#how-the-warnings-work)).
- Perforce, read-only: files that someone else has opened or locked in Perforce are reported. swai only runs `p4 fstat` and never changes anything in Perforce. Tested against a fake `p4` so far, not a real server ([docs](docs/PERFORCE.md)).
- Unity: `.meta` files travel with their asset, duplicate GUIDs and orphaned `.meta` files are flagged, and UnityYAMLMerge says whether a conflicted scene or prefab would resolve ([docs](docs/UNITY.md)).
- Jujutsu (`jj`) workspaces and changes alongside Git worktrees. Git stays the default ([docs](docs/JUJUTSU.md)).
- `swai report` summarizes your local log of warnings against the merges that followed.

**Where it runs**

- Hooks for Claude Code, Cursor and Codex that warn before an edit, and an MCP server with the same checks. `swai init` prints the instructions and `init --agent --apply` installs them ([docs](docs/AGENT-INTEGRATIONS.md)).
- A pull request conflict matrix with a merge order, as a GitHub Action and a GitLab template ([docs](docs/PR-MATRIX.md)). Use the Action from a pinned commit until its `v0` tag is published.
- Versioned JSON output (`"schema": 1`, [docs](docs/JSON.md)) and a guide for orchestrators that start and supervise agents ([docs](docs/EMBEDDING.md)).
- Binaries for Linux, macOS and Windows, a zipapp, a wheel (`pip install swai-worktree`) and a Homebrew formula ([Install](#install)).

**Storage (the optional `swai-store` add-on)**

- Verified backups and restore on every platform, with a trial restore before anything is shared.
- Clone with shared storage: reflinks on Linux x86-64 (XFS, and Btrfs without independent verification), experimental on APFS (macOS) and on ReFS or a Dev Drive (Windows). Linux ARM64 has backup and restore only. Where the filesystem cannot share blocks, clone keeps independent copies.
- `dedupe` of identical file data between checkouts on Linux x86-64 (XFS or Btrfs), `swai sharing` to report shared and unique disk space, and `swai warm` to clone a warm Unity Library or Unreal DerivedDataCache into a new workspace.
- Each of these previews by default and changes nothing without `--apply`. The [Platforms](#platforms) table and [docs/STORAGE.md](docs/STORAGE.md) say what runs where.

Other version control (Plastic SCM, Lore): [open an issue](https://github.com/twest0001/swai/issues) if you use one. Ideas and votes are welcome in [Discussions](https://github.com/twest0001/swai/discussions).

## Local logs and configuration

The optional `~/.config/swai/site.json` is a trusted JSON object. `log` overrides the log path, `repo` sets the default report checkout and `published` can select its history repository. `symbols` turns on symbol comparison. `unity` set to `false` turns off the Unity checks, and `unity_yaml_merge` names the UnityYAMLMerge to run on conflicted Unity YAML (a path or a command array, trusted like `semantic`). `reserve` sets minimum free bytes on the backup volume. On Linux, `guard_timeout` limits the wait when the one-minute load average exceeds 30 (default 60 seconds). `git_timeout` sets the subprocess timeout in seconds. **A `semantic` argument array can run programs as you** when you pass `--semantic` without a command, and `semantic_timeout` limits that job in seconds. Review configuration and local Git filters and drivers before use. At 10 MiB the log rotates to `.1`, replacing the previous generation, and reports read both.

## Warm Unity and Unreal caches

A new checkout has no Unity `Library`, so the editor reimports every asset before work can start. On a block-cloning volume `swai warm` gives the new checkout a warm `Library` (or Unreal `DerivedDataCache`) from another checkout in seconds, with almost no extra disk.

```sh
./swai warm ../ready ../new-workspace              # preview: divergence and whether storage can be shared
./swai warm ../ready ../new-workspace --apply --verify
./swai sharing ../ready ../new-workspace --subdir Library --record --compare
```

It refuses to clone from or into a project an editor has open, across editor versions, onto a volume that cannot share blocks, or over an existing `Library` unless you pass `--replace` (which moves it aside, never deletes it). It reports how many input files differ so you know what the editor will reimport, and `--verify` opens the editor once and counts the real reimports. On a project with about 11,000 assets a warm start took 2 to 5 minutes instead of 32, with the clone itself under 30 seconds and almost no extra disk. Linux XFS is tested. APFS and ReFS paths are implemented but not run on real hardware. See [warm caches](docs/WARM-CACHE.md).


## Related work

Clash inspired pre-write checks and Grove informed hunk comparison. See also worktree-clash, amux, Worktrunk, Graft and cowtree for parallel development and checkout management, and ConE and Crystal for early conflict detection. The cmux worktree-care proposal informed the use of a bundle plus a manifest. For plain cloning and disk sharing, `cp --reflink` and `duperemove` are much faster on supported filesystems.

[Apache License 2.0](LICENSE)
