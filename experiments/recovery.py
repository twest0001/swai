"""Small integration test. Operates only inside a new temporary directory."""
import argparse
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tempfile

CLI = Path(__file__).resolve().parents[1]/"swai"


def interrupt(roots, xfs):
    core = runpy.run_path(str(CLI))
    api = core["store_tools"]()   # the swai-store module, bound to this core
    namespace = api["dedupe"].__globals__
    if not xfs:
        # Keep the actual backup path. Simulate the first range completion
        # without attempting an unsupported ioctl on the fallback filesystem.
        namespace["fs"] = lambda path: "xfs"

    def first_range(src, dst, size):
        if xfs:
            assert api["share"](src, dst, size) == size
        pid = os.getpid()
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        assert os.fsencode(__file__) in cmd and b"--child" in cmd
        os.kill(pid, signal.SIGKILL)

    namespace["share"] = first_range
    sys.argv = [str(CLI), "store", "-C", str(roots[0]), "dedupe", str(roots[1]), "--apply"]
    core["main"]()


def check(folder, xfs):
    env = dict(os.environ, SWAI_BACKUP_DIR=str(folder/"vault"), SWAI_RCLONE_REMOTE="")
    roots = [folder/"one", folder/"two"]
    for root in roots:
        root.mkdir()
        def git(*args):
            subprocess.run(["git", "-c", "user.name=swai", "-c", "user.email=example.invalid",
                            *args], cwd=root, env=env, check=True)
        git("init", "-qb", "main")
        for name in ("first", "second"):
            (root/name).write_bytes(b"0123456789abcdef"*8192)
        (root/"edit").write_text("committed")
        git("add", ".")
        git("commit", "-qm", "test")
        (root/"edit").write_text(root.name)
        (root/"untracked").write_text("new")
    cmd = [sys.executable, __file__, str(folder), "--child"]
    if xfs:
        cmd.append("--require-xfs")
    child = subprocess.run(cmd, capture_output=True, env=env)
    if child.returncode != -signal.SIGKILL:
        raise RuntimeError(child.stderr.decode())
    archives = child.stdout.decode().splitlines()
    assert len(archives) == 2
    for root, backup in zip(roots, archives):
        dest = folder/("recovered-"+root.name)
        subprocess.run([CLI, "store", "restore", backup, dest, "--apply"], check=True, env=env)
        for name in ("first", "second", "edit", "untracked"):
            assert (dest/name).read_bytes() == (root/name).read_bytes()
        assert (dest/"edit").read_text() == root.name
        assert (dest/"first").read_bytes() == b"0123456789abcdef"*8192
    print("Recovery passed", "with XFS" if xfs else "on independent copies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--require-xfs", action="store_true")
    args = parser.parse_args()
    if args.child:
        interrupt([args.directory/"one", args.directory/"two"], args.require_xfs)
    else:
        with tempfile.TemporaryDirectory(dir=args.directory) as tmp:
            check(Path(tmp), args.require_xfs)
