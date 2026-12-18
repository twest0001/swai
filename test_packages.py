"""The two distributions: swai-worktree ships without the storage code, swai-store adds it."""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent
NEEDS = all(importlib.util.find_spec(name) for name in ("setuptools", "wheel"))


def wheel(source, out):
    subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-q", "-w", str(out), source],
                   cwd=ROOT, check=True, capture_output=True)
    return next(Path(out).glob("*.whl"))


@unittest.skipUnless(NEEDS, "setuptools and wheel are needed to build the wheels")
class Packages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix="swai-packages-"))
        cls.core = wheel(".", cls.base/"core")
        cls.store = wheel("./store", cls.base/"store")
        # Building leaves generated folders and copies of the scripts behind. Ignored by Git.
        cls.addClassCleanup(shutil.rmtree, cls.base, True)

    def names(self, path):
        return [Path(n).name for n in zipfile.ZipFile(path).namelist()]

    def test_core_wheel_has_no_storage_code(self):
        names = self.names(self.core)
        self.assertIn("swai_cli.py", names)
        self.assertIn("swai_agent.py", names)
        for stored in ("swai_store.py", "swai_archive.py"):
            self.assertNotIn(stored, names)
        code = zipfile.ZipFile(self.core).read("swai_cli.py").decode()
        for stored in ("def dedupe(", "def block_clone(", "def backup(", "def restore(", "def clone(", "FICLONE"):
            self.assertNotIn(stored, code)
        meta = next(n for n in zipfile.ZipFile(self.core).namelist() if n.endswith("entry_points.txt"))
        entry = zipfile.ZipFile(self.core).read(meta).decode()
        self.assertIn("swai = swai_cli:entry", entry)
        self.assertNotIn("swai-store", entry)

    def test_store_wheel_is_the_add_on_and_needs_the_same_version(self):
        names = self.names(self.store)
        self.assertEqual({"swai_store.py", "swai_archive.py"}, {n for n in names if n.endswith(".py")})
        archive = zipfile.ZipFile(self.store)
        meta = next(n for n in archive.namelist() if n.endswith("METADATA"))
        text = archive.read(meta).decode()
        version = next(line.split(": ")[1] for line in text.splitlines() if line.startswith("Version: "))
        # Older setuptools write "swai-worktree ==X", newer ones "swai-worktree==X".
        self.assertTrue(re.search(rf"^Requires-Dist: swai-worktree ?== ?{re.escape(version)}$", text, re.M),
                        "the add-on must pin the swai-worktree of the same version")
        self.assertIn("swai-store = swai_store:entry",
                      archive.read(next(n for n in archive.namelist() if n.endswith("entry_points.txt"))).decode())
        core_version = next(line.split(": ")[1] for line in zipfile.ZipFile(self.core).read(
            next(n for n in zipfile.ZipFile(self.core).namelist() if n.endswith("METADATA"))).decode().splitlines()
            if line.startswith("Version: "))
        self.assertEqual(version, core_version)

    def run_module(self, folders, code, *args, cwd):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, folders)), SWAI_NO_DEPRECATION_NOTE="")
        env.pop("SWAI_STORE", None)
        env["PATH"] = os.defpath
        return subprocess.run([sys.executable, "-c", code, *args], cwd=cwd, env=env, capture_output=True, text=True)

    def test_installed_program_alone_and_with_the_add_on(self):
        alone, both = self.base/"alone", self.base/"both"
        for target, wheels in ((alone, [self.core]), (both, [self.core, self.store])):
            with zipfile.ZipFile(wheels[0]) as _:
                pass
            for path in wheels:
                with zipfile.ZipFile(path) as package:
                    package.extractall(target)
        repo = self.base/"repo"
        subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t.invalid", "commit", "-q", "--allow-empty", "-m", "x"],
                       cwd=repo, check=True)
        swai = "import swai_cli; swai_cli.entry()"
        ok = self.run_module([alone], swai, "overlap", "--target", "main", "--check", cwd=repo)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        no = self.run_module([alone], swai, "backup", cwd=repo)
        self.assertEqual(no.returncode, 1)
        self.assertIn("swai-store add-on", no.stderr)
        self.assertNotIn("deprecated", no.stderr)
        both_version = self.run_module([both], swai, "store", "--version", cwd=repo)
        self.assertEqual(both_version.returncode, 0, both_version.stderr)
        self.assertTrue(both_version.stdout.startswith("swai-store "))
        direct = self.run_module([both], "import swai_store; swai_store.entry()", "--version", cwd=repo)
        self.assertEqual(direct.stdout, both_version.stdout, direct.stderr)
        vault = self.base/"vault"
        env = dict(os.environ, SWAI_BACKUP_DIR=str(vault), SWAI_RCLONE_REMOTE="", PYTHONPATH=str(both), PATH=os.defpath)
        old = subprocess.run([sys.executable, "-c", swai, "backup"], cwd=repo, env=env, capture_output=True, text=True)
        self.assertEqual(old.returncode, 0, old.stderr)
        self.assertIn("deprecated", old.stderr)
        self.assertTrue(list(vault.glob("*.tar")))


if __name__ == "__main__":
    unittest.main()
