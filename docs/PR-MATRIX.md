# Conflict matrix for open pull requests

When several agents (or people) open pull requests at once, each one can pass review alone and still collide with the others. The swai PR matrix previews every open pull request against the base branch **and against every other open pull request**. It keeps one comment per pull request up to date with:

- which pull requests conflict, in which files, and on which lines
- a suggested merge order that minimises rebases

It runs in a plain GitHub runner or GitLab job with only the repository. It needs no sibling worktrees and no checkout of pull request code.

```text
### Conflict matrix for open pull requests

4 of 8 pull requests conflict with `main` or with another open pull request. 3 conflicting pair(s), 1 against the base branch.

| | `main` | #1 | #2 | #3 | #8 |
|---|---|---|---|---|---|
| **#1** Agent A refactor | · | ▪ | ❌ 1 | · | ❌ 1 |
| **#2** Agent B fix | · | ❌ 1 | ▪ | · | · |
| **#3** Agent C tweak | ❌ 1 | · | · | ▪ | · |
| **#8** Human change | · | ❌ 1 | · | · | ▪ |

Suggested merge order
1. #2 Agent B fix: merges cleanly
2. #8 Human change: merges cleanly
3. #3 Agent C tweak: conflicts with `main` already. Rebase onto it before merging
4. #1 Agent A refactor: rebase after #2, #8 lands

This order merges 2 of 4 cleanly in sequence. Merging by number merges 1 of 4 cleanly.
```

Each conflict lists the file and the conflict-marker line span in Git's preview of the merged file, the same ranges as `swai overlap --precise --json`.

## GitHub setup

Copy [`examples/pr-matrix/github-workflow.yml`](../examples/pr-matrix/github-workflow.yml) to `.github/workflows/swai-pr-matrix.yml`:

```yaml
name: PR conflict matrix
on:
  pull_request:
    types: [opened, reopened, synchronize, ready_for_review, labeled, unlabeled]
  push:
    branches: [main]
  schedule:
    - cron: '23 * * * *'
  workflow_dispatch:
permissions:
  contents: read
  pull-requests: write
concurrency:
  group: swai-pr-matrix-${{ github.event.pull_request.number || 'all' }}
  cancel-in-progress: true
jobs:
  matrix:
    runs-on: ubuntu-latest
    steps:
      - uses: twest0001/swai@v0
        with:
          labels: agent
          authors: 'app/*,*[bot],claude-*,codex-*'
```

No `actions/checkout` step is needed. The Action fetches the base branch and each pull request head (`refs/pull/N/head`) with the job token. For a very large repository, add `actions/checkout` with `fetch-depth: 0` before it (and a cache for it if you like): the Action then reuses those objects and downloads only what the pull requests add.

Why these triggers:

| Event | Effect |
|---|---|
| `pull_request` | refreshes the comment on that pull request |
| `push` to the base branch | the base moved, so every conflicting pull request is refreshed |
| `schedule` | catches changes that raise no event, such as a force-pushed head or a merged peer |

### Inputs

| Input | Default | Meaning |
|---|---|---|
| `github-token` | `github.token` | Needs `contents: read` and `pull-requests: write`. |
| `base` | repository default branch | Pull requests that target other branches are ignored. |
| `labels` | empty | Focus on pull requests with any of these labels (comma list, `*` allowed). |
| `authors` | empty | Focus on pull requests by any of these accounts (comma list, `*` allowed). Labels and authors combine as OR. |
| `exclude-labels`, `exclude-authors` | empty | Leave these pull requests out entirely. |
| `include-drafts` | `true` | Agents often open drafts. |
| `max-prs` | `40` | Cost grows with the square of this number. Focus pull requests are kept first, newest first. |
| `comment-on` | `auto` | `auto`: the triggering pull request, or every conflicting focus pull request on `push`, `schedule` and manual runs. Also `triggering`, `conflicting`, `issue` and `none`. |
| `comment-when` | `conflicts` | `conflicts`: create a comment only when the pull request conflicts, then keep it current (it switches to "no conflicts" when resolved). `always`: comment on every pull request. |
| `tracking-issue` | empty | With `comment-on: issue`, the one issue that holds a single matrix for the whole repository. |
| `fail-on-conflict` | `false` | Exit with status 2 when the triggering pull request (or any focus pull request outside a pull request event) conflicts. Use it for a required check. |
| `json-path` | `$RUNNER_TEMP/swai-pr-matrix.json` | Where the full result is written. |

