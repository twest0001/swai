#!/usr/bin/env bash
# Linux x86-64. Pass a writable, fresh 2 GiB XFS reflink loop mount.
set -euo pipefail
cd "$(dirname "$0")/.."
repo=$PWD
volume=$(realpath "${1:?Pass a fresh XFS loop mount}")
[[ $(findmnt -no FSTYPE -T "$volume") == xfs ]]
[[ $(findmnt -no SOURCE -T "$volume") == /dev/loop* ]]
[[ $(findmnt -no FSTYPE -T /tmp) == ext4 ]]
scratch=$(mktemp -d /tmp/review.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
export HOME=$scratch TMPDIR=$scratch SWAI_RCLONE_REMOTE="" GIT_CONFIG_NOSYSTEM=1
py=${PYTHON:-python3}
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR SWAI_BACKUP_DIR SWAI_BIN
"$py" -m unittest discover -v
echo 'PASS unit suite'
examples/demo/run-demo.sh | tee "$scratch/plain"
grep -Fx 'Storage     skipped on ext4' "$scratch/plain"
TMPDIR="$volume" examples/demo/run-demo.sh | tee "$scratch/shared"
grep -Fx 'Storage     shared on xfs' "$scratch/shared"
"$py" experiments/recovery.py "$volume" --require-xfs
"$py" experiments/recovery.py "$scratch"
"$py" experiments/platform_check.py "$volume" --require-sharing
"$py" experiments/platform_check.py "$scratch"
"$py" - "$scratch" <<'PY'
from pathlib import Path
import json
import os
import signal
import subprocess as sp
import sys
import time

base = Path(sys.argv[1])
cli = Path("swai").resolve()
root = base/"checkout 한글"
root.mkdir()
vault = base/"vault"
os.environ["SWAI_BACKUP_DIR"] = str(vault)
def git(*args):
    return sp.check_output(["git", "-c", "user.name=Review", "-c", "user.email=review.invalid",
                            *args], cwd=root)
def check(*args, expected=0):
    p = sp.run([cli, *args], cwd=root, capture_output=True, text=True)
    assert p.returncode == expected, p.stderr
    return p.stdout.strip()
git("init", "-qb", "master")
path = root/"a résumé.txt"
path.write_text("one\ntwo\nthree\n")
binary = root/"binary"
binary.write_bytes(b"\0base")
git("add", ".")
git("commit", "-qm", "base")
git("switch", "-qc", "renamed")
git("mv", path.name, "new name")
git("commit", "-qm", "rename")
git("switch", "-q", "master")
path.write_text("one\ntwo\nchanged\n")
check("overlap", "--precise", "--target", "renamed", "--check")
git("commit", "-qam", "edit")
git("merge", "--no-edit", "renamed")
assert (root/"new name").read_text().endswith("changed\n")
print("PASS rename versus edit")
git("switch", "-qc", "incoming")
binary.write_bytes(b"\0incoming")
git("commit", "-qam", "binary")
git("switch", "-q", "master")
binary.write_bytes(b"\0dirty")
path.write_text("local")
out = check("overlap", "--precise", "--target", "incoming", "--check", "--json", expected=2)
assert json.loads(out)["ranges"] == {"binary":[]}
print("PASS dirty binary conflict")
def pair(*args):
    jobs = [sp.Popen([cli, *args], cwd=root, stdout=sp.PIPE, text=True) for i in range(2)]
    results = [job.communicate(timeout=90)[0].strip() for job in jobs]
    assert all(job.returncode == 0 for job in jobs) and results[0] == results[1]
    return results[0]
pair("overlap", "--precise")
saved = pair("store", "backup")
check("store", "restore", saved, base/"restored", "--apply")
assert (base/"restored"/path.name).read_text() == "local"
print("PASS concurrent previews and backups, spaces and non-ASCII")
modes = {p:p.stat().st_mode for p in (root, *root.rglob("*"))}
try:
    for p, mode in modes.items():
        p.chmod(mode & ~0o222)
    check("overlap", "--precise")
    check("store", "backup")
finally:
    for p, mode in modes.items():
        p.chmod(mode)
print("PASS read-only checkout")
with (root/"big").open("wb") as stream:
    stream.truncate(181*1024**2)
for sig in (signal.SIGINT, signal.SIGTERM):
    before = set(vault.iterdir())
    # A backgrounded launcher can leave SIGINT ignored, which hides the interruption.
    proc = sp.Popen([cli, "store", "backup"], cwd=root, stdout=sp.PIPE, stderr=sp.PIPE,
                    preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    deadline = time.monotonic()+60
    while proc.poll() is None and time.monotonic() < deadline:
        if any(p.stat().st_size > 1024**2 for p in vault.glob("tmp*/payload")):
            cmd = Path(f"/proc/{proc.pid}/cmdline").read_bytes().split(b"\0")
            assert os.fsencode(cli) in cmd and b"backup" in cmd
            proc.send_signal(sig)
            break
        time.sleep(.005)
    stdout, stderr = proc.communicate(timeout=90)
    assert proc.returncode == 1 and b"interrupted" in stderr and b"Traceback" not in stderr, stderr
    assert set(vault.iterdir()) == before
    print("PASS clean interruption", sig.name)
PY
"$py" tools/build_release.py
"$py" -m pip install --no-deps --target "$scratch/installed" dist/swai_worktree-*.whl
export PYTHONPATH="$scratch/installed"
"$repo/dist/swai-store.pyz" --version | grep -Fx 'swai-store 0.1.19'
for tool in "$scratch/installed/bin/swai" "$repo/dist/swai.pyz" "$repo/dist/swai-linux-x86_64"; do
    "$tool" --version | grep -Fx 'swai 0.1.19'
    # None of these hold the storage code: they hand it to swai-store.pyz, and without it they say so.
    if env -u SWAI_STORE "$tool" -C "$repo" backup 2>"$scratch/err"; then echo "backup ran without swai-store"; exit 1; fi
    grep -F 'swai-store add-on' "$scratch/err"
    SWAI_STORE="$repo/dist/swai-store.pyz" SWAI_BIN="$tool" examples/demo/run-demo.sh | grep -Fx 'main        clean, checks passed'
    unset PYTHONPATH
    echo "PASS $(basename "$tool")"
done
