# Plan: two repositories, conflict preview and storage add-on

Status: plan only. Nothing here is built. The code is already split into two distributions in one repository; this page says when, and how, to split the repository too.

## Where we are

- `swai-worktree` (command `swai`) carries the conflict preview, claims, hooks, MCP server, the GitHub Action and GitLab template, and the Perforce, Jujutsu and Unity awareness. It contains no storage code.
- `swai-store` (command `swai-store`, also `swai store ...` when installed) carries verified backups, restore, clone, dedupe and the warm-cache clone. It depends on `swai-worktree` of the same version.
- Both are built from this one repository: `swai` and `pyproject.toml` for the preview, `swai-store`, `swai-archive` and `store/` for the add-on. They share one version number, one CI and one release.

## Why split the repository, and why not yet

For: the preview is the product most users come for (Linux, macOS, Windows, cloud agents) and has no filesystem requirements; the add-on is Linux-first and needs reflink filesystems. Separate issues, releases and READMEs make that plain, and a security report about the add-on's archives would not touch the preview's release.

Against: one repository means one CI matrix, one test run for the shared pieces, and no version skew. The add-on still calls helpers that live in the preview program (log path, site file, Git helpers). Splitting before those are a small stable surface would make every release a two-repository dance.

Decision for now: **keep one repository until the shared surface is below** and the add-on has an owner who wants separate releases.

## Steps

1. **Define the shared surface** (no code split). List what `swai-store` imports or shells out to from `swai`: site-file reading, log location, `git` helpers, `swai warm` entry points. Put it behind one module with a documented, versioned interface, and add a test that fails if the add-on uses anything else.
2. **Version the interface.** `swai-store` declares `swai-worktree>=X,<Y` instead of an exact pin, and `swai` reports the interface number in `swai --version --json`.
3. **Move the add-on tree.** Create `twest0001/swai-store` with `swai-store`, `swai-archive`, `store/`, their tests, `docs/STORAGE.md` and `docs/WARM-CACHE.md`, keeping history with `git subtree split`. This repository keeps a short pointer in the README and in `docs/STORAGE.md`.
4. **Split CI and releases.** Each repository builds and publishes its own PyPI project (trusted publishing) and its own release assets. The Homebrew formula keeps installing both; the add-on's tests run against the latest and the oldest supported `swai-worktree`.
5. **Announce** in the CHANGELOG of both, keeping `swai store ...` and the old `swai backup` names working through a deprecation period of at least two releases.

## Triggers to do it

Any one of: the add-on has contributors who are not working on the preview; the add-on needs a release when the preview does not (or the reverse) more than twice in a quarter; the shared surface has been stable for three releases.

## Not planned

Rewriting either part in another language, or merging the two commands back into one.
