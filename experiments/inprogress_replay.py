"""Replay in-progress branch states from a public Git history and score swai's warnings.

For every real two-parent merge M (mainline parent P1, branch parent P2) the
script cuts the branch at 25, 50 and 75 percent of its commits. Each cut is a
"state": the work-in-progress an agent would have had at that moment, set against
the mainline as it stood at the same time. Three predictors look at the two
states and say "warn" or "quiet":

  paths    any file changed on both sides (the pre-edit path scan, swai --by-path)
  hunks    any overlapping or touching line range in a shared file (the default)
  symbols  the same function or class changed on both sides (--symbols, needs tree-sitter;
           a file in an unsupported language is compared by hunks)
  preview  Git's own merge of the two in-progress states (overlap --precise)

The truth is what Git does with the final parents, P1 and P2. "Detection" is the
share of merges that finally conflicted and were warned at some in-progress
state. "False alarm" is the share of merges that finally merged cleanly and were
warned anyway. The final-parent row repeats each predictor on P1 and P2 and is
only a consistency check, because the preview and the truth are the same engine.

Nothing in the source repository is changed: objects stay in the clone, merges are
computed in a scratch repository that borrows them, and no refs are written.

    python3 experiments/inprogress_replay.py https://github.com/git/git --merges 300
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

SWAI = runpy.run_path(str(Path(__file__).resolve().parents[1]/"swai"))
FRACTIONS = (0.25, 0.5, 0.75)
PREDICTORS = ("paths", "hunks", "symbols", "preview")
DAY = 86400


def git(repo, *args, codes=(0,)):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", LC_ALL="C")
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=env)
    if done.returncode not in codes:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.decode(errors='replace')[:200]}")
    return done.stdout


def text(repo, *args):
    return git(repo, *args).decode().strip()


def name_set(repo, *args):
    return {n for n in git(repo, *args).split(b"\0") if n}


def clone(url, cache):
    """Bare, tagless clone into the cache folder. Reuses an earlier clone."""
    target = cache/(url.rstrip("/").removesuffix(".git").rsplit("/", 1)[-1]+".git")
    if not target.exists():
        subprocess.run(["git", "clone", "-q", "--bare", "--no-tags", url, str(target)], check=True)
        # A commit graph makes the history walks in the replay much faster.
        subprocess.run(["git", "-C", str(target), "commit-graph", "write", "--reachable"], check=False)
    return target


def candidates(repo, tip, limit, wanted, longest):
    """Newest first: two-parent merges whose branch has at least four commits."""
    rows = text(repo, "rev-list", "--merges", "--parents", tip).splitlines()
    for row in rows:
        fields = row.split()
        if len(fields) != 3:
            continue
        merge, left, right = fields
        base = git(repo, "merge-base", left, right, codes=(0, 1)).decode().strip()
        if not base or base in (left, right):
            continue  # unrelated histories, or nothing diverged
        chain = text(repo, "rev-list", "--first-parent", "--reverse", f"{base}..{right}").split()
        if 4 <= len(chain) <= longest:
            wanted.append((merge, left, right, base, chain))
            if len(wanted) >= limit:
                return


def states(chain):
    """The commit at each nominal fraction, never the final one."""
    picks = {}
    for fraction in FRACTIONS:
        index = min(len(chain)-1, max(1, round(len(chain)*fraction)))
        picks[fraction] = chain[index-1]
    return picks


def mainline_at(repo, left, base, when):
    found = text(repo, "rev-list", "-n1", "--first-parent", f"--until={when}", left, "--not", base)
    return found or base


def overlaps(repo, base, mine, theirs, path, symbols=False):
    """The tool's own test: overlapping hunks (or symbols), unless both sides ended with the same file."""
    ours, other = SWAI["diff_spans"](repo, base, mine, path), SWAI["diff_spans"](repo, base, theirs, path)
    if symbols:
        ours, other = SWAI["at_symbols"](repo, base, path, ours, other)
    return bool(SWAI["span_pairs"](ours, other) and not SWAI["same_result"](repo, mine, repo, theirs, path))


