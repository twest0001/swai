"""Portable checks of the conflict-preview commands. CI runs this file on Linux, macOS and Windows.

It avoids anything the storage add-on needs (reflinks, /proc, findmnt) and file names that
Windows cannot hold, and it starts the CLI with the running interpreter so no shebang is needed.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("swai").resolve()


def run(*args, cwd=None, code=0, env=None):
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env)
    if done.returncode != code:
        raise AssertionError((args, done.returncode, done.stdout, done.stderr))
    return done.stdout


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-preview-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        home = self.base/"home"
        home.mkdir()
        self.env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_NOSYSTEM="1",
                        GIT_TERMINAL_PROMPT="0")
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            self.env.pop(name, None)
        self.one, self.two = self.base/"one", self.base/"two"
        self.git(self.base, "init", "-qb", "main", str(self.one))
        for key, value in (("user.name", "swai"), ("user.email", "example.invalid"),
                           ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
            self.git(self.one, "config", key, value)
        self.write(self.one, "code.txt", "".join(f"line {n}\n" for n in range(1, 61)))
        self.write(self.one, "other.txt", "other\n")
        self.git(self.one, "add", ".")
        self.git(self.one, "commit", "-qm", "base")
        self.git(self.one, "worktree", "add", "-qb", "peer", str(self.two))

    def git(self, cwd, *args, code=0):
        return run("git", "-C", str(cwd), *args, env=self.env, code=code)

    def swai(self, *args, root=None, code=0):
        return run(sys.executable, str(CLI), "-C", str(root or self.one), *args, env=self.env, code=code)

    @staticmethod
    def write(root, name, text):
        # Newline-preserving write so Windows keeps the bytes the test names.
        with open(Path(root)/name, "w", newline="\n") as stream:
            stream.write(text)

    def replace_line(self, root, number, text):
        path = Path(root)/"code.txt"
        lines = path.read_text().splitlines(True)
        lines[number-1] = text+"\n"
        self.write(root, "code.txt", "".join(lines))

    def test_help_and_version(self):
        self.assertIn("overlap", self.swai("--help"))
        self.assertIn("swai", self.swai("--version"))
        self.assertIn("swai-store", self.swai("--help"))

    def test_init_prints_the_guide(self):
        guide = (CLI.parent/"AGENTS.md").read_text(encoding="utf-8")
        self.assertEqual(self.swai("init").replace("\r\n", "\n"), guide.replace("\r\n", "\n"))

    def test_distant_edits_do_not_overlap(self):
        self.replace_line(self.one, 2, "mine")
        self.replace_line(self.two, 50, "theirs")
        self.assertIn("0 overlap", self.swai("overlap", "--peer", str(self.two), "--check"))
        self.assertIn("1 overlap", self.swai("overlap", "--peer", str(self.two), "--by-path", "--check",
                                             code=2))
        self.assertIn("0 intersecting hunk pair", self.swai("before-write", "code.txt", "--check"))
        self.swai("before-write", "code.txt", "--by-path", "--check", code=2)

    def test_nearby_edits_overlap(self):
        self.replace_line(self.one, 2, "mine")
        self.replace_line(self.two, 3, "theirs")
        out = self.swai("overlap", "--peer", str(self.two), "--check", code=2)
        self.assertIn("yours lines 2-2; theirs lines 3-3", out)
        data = json.loads(self.swai("overlap", "--peer", str(self.two), "--json"))
        self.assertEqual((data["paths"], data["scan"]), (["code.txt"], "hunks"))
        self.assertIn("1 intersecting", self.swai("before-write", "code.txt", "--lines", "2-3"))

    def test_planned_path_is_a_note(self):
        self.replace_line(self.two, 10, "theirs")
        out = self.swai("overlap", "--peer", str(self.two), "--check", "--", "code.txt")
        self.assertIn("note: your lines are unknown", out)
        self.assertIn("1 overlap", self.swai("overlap", "--peer", str(self.two), "--", "code.txt:9-11"))

    def test_precise_preview(self):
        self.replace_line(self.two, 5, "incoming")
        self.git(self.two, "commit", "-qam", "incoming")
        self.replace_line(self.one, 5, "working")
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("Conflict 'code.txt'", out)
        before = self.git(self.one, "rev-parse", "HEAD")
        self.assertEqual(before, self.git(self.one, "rev-parse", "HEAD"))
        self.replace_line(self.one, 40, "elsewhere")
        self.git(self.one, "checkout", "--", "code.txt")
        self.replace_line(self.one, 40, "elsewhere")
        self.assertIn("0 conflicting", self.swai("overlap", "--precise", "--target", "peer", "--check"))

    def test_untracked_file_in_preview(self):
        self.write(self.two, "new.txt", "two\n")
        self.git(self.two, "add", "new.txt")
        self.git(self.two, "commit", "-qm", "new")
        self.write(self.one, "new.txt", "one\n")
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("Conflict 'new.txt'", out)

    def test_report_runs(self):
        self.replace_line(self.one, 2, "mine")
        self.swai("overlap", "--target", "main")
        self.assertIn("run", self.swai("report", "--since", "24h").lower())


if __name__ == "__main__":
    unittest.main()
