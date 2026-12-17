"""Replay a local Git DAG in a new scratch repository. Writes no source refs."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess

from structured import mapping_merge


def guard(path, load):
    if shutil.disk_usage(path).free < 20_000_000_000 or os.getloadavg()[0] > load:
        raise SystemExit("Insufficient free space or load too high. Retry in a fresh directory.")


def replay(source, scratch, tip, since, driver, max_load):
    guard(scratch.parent, max_load)
    scratch.mkdir(mode=0o700)
    env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", LC_ALL="C")

    def git(*args, root=scratch, data=None, codes=(0,)):
        cmd = ["git", "-c", "core.hooksPath=/dev/null", "-c", "rerere.enabled=true",
               "-c", "rerere.autoupdate=false", "-c", "gc.auto=0", *args]
        p = subprocess.run(cmd, input=data, capture_output=True, env=env, cwd=root)
        if p.returncode not in codes:
            raise RuntimeError(f"Git {args[0]} failed with {p.returncode}")
        return p.stdout

    objects = git("rev-parse", "--path-format=absolute", "--git-path", "objects",
                  root=source).decode().strip()
    git("init", "-q")
    env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = objects
    git("update-ref", "HEAD", tip)
    history = ["rev-list", "--merges", f"--since={since}", tip]
    first = set(git(*history, "--first-parent").splitlines())
    events = git(*history, "--parents", "--reverse", "--date-order").splitlines()
    result = Counter()
    types = Counter()
    for event in events:
        guard(scratch, max_load)
        commit, left, right = event.split()
        record = {"commit":commit.decode(), "mainline":commit in first, "conflicts":[]}
        result["merges"] += 1
        if commit in first:
            result["mainline"] += 1
        raw = git("merge-tree", "--write-tree", "-z", left, right, codes=(0,1))
        tree, *lines = raw.split(b"\0")
        entries = {}
        index = bytearray()
        for line in lines:
            if not line:
                break
            fields, name = line.split(b"\t", 1)
            mode, oid, stage = fields.split()
            entries.setdefault(name, {})[int(stage)] = (mode, oid)
            index.extend(line + b"\0")
        if not entries:
            result["clean"] += 1
            if commit in first:
                result["mainline_clean"] += 1
            continue
        git("read-tree", "--empty")
        git("update-index", "-z", "--index-info", data=index)
        paths = {}
        for name, stages in entries.items():
            path = scratch / os.fsdecode(name)
            types[path.suffix] += 1
            if (not path.is_relative_to(scratch) or ".." in path.parts
                    or ".git" in path.relative_to(scratch).parts
                    or any(mode not in (b"100644", b"100755") for mode,_ in stages.values())):
                raise ValueError("Unexpected conflict path or type")
            listing = git("ls-tree", "-z", commit, b":(literal)" + name)
            if not listing.startswith((b"100644 blob ", b"100755 blob ")):
                continue
            merged = git("cat-file", "blob", tree+b":"+name)
            if b"<<<<<<< " not in merged or b"\0" in merged:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(merged)
            answer = git("cat-file", "blob", commit+b":"+name)
            paths[name] = (path, merged, answer)

        git("rerere")
        matches = exact = proposals = same = combined = 0
        for name, (path, original, answer) in paths.items():
            output = path.read_bytes()
            reused = output != original and b"<<<<<<< " not in output
            matches += reused
            exact += reused and output == answer
            proposal = None
            if set(entries[name]) == {1,2,3}:
                blobs = [git("cat-file", "blob", entries[name][i][1]) for i in (1,2,3)]
                if path.suffix == ".cs" and driver:
                    p = subprocess.run([driver], input=json.dumps([b.decode("utf-8") for b in blobs]),
                                       capture_output=True, text=True, timeout=30)
                    if p.returncode not in (0,1):
                        raise RuntimeError("C# driver failed")
                    if p.returncode == 0:
                        proposal = p.stdout.encode()
                elif path.suffix in (".json", ".yaml", ".yml"):
                    proposal = mapping_merge(path.suffix, blobs)
            proposals += proposal is not None
            same += proposal == answer
            combined += (output if reused else proposal) == answer
            record["conflicts"].append([os.fsdecode(name), reused, reused and output == answer,
                                        proposal is not None, proposal == answer])
            # Historical resolution is available only AFTER measuring this merge.
            path.write_bytes(answer)
        git("read-tree", "--empty")
        git("rerere")
        result["conflicted_files"] += len(entries)
        result["text_files"] += len(paths)
        result["rerere"] += matches
        result["rerere_exact"] += exact
        result["structured"] += proposals
        result["structured_exact"] += same
        result["combined_exact"] += combined
        result["all_exact"] += combined == len(entries)
        result["all_reused"] += matches == len(entries)
        print(json.dumps(record), flush=True)
    print(json.dumps({"summary":dict(result), "extensions":dict(types)}, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("tip", help="full commit ID")
    parser.add_argument("since", help="Git date or @epoch")
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--max-load", type=float, default=10)
    args = parser.parse_args()
    replay(**vars(args))
