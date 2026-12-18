"""Build the wheels, the two zipapps (swai.pyz and swai-store.pyz) and the native binary from one checkout."""
import argparse
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipapp
import zipfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("platform", nargs="?")
parser.add_argument("--pyz-only", action="store_true",
                    help="build only the wheel and swai.pyz (skips the native binary), for packaging checks")
args = parser.parse_args()
arch = {"amd64":"x86_64", "aarch64":"arm64"}.get(platform.machine().lower(), platform.machine().lower())
expected = {"linux":"linux", "darwin":"macos", "win32":"windows"}[sys.platform]+"-"+arch
if args.platform and args.platform != expected:
    sys.exit("Expected native build for "+expected)
out = Path("dist").resolve()
out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    staged = tmp/"app"
    py = sys.executable
    subprocess.run([py, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", out, "."], check=True)
    wheel, = out.glob("swai_worktree-*.whl")
    # The storage add-on is its own distribution (store/), built from the same checkout.
    subprocess.run([py, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", out, "./store"], check=True)
    store_wheel, = out.glob("swai_store-*.whl")
    subprocess.run([py, "-m", "pip", "install", "--no-deps", "--no-compile", "--target", staged, wheel], check=True)
    (staged/"__main__.py").write_text("from swai_cli import entry\nentry()\n")
    zipapp.create_archive(staged, out/"swai.pyz", interpreter="/usr/bin/env python3", compressed=True)
    # swai-store.pyz carries the core as well, because the add-on is built on it.
    stored = tmp/"app-store"
    subprocess.run([py, "-m", "pip", "install", "--no-deps", "--no-compile", "--target", stored, wheel, store_wheel],
                   check=True)
    (stored/"__main__.py").write_text("from swai_store import entry\nentry()\n")
    zipapp.create_archive(stored, out/"swai-store.pyz", interpreter="/usr/bin/env python3", compressed=True)
    guide = Path("AGENTS.md").read_bytes()
    (out/"AGENTS.md").write_bytes(guide)
    for artifact in (wheel,out/"swai.pyz"):
        with zipfile.ZipFile(artifact) as package:
            if package.read("swai_guide/AGENTS.md") != guide:
                sys.exit("Mismatched agent guide")
            # The program ships without the storage code.
            for name in package.namelist():
                if Path(name).name.startswith(("swai_store", "swai_archive")):
                    sys.exit(f"{artifact.name} holds storage code: {name}")
            if b"def dedupe(" in package.read("swai_cli.py"):
                sys.exit(f"{artifact.name} holds storage code in swai_cli.py")
    subprocess.run([py, out/"swai.pyz", "--version"], check=True)
    # swai-store.pyz is the add-on program, and the core finds it by SWAI_STORE or by PATH.
    version = subprocess.check_output([py, out/"swai.pyz", "--version"], text=True).split()[-1]
    if subprocess.check_output([py, out/"swai-store.pyz", "--version"], text=True).split() != ["swai-store", version]:
        sys.exit("swai-store.pyz reports another version")
    env = dict(os.environ, SWAI_STORE=str(out/"swai-store.pyz"))
    if subprocess.check_output([py, out/"swai.pyz", "store", "--version"], text=True, env=env).split() != ["swai-store", version]:
        sys.exit("swai.pyz does not hand 'store' to swai-store.pyz")
    if args.pyz_only:
        sys.exit(0)
    subprocess.run([py, "-m", "PyInstaller", "--onefile", "--noupx", "--name", "swai-"+expected,
                    "--distpath", out, "--paths", staged, "--add-data",
                    str(staged/"swai_guide/AGENTS.md")+":swai_guide", staged/"__main__.py"], cwd=tmp, check=True)
    demo=tmp/"guide-check"
    subprocess.run(["git","init","-qb","main",demo],check=True)
    subprocess.run(["git","-c","user.name=Trial","-c","user.email=trial.invalid","commit","-qm","root",
                    "--allow-empty"],cwd=demo,check=True)
    binary=out/("swai-"+expected+(".exe" if sys.platform=="win32" else ""))
    for cmd in ([py,out/"swai.pyz"],[binary]):
        text=subprocess.check_output([*cmd,"init"],cwd=demo,text=True)
        if text != Path("AGENTS.md").read_text(encoding="utf-8"):
            sys.exit("Embedded guide differs from release file")
