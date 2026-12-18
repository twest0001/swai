# Perforce awareness

swai warns when a file you are about to edit is already **opened or locked by someone else in Perforce**. It works like the [Git LFS lock check](HOW-IT-WORKS.md) and is **read-only**.

What it does not do: swai does not preview merges in Perforce, and it never runs `p4 edit`, `p4 lock`, `p4 submit`, `p4 revert` or any other command that changes the depot, a workspace or a changelist. The only command it runs is `p4 -ztag fstat <files>`, and the code refuses any other subcommand. Ask the owner or the other user to submit or revert, or take the lock yourself with your own tools.

## When it runs

The check runs only if the checkout looks like a Perforce workspace:

- `P4CLIENT` or `P4PORT` is set in the environment, or
- a file named by `P4CONFIG` exists in the checkout or a folder above it, or `p4 set` values (`P4PORT` or `P4CLIENT` in `~/.p4enviro`, or the file named by `P4ENVIRO`) exist, or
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

If `p4` is not installed, the server cannot be reached, the login has expired, the client does not exist or the command takes longer than 5 seconds, the result is `"perforce": "unavailable"` and nothing else changes: no error, the Git warnings still appear, exit code as before. `SWAI_P4_TIMEOUT` (seconds) or `"perforce_timeout"` in `site.json` changes the 5 seconds. After a failure or a timeout swai does not ask that server again for 30 seconds, so a dead server costs one wait and not one per edit. Files outside the client view or not yet in the depot are treated as not opened.

## Limits

- Only files you name (`before-write`) or that your branch changed (`overlap`) are asked about, 200 per call.
- It reports what the server says at that moment. Files you opened yourself are not reported, only other users' and clients'.
- The checkout has to be inside the Perforce client's root. Otherwise `p4` cannot map the files and the result is `unavailable`.
- A Unicode server needs `P4CHARSET` set the way `p4` itself needs it; swai passes your `P4*` settings on unchanged.
- Tested against a real Helix Core server (p4d 2024.2, free, no licence) in `test_perforce_real.py` and in CI: opened files, numbered changelists, deletes, `p4 lock`, exclusive `+l` file types, two openers, `P4CONFIG` and `P4ENVIRO`, a Unicode server with non-ASCII file names, `p4` missing, an offline server and a server that accepts connections and never answers. The test that makes sure swai only ever sends `fstat` reads the server log. Without `p4d` those tests skip, and `test_perforce.py` (a fake `p4`) still runs. Other server versions, streams, and sites with `P4AUTH` or single sign-on were not tried.
- Plastic SCM and Lore are on the watch list, not built.
