"""No module imports a POSIX-only library without a fallback: swai must start and work where fcntl is missing (Windows)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCRIPTS = ("swai", "swai-store", "swai-archive", "swai-agent")
POSIX_ONLY = ("fcntl", "termios", "pwd", "grp", "resource")
POSIX_CALLS = ("getuid", "geteuid", "getgid", "nice", "uname", "getloadavg", "fork", "killpg", "setsid", "getpgid")
# Runs a script as a program with the POSIX-only modules hidden: importing one raises ImportError.
LAUNCH = """
import runpy, sys
import os
for name in %r:
    sys.modules[name] = None
for name in %r:   # Windows has no such os functions
    if hasattr(os, name):
        delattr(os, name)
script, sys.argv = sys.argv[1], sys.argv[1:]
runpy.run_path(script, run_name=%%r)
""" % (POSIX_ONLY, POSIX_CALLS)


class WithoutPosixModules(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-portable-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        (self.base/"home").mkdir()
        self.env = dict(os.environ, HOME=str(self.base/"home"), USERPROFILE=str(self.base/"home"),
                        GIT_CONFIG_NOSYSTEM="1")
        for key in list(self.env):
            if key.startswith("GIT_") and key != "GIT_CONFIG_NOSYSTEM":
                del self.env[key]

    def run_hidden(self, script, *args, name="__main__", code=0, cwd=None):
        done = subprocess.run([sys.executable, "-c", LAUNCH % name, str(HERE/script), *args],
                              capture_output=True, text=True, env=self.env, cwd=cwd)
        self.assertEqual(done.returncode, code, (script, args, done.stdout, done.stderr))
        return done

    def repo(self):
        root = self.base/"repo"
        root.mkdir()
        for args in (("init", "-qb", "main"), ("config", "user.email", "example.invalid"),
                     ("config", "user.name", "a"), ("config", "core.hooksPath", "/dev/null")):
            subprocess.run(["git", "-C", root, *args], check=True, env=self.env)
        (root/"a.txt").write_text("".join(f"line {n}\n" for n in range(1, 40)))
        (root/"big.bin").write_bytes(os.urandom(100_000))
        subprocess.run(["git", "-C", root, "add", "."], check=True, env=self.env)
        subprocess.run(["git", "-C", root, "commit", "-qm", "base"], check=True, env=self.env)
        return root

    def test_every_module_imports(self):
        for script in SCRIPTS:
            with self.subTest(script):
                self.run_hidden(script, name="not_main")

    def test_no_posix_only_import_is_left_unguarded(self):
        # Belt and braces for code that is not run above: a bare module-level import is the bug.
        for script in (*SCRIPTS, "tools/build_release.py", "tools/update_formula.py", "setup.py"):
            for number, line in enumerate((HERE/script).read_text().splitlines(), 1):
                words = line.replace(",", " ").split()
                if line[:1] != " " and words[:1] in (["import"], ["from"]) and set(words[1:2]) & set(POSIX_ONLY):
                    self.fail(f"{script}:{number} imports {words[1]} without a guard: {line}")

    def test_overlap_and_its_log_work(self):
        root = self.repo()
        (root/"a.txt").write_text("changed\n")
        done = self.run_hidden("swai", "-C", str(root), "overlap", "--json", cwd=root)
        self.assertEqual(json.loads(done.stdout.strip().splitlines()[-1])["schema"], 1)
        self.run_hidden("swai", "-C", str(root), "report", "--json", cwd=root)

    def test_hook_and_claims_work(self):
        root = self.repo()
        self.run_hidden("swai", "-C", str(root), "claim", "add", "--json", "--", "a.txt", cwd=root)
        self.run_hidden("swai", "-C", str(root), "before-write", "a.txt", "--json", cwd=root)

    def test_store_clone_falls_back_to_independent_copies(self):
        root = self.repo()
        target = self.base/"clone"
        env = dict(self.env, SWAI_BACKUP_DIR=str(self.base/"vault"), SWAI_LOAD_LIMIT="100000")   # a busy machine is not the test
        done = subprocess.run([sys.executable, "-c", LAUNCH % "__main__", str(HERE/"swai-store"), "-C", str(root),
                               "clone", str(target), "--apply"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, (done.stdout, done.stderr))
        self.assertTrue((target/"a.txt").is_file() and (target/"big.bin").is_file())
        self.assertEqual((target/"big.bin").read_bytes(), (root/"big.bin").read_bytes())
        self.assertIn("Storage sharing unavailable", done.stdout)


if __name__ == "__main__":
    unittest.main()
