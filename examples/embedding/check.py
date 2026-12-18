"""Call swai from an orchestrator: before it starts an agent, and before it marks the agent's work ready.

    python3 check.py before REPO PATH [START-END]   # a file the agent is about to edit
    python3 check.py ready REPO [TARGET]            # the agent's work, before it is marked ready

Exit codes of this script: 0 go ahead, 2 stop and look at the report, 1 swai could not answer.
"""
import json
import os
import subprocess
import sys

SWAI = os.environ.get("SWAI", "swai")
SCHEMA = 1


def ask(*args):
    """Run swai and return (exit code, parsed JSON). Exit 1 means swai failed: no JSON to trust."""
    done = subprocess.run([SWAI, *args, "--json"], capture_output=True, text=True, timeout=300)
    if done.returncode == 1 or not done.stdout.strip():
        raise RuntimeError(done.stderr.strip() or "swai gave no answer")
    report = json.loads(done.stdout.strip().splitlines()[-1])
    if report.get("schema") != SCHEMA:   # a newer schema: read docs/JSON.md again before trusting fields
        raise RuntimeError(f"unknown swai JSON schema {report.get('schema')!r}")
    return done.returncode, report


def before_write(repo, path, lines=None):
    """Before an agent edits PATH: (ok, report). Not ok when a peer, a claim or a lock is in the way."""
    args = ["-C", repo, "before-write", path, "--check"] + (["--lines", lines] if lines else [])
    code, report = ask(*args)
    return code == 0, report


def ready(repo, target="main"):
    """Before the agent's work is marked ready: (ok, conflicting paths). Previews the merge into TARGET."""
    code, report = ask("-C", repo, "overlap", "--target", target, "--peer", "--precise", "--check")
    return code == 0, report["paths"]


if __name__ == "__main__":
    mode, repo, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    try:
        if mode == "before":
            ok, report = before_write(repo, *rest)
            print(json.dumps({"ok": ok, "peers": report["peers"], "locks": report["locks"], "claims": report["claims"]}))
        else:
            ok, paths = ready(repo, *rest)
            print(json.dumps({"ok": ok, "conflicts": paths}))
    except RuntimeError as error:
        print(f"swai could not answer: {error}", file=sys.stderr)
        sys.exit(1)
    sys.exit(0 if ok else 2)
