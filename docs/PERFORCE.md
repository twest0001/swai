# Perforce awareness

swai warns when a file you are about to edit is already **opened or locked by someone else in Perforce**. It works like the [Git LFS lock check](../README.md#how-the-warnings-work) and is **read-only**.

What it does not do: swai does not preview merges in Perforce, and it never runs `p4 edit`, `p4 lock`, `p4 submit`, `p4 revert` or any other command that changes the depot, a workspace or a changelist. The only command it runs is `p4 -ztag fstat -Ro <files>`, and the code refuses any other subcommand. Ask the owner or the other user to submit or revert, or take the lock yourself with your own tools.

## When it runs

The check runs only if the checkout looks like a Perforce workspace:

- `P4CLIENT` or `P4PORT` is set in the environment, or
- a file named by `P4CONFIG` exists in the checkout or a folder above it, or
- `"perforce": true` is in `~/.config/swai/site.json`.

`SWAI_PERFORCE=off` (or `"perforce": false` in `site.json`) turns it off. In a plain Git checkout with none of those, `p4` is never started.

It runs for `swai before-write`, `swai overlap`, the Claude Code, Cursor and Codex hooks and the MCP tools. It does not run for Jujutsu workspaces.

## What you see

```
Perforce file opened for edit by 'bob' on client 'ws2', change 12345: src/render.cpp
  ask them to submit or revert it before you edit
1 Perforce file(s) opened by others
```

A file locked with `p4 lock`, or a file type with exclusive checkout (`+l`), says so. `--check` exits 2, as for any other lock. The agent hook shows the same text and tells the agent not to edit the file.

In JSON ([docs/JSON.md](JSON.md)) each opener is a `locks` row:

```json
{"kind": "perforce", "path": "src/render.cpp", "owner": "bob", "client": "ws2",
 "change": "12345", "action": "edit", "locked": false, "exclusive": false}
```

and `perforce` is `"ok"`, `"unavailable"` or `null`.

## When Perforce is not reachable

If `p4` is not installed, the server cannot be reached, the login has expired or the command takes longer than 10 seconds, the result is `"perforce": "unavailable"` and nothing else changes: no warning, no error, exit code as before. Files outside the client view or not in the depot are treated as not opened.

## Limits

- Only files you name (`before-write`) or that your branch changed (`overlap`) are asked about, 200 per call.
- It reports what the server says at that moment. `p4 fstat -Ro` lists other users' open files, so your own opened files are not reported.
- It has been tested against a fake `p4` that records every call. It has not been run against a real server yet (no `p4d` was available when it was written), so treat the first real use as a trial and report problems.
- Plastic SCM and Lore are on the watch list, not built.
