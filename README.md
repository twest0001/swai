<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/swai-logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/swai-logo-light.svg">
  <img src="assets/swai-logo.svg" width="300" alt="swai fish logo">
</picture>

# swai · Shared Worktree AI

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/twest0001/swai)](https://github.com/twest0001/swai/releases/latest)
[![CI](https://github.com/twest0001/swai/actions/workflows/ci.yml/badge.svg)](https://github.com/twest0001/swai/actions/workflows/ci.yml)

**Know before your coding agents collide.** swai previews the Git merge of every open agent pull request against the base branch and against each other, comments one conflict matrix with a suggested merge order, and warns local agents before they edit the same code as a sibling worktree. It is built for repositories where many agents work at once and competing edits are common; it helps less with one to three agents on a small repository.

- **Conflict preview (the main product).** A GitHub Action and a GitLab template for cloud and CI agents ([below](#use-as-a-github-action)); hooks for Claude Code, Cursor and Codex, an MCP server and a CLI for local agents. In a replay of 900 merges from git, cpython and emacs, line-range warnings caught 70% of the conflicts before the branch was finished and flagged 11% of the clean merges, comparing against everything on the target since the fork. The default 24-hour look-back catches 35% and flags 4% ([method and rerun command](REPORT.md), [raw output](docs/evidence/public-replay.txt)). Every overlap prints which window it used.
- **Storage and warm caches (the optional `swai-store` add-on).** Verified backups and copy-on-write clones of a checkout and of its warm Unity `Library` or Unreal `DerivedDataCache`, so a new agent workspace shares disk blocks with the original instead of copying them. Linux XFS is the tested path; see [docs/STORAGE.md](docs/STORAGE.md) and [docs/WARM-CACHE.md](docs/WARM-CACHE.md).

No token or time savings are claimed yet. An A/B on public repositories is in progress; [REPORT.md](REPORT.md) lists what is not measured.

## Use as a GitHub Action

Published on the GitHub Marketplace as **swai PR conflict matrix**: it previews every open pull request against the base branch and against each other, keeps one comment up to date and suggests a merge order. It needs no checkout and never runs pull request code. Save as `.github/workflows/swai-pr-matrix.yml`:

```yaml
name: PR conflict matrix
on:
  pull_request:
    types: [opened, reopened, synchronize, ready_for_review, labeled, unlabeled]
  push:
    branches: [main]
  workflow_dispatch:
permissions:
  contents: read
  pull-requests: write
jobs:
  matrix:
    runs-on: ubuntu-latest
    steps:
      - uses: twest0001/swai@v0.3.0
        with:
          fail-on-conflict: false
```

Pin the release tag or a commit SHA. Inputs, outputs and the fork-pull-request caveat are in [docs/PR-MATRIX.md](docs/PR-MATRIX.md); GitLab has a template there too.

## Quick start

1. **Download** the binary for your system from [Releases](https://github.com/twest0001/swai/releases), compare it with `SHA256SUMS` (or run `gh attestation verify FILE --repo twest0001/swai`), rename it to `swai` and run `chmod +x swai` (other ways to install: [docs/INSTALL.md](docs/INSTALL.md)). Git 2.38 or newer must be installed.
2. **Set up your repo.** Run `swai init` inside your Git repository. It writes nothing and prints instructions for Claude Code, Codex and Cursor. `swai init --agent claude` (or `cursor`, `codex`) prepares a pre-edit hook and the MCP server ([docs](docs/AGENT-INTEGRATIONS.md)).
3. **Check before merging.** `swai overlap --target main --precise --check` exits 0 when the merge is clean and 2 on a conflict, and lists the files.
4. **New workspaces (storage add-on).** `swai warm ../ready ../new-workspace` previews a warm-cache clone; add `--apply --verify` to do it. `swai-store clone ../copy --apply` clones a whole checkout. Both preview unless you pass `--apply`.

`swai --help` lists every command. The [offline demo](examples/demo/README.md) walks three agents through a conflict, recovery and a clean merge.

## Features

What swai does today. Everything listed here ships in the release and has tests; the [CHANGELOG](CHANGELOG.md) says which version added it.

**Conflict warnings**

- Hunk-level overlap warnings by default, `--by-path` for any shared file and `--symbols` for the same function or class (needs tree-sitter), checked against sibling worktrees and recent commits on the target.
- A look-back window that every scan prints (`window: last 24h` or `window: since fork`, and `"window"` in the JSON): 24 hours by default, `--since 36h` or `--hours 36` to change it, and `--since fork` for everything on the target since your branch left it (`"since"` in `site.json` sets it per machine). The 24-hour default flags fewer clean merges and misses more conflicts on long-lived branches; the table is in [REPORT.md](REPORT.md#window-before-and-after).
- Merge preview with `--precise`: a real Git merge of your working files, including local edits and untracked files, with the conflicting paths and line ranges. `--check` gives exit codes for scripts, and `--semantic` runs your own trusted command on the merged result.
- `before-write` for one file or line range before an edit, and `swai claim` to announce the files, lines or symbols you are about to edit so other worktrees are warned. Claims expire on their own and never change a file ([docs](docs/CLAIMS.md)).
- Binary files that two sides changed are reported whatever the lines, and files locked in Git LFS by someone else are reported when a server is configured ([how the warnings work](docs/HOW-IT-WORKS.md)).
- Perforce, read-only: files that someone else has opened or locked in Perforce are reported. swai only runs `p4 fstat` and never changes anything in Perforce. Tested against a real Helix Core server ([docs](docs/PERFORCE.md)).
- Unity: `.meta` files travel with their asset, duplicate GUIDs and orphaned `.meta` files are flagged, and UnityYAMLMerge says whether a conflicted scene or prefab would resolve ([docs](docs/UNITY.md)).
- Jujutsu (`jj`) workspaces and changes alongside Git worktrees. Git stays the default ([docs](docs/JUJUTSU.md)).
- `swai report` summarizes your local log of warnings against the merges that followed.

**Where it runs**

- Hooks for Claude Code, Cursor and Codex that warn before an edit, and an MCP server with the same checks. `swai init` prints the instructions and `init --agent --apply` installs them ([docs](docs/AGENT-INTEGRATIONS.md)).
- A pull request conflict matrix with a merge order, as a GitHub Action and a GitLab template ([docs](docs/PR-MATRIX.md)).
- Versioned JSON output (`"schema": 1`, [docs](docs/JSON.md)) and a guide for orchestrators that start and supervise agents ([docs](docs/EMBEDDING.md)).
- Binaries for Linux, macOS and Windows, a zipapp, a wheel (`pip install swai-worktree`) and a Homebrew formula ([install](docs/INSTALL.md)).

**Storage (the optional `swai-store` add-on)**

- Verified backups and restore on every platform, with a trial restore before anything is shared.
- Clone with shared storage: reflinks on Linux x86-64 (XFS, and Btrfs without independent verification), experimental on APFS (macOS) and on ReFS or a Dev Drive (Windows). Linux ARM64 has backup and restore only. Where the filesystem cannot share blocks, clone keeps independent copies.
- `dedupe` of identical file data between checkouts on Linux x86-64 (XFS or Btrfs), `swai sharing` to report shared and unique disk space, and `swai warm` to clone a warm Unity Library or Unreal DerivedDataCache into a new workspace.
- Each of these previews by default and changes nothing without `--apply`. The [platforms table](docs/INSTALL.md#platforms) and [docs/STORAGE.md](docs/STORAGE.md) say what runs where.

Other version control (Plastic SCM, Lore): [open an issue](https://github.com/twest0001/swai/issues) if you use one. Ideas and votes are welcome in [Discussions](https://github.com/twest0001/swai/discussions).

## Safety

The CLI never deletes a workspace, overwrites an existing restore destination, pushes commits or chooses conflict resolutions, and hooks are installed only with `--apply`. **Backups include `.env` and other ignored files, unencrypted: treat the backup directory as a secret store.** `--semantic` runs your command with your permissions on the other branch's code. More in [docs/SAFETY.md](docs/SAFETY.md) and [SECURITY.md](SECURITY.md).

## More

[How the warnings work](docs/HOW-IT-WORKS.md) · [Install and platforms](docs/INSTALL.md) · [Configuration and logs](docs/CONFIGURATION.md) · [JSON output](docs/JSON.md) · [Perforce](docs/PERFORCE.md) · [Embedding](docs/EMBEDDING.md) · [Related work](docs/RELATED-WORK.md) · [Contributing](CONTRIBUTING.md) · [Discussions](https://github.com/twest0001/swai/discussions)

[Apache License 2.0](LICENSE)
