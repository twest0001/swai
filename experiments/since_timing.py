"""Time `swai overlap` with a 24 hour look-back and with --since fork on real repositories.

    python3 experiments/since_timing.py WORKDIR [CACHE_DIR]

Uses the bare clones that experiments/public_replay.sh makes (default CACHE_DIR ~/.cache/swai-replay),
checks out a commit that is 3 or 14 days older than each pinned tip, edits up to 15 files that the
mainline changed since then (uncommitted, one appended line each), and runs `swai overlap --target TIP`
three times per window, in path mode and in line mode. It prints one JSON line per repository and age:
median seconds, files flagged and the exit code. The edits are synthetic and sit at the end of each file,
so the flagged counts show what each window can see, not how often a real edit would conflict.
"""
import json, os, statistics, subprocess, sys, time
from pathlib import Path
S = Path(sys.argv[1]).resolve(); S.mkdir(parents=True, exist_ok=True)
cache = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.home()/".cache/swai-replay"
swai = Path(__file__).resolve().parent.parent/"swai"
if not swai.exists():
    swai = Path(__file__).resolve().parent.parent/"swai"
tips = {"git": "2b8f67cf026274450a444a363100d33b45040298", "cpython": "2682b9f7545a0862e66ad4f7de83d7741dabca94",
        "emacs": "18e2853b7df2c0f18eb6e5bc56b03af3943735d7"}
home = S/"mhome"; home.mkdir(exist_ok=True)
env = dict(os.environ, HOME=str(home))
def g(repo, *a, **k): return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True, **k).stdout
out = []
for name, tip in tips.items():
    bare = cache/f"{name}.git"
    when = int(g(bare, "show", "-s", "--format=%ct", tip))
    for days in (3, 14):
        fork = g(bare, "rev-list", "-1", "--first-parent", f"--before={when-days*86400}", tip).strip()
        wt = S/f"mwt-{name}-{days}"
        if not wt.exists():
            g(bare, "worktree", "add", "--detach", str(wt), fork)
        # our uncommitted edits: 15 text files that mainline changed since the fork
        files = [f for f in g(wt, "diff", "--name-only", "--diff-filter=M", fork, tip).split("\n") if f.endswith((".c", ".py", ".el", ".h"))][:15]
        for f in files:
            p = wt/f
            if p.exists(): p.write_text(p.read_text()+"\n/* swai measure */\n")
        commits = len(g(bare, "rev-list", f"{fork}..{tip}").split())
        row = dict(repo=name, fork_age_days=days, mainline_commits_since_fork=commits, edited=len(files))
        for mode, flags in (("paths", ["--by-path"]), ("hunks", [])):
            for since in ("24h", "fork"):
                times = []
                for _ in range(3):
                    t = time.time()
                    r = subprocess.run([str(swai), "-C", str(wt), "overlap", "--target", tip, "--since", since, "--json", *flags],
                                       capture_output=True, text=True, env=env)
                    times.append(time.time()-t)
                data = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip().startswith("{") else {}
                row[f"{mode}_{since}"] = dict(seconds=round(statistics.median(times), 2), flagged=len(data.get("paths", [])), exit=r.returncode)
        print(json.dumps(row), flush=True)
