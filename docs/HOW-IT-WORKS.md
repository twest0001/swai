# How the warnings work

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
