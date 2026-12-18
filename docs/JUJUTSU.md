# Jujutsu (jj) workspaces

swai compares the changes of several agents before they merge. With [Jujutsu](https://jj-vcs.github.io/jj/) each agent usually works in its own `jj workspace`, and swai reads those the way it reads Git worktrees. **Git stays the default.** Nothing changes for a Git checkout, and swai never runs `jj` unless the checkout is a Jujutsu one.

Needs Jujutsu on the `PATH`, with the Git backend (the default). Tested with 0.48; a jj too old to answer `jj workspace root --name` still works, with workspace paths unknown. Git 2.38 or newer is still required: swai reads every jj change as a commit in the repository's Git store.

## Which one is used

| Where you run swai | Read as |
| --- | --- |
| A Git checkout with no `.jj` folder | Git, exactly as before. jj is never started. |
| A colocated jj repository (`.jj` and `.git` together) | Git. Add `--vcs jj` (or set `SWAI_VCS=jj`) to compare jj workspaces. |
| A jj workspace Git cannot read: no `.git`, or a `.git` whose HEAD names no commit (a workspace that sits on jj's root commit) | Jujutsu. |

`--vcs auto` is the default, `--vcs git` and `--vcs jj` force one reading. `init`, `overlap`, `before-write` and `worktrees` accept the option. Other commands (`status`, `report`, `clean` and the `swai-store` add-on) need a Git checkout and say so in a Jujutsu-only workspace; run them from a colocated main workspace.

When Git reads a colocated main workspace, `--peer` skips the jj workspaces whose Git HEAD names no commit and prints one line to standard error for each. Use `--vcs jj` to include them.

If jj is not installed, a Git or colocated checkout works as before, and `swai worktrees` prints a note that Jujutsu workspaces were not listed. A Jujutsu-only checkout fails with a message that jj is missing (exit 1).

## List workspaces

```sh
swai worktrees          # Git worktrees and jj workspaces together
swai worktrees --json   # {"worktrees": [{path, vcs, name, branch, head, change, current, locked, prunable, bare}]}
```

`vcs` is `git`, `jj` or `jj+git` (a jj workspace that also has Git files). For a jj workspace `head` is the commit that holds its working copy and `change` its change ID. A workspace whose directory jj cannot report (older jj) has a `null` path.

## Compare workspaces and changes

The commands and exit codes are those of the Git checks: 0 clean, 1 error, 2 a match with `--check`.

```sh
swai overlap --vcs jj --peer                       # every other workspace
swai overlap --vcs jj --peer ../agent-b -- src/a.py:12-18
swai before-write src/a.py --lines 12-18 --vcs jj --check
swai overlap --vcs jj --target main --precise --check
swai overlap --vcs jj --target main --precise --head 'description(substring:"fix login")'
```

- **Peers.** `--peer` with no value compares this workspace's change with the working-copy change of every other workspace. `--peer PATH` or `--peer NAME` picks one. swai first lets jj record each workspace's files as its working-copy commit, as any `jj` command does. That changes no file. A workspace jj cannot read is compared at its last recorded state, with a note.
- **Changes.** `--target REVSET` compares with that change (a bookmark such as `main`, or any revset naming one change). Without it, recent mutable changes from the last `--hours` hours (or `--since 24h`; `--since fork` has no time limit) are compared, except working copies and empty changes. `--precise` previews the merge of this workspace's change, or of `--head REVSET`, into the target. Without `--target` the target is `trunk()`, then a `main`, `master` or `trunk` bookmark. A change with unresolved jj conflicts is refused.
- **Output.** The text and JSON are those of the Git checks, and the JSON says `"vcs": "jj"` (every result of `overlap`, `before-write` and `report` carries `schema` and `vcs`, `"git"` for Git; see [JSON.md](JSON.md)). Binary files are flagged as in Git. Git LFS locks, claims and the Unity checks that read Git worktrees are not applied through jj (`locks` stays empty, `lfs` is `null`); `swai claim` needs a Git checkout. The overlap log records the workspace as `jj:NAME`.
- **Unrelated starting points.** Make workspaces from the same base (`jj workspace add -r main ../agent-b`). A workspace made without `-r` sits on jj's root commit, which shares no Git history with `main`. swai still previews it, but every file the two sides both hold counts as a whole-file overlap.

## Hooks and the MCP server

`swai init --agent ...` hooks and `swai mcp` work in a jj-only workspace: they find the workspace by its `.jj` folder and run the same `before-write` check.

## Tests

`python -m unittest test_jj` runs the Jujutsu tests. They skip when `jj` is not on the `PATH`; set `SWAI_TEST_JJ_DIR` to a folder holding a jj binary to run them without installing it. CI downloads a pinned release.
