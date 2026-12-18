# JSON output

`swai overlap --json`, `swai before-write --json` and `swai report --json` print one JSON object on standard output. The object is a stable contract: tools such as orchestrators, hooks and CI can read it without parsing the text.

## Schema versions

Every result starts with two fields:

- `schema` (integer). **Schema 1** is the shape described here. The number goes up when a field is removed, renamed or changes meaning or type. New fields are added without a new number, so read the fields you know and ignore the rest. `test_json.py` fails if a field of the current schema is removed or changes type without a new number.
- `vcs` (string). `"git"` or `"jj"`: how the checkout was read. Always present. `--vcs` and `SWAI_VCS` choose it ([Jujutsu](JUJUTSU.md)).

Other commands (`claim`, `worktrees`, `warm`, `sharing`) print their own JSON without these two fields.

## Exit codes

JSON mode never changes the exit status. The JSON is printed even when the command exits non-zero, except for a usage error or a crash, which print nothing on standard output.

| Command | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| `overlap` | no match, or a match without `--check` | an error (`swai:` message on standard error) | a match, with `--check` or `--semantic` | `--semantic` command failed |
| `before-write` | no match, or a match without `--check` | an error | a peer hunk overlaps, a claim overlaps or a lock is held, with `--check` | |
| `report` | always | an error | | |

## `overlap`

| Field | Type | Meaning |
| --- | --- | --- |
| `schema` | integer | 1 |
| `vcs` | string | `git` or `jj` |
| `paths` | array of strings | Repository-relative paths that overlap with a peer or the target. In a precise preview, the paths that conflict in the merge. |
| `precise` | boolean | `true` for `--precise` (a real merge preview), `false` for the quick hunk scan |
| `scan` | string | How paths were compared: `hunks` (default), `paths` (`--by-path`) or `symbols` (`--symbols`) |
| `notes` | array of strings | Paths changed elsewhere but not counted as overlaps (path-only notes) |
| `duplicate` | boolean | The same base and head were previewed just before, so no new alert is due |
| `provisional` | boolean | The preview was made against a provisional base (review trains) |
| `ranges` | object | Conflicting line ranges for `--precise`: path to a list of `[start, end]` pairs in the merge result, with Git's conflict markers |
| `semantic` | string or null | Result of the `--semantic` command: `passed`, `failed`, `skipped`, or `null` when not asked |
| `onto` | string or null | The target revision a review-train preview was made onto (set by the watchers), `null` in manual runs |
| `blocked_first` | boolean or null | In a review-train preview: an earlier change in the train already blocks this one. `null` in manual runs |
| `advisory` | array of strings | Paths reported only as advisory (provisional previews) |
| `binary` | array of strings | Paths of `paths` that Git cannot merge line by line (binaries, LFS files) |
| `locks` | array of objects | Files locked or opened by someone else on those paths. Every row has `kind` (`lfs` or `perforce`), `path` and `owner`. An `lfs` row also has `id` and `locked_at`. A `perforce` row also has `client`, `change`, `action`, `locked` (boolean) and `exclusive` (boolean) |
| `lfs` | string or null | `null` (no LFS paths, or `SWAI_LFS_LOCKS=off`), `ok` (the server answered), `unavailable` (no git-lfs or server) |
| `perforce` | string or null | `null` (the checkout does not use Perforce, or `SWAI_PERFORCE=off`), `ok` (the server answered), `unavailable` (no `p4`, no server or no login). See [PERFORCE.md](PERFORCE.md) |
| `unity` | object | The Unity checks (see below). All lists are empty outside Unity projects. |

`unity` has five members, each a list: `pairs` (`source`, `path`, `companion`: an asset and its `.meta` changed in different places), `guid_clashes` (`guid`, `paths`, `where`, `advisory`), `orphans` (`path`, `kind`), `meta_conflicts` (`path`, `reason`) and `yaml` (`path`, `verdict` of `auto`, `manual` or `unknown`, `reason`). See [UNITY.md](UNITY.md).

## `before-write`

| Field | Type | Meaning |
| --- | --- | --- |
| `schema` | integer | 1 |
| `vcs` | string | `git` or `jj` |
| `peers` | array of objects | One row per other worktree that changed the file (see below) |
| `locks` | array of objects | Locks and Perforce checkouts by someone else on the file, with the same fields as in `overlap` |
| `binary` | boolean | The file is binary or under LFS: Git cannot merge it, so lines do not matter |
| `lfs` | string or null | As in `overlap` |
| `perforce` | string or null | As in `overlap` |
| `claims` | array of objects | Active claims by other worktrees on the file (see below) |

Each `peers` row has `peer` (worktree name), `path`, `intersections` (integer: how many of your planned hunks intersect theirs; for a binary file 1 when both sides changed it differently), `theirs` (string: `lines A-B` of the file they changed, or `whole file`) and `binary` (boolean). A Unity companion row (the `.meta` or asset of the file) has `intersections` 0, `theirs` `whole file` and `unity` `true` instead of `binary`.

Each `claims` row has `id`, `peer` (worktree name), `worktree` (path), `branch`, `agent` (string or null), `note` (string or null), `created`, `expires` and `expires_in` (seconds, integers), `mine` (always `false` here), `entries` (list of `path`, `lines` as `A-B` or null, `symbol` or null: only the entries that met your plan) and `severity` (`overlap` or `note`). See [CLAIMS.md](CLAIMS.md).

## `report`

| Field | Type | Meaning |
| --- | --- | --- |
| `schema` | integer | 1 |
| `vcs` | string | `git` |
| `integration` | object | Integration preview results: `heads`, `matched`, `true`, `false`, `missed`, `duplicates` (integers), `precision` and `median_seconds` (numbers or null) |
| `provisional_pairs` | integer | Provisional pair previews in the window |
| `false_candidates` | integer | Candidates excluded as false by triage |
| `reviewed_candidates` | integer | Candidates reviewed by triage |
| `ordered_peers` | object | Pair outcomes in train order: `pairs`, `blocked_first`, `warnings`, `matched`, `false_alarms`, `pending` (integers) |
| `branch` | string | The branch the report is about |
| `runs` | integer | Overlap runs in the window |
| `warnings` | integer | Runs that warned |
| `merges` | integer | Merges seen in the window |
| `conflicts` | integer | Merges that conflicted |
| `warned` | integer | Conflicting merges that had been warned about |
| `skipped` | integer | Merges that could not be judged |
| `false_alarms` | integer | Warnings with no later conflict |
| `unmatched` | integer | Warnings with no later merge of both sides |
| `semantic` | object | Counts of `--semantic` results by outcome |

`--since Nh` (default `24h`) sets the window. Numbers in a report are counts from your own local log; they are not the measurements in [REPORT.md](../REPORT.md).

## Reading it

```sh
swai overlap --target main --precise --check --json | python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["schema"] == 1; print(r["paths"])'
```

Check `schema` first. Treat an unknown, larger number as a reason to look at this page again, not as an error: fields you already use keep their meaning within a schema number.
