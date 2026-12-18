"""Small disposable Git checkout for clone, isolation, fallback and restore checks."""
from pathlib import Path
import argparse
import os
import subprocess
import sys
import tempfile

cli = Path(__file__).resolve().parents[1]/"swai"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("directory", type=Path)
parser.add_argument("--require-sharing", action="store_true")
args = parser.parse_args()
with tempfile.TemporaryDirectory(dir=args.directory) as name:
    base = Path(name).resolve()
    src, dst = base/"source", base/"clone"
    src.mkdir()
    env = dict(os.environ, SWAI_BACKUP_DIR=str(base/"backup"), SWAI_RCLONE_REMOTE="", SWAI_PLATFORM_FIXTURE="1")

    def run(*cmd):
        result = subprocess.run(cmd, cwd=src, capture_output=True, text=True, env=env)
        if result.returncode:
            print(result.stderr, file=sys.stderr, flush=True)
            result.check_returncode()
        return result.stdout

    def swai(*cmd):
        if os.getenv("SWAI_BIN"):
            return run(os.environ["SWAI_BIN"], *cmd)
        return run(sys.executable, cli, *cmd)

    run("git", "init", "-qb", "main")
    file = src/"large.bin"
    original = bytes(range(256))*1025
    file.write_bytes(original)
    run("git", "add", ".")
    run("git", "-c", "user.name=test", "-c", "user.email=test.invalid", "commit", "-qm", "base")
    (src/"new file").write_text("private change")
    assert "Dry run" in swai("store", "clone", dst) and not dst.exists()
    output = swai("store", "clone", dst, "--apply")
    if args.require_sharing:
        assert "Cloned and verified 1 file" in output, output
    other = dst/file.name
    assert not file.samefile(other) and other.read_bytes() == original
    with other.open("r+b") as f:
        f.write(b"x")
        f.flush()
        os.fsync(f.fileno())
    assert file.read_bytes() == original
    assert other.read_bytes()[0] != original[0]
    archive, = (base/"backup").glob("*.tar")
    restored = base/"restored"
    swai("store", "restore", archive, restored, "--apply")
    assert (restored/file.name).read_bytes() == original
    assert (restored/"new file").read_text() == "private change"
    assert "0 conflicting" in swai("overlap", "--precise", "--target", "main")
    print(output.splitlines()[-1])
    print("Independent writes, backup, restore and merge preview passed.")
