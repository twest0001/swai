# Security policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |

## Reporting a vulnerability

Please report vulnerabilities privately with GitHub private vulnerability reporting: open the **Security** tab of this repository and choose **Report a vulnerability**. Do not open a public issue or discussion.

Include the swai version, your OS and filesystem, the Git version, and steps to reproduce. Do not attach backup archives or `.env` files, and remove any secrets from logs.

You can expect an acknowledgement within a few days. Fixes ship in the next 0.1.x patch release.

## Using swai safely

swai runs on your machine with your permissions and reads your repositories. These are the places where that matters.

- **Backups contain secrets.** `swai-store backup` archives untracked and ignored files such as `.env`, keys and local configuration, unencrypted, plus an `objects/` store beside the archive. Treat the backup directory as a secret store. swai creates it with mode 700 and refuses to back up into a directory that group or other users can access (on Windows it relies on your profile folder permissions). Copies you make, rclone uploads and archives attached to bug reports are not protected by that check. Cloud upload is off until you set `SWAI_RCLONE_REMOTE`. Deleting an old archive does not securely erase it.
- **`--semantic` and the `semantic` site setting run arbitrary commands.** The command runs with your account's permissions in a checkout of the merged result, which includes the other branch's code. Anyone who can edit `~/.config/swai/site.json` can make `swai overlap --semantic` run a program of their choice, so keep that file writable by you alone. Do not run semantic checks on branches you do not trust. Git filters, merge drivers and LFS settings in your Git configuration also run during previews.
- **`swai-store restore --fetch-base` uses your Git credentials.** It lets Git fetch a missing base commit from the remote recorded in the archive, with your credential helpers and SSH keys. An archive from someone else can name a host you did not mean to contact. swai limits the fetch to `https`, `ssh` and local files and rejects addresses with embedded passwords, but you must trust the archive. The default is to restore offline; use `--base` with a local clone instead.
- **Hooks and the MCP server** run `swai` with file paths and branch names chosen by the agent. Treat those names as untrusted data. `swai init --agent` only previews its changes until you add `--apply`.
- **The local log** records repository and worktree paths, branch names, revisions and matched paths in `~/.local/share/swai/swai-log.jsonl`. Keep it private, and review it before sharing a report.