Outputs: `conflicts` (conflicting pairs plus pull requests that conflict with the base), `order` (comma list of pull request numbers in the suggested order) and `json-path`. The matrix is also written to the job summary.

**Focus.** With `labels` or `authors` set, those pull requests are the focus. Every focus pull request is compared with the base and with *every other open pull request*, focus or not, so an agent pull request that collides with a human one is reported. Two non-focus pull requests are not compared with each other. Comments are written on focus pull requests only. With neither set, every pull request is in focus.

### Pull requests from forks

On a `pull_request` event from a fork, GitHub gives the job a read-only token, so the comment cannot be written. The job logs `could not comment` and still writes the job summary and outputs. To comment on fork pull requests, use `pull_request_target` instead of `pull_request`. That is safe here for a specific reason: the Action never checks out or executes pull request code. It reads Git objects with `git merge-tree` and uses only the pull request number from the event. Do not add an `actions/checkout` step for the pull request head to a `pull_request_target` workflow.

### Your own checkout

`uses: twest0001/swai@v0` follows the moving `v0` tag. Pin a full release tag or commit SHA if you want fixed behavior.

## Inputs and outputs

| Input | Default | Meaning |
|---|---|---|
| `github-token` | `github.token` | Reads pull requests and writes comments (`contents: read`, `pull-requests: write`) |
| `base` | the default branch | Base branch to preview against |
| `labels`, `authors` | all | Focus on pull requests with these labels or authors (comma separated, `*` allowed) |
| `exclude-labels`, `exclude-authors` | none | Ignore these pull requests |
| `include-drafts` | `true` | Include draft pull requests |
| `max-prs` | `40` | Most pull requests to compare |
| `comment-on` | `auto` | `auto`, `triggering`, `conflicting`, `issue` or `none` |
| `comment-when` | `conflicts` | `conflicts` or `always` |
| `tracking-issue` | none | Issue that holds the single matrix when `comment-on` is `issue` |
| `fail-on-conflict` | `false` | Fail the job when the triggering pull request conflicts |
| `json-path` | in `runner.temp` | Where to write the full result as JSON |

Outputs: `conflicts` (number of conflicts), `order` (suggested merge order, pull request numbers) and `json-path`. Read one with `${{ steps.matrix.outputs.conflicts }}` after giving the step an `id`.

GitLab has a template instead (below).

## GitLab setup

1. Create a project access token with the `api` scope and the Reporter role or higher. Store it as a masked CI/CD variable named `GITLAB_TOKEN`. The built-in job token cannot write merge request notes.
2. Include the template in `.gitlab-ci.yml`:

```yaml
include:
  - remote: 'https://raw.githubusercontent.com/twest0001/swai/v0/ci/gitlab-swai-prs.yml'

variables:
  SWAI_LABELS: agent
```

The job `swai-mr-matrix` runs on merge request pipelines, on schedules and on pushes to the default branch. Create a pipeline schedule (hourly is plenty) to catch events that do not trigger a pipeline. The default image is `alpine/git`, which provides Git 2.38 or newer. Other variables: `SWAI_AUTHORS`, `SWAI_EXCLUDE_LABELS`, `SWAI_EXCLUDE_AUTHORS`, `SWAI_BASE`, `SWAI_MAX_PRS`, `SWAI_COMMENT_ON`, `SWAI_COMMENT_WHEN` and `SWAI_FAIL_ON_CONFLICT`. Copy `ci/swai_prs.py` into your repository and set `SWAI_PRS_LOCAL` to its path if you do not want the job to download it.