def judge(repo, scratch, base, mine, theirs, when, hours):
    """Run the three predictors on one pair of states. Returns a dict of warned paths."""
    changed_mine = name_set(repo, "diff", "-z", "--name-only", "--no-renames", base, mine)
    recent = name_set(repo, "log", theirs, "--not", base, f"--since=@{when - hours*3600}",
                      "--no-merges", "--name-only", "--no-renames", "-z", "--pretty=format:")
    everything = name_set(repo, "diff", "-z", "--name-only", "--no-renames", base, theirs)
    verdict = {}
    for label, pool in (("", recent), ("_all", everything)):
        shared = sorted(changed_mine & pool)
        verdict["paths"+label] = shared
        verdict["hunks"+label] = [path for path in shared if overlaps(repo, base, mine, theirs, os.fsdecode(path))]
        verdict["symbols"+label] = [path for path in shared
                                    if overlaps(repo, base, mine, theirs, os.fsdecode(path), symbols=True)]
    verdict["preview"] = sorted(SWAI["merge_result"](scratch, theirs, mine)[1]) if theirs != base else []
    return {key: [os.fsdecode(p) for p in value] for key, value in verdict.items()}


def replay_one(repo, scratch, hours, row):
    merge, left, right, base, chain = row
    truth = SWAI["merge_result"](scratch, left, right)[1]
    result = dict(merge=merge, branch_commits=len(chain), conflict=bool(truth),
                  conflicting_paths=sorted(truth), states={})
    for fraction, commit in states(chain).items():
        when = int(text(repo, "show", "-s", "--format=%ct", commit))
        main = mainline_at(repo, left, base, when)
        result["states"][fraction] = dict(commit=commit, mainline=main, **judge(
            repo, scratch, base, commit, main, when, hours))
    result["final"] = judge(repo, scratch, base, right, left, int(text(
        repo, "show", "-s", "--format=%ct", right)), hours)
    return result


def rate(hit, total):
    return f"{hit} of {total}" if total else "n/a"


def summarize(rows):
    """Table of detection and false alarms for each predictor, window and stage."""
    out = []
    conflicts = [r for r in rows if r["conflict"]]
    clean = [r for r in rows if not r["conflict"]]
    out.append(f"{len(rows)} merges: {len(conflicts)} conflicted, {len(clean)} clean.")
    out.append("")
    out.append("| Predictor | Stage | Conflicts caught | Clean merges flagged |")
    out.append("|---|---|---:|---:|")
    names = {"paths": "path scan, 24 h window", "paths_all": "path scan, whole branch",
             "hunks": "hunk overlap, 24 h window", "hunks_all": "hunk overlap, whole branch",
             "symbols": "symbol overlap, 24 h window", "symbols_all": "symbol overlap, whole branch",
             "preview": "merge preview"}
    if not any(r["final"].get("symbols_all") is not None for r in rows):
        names = {k: v for k, v in names.items() if not k.startswith("symbols")}
    for key, label in names.items():
        for stage in (*FRACTIONS, "any in-progress", "final parents"):
            def warned(r):
                if stage == "final parents":
                    return bool(r["final"][key])
                if stage == "any in-progress":
                    return any(s[key] for s in r["states"].values())
                return bool(r["states"][stage][key])
            stage_name = f"{int(stage*100)}% of branch" if isinstance(stage, float) else stage
            out.append(f"| {label} | {stage_name} | {rate(sum(map(warned, conflicts)), len(conflicts))}"
                       f" | {rate(sum(map(warned, clean)), len(clean))} |")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", help="repository URL or path of an existing clone")
    parser.add_argument("--tip", default="HEAD", help="newest revision to read history from")
    parser.add_argument("--merges", type=int, default=300, help="merges to replay (default 300)")
    parser.add_argument("--hours", type=int, default=24, help="look-back of the path scan (default 24)")
    parser.add_argument("--longest", type=int, default=200, help="skip branches longer than this many commits")
    parser.add_argument("--cache", type=Path, default=Path.home()/".cache/swai-replay",
                        help="where URL sources are cloned")
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--json", type=Path, help="write one JSON line per merge here")
    args = parser.parse_args()
    if Path(args.source).exists():
        repo = Path(args.source).resolve()
    else:
        args.cache.mkdir(parents=True, exist_ok=True)
        repo = clone(args.source, args.cache)
    wanted = []
    candidates(repo, args.tip, args.merges, wanted, args.longest)
    with tempfile.TemporaryDirectory(prefix="swai-replay-") as folder:
        scratch = Path(folder)
        SWAI["scratch_repo"](scratch, repo)
        with ThreadPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(lambda row: replay_one(repo, scratch, args.hours, row), wanted))
    if args.json:
        args.json.write_text("".join(json.dumps(r)+"\n" for r in rows))
    version = subprocess.check_output(["git", "--version"]).decode().split()[-1]
    print(f"Source {args.source} at {text(repo, 'rev-parse', args.tip)[:12]}, Git {version}")
    print(summarize(rows))


if __name__ == "__main__":
    main()
