# Security policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.3.x   | Yes       |
| 0.2.x   | Fixes for serious problems only; please upgrade |
| older   | No        |

## Reporting a vulnerability

Please report vulnerabilities privately with GitHub private vulnerability reporting: open the **Security** tab of this repository and choose **Report a vulnerability**. Do not open a public issue or discussion.

Include the swai version, your OS and filesystem, the Git version, and steps to reproduce. Do not attach backup archives or `.env` files, and remove any secrets from logs.

You can expect an acknowledgement within a few days. Fixes ship in the next patch release of the current 0.x line. Reports are credited in the CHANGELOG unless you ask us not to.

## What swai executes

swai is a Python program (3.10 or newer, no third-party packages; `tree-sitter` only with the optional `symbols` extra). It runs these programs, with your account's permissions, and no others:

- **`git`** for everything: reading history, `merge-tree`, temporary repositories and checkouts for the preview. Git filters, merge drivers, hooks and LFS settings in your configuration run as they do for any Git command.
- **`git lfs locks`** (only for files that are LFS-tracked or `lockable`), **`p4 fstat`** (read-only, only when Perforce is configured) and **`jj`** (only in a Jujutsu workspace).
- **`UnityYAMLMerge`**, only in a Unity project and only if it is installed or named in `site.json` (`unity_yaml_merge`).
- **Your own commands**, only when you ask: the `--semantic` command or the `semantic` site setting, and `rclone` when you set `SWAI_RCLONE_REMOTE`.
- Hooks and the MCP server (below) call `swai` itself.

swai never runs code from a branch it is comparing, except through `--semantic`, and never pushes, force-pushes, deletes a workspace or resolves a conflict. Commands that change anything on disk preview by default and need `--apply`.

## Network

**swai makes no network connections by default.** Network traffic comes only from tools you configured or features you turn on:

- `git lfs locks` and `p4 fstat` talk to the LFS or Perforce server you already use.
- `swai-store restore --fetch-base` lets Git fetch from the remote recorded in the archive (restricted to `https`, `ssh` and local files).
- `rclone` upload runs only if `SWAI_RCLONE_REMOTE` is set.
- The GitHub Action and GitLab template call the GitHub or GitLab API with the token the workflow gives them, to read pull requests and keep one comment up to date. The Action reads with `contents: read` and writes only that comment (`pull-requests: write`), and never executes pull request code.
- There is no telemetry, update check or crash reporting.

## Hooks and the MCP server

`swai init` only prints instructions. `swai init --agent claude|cursor|codex --apply` writes a pre-edit hook entry and an MCP server entry into that agent's own configuration file (for example `.claude/settings.json`) and nothing else; without `--apply` it shows the change. The hook and the MCP server run `swai before-write` and `swai overlap` with the file path the agent is about to edit. They only read and never change a file themselves. By default (`SWAI_HOOK_MODE=once`) the hook refuses the first edit of a flagged file once so the agent sees the warning, and lets the retry through; `context` only adds the warning, `block` refuses every flagged edit and `off` disables it. File paths, branch names and commit subjects come from the agent or from other branches, so swai treats them as untrusted data and an agent should too. Remove the entries from that file to uninstall.

## Files swai writes, and their permissions

| Location | Contents | Mode |
|---|---|---|
| `~/.local/share/swai/swai-log.jsonl` (rotates at 10 MiB) | repository and worktree paths, branch names, revisions, matched paths | directory 700, file 600 |
| `<git common dir>/swai/claims/` | what each worktree announced it will edit; expires on its own | directory 700 |
| `~/.local/share/swai/hook/` | which warnings a hook already showed in a session; pruned after 3 days | directory 700 |
| `~/.config/swai/site.json` (you create it) | settings, including commands that `--semantic` may run | yours; keep it writable by you alone |
| backup directory (`swai-store`) | archives and an `objects/` store of your files, including `.env`, **unencrypted** | directory 700; swai refuses a directory that group or others can access (on Windows it relies on your profile permissions) |
| restored checkouts | restored with the recorded file modes | new directory 700 |

Nothing is written outside these places except the temporary directories used for a preview, which are removed afterwards.

## Using swai safely

swai runs on your machine with your permissions and reads your repositories. These are the places where that matters.

- **Backups contain secrets.** `swai-store backup` archives untracked and ignored files such as `.env`, keys and local configuration, unencrypted, plus an `objects/` store beside the archive. Treat the backup directory as a secret store. swai creates it with mode 700 and refuses to back up into a directory that group or other users can access (on Windows it relies on your profile folder permissions). Copies you make, rclone uploads and archives attached to bug reports are not protected by that check. Cloud upload is off until you set `SWAI_RCLONE_REMOTE`. Deleting an old archive does not securely erase it.
- **`--semantic` and the `semantic` site setting run arbitrary commands.** The command runs with your account's permissions in a checkout of the merged result, which includes the other branch's code. Anyone who can edit `~/.config/swai/site.json` can make `swai overlap --semantic` run a program of their choice, so keep that file writable by you alone. Do not run semantic checks on branches you do not trust. Git filters, merge drivers and LFS settings in your Git configuration also run during previews.
- **`swai-store restore --fetch-base` uses your Git credentials.** It lets Git fetch a missing base commit from the remote recorded in the archive, with your credential helpers and SSH keys. An archive from someone else can name a host you did not mean to contact. swai limits the fetch to `https`, `ssh` and local files and rejects addresses with embedded passwords, but you must trust the archive. The default is to restore offline; use `--base` with a local clone instead.
- **Hooks and the MCP server** run `swai` with file paths and branch names chosen by the agent. Treat those names as untrusted data. `swai init --agent` only previews its changes until you add `--apply`.
- **The local log** records repository and worktree paths, branch names, revisions and matched paths in `~/.local/share/swai/swai-log.jsonl`. Keep it private, and review it before sharing a report.
