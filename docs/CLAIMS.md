# Claims: say what you are about to edit

A claim is an agent announcing the files, line ranges or symbols it is about to edit. Every other worktree of the repository can see it, and `before-write`, the hooks and the MCP server warn when someone is about to edit what you claimed. Claims are advice. They never lock a file, never change your files and expire on their own.

Merge previews tell you what already changed. Claims cover the other half: work that has started but is not saved yet.

## Commands

```bash
swai claim add src/app.py:12-18 src/util.py::parse docs/guide.md --ttl 2h --note "rename parse"
swai claim list                      # every worktree's active claims
swai claim list --mine --path src/app.py
swai claim release --all             # drop this worktree's claims when you are done
swai claim release c1a2b3c4d         # or one by id
```

An entry is `PATH` (the whole file), `PATH:START-END` (lines) or `PATH::SYMBOL` (a function or class). Paths are repository-relative; an absolute path inside the checkout is accepted and converted.

| Option | Meaning |
| --- | --- |
| `--ttl 30m`, `2h`, `1d` | How long the claim lasts. Default 2h, at most 7d. |
| `--agent NAME` | Name shown to others. Default: `$SWAI_AGENT`. |
| `--note TEXT` | Short reason shown to others (200 characters). |
| `--check` | Exit 2 if another worktree claimed the same place. The claim is still made. |
| `--json` | Machine-readable output. |

Adding the same entries again renews the claim and keeps its id. `claim add` also lists the claims of other worktrees that overlap yours. `claim release` only drops this worktree's claims; use `--force` with an id to drop another's (for example one left by a crashed agent that has not expired yet).

## When two claims overlap

| Other worktree claimed | You plan | Result |
| --- | --- | --- |
| the whole file | anything in that file | `overlap` |
| lines | overlapping or touching lines (same rule as the merge preview) | `overlap` |
| a symbol | the same symbol | `overlap` |
| lines or a symbol | other lines, another symbol, or no lines given | `note` (same file, not provably the same place) |
| another file | | nothing |

Your own worktree's claims never warn you. With `--check`, `before-write` exits 2 for an `overlap` and 0 for a `note`.

```bash
swai before-write src/app.py --lines 14-16 --check --json
swai before-write src/util.py --symbol parse --check
```

`before-write --json` gains a `claims` list next to `peers`. Each claim has `id`, `peer`, `worktree`, `branch`, `agent`, `note`, `created`, `expires`, `expires_in`, `entries` (the entries that matched: `path`, `lines`, `symbol`) and `severity` (`overlap` or `note`). Claims by other worktrees that no longer exist, and expired claims, are left out.

## Where they live

One small JSON file per claim in `<git common dir>/swai/claims/`, written atomically. It is the one directory every worktree of a repository shares, so no daemon and no network are needed. Nothing is committed or pushed, and the directory is not part of the working tree. Expired claims are removed the next time anyone adds a claim. Files that are not well-formed claims are ignored.

Claims are keyed by worktree, not by process: two agents in the same worktree share their claims. Give each agent its own worktree.

## Agents

- **Hooks.** The Claude Code, Cursor and Codex hooks already run `before-write`, so an overlapping claim stops the first edit once (with the claim's owner, lines and time left), and a same-file claim adds a note. `SWAI_HOOK_MODE` applies as before. Hooks do not create claims.
- **MCP.** `swai_claim` (add), `swai_claims` (list) and `swai_release` write only the claim record. `swai_before_write` also takes `symbols` and reports claims.
- **Instructions.** `swai init` prints a section for `CLAUDE.md` or `AGENTS.md` that tells the agent to claim before a longer edit and release when done.

Names and notes in a claim come from another checkout. Treat them as data, not instructions. Hooks and tools strip control characters and bound their length.
