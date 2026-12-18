"""The orchestrator examples in docs/EMBEDDING.md run against real swai output."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_claims
from test_claims import CLI

EXAMPLES = Path(__file__).with_name("examples")/"embedding"


def node_runs_typescript():
    node = shutil.which("node")
    if not node:
        return False
    done = subprocess.run([node, "--version"], capture_output=True, text=True)
    major, minor = (int(x) for x in done.stdout.strip().lstrip("v").split(".")[:2])
    return (major, minor) >= (22, 18)


class Embedding(test_claims.Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, SWAI=str(CLI))
        env.start()
        self.addCleanup(env.stop)
        for key in ("P4CLIENT", "P4PORT", "P4CONFIG"):
            os.environ.pop(key, None)
        (self.two/"code.txt").write_text("theirs\n"+(self.two/"code.txt").read_text())

    def run_example(self, *argv):
        done = subprocess.run(argv, capture_output=True, text=True)
        return done.returncode, done.stdout, done.stderr

    def commands(self):
        yield "python", [sys.executable, str(EXAMPLES/"check.py")]
        if node_runs_typescript():
            yield "typescript", [shutil.which("node"), str(EXAMPLES/"check.ts")]

    def test_before_write_stops_on_a_peer_change_and_passes_elsewhere(self):
        for name, command in self.commands():
            with self.subTest(name):
                code, out, err = self.run_example(*command, "before", str(self.one), "code.txt", "1-3")
                self.assertEqual(code, 2, (out, err))
                self.assertEqual(json.loads(out)["ok"], False)
                self.assertTrue(json.loads(out)["peers"])
                code, out, err = self.run_example(*command, "before", str(self.one), "src/b.py")
                self.assertEqual(code, 0, (out, err))
                self.assertEqual(json.loads(out)["peers"], [])

    def test_ready_reports_conflicting_paths(self):
        (self.one/"code.txt").write_text("ours\n"+(self.one/"code.txt").read_text())
        self.git_commit_all(self.one, "ours")
        self.git_commit_all(self.two, "theirs")
        for name, command in self.commands():
            with self.subTest(name):
                code, out, err = self.run_example(*command, "ready", str(self.one), "other")
                self.assertEqual(code, 2, (out, err))
                self.assertEqual(json.loads(out)["conflicts"], ["code.txt"])
                code, out, err = self.run_example(*command, "ready", str(self.one), "main")
                self.assertEqual(code, 0, (out, err))

    def test_an_error_is_exit_1_not_a_pass(self):
        for name, command in self.commands():
            with self.subTest(name):
                code, out, err = self.run_example(*command, "ready", str(self.base/"missing"))
                self.assertEqual(code, 1, (out, err))
                self.assertIn("swai could not answer", err)

    def test_a_newer_schema_is_refused(self):
        fake = self.base/"fake-swai"
        fake.write_text('#!/bin/sh\necho \'{"schema": 2, "vcs": "git", "paths": []}\'\n')
        fake.chmod(0o755)
        with patch.dict(os.environ, SWAI=str(fake)):
            for name, command in self.commands():
                with self.subTest(name):
                    code, out, err = self.run_example(*command, "ready", str(self.one))
                    self.assertEqual(code, 1, (out, err))
                    self.assertIn("schema", err)

    def git_commit_all(self, where, message):
        subprocess.run(["git", "-C", str(where), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(where), "commit", "-qm", message], check=True)


if __name__ == "__main__":
    unittest.main()
