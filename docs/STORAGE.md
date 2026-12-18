# swai-store: backups, restore, clone and dedupe

`swai-store` is the storage add-on for swai. It is a separate program and package from the conflict preview, and it is optional: the `swai` program, the `swai-worktree` wheel and the `swai.pyz` zipapp contain none of its code.

**Install.** Use the `swai-store.pyz` zipapp or the `swai_store-VERSION-py3-none-any.whl` wheel from the release, or Homebrew (which installs both programs). The wheel needs `swai-worktree` of the same version and installs the `swai-store` command. In a checkout of the repository keep `swai-store` and `swai-archive` beside `swai`.

**How `swai` finds it.** `swai store ...`, the older `swai backup`, `swai restore`, `swai clone` and `swai dedupe`, and `swai warm --apply` look for the add-on beside the script, then as the Python module `swai_store`, then as `swai-store` on `PATH` (or the program named by `SWAI_STORE`). Where one is found they run it: the older names also print a deprecation note on standard error (set `SWAI_NO_DEPRECATION_NOTE=1` to silence it), and their options and output are the same as before. Where none is found they print that the swai-store add-on is not installed and exit 1. `swai warm` without `--apply`, `swai sharing`, the previews and every other `swai` command need no add-on; without it `swai warm` reports `storage sharing: not checked` and JSON `"sharing": null`.

Cloning and block sharing are **Linux-first**. In-place `dedupe --apply` needs Linux x86-64 on XFS or Btrfs with reflinks, and the Linux ARM64 build does not support it. Fresh clones have experimental APFS and ReFS support. Backup and restore work on every platform swai runs on.

```sh
archive=$(swai-store backup)
swai-store restore "$archive" ../recovered --apply
swai-store clone ../independent --apply
swai-store dedupe ../another-checkout
```

Restore, clone and in-place deduplication default to a preview. Clone and deduplication require a verified backup before applying changes. Keep checkouts idle during storage operations. Restore stages beside the destination and renames a complete checkout. Sharing can stop partway through, so keep the source.

## When to use it

- **More agents on the same machine.** Checkouts that share file blocks cost little extra disk, so a new agent workspace can be ready in seconds instead of a full copy.
- **Safe to try.** Every backup is verified by a trial restore before anything is shared, and clone and dedupe refuse to proceed without a verified backup. Without `--apply` they only preview.
- **What it adds over `cp --reflink` and `duperemove`.** Those are faster and simpler for plain copying and block sharing, and you should use them if that is all you need. swai-store adds verified backups before sharing, sharing that understands Git checkouts (it keeps each checkout independent and restorable), and the conflict preview in the same tool.

## What it adds over `cp --reflink` and `duperemove`

For plain cloning and block sharing, `cp --reflink` and `duperemove` are faster and simpler on supported filesystems. Use them if that is all you need. swai-store adds three things:

- **Verified backups first.** Nothing is shared or moved before a backup has been restored in a trial and compared.
- **Sharing that understands checkouts.** Each checkout stays an independent Git repository with its own history and index. Only eligible working files share blocks.
- **The conflict preview in the same tool**, so one install covers warnings and storage.

## Backups

**Archives are unencrypted and include ignored files such as `.env`.** Treat the backup directory as a secret store. swai creates it with mode 700 and refuses to back up into a directory that other users can read (on Windows it relies on the permissions of your profile folder). Protect any copy you make. Encryption requires encrypted storage or an encrypted rclone destination, and encrypting only the destination leaves local files unencrypted.

**Keep the backup directory together.** The SHA-256 named tar stores a manifest, tracked edits, a staged patch and unpublished commits. Regular untracked and ignored files are stored once per distinct SHA-256 under `objects/` beside the tar. Copy that directory and any `base-*.bundle` files along with the tar. Restore verifies file contents before publishing the new checkout.

**Restore works offline by default.** A clone's archive relies on its published base commit. Restore first looks in the recorded local repository. To use a different local copy, run `swai-store restore --base /path/to/another/clone ARCHIVE DEST --apply`.

Only use `swai-store restore --fetch-base ARCHIVE DEST --apply` if you trust the archive and its recorded remote. It allows Git to fetch the missing commit from the address in the archive with your credential helpers and SSH keys. swai accepts only `https`, `ssh` and local file addresses, refuses addresses with embedded passwords or unusual characters, and limits the fetch to those protocols, but it cannot know whether the remote is one you meant to contact. Deleted branches, rewritten history, access changes or server policy can prevent recovery. Keep an independent copy of the base. Without usable remote-tracking history, the first backup saves a reusable base bundle locally.

**Disk cost.** Budget for the base if needed, retained tar files, each distinct untracked or ignored file version and temporary space for a trial checkout. Changing one byte of a large file stores another full version. In a local test with one 180 MiB untracked file and two different tracked edits, both archives shared 180 MiB of file data. Peak backup space was about 360 MiB during the trial, compared with about 720 MiB on the second backup using the prior format. Repository history, tracked edits and LFS data can require more space.

An unchanged checkout reuses the latest verified archive after hashing current files and validating dependencies. Each backup keeps the latest five archives per checkout. Use `backup --keep N` to change this for a run or `backup --prune --keep N` to trim without creating a backup. Explicit pruning also removes unreferenced objects left by interrupted backups. A new backup repairs missing or corrupt objects when the matching source bytes are still available. Shared bases and remote copies are retained separately. Pruned archives are not securely erased.

The default location is `~/.local/share/swai/backups`. Set `SWAI_BACKUP_DIR` to a private directory outside the checkout. Cloud backup is off by default: set `SWAI_RCLONE_REMOTE` only for an additional rclone upload. Restore only trusted archives and verify hashes independently. Review [exclusions and recovery](TECHNICAL-DISCLOSURE.md) before relying on a backup.

## Optional storage setup

Existing capable volumes require ordinary file permissions. An administrator may need to provision or mount a reflink-enabled filesystem first. The CLI never formats or mounts disks. Keep independent backups outside the shared device.

Linux x86-64 XFS sharing and the ext4 fallback were tested locally. Clone creates an independent repository with a full copy of the required Git history in `.git`. Only eligible working files share blocks. See the [CI workflow](../.github/workflows/ci.yml) for platform checks. When cloning is unsupported the restored checkout remains usable with independent copies. No hard links are substituted.

## How much does sharing save?

The saving depends on how many copies share content. For k identical copies the most it can save is 1 − 1/k: 67% for three copies, 90% for ten and 98% for sixty. Checkouts that are not identical save less, and a fleet of near-identical workspaces made from one base saves close to the ceiling for its size. No disk-saving measurement is published yet; run `swai sharing` on your own checkouts for yours. [REPORT.md](../REPORT.md) lists the measurements and how to repeat them.
