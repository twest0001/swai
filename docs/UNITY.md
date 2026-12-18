# Unity projects in the conflict preview

Git sees a Unity project as text and binary files. Unity sees assets, each with a `.meta` file that holds the asset's GUID and import settings. Scenes and prefabs refer to assets by GUID, so a merge that is clean for Git can still break a project. swai's Unity checks run in the same commands as the rest of the preview (`overlap`, `before-write`, `overlap --precise`). They switch on only when a changed path is under `Assets/` (or an embedded package under `Packages/NAME/`), so other repositories see no new output. `--no-unity`, or `"unity": false` in the site file, turns them off.

## What it checks

| Check | Command | What it reports |
|---|---|---|
| **Asset and `.meta` as a pair** | `overlap --peer`, `before-write` | You changed `X` and another worktree changed `X.meta` (or the other way round). It is a **note**, not an overlap: it does not fail `--check`. `before-write --by-path --check` exits 2, because the hooks check a whole file when no lines are known. |
| **GUID clashes** | `overlap --peer`, `overlap --precise` | Two different `.meta` paths with the same GUID: a copied asset in this checkout, the same GUID in a sibling worktree, or in the merged result. Fails `--check` (exit 2), except in the early path heads-up of `--precise`, which is advisory. A file one side moved or changed is not counted as a second user. |
| **Orphans** | `overlap --precise` | The merge would leave an asset or folder without its `.meta`, or a `.meta` without its asset. Only paths changed since the common ancestor are checked, and only in a project that has `ProjectSettings/ProjectVersion.txt`. Fails `--check`. |
| **`.meta` conflicts** | `overlap --precise` | A conflicted `.meta` where the two sides hold different GUIDs (the same asset created twice), or where one side deleted it (the asset moved or was removed). Already a Git conflict, so it adds an explanation, not a second failure. |
| **YAML conflicts** | `overlap --precise` | For a conflicted `.unity`, `.prefab`, `.asset`, `.mat`, `.anim`, `.controller` and similar text-YAML file: would UnityYAMLMerge resolve it? |

Moving an asset moves its `.meta`. A path that one worktree deleted and another edited is reported as an overlap like any other; the asset and its `.meta` are each checked.

## UnityYAMLMerge

swai runs the tool on temporary copies of the three versions (base, theirs, ours) and never touches your files:

```sh
UnityYAMLMerge merge -p -h --fallback none BASE THEIRS OURS MERGED
```

`-h` and `--fallback none` keep it from opening a window or a second tool. Exit 0 with a result free of conflict markers is **auto** (UnityYAMLMerge would resolve it). Any other result is **manual**. A file where one side added, deleted or moved it, or that is not text YAML (binary serialization), is manual without running the tool. If no tool is found the verdict is **unknown**.

The tool is found, in order, from `--unity-merge PATH`, the `SWAI_UNITYYAMLMERGE` environment variable, `unity_yaml_merge` in the site file (a path, or a command list such as `["wine", "UnityYAMLMerge.exe"]`), `UnityYAMLMerge` on `PATH`, then the newest installed editor (Unity Hub folders on Linux, macOS and Windows, and `/opt/unity`). It runs with your permissions, like `--semantic`: configure only a tool you trust. `unity_timeout` in the site file limits each run (default 120 seconds).

```text
Conflict 'Assets/Prefabs/Cube.prefab'  5-11
Unity YAML 'Assets/Prefabs/Cube.prefab': UnityYAMLMerge would resolve this (UnityYAMLMerge merged every change)
1 Unity YAML conflict(s), 1 that UnityYAMLMerge would resolve. Git still lists them until UnityYAMLMerge is your merge tool (see merge-setup).
```

The verdict does not change the exit code: Git still reports the conflict until you merge with UnityYAMLMerge. `swai merge-setup` prints the proposed `git config mergetool.unityyamlmerge.cmd` line when it finds a tool, and changes nothing.

## JSON

`overlap --json` gains a `unity` object (always present, with empty lists when nothing was found):

```json
"unity": {
  "pairs": [{"source": "two", "path": "Assets/A.png", "companion": "Assets/A.png.meta"}],
  "guid_clashes": [{"guid": "…", "paths": ["Assets/A.png.meta", "Assets/B.png.meta"], "where": "merged tree", "advisory": false}],
  "orphans": [{"path": "Assets/C.png", "kind": "asset-without-meta"}],
  "meta_conflicts": [{"path": "Assets/D.png.meta", "reason": "…"}],
  "yaml": [{"path": "Assets/Main.unity", "verdict": "auto", "reason": "…"}]
}
```

`orphans[].kind` is `asset-without-meta` or `meta-without-asset`. `yaml[].verdict` is `auto`, `manual` or `unknown`. With `--check`, exit 2 now also covers non-advisory `guid_clashes` and any `orphans`. `before-write --json` adds a `peers` entry with `"unity": true`, `"intersections": 0` and the companion path when the other half of the pair changed.

## Limits

- It reads the working files and Git objects. It does not start the editor and does not know which assets a scene really uses.
- Orphan checks need a project with `ProjectSettings/ProjectVersion.txt` in the checkout. A repository that keeps only part of a project is not checked.
- Only GUIDs in `.meta` files are compared. A GUID written by hand into a scene is not.
- The tests use a stand-in for UnityYAMLMerge that follows its command line, and run the real one when it is installed.
