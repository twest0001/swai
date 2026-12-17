# swai technical disclosure

Prepared December 16, 2026 · version 0.1.0 candidate

This document describes a Git workflow for many concurrent editing agents. The portable CLI implements the local checks, archive, restore, fresh clone and Linux deduplication. Scheduling, mount management, publication and build submission belong to the integrating environment.

## Local observations

Resolve the checkout root and common Git directory. Disable optional locks and lazy fetches. Read NUL-delimited names from the union of the working comparison with HEAD, the index comparison with HEAD and untracked non-ignored files. Disable rename detection so either end can trigger a match. Add any explicitly proposed paths. Compare this set to names touched by non-merge commits on the target outside HEAD in a lookback window, normally 24 hours. Do not fetch.

For live peers parse Git worktree porcelain records with NUL termination. Exclude the caller, duplicates, bare and prunable entries. Query status for literal requested paths in batches of 128, at most six sibling scans at once. Report a match as an advisory. A peer can change after enumeration. A checkout using another object database is invisible.

Before writing, compute zero-context diffs from the common ancestor for the proposed path. Treat the old start and count in a hunk as a closed interval with length at least one. Count intersecting interval pairs. Use proposed lines when the local file still matches the ancestor. Insertions, moves and binaries limit accuracy. A path match can have zero intersecting pairs.

## Merge preview

Resolve target and candidate commits to object IDs. For a live checkout reject an unresolved index. Initialize a temporary bare repository and list the absolute object directory of the source as an alternate with a single LF terminator. Copy effective Git line-ending, attribute, filter, merge and diff settings for trusted repositories. A peer scan provides advisory paths only. The merge target supplies committed content. All new objects and the scratch index go into the temporary repository. For a dirty candidate, read HEAD into that index and feed changed paths to update-index with add, remove and NUL input, using the original checkout as the working tree. Write a tree and create a synthetic child of HEAD. This uses final working bytes and does not model an index-only commit when staged and unstaged bytes differ.

Run `git merge-tree --write-tree -z TARGET CANDIDATE`. Exit zero yields a tree, exit one indicates conflicts, and other exits are failures. Split stage records at the first tab and group paths until the empty record. Read textual blobs from the resulting tree and pair conflict markers, counting lines from one in Git’s merged file including markers. Report the path alone when markers are absent. Never update source refs or stage a resolution. A merge train should advance its target after each accepted change and recompute pending previews. The final parents can differ from an earlier prediction.

## Combined tests and warm editors

For a clean textual preview, create a commit pointing to the result tree with both parents. Initialize a second scratch checkout with access to the scratch object database, set its HEAD and materialize the tree. Pass the target and merged IDs to a trusted command through SWAI_TARGET and SWAI_MERGED. Record pass, failure or skip separately from textual warnings. A failing command can indicate environmental issues. Test both parents separately before attributing a regression to integration.

An expensive editor can instead remain open on its own private checkout. Transfer the temporary commit and reachable objects to that checkout, verify the expected ID, acquire an exclusive slot, materialize the revision and refresh imports. Select tests from the difference to the target, compile and collect results tagged with the revision. Reuse caches only inside that slot. Release it after collecting results. Compare identical fixture selections from ordinary and shared sources. This measures the submission path. It does not establish direct import compatibility on a shared filesystem.

## Backup gate and recovery

The archive covers one HEAD (including detached HEAD), a binary staged patch, skip-worktree entries, sparse patterns, changed and deleted paths, untracked and ignored files, link targets and empty directories. Unresolved indexes, unsupported index flags and active Git operations block backup. Restore recreates links without copying their referents.

Exclusions and dependencies

- Git administration files, hooks, local configuration, tags, stashes, unrelated branches and sibling worktrees require separate protection. Submodules retain their index gitlink only. Nested repositories are skipped with a warning. Back these repositories up individually.
- A Unity checkout has both an `Assets` directory and `ProjectSettings/ProjectVersion.txt`. Only there, omit untracked cache trees at the root named `Library`, `Temp`, `Logs`, `obj`, `.vs` and `UserSettings/Layouts`. Tracked changes are retained. Other checkouts include these names.
- Missing LFS objects produce a warning. The Git pointer remains recoverable. Hydrate objects separately. Keep the published history or the adjacent shared base bundle available. Remote-tracking refs are local evidence and may be stale. Restore is offline by default. Use `--base` with another local clone or explicitly opt in with `--fetch-base` to let Git contact a trusted archive’s recorded remote using your account credentials. Keep independent history in case a remote stops serving the commit.

The local store places regular untracked and ignored files in `objects/` by SHA-256. A changed version costs its full size. Keep the directory with the archive. A new backup needs space for a temporary restored checkout. For a matching state, verify the newest tar and shared data and skip rebuilding and trial restoration. New snapshots check the manifest again after reading files and perform a trial restore. Publish the temporary tar by rename. The manifest includes checksums, modes and a checkout identifier. Archive headers omit user and group names. Local archives contain sensitive plaintext, including ignored files. Keep remote uploads disabled unless a trusted destination is configured.

For recovery, verify the archive digest and base, initialize an independent repository, import history, restore HEAD, apply the patch to the index and materialize the working tree. Remove replaced leaves before writing retained files, links and directories. Check hashes and HEAD before renaming the temporary checkout beside the destination. Verify status and branch before resuming work.

## Sharing data with independent files

For Linux x86-64 in-place deduplication group tracked regular single-link files by filesystem device, index blob ID and byte length. Ignore small files by default. Require different checkout roots. Recheck descriptor identity, size and link count before use. Send ranges to FIDEDUPERANGE and advance by the kernel's reported length, stopping on mismatch, error or no progress. The kernel compares actual data. Compare FIEMAP physical ranges before and after to count newly shared bytes. Filesystem free space includes other costs. Equal index IDs alone cannot authorize sharing modified bytes. Never use hard links.

For fresh clones first restore a verified archive. The new repository stores its required Git history in full. Only working files are candidates for block cloning. For each eligible file create a separate temporary file on the destination filesystem. Use Linux FICLONE, macOS clonefile, or Windows FSCTL_DUPLICATE_EXTENTS_TO_FILE on a pre-sized ReFS destination, in chunks up to 1 GiB aligned to 64 KiB with a copied remainder. Compare the candidate digest with the restored file and require different file identities. Preserve metadata before replacement. Unsupported cloning leaves independent copies. A later write allocates private blocks. Test by changing a byte and syncing before reading the other file again.

## Coordinating agents and measuring outcomes

Run the path check at edit time and a precise check at submission and before each integration. Keep checks independent from the authority to merge. Log timestamp, common repository directory, branch, candidate and target IDs, checkout, tier, changed-state flag, matched paths, completion and elapsed seconds as one JSON line per invocation. Logs include local names and should remain private. For observed merges append a record in the same log with kind equal to merge, time in Unix seconds, repository equal to the absolute Git common directory, branch equal to the incoming branch and conflicts equal to an array of paths, empty on clean integration. Include a rebased boolean when independently known.

Match earlier events for the same branch and repository to its next observed integration. Count distinct conflicting paths warned and elapsed time from the first matching warning. Count earlier path warnings missing from that outcome separately, including repeated warnings. For unfinished changes compute the fraction of resolved warnings absent by merge time. A rebase between warning and clean outcome is evidence of possible avoidance only. Unmatched predictions stay pending. Keep retrospective replays and prospective measurements separate.

Measure storage by summing checkout allocated bytes and subtracting the backing file's allocated 512-byte blocks, accounting for retained copies. Compare with host free space across the same interval. Discard, image metadata, backups and unrelated writes can affect these figures differently.
