"""overlap --since: a number of hours or "fork" (everything on the target since it left this branch)."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

CLI = Path(__file__).with_name("swai").resolve()
swai = runpy.run_path(str(CLI))


def run(*args, code=0, **kw):
    result = subprocess.run(args, capture_output=True, text=True, **kw)
    if result.returncode != code:
        raise AssertionError((result.returncode, result.stdout, result.stderr))
    return result.stdout


class Since(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-since-")).resolve()
        self.addCleanup(shutil.rmtree, self.base)
        (self.base/"home").mkdir()
        env = patch.dict(os.environ, HOME=str(self.base/"home"))
        env.start()
        self.addCleanup(env.stop)
        self.repo = self.base/"repo"
        self.git("init", "-qb", "main", self.repo, where=None)
        for key, value in (("user.email", "example.invalid"), ("user.name", "swai"),
                           ("core.hooksPath", "/dev/null")):
            self.git("config", key, value)
        for name in ("old.txt", "new.txt", "quiet.txt"):
            (self.repo/name).write_text("".join(f"line {n:02}\n" for n in range(1, 21)))
        self.git("add", ".")
        self.commit("base", age=10*24)
        self.git("switch", "-qc", "work")
        self.git("switch", "-q", "main")
        self.edit("old.txt", "main change\n", "old change on main", age=3*24)
        self.edit("new.txt", "main change\n", "new change on main", age=1)
        self.git("switch", "-q", "work")
        for name in ("old.txt", "new.txt"):   # our uncommitted edits, on the same lines
            (self.repo/name).write_text("ours\n"+(self.repo/name).read_text())

    def git(self, *args, where=True, **kw):
        cmd = ["git", "-C", self.repo, *args] if where else ["git", *args]
        return run(*cmd, **kw)

    def commit(self, message, age):
        when = f"{int(time.time()) - age*3600} +0000"
        with patch.dict(os.environ, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when):
            self.git("commit", "-qm", message)

    def edit(self, name, text, message, age):
        (self.repo/name).write_text(text+(self.repo/name).read_text())
        self.git("add", name)
        self.commit(message, age)

    def overlap(self, *args, code=0, by_path=True):
        out = run(CLI, "-C", self.repo, "overlap", "--target", "main", *(["--by-path"] if by_path else []),
                  "--json", *args, code=code)
        return json.loads(out.strip().splitlines()[-1])

    def test_default_is_24_hours(self):
        report = self.overlap("--check", code=2)
        self.assertEqual(report["paths"], ["new.txt"])

    def test_output_names_the_window(self):
        for flags, word, field in ((["--since", "fork"], "window: since fork", "fork"), ([], "window: last 24h", "24h"),
                                   (["--hours", "36"], "window: last 36h", "36h")):
            out = run(CLI, "-C", self.repo, "overlap", "--target", "main", "--by-path", *flags)
            self.assertIn(word, out)
            self.assertEqual(self.overlap(*flags)["window"], field)

    def test_fork_has_no_time_limit(self):
        report = self.overlap("--since", "fork", "--check", code=2)
        self.assertEqual(report["paths"], ["new.txt", "old.txt"])

    def test_hours_and_since_hours_agree(self):
        for flags in (["--since", "24h"], ["--hours", "24"]):
            self.assertEqual(self.overlap(*flags, "--check", code=2)["paths"], ["new.txt"], flags)
        for flags in (["--since", "100h"], ["--hours", "100"], ["--since", "FORK"]):
            self.assertEqual(self.overlap(*flags, "--check", code=2)["paths"], ["new.txt", "old.txt"], flags)

    def test_the_window_is_inclusive_of_whole_hours(self):
        self.assertEqual(self.overlap("--since", "2h", "--check", code=2)["paths"], ["new.txt"])
        self.assertEqual(self.overlap("--since", "71h", "--check", code=2)["paths"], ["new.txt"])
        self.assertEqual(self.overlap("--since", "73h", "--check", code=2)["paths"], ["new.txt", "old.txt"])

    def test_without_target_it_finds_other_branches_too(self):
        out = run(CLI, "-C", self.repo, "overlap", "--since", "fork", "--by-path", "--json", "--check", code=2)
        self.assertEqual(json.loads(out.strip().splitlines()[-1])["paths"], ["new.txt", "old.txt"])

    def test_precise_hunks_use_the_same_window(self):
        # Line by line: we and main both put a new first line on each file.
        self.assertEqual(self.overlap("--check", code=2, by_path=False)["paths"], ["new.txt"])
        self.assertEqual(self.overlap("--since", "fork", "--check", code=2, by_path=False)["paths"],
                         ["new.txt", "old.txt"])

    def test_bad_values_are_errors(self):
        for flags in (["--since", "0h"], ["--since", "soon"], ["--since", "24"], ["--since", "-1h"],
                      ["--since", "24h", "--hours", "24"], ["--hours", "0"]):
            run(CLI, "-C", self.repo, "overlap", "--target", "main", *flags, code=1)

    def test_site_json_sets_the_default_and_a_flag_wins(self):
        site = self.base/"home/.config/swai/site.json"
        site.parent.mkdir(parents=True)
        site.write_text('{"since": "fork"}')
        self.assertEqual(self.overlap("--check", code=2)["paths"], ["new.txt", "old.txt"])
        self.assertEqual(self.overlap("--since", "24h", "--check", code=2)["paths"], ["new.txt"])
        site.write_text('{"since": "soon"}')
        run(CLI, "-C", self.repo, "overlap", "--target", "main", code=1)

    def test_the_jj_query_drops_its_date_filter_for_fork(self):
        seen = []

        class Jj:
            root = self.repo

        def fake(root, *args, **kw):
            seen.append(args[-1])
            return ""
        scope = swai["jj_sources"].__globals__
        for since, dated in (("24h", True), ("fork", False)):
            args = type("A", (), dict(target=None, peer=[], since=since, hours=None))()
            swai["resolve_since"](args)
            with patch.dict(scope, jj_text=fake, jj_peers=lambda jj, peers: []):
                swai["jj_sources"](Jj, args)
            self.assertEqual("committer_date" in seen[-1], dated, seen[-1])
        self.assertIn("24 hours ago", seen[0])
        self.assertTrue(seen[1].startswith("--revisions=heads(mutable() ~ ::@"), seen[1])


if __name__ == "__main__":
    unittest.main()
