# Safety and secrets

The CLI never deletes a workspace, overwrites an existing restore destination, pushes commits, installs hooks without `--apply` or chooses conflict resolutions. Cloud backup is off by default.

- **Backups include `.env`.** Archives and the `objects/` store beside them hold untracked and ignored files such as `.env`, keys and local configuration, unencrypted. **Treat the backup directory as a secret store.** swai creates it private (mode 700) and refuses to back up into a directory other users can read. Protect any copy you make, and use disk encryption or an encrypted rclone destination for off-machine copies.
- **`--semantic` runs commands.** A command after `--semantic`, or the `semantic` array in the site file when you pass `--semantic` alone, runs with your permissions in a checkout of the merged result, which contains the other branch's code. Use only trusted commands and branches, and keep the site file writable by you alone.
- **`restore --fetch-base` uses your Git credentials.** It lets Git fetch a missing base commit from the remote recorded in the archive, with your credential helpers and SSH keys. Use it only for archives you trust, and prefer `--base` with a local clone.
- **Local log.** Each overlap records repository and worktree locations, branch names, revisions and matched paths in `~/.local/share/swai/swai-log.jsonl`. Keep it private.

[SECURITY.md](SECURITY.md) has the full notes and how to report a vulnerability.
