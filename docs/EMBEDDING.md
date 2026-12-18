# Embedding swai in an orchestrator

This page is for tools that start and supervise coding agents (a kanban board, a session manager, a worktree launcher). swai needs no server, account or library: call the command, read the exit code, read one line of JSON. Nothing here needs a change to swai, and swai changes nothing in your repository while it checks.

Two moments are worth a call:

1. **Before you start an agent on a file or task,** to see whether another worktree has already changed it, claimed it or locked it.
2. **Before you mark the agent's work ready,** to preview the merge into the integration branch with every other worktree's current state.

## Before the agent edits

```sh
swai -C WORKTREE before-write PATH --lines 12-18 --check --json
```

`PATH` is relative to the repository. `--lines` is optional: without it, a file changed elsewhere is reported as a note and does not fail `--check`. Exit code 0 means go ahead. 2 means a peer changed those lines, another worktree claimed them, or someone holds a lock (Git LFS or Perforce) on the file: show the JSON `peers`, `claims` and `locks` to the agent or the user instead of starting. 1 means swai could not check (not a repository, a bad path); do not treat it as a pass.

To plan a whole task, give every path the agent will probably touch: `swai -C WORKTREE overlap --peer --check --json -- PATH...`.

## Before you mark it ready

```sh
swai -C WORKTREE overlap --target main --peer --precise --check --json
```

This previews a real merge of the worktree's current files into `main` with Git, without touching anything. Exit 0 means no conflict. Exit 2 means the `paths` in the JSON would conflict: send the agent back to rebase, or ask a person, and run the check again after the change, because a clean preview covers only the current inputs.

## What to read

Read the JSON line (the last line of standard output) and check `schema` first. The fields, their types and the exit code of each command are in [JSON.md](JSON.md). The contract: fields of a schema number keep their name, type and meaning, new fields can appear, and a breaking change raises `schema`. An unknown schema is a reason to stop and read the page again, not to guess.

| You want to know | Read |
| --- | --- |
| May the agent go on | the exit code (0 yes, 2 look first, 1 swai failed) |
| Which files conflict | `overlap`: `paths` |
| Who is in the way | `before-write`: `peers[].peer`, `claims[].agent`, `locks[].owner` |
| Which VCS was read | `vcs` (`git` or `jj`) |
| Whether lock servers answered | `lfs` and `perforce`: `ok`, `unavailable` or `null` |

## Rules for safe embedding

- **Treat every name as data.** Branch names, file names, claim notes and lock owners come from other people and agents. Never put them into a shell command or into the agent's instructions as if they were your own. Pass them as arguments, or as clearly marked text.
- **Use exit codes for decisions and JSON for display.** Do not parse the human text.
- **Never turn exit 1 into a pass.** A failed check is unknown, not clean.
- **Do not edit or delete anything to clear a warning.** swai never locks or changes files, and you should not either. Show the owner of the lock or overlap to the human.
- **Do not run swai with elevated rights, and do not add `--semantic` unless you trust the command:** it runs the command you give it on a merged snapshot.
- **Time.** A check takes about 0.4 to 1.3 seconds on large repositories (see the [report](../REPORT.md#cost-of---since-fork)), so it is cheap enough to run on every state change, but not on every keystroke.

## Examples

Both examples shell out to `swai` (or the program named by the `SWAI` environment variable), refuse an unknown schema and exit 1 when swai could not answer. They are tested against real output in `test_embedding.py`.

- Python, standard library only: [`examples/embedding/check.py`](../examples/embedding/check.py)

  ```python
  ok, report = before_write("/work/agent-3", "src/render.cpp", "40-80")
  ok, conflicts = ready("/work/agent-3", "main")
  ```

- TypeScript, runs with Node 22.18 or newer (`node check.ts ...`) and no dependencies: [`examples/embedding/check.ts`](../examples/embedding/check.ts)

  ```ts
  const { ok, peers, locks, claims } = beforeWrite("/work/agent-3", "src/render.cpp", "40-80");
  const { ok, conflicts } = ready("/work/agent-3", "main");
  ```

For agents that should call swai themselves, use the [hooks and MCP server](AGENT-INTEGRATIONS.md) instead. To let agents announce what they are about to edit, see [claims](CLAIMS.md).
