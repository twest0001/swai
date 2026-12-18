"""The in-progress replay harness on a small history with one conflict and one clean merge."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).with_name("experiments")))
import inprogress_replay as replay  # noqa: E402

HOUR = 3600
START = 1_700_000_000


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="swai-replay-test-"))
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git("init", "-qb", "main")
        for key, value in (("user.name", "t"), ("user.email", "example.invalid"), ("commit.gpgsign", "false")):
            self.git("config", key, value)

    def git(self, *args, hours=0):
        when = f"{START + hours*HOUR} +0000"
        env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when, GIT_CONFIG_NOSYSTEM="1")
        done = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def edit(self, name, line, text, hours, message):
        path = self.repo/name
        lines = path.read_text().splitlines(True)
        lines[line-1] = text+"\n"
        path.write_text("".join(lines))
        self.git("commit", "-qam", message, hours=hours)

    def branch(self, name, start, file, first_line, hours):
        self.git("switch", "-qc", name, start)
        for step in range(4):
            self.edit(file, first_line+2*step, f"{name} {step}", hours+step, f"{name} {step}")

    def test_replay(self):
        for name in ("f", "g"):
            (self.repo/name).write_text("".join(f"{name} {n}\n" for n in range(1, 41)))
        self.git("add", ".")
        self.git("commit", "-qm", "base", hours=0)
        base = self.git("rev-parse", "HEAD")
        # Conflicting merge: both sides edit f at line 2.
        self.edit("f", 2, "mainline", 1, "main f")
        left = self.git("rev-parse", "HEAD")
        self.branch("a", base, "f", 2, 2)
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "-s", "ours", "--no-edit", "a", hours=7)
        # Clean merge: both sides edit g, in different places.
        middle = self.git("rev-parse", "HEAD")
        self.edit("g", 2, "mainline", 8, "main g")
        self.branch("b", middle, "g", 30, 9)
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "-s", "ours", "--no-edit", "b", hours=14)
        self.assertNotEqual(left, base)

        wanted = []
        replay.candidates(self.repo, "main", 10, wanted, 200)
        self.assertEqual(len(wanted), 2)
        with tempfile.TemporaryDirectory() as scratch:
            replay.SWAI["scratch_repo"](Path(scratch), self.repo)
            rows = [replay.replay_one(self.repo, Path(scratch), 24, row) for row in wanted]
        by_conflict = {row["conflict"]: row for row in rows}
        clean, conflicted = by_conflict[False], by_conflict[True]
        self.assertEqual(conflicted["conflicting_paths"], ["f"])
        # The path scan warns on both merges; hunks and the preview only on the real conflict.
        for row, expected in ((conflicted, True), (clean, False)):
            states = list(row["states"].values())
            self.assertTrue(all(s["paths_all"] for s in states))
            self.assertEqual(any(s["hunks_all"] for s in states), expected, row["merge"])
        self.assertTrue(conflicted["states"][0.75]["preview"])
        self.assertFalse(any(s["preview"] for s in clean["states"].values()))
        for row in rows:  # the final parents are the consistency check
            self.assertEqual(bool(row["final"]["preview"]), row["conflict"])
        table = replay.summarize(rows)
        self.assertIn("2 merges: 1 conflicted, 1 clean.", table)
        self.assertIn("| path scan, whole branch | any in-progress | 1 of 1 | 1 of 1 |", table)
        self.assertIn("| hunk overlap, whole branch | any in-progress | 1 of 1 | 0 of 1 |", table)

    def test_states_never_include_the_final_commit(self):
        chain = [f"c{n}" for n in range(1, 9)]
        picks = replay.states(chain)
        self.assertEqual(sorted(picks), [0.25, 0.5, 0.75])
        self.assertNotIn("c8", picks.values())
        self.assertEqual(picks[0.5], "c4")


if __name__ == "__main__":
    unittest.main()
