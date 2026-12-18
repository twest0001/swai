# Warm engine caches for new workspaces

A new Unity checkout starts with no `Library` folder, so the editor imports every asset before anyone can work. For a project with thousands of assets that costs many minutes of CPU and several GB of disk per workspace. `swai warm` gives the new checkout a copy of a warm `Library` from a checkout that already has one. On a filesystem with block cloning the copy takes seconds and almost no extra disk. Unreal's `DerivedDataCache` works the same way.

```sh
# Preview: compare the two checkouts and check that storage can be shared
swai warm ../ready ../new-agent-workspace
# Clone the Library, then open the target once in the editor and count what it reimports
swai warm ../ready ../new-agent-workspace --apply --verify
```

Both arguments are project folders, the folder that holds `Assets` and `ProjectSettings` (Unity) or the `.uproject` (Unreal). The source needs no Git repository. Without `--apply` nothing is written.

## What it checks

- **Same volume.** Block cloning works only inside one XFS, Btrfs, APFS or ReFS volume. A probe clones a scratch file first. If sharing is impossible, `warm` stops and tells you. `--allow-copy` makes a full copy instead.
- **No editor running.** The target must be closed. The source must be closed too, because a cache copied while the editor writes it can be half-written. `--allow-live-source` overrides this for the source.
- **Same editor version.** A Library built by another Unity version is rebuilt from scratch, so `warm` refuses unless you pass `--force`.
- **Nothing is overwritten.** If the target already has a `Library`, `--replace` renames it to `Library.before-swai-DATE`. swai never deletes it.
- **Atomic result.** The clone is built in a hidden folder beside the target and renamed into place after the file count and total size match and a sample (the five largest files and 195 others) is confirmed to share the source's blocks, or to match by content where blocks cannot be compared. A failure removes only that hidden folder. The source is compared before and after, and a change aborts the clone.

`Library/EditorInstance.json` (a stale process ID) and `Library/Temp` are not copied. Symlinks, hard links, permissions and modification times are kept. A `.swai-warm.json` file inside the cloned folder records the source and the divergence at clone time.

## Divergence: a clone of a different branch

A cache stays valid for the files it was built from. The target is usually a different branch or a newer commit, so `warm` compares `Assets`, `Packages` and `ProjectSettings` (Unreal: `Content`, `Config`, `Plugins`, `Source`) in both folders by content and prints

- how many input files were added, changed or removed, and how many assets the editor will reimport (a changed `.meta` counts for its asset),
- how many cache entries are stale because their asset no longer exists, which the editor drops on its next refresh,
- whether `Packages/manifest.json` or `packages-lock.json` changed, which refreshes packages and recompiles scripts,
- how many project settings files differ, because settings can invalidate imports.

The editor decides what to reimport from content hashes, never from file times, so a partly stale clone is safe: unchanged assets stay warm and only the changed ones are imported. `--max-changed N` refuses a clone when more than N inputs differ. On Linux, files that still share blocks with their counterpart are known identical without reading them, which keeps the comparison quick. `--no-diff` skips it.

## Does the editor accept it?

`--verify` runs the target in batch mode (`-batchmode -nographics -quit`), reads the first asset refresh from the editor log and reports its duration, `Imports: total (actual, cache server)` and script compile time. The verdict is `accepted` when the editor imported no more assets than the divergence predicts. Otherwise swai exits with status 2 and prints the log path. `--editor` or `SWAI_UNITY` names the editor, `--runner` puts a command such as a CPU limiter in front of it, and `--timeout` bounds the run. The check opens the editor once, so it adds the editor's start time and writes a little into the cloned Library, which un-shares only the blocks it writes. Verification supports Unity only.

## Measuring disk

`swai warm ... --measure` prints the unique and shared bytes of the new clone (`--verify` implies it). `swai sharing PATH... --subdir Library` reports, per folder, the bytes whose extents are shared with another file and the bytes unique to it (Linux, from file extent maps; no file is opened for writing). `--record` appends the result to a history file and `--compare` prints the change since the previous record. Run it again after a week of work to see how far clones diverge. Shared bytes are counted for each folder that references them, so sum only independent folders.

## Platforms

| Platform | Mechanism | Status |
| --- | --- | --- |
| Linux XFS, reflink on | `FICLONE` per file | tested, including real editor runs |
| Linux Btrfs | `FICLONE` per file | same code, tested only with the sharing probe logic |
| macOS APFS | `clonefile` of the whole folder, per-file fallback | implemented, not run on real hardware |
| Windows ReFS or Dev Drive | `FSCTL_DUPLICATE_EXTENTS_TO_FILE` | implemented, not run on real hardware |
| ext4, NTFS, HFS+ | no block cloning | `warm` refuses, or copies with `--allow-copy` |

Sharing reports (`swai sharing`) need Linux.

## Measured on a real project

Unity 6000.7.0f1, a project with about 11,000 asset files and a 5.84 GB, 45,408 file Library, on an XFS volume, on a busy 18-core Linux host (load 12 to 30 during every run). Targets are fresh checkouts of the project without a Library.

| Way to get a ready editor | Time to a quit-clean first start | Library disk after |
| --- | --- | --- |
| No Library, editor imports everything | 1914 s (first refresh 1804 s, 11,528 imports) | 5.10 GB, all unique |
| Full copy of the Library (`cp --reflink=never`) | 118 s to copy, then the same first start as below | 6.0 GB extra |
| `swai warm`, 293 input files differ from the source | 13 to 26 s clone, then 139 s first start (211 imports) | 1.22 GB unique, 4.71 GB shared |
| `swai warm`, 825 input files differ, packages changed | 314 s first start (429 imports) | 1.52 GB unique |
| `swai warm`, identical inputs | 12 s clone, then 215 s first start (19 imports) | under 1 MB at clone time |

`cp -a --reflink=always` of the same Library took 7 to 9 s on this volume, so the clone itself runs within about 2x of the filesystem floor. At clone time the new Library adds under 1 MB of unique data. The editor's first start writes 1.2 to 1.5 GB of new blocks, mostly rebuilt script state, the asset databases and the reimported assets, and the rest stays shared.

**Script compilation dominates what is left.** The first start in a new folder recompiled all scripts every time (90 s for the 293-file case, 136 s for the 825-file case, 170 s with identical inputs under heavier load) while the log of an in-place restart of the source shows 6 s of compile time. The editor log says `Rebuilding DAG because FileSignature timestamp changed: Library/Bee/...-inputdata.json`. swai preserves modification times to the nanosecond, so the editor is comparing something else, or regenerating that file. Imports are not affected: a handful of generated assemblies reimport even with identical inputs, which is why `--verify` accepts up to 50 more imports than the divergence predicts. Avoiding the script rebuild is an open follow-up.

## Things to know

- A clone shares storage with its source. Deleting or rewriting the source frees only blocks nobody else references. Writing to the clone, which the editor does constantly, allocates new blocks for just the changed ranges.
- A clone in another folder recompiles scripts once (see above) even when no asset changed. `--verify` shows this as compile time.