## Run it by hand

`ci/swai_prs.py` is a single standard-library Python 3.10+ file that needs Git 2.38 or newer. Try it without any hosting service by listing the pull requests in a JSON file and pointing `--remote` at a repository that has `refs/pull/N/head` refs:

```sh
python3 ci/swai_prs.py --provider local --prs-file prs.json --remote /path/to/origin.git --dry-run
```

`prs.json` is a list such as `[{"number": 1, "title": "Fix", "author": "agent-a", "labels": ["agent"]}]`. `--dry-run` prints the comment and posts nothing. `--json FILE` writes the full result and `--markdown FILE` writes the comment.

## How it works and where it stops

- It fetches the base branch and each open head into a scratch bare repository, then runs `git merge-tree --write-tree` for the base and for each pair. Nothing is checked out, no hook, merge driver or filter runs, and no pull request code executes.
- For the order, it merges pull requests one by one into a preview of the base, least-conflicting first, and defers any pull request that conflicts with what already landed. Deferred pull requests follow, fewest conflicts first, each with the pull requests it must wait for. Pull requests that already conflict with the base come last. A pull request stacked on another (it contains the other's commits) is placed after it. This is a greedy heuristic, not a proven optimum. The comment shows how many pull requests merge cleanly in this order and in plain number order.
- **Preview only.** A clean preview covers the current heads. It cannot see semantic conflicts, such as two clean merges that break a test together. Run your tests on the merged result.
- Merge settings that live in your local Git configuration (custom merge drivers, `core.autocrlf`) are not applied. A repository that depends on them can see different results from a local merge.
- A stacked pull request inherits every conflict of the pull request it contains.
- Cost grows with the number of pairs. About 40 pull requests (780 pairs) took 9 seconds in a local test on a busy machine. Lower `max-prs` if a run is slow.
- Comments are capped below the host's size limit and cut with a note when the matrix is huge. The job summary and JSON hold everything.

## Security notes

- Titles, branch names, authors and file names come from pull requests and are untrusted. The comment escapes Markdown and HTML in them, defuses `@` mentions and puts paths in code spans.
- The comment is found again by a hidden marker. A comment carrying the marker that the job cannot edit is skipped and a new one is created.
- Grant only `contents: read` and `pull-requests: write`. The token is passed to Git through the environment, not a command line.
- Pin the Action by tag or SHA, as with any third-party Action.

## Publishing the Action to the Marketplace

Maintainers only. The repository already meets GitHub's listing requirements: it is public, `action.yml` is the only action metadata file and sits at the repository root, `name` is **swai PR conflict matrix** (not taken on the Marketplace when it was checked), `description` is 125 characters or fewer, every input and output is documented, and `branding` has an icon and a color. GitHub does not refuse a repository for having workflow files.

For each release:

1. Push the version tag that the release workflow expects (`vX.Y.Z`). The workflow builds the files and creates the GitHub release.
2. Move the major tag so `@v0` follows it: `git tag -f v0 vX.Y.Z && git push -f origin v0`. This is the only place a tag is force-pushed, and only the moving `v0` tag.
3. Open the release on GitHub and choose **Edit**. Under the release title tick **Publish this Action to the GitHub Marketplace**. The first time, GitHub asks you to accept the GitHub Marketplace Developer Agreement (a signed-in owner with two-factor authentication on) and shows any problems with `action.yml`. Pick the primary category **Continuous integration** (and, optionally, **Code review** as the second) and click **Update release**.
4. Later releases show the same checkbox ticked; leave it ticked so the Marketplace lists the new version.
5. Check `https://github.com/marketplace/actions/swai-pr-conflict-matrix`.

Test the Action before tagging with `uses: ./` in a workflow of this repository (the `pr-matrix` job in `ci.yml` does, read-only) or from a scratch repository with `uses: twest0001/swai@<commit>`.
