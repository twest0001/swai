# Three agents, one todo list

Run this from the repository root on Linux or macOS with Bash, Python 3.10+, Git
2.38+ with `merge-tree --write-tree`, and standard shell utilities. Linux also uses coreutils and util-linux.

```sh
examples/demo/run-demo.sh
```

The script works offline. It creates a temporary Git repository with 50 MiB
of repeated binary assets and three worktrees. It removes the repository,
backups and logs on exit.

A trims whitespace and B uppercases the same task label. The demo backs up
B's uncommitted edit, discards it and copies it back from a restored checkout.
C edits the README. Local commits let each agent preview a peer by branch
name before merging.

Expect `swai overlap --precise` to print `Conflict 'todo.py'  2-6` for A
and B. The range includes Git's conflict markers. C merges cleanly with
both, so the demo takes C first. The previews give pairwise results and
the demo breaks the tie alphabetically. It resolves B's real rebase
conflict by applying both transformations and checks the final label.

Typical summary on ext4

```text
Check       Result
A and B     conflict in todo.py
C           clean against both
B edit      restored
Storage     skipped on ext4
Merge       C -> A -> rebased B
main        clean, checks passed
```

Set `TMPDIR` to a writable directory on reflink-enabled XFS or Btrfs on
x86-64 Linux to try storage sharing. The demo probes reflinks first.
`swai store dedupe --apply` backs up each checkout before sharing identical
extents. The before and after readings show filesystem-wide free space,
including backup costs and concurrent writes.

On macOS the demo uses `swai store clone --apply` to back up main and clone its
50 assets into a fresh checkout. The APFS run adds a checkout, so free
space may decrease even when all clones succeed.

CI requires 150 MiB of kernel matches on a temporary 1 GiB XFS loop
filesystem and 50 verified clones on the macOS runner. Local runs can
still skip sharing on ext4.
