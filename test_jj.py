"""Jujutsu (jj) support. Tests that run jj skip when it is not installed; the rest need only Git.

To run them without installing jj system-wide, put a jj binary on PATH or in $SWAI_TEST_JJ_DIR.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("swai").resolve()
swai = runpy.run_path(str(CLI))
AGENT = runpy.run_path(str(CLI.with_name("swai-agent")))
SEARCH = os.pathsep.join(filter(None, [os.environ.get("SWAI_TEST_JJ_DIR"), os.environ.get("PATH")]))
JJ = shutil.which("jj", path=SEARCH)
NEEDS_JJ = unittest.skipUnless(JJ, "jj is not installed")
LINES = "".join(f"line {n}\n" for n in range(1, 61))


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-jj-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        (self.base/"home").mkdir()
        (self.base/"jj.toml").write_text('[user]\nname = "swai"\nemail = "example.invalid"\n')
        self.env = dict(os.environ, HOME=str(self.base/"home"), USERPROFILE=str(self.base/"home"),
                        PATH=SEARCH, JJ_CONFIG=str(self.base/"jj.toml"), GIT_CONFIG_NOSYSTEM="1")
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "SWAI_VCS"):
            self.env.pop(name, None)

    def run_in(self, cwd, *args, code=0, env=None):
        done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env or self.env)
        if done.returncode != code:
            raise AssertionError((args, done.returncode, done.stdout, done.stderr))
        return done

    def swai(self, cwd, *args, code=0, env=None):
        return self.run_in(cwd, sys.executable, str(CLI), *args, code=code, env=env)

    flags = ()   # extra options for every overlap and before-write call

    def overlap(self, cwd, *args, code=0):
        done = self.swai(cwd, "overlap", "--json", *self.flags, *args, code=code)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def before(self, cwd, path, *args, code=0):
        done = self.swai(cwd, "before-write", "--json", *self.flags, *args, "--", path, code=code)
        return json.loads(done.stdout.strip().splitlines()[-1])


@NEEDS_JJ
class JjTests(Base):
    colocate = True

    @property
    def flags(self):
        # Git is the default in a colocated workspace, so ask for Jujutsu there.
        return ("--vcs", "jj") if self.colocate else ()

    def jj(self, cwd, *args):
        return self.run_in(cwd, "jj", *args).stdout

    def setUp(self):
        super().setUp()
        self.one, self.two = self.base/"one", self.base/"two"
        self.jj(self.base, "git", "init", "--colocate" if self.colocate else "--no-colocate", "one")
        (self.one/"code.txt").write_text(LINES)
        self.jj(self.one, "commit", "-m", "base")
        self.jj(self.one, "bookmark", "create", "main", "-r", "@-")
        self.jj(self.one, "workspace", "add", "-r", "main", str(self.two))

    def edit(self, folder, line, text, path="code.txt"):
        rows = (folder/path).read_text().splitlines(keepends=True)
        rows[line-1] = text+"\n"
        (folder/path).write_text("".join(rows))

    def test_workspaces_are_listed_like_worktrees(self):
        for cwd in (self.one, self.two):
            done = self.swai(cwd, "worktrees", "--json")
            rows = json.loads(done.stdout)["worktrees"]
            self.assertEqual([r["name"] for r in rows], ["default", "two"])
            self.assertEqual([Path(r["path"]) for r in rows], [self.one, self.two])
            self.assertEqual([r["current"] for r in rows], [cwd == self.one, cwd == self.two])
            self.assertEqual({r["vcs"] for r in rows}, {"jj+git"})
            self.assertTrue(all(len(r["head"]) == 40 and r["change"] for r in rows))
        text = self.swai(self.one, "worktrees").stdout
        self.assertIn("workspace 'two'", text)
        self.assertEqual(len(text.splitlines()), 2)

    def test_overlap_between_workspaces(self):
        self.edit(self.one, 10, "mine")
        self.edit(self.two, 20, "theirs")
        report = self.overlap(self.two, "--peer", "--check")
        self.assertEqual((report["vcs"], report["paths"]), ("jj", []))
        self.edit(self.two, 10, "theirs")
        report = self.overlap(self.two, "--peer", "--check", code=2)
        self.assertEqual(report["paths"], ["code.txt"])
        self.assertEqual(self.overlap(self.one, "--peer", "--check", code=2)["paths"], ["code.txt"])
        # By name or by path, and a planned file that nobody else touched stays clean.
        self.assertEqual(self.overlap(self.one, "--peer", "two", "--check", code=2)["paths"], ["code.txt"])
        self.assertEqual(self.overlap(self.one, "--peer", str(self.two), "--check", code=2)["paths"], ["code.txt"])
        self.assertEqual(self.overlap(self.one, "--peer", "--check", "--", "other.txt", code=2)["paths"],
                         ["code.txt"])
        self.swai(self.one, "overlap", "--peer", "nonexistent", code=1)

    def test_binary_files_conflict_whatever_the_lines(self):
        for folder, byte in ((self.one, b"\1"), (self.two, b"\2")):
            (folder/"asset.bin").write_bytes(b"\0"+byte*20)
        report = self.overlap(self.two, "--peer", "--check", code=2)
        self.assertEqual((report["paths"], report["binary"]), (["asset.bin"], ["asset.bin"]))
        self.assertEqual((report["locks"], report["lfs"]), ([], None))   # same keys as a Git run
        found = self.before(self.two, "asset.bin", "--check", code=2)
        self.assertTrue(found["binary"])
        self.assertEqual(found["peers"][0]["intersections"], 1)

    def test_since_fork_has_no_time_limit(self):
        # A change in workspace two, committed five days ago, on a line that this workspace also edits.
        self.edit(self.two, 10, "theirs")
        old = dict(self.env, JJ_TIMESTAMP=(datetime.now(timezone.utc)-timedelta(days=5)).isoformat())
        self.run_in(self.two, "jj", "commit", "-m", "old change", env=old)
        self.edit(self.one, 10, "mine")
        recent = self.overlap(self.one, "--check")
        self.assertEqual(recent["paths"], [])   # outside the default 24 hours
        for flags in (["--since", "24h"], ["--hours", "24"]):
            self.assertEqual(self.overlap(self.one, *flags, "--check")["paths"], [], flags)
        for flags in (["--since", "fork"], ["--since", "200h"]):
            self.assertEqual(self.overlap(self.one, *flags, "--check", code=2)["paths"], ["code.txt"], flags)
        self.swai(self.one, "overlap", "--since", "soon", *self.flags, code=1)
        self.swai(self.one, "overlap", "--since", "fork", "--hours", "5", *self.flags, code=1)

    def test_planned_lines_and_before_write(self):
        self.edit(self.two, 10, "theirs")
        near = self.before(self.one, "code.txt", "--lines", "10-10", "--check", code=2)
        self.assertEqual(near["vcs"], "jj")
        self.assertEqual([(p["peer"], p["intersections"]) for p in near["peers"]], [("two", 1)])
        far = self.before(self.one, "code.txt", "--lines", "40-41", "--check")
        self.assertEqual([p["intersections"] for p in far["peers"]], [0])
        unknown = self.before(self.one, "code.txt", "--check")
        self.assertEqual(unknown["peers"][0]["theirs"], "lines 10-10")
        self.assertEqual(self.before(self.one, "other.txt")["peers"], [])
        self.assertEqual(self.before(self.one, "code.txt", "--by-path", "--check", code=2)["peers"][0]["peer"], "two")

    def test_precise_preview_against_the_target(self):
        self.edit(self.one, 10, "trunk")
        self.jj(self.one, "commit", "-m", "trunk moves")
        self.jj(self.one, "bookmark", "set", "main", "-r", "@-")
        self.edit(self.two, 12, "far away")
        report = self.overlap(self.two, "--precise", "--target", "main", "--check")
        self.assertEqual((report["paths"], report["precise"], report["vcs"]), ([], True, "jj"))
        self.edit(self.two, 10, "branch")
        report = self.overlap(self.two, "--precise", "--target", "main", "--check", code=2)
        self.assertEqual(report["paths"], ["code.txt"])
        self.assertEqual(report["ranges"]["code.txt"], [[10, 14]])
        # The preview reads the change. It leaves the workspace files alone.
        self.assertEqual((self.two/"code.txt").read_text().splitlines()[9], "branch")
        # A named change works as well as the working copy.
        self.jj(self.two, "commit", "-m", "branch work")
        self.assertEqual(self.overlap(self.one, "--precise", "--target", "main", "--head", "main")["paths"], [])
        report = self.overlap(self.one, "--precise", "--target", "main",
                              "--head", 'description(substring:"branch work")', "--check", code=2)
        self.assertEqual(report["paths"], ["code.txt"])

    def test_target_and_recent_changes_without_peers(self):
        self.edit(self.one, 10, "trunk")
        self.jj(self.one, "commit", "-m", "trunk moves")
        self.edit(self.two, 10, "branch")
        report = self.overlap(self.two, "--check", code=2)
        self.assertEqual(report["paths"], ["code.txt"])

    def test_log_row_names_the_workspace(self):
        log = self.base/"log.jsonl"
        (self.base/"home/.config/swai").mkdir(parents=True)
        (self.base/"home/.config/swai/site.json").write_text(json.dumps({"log": str(log)}))
        self.edit(self.one, 10, "mine")
        self.overlap(self.one, "--peer")
        row = json.loads(log.read_text().splitlines()[-1])
        self.assertEqual((row["branch"], row["complete"]), ("jj:default", True))

    def test_conflicted_change_is_refused(self):
        self.edit(self.one, 10, "trunk")
        self.jj(self.one, "commit", "-m", "trunk moves")
        self.jj(self.one, "bookmark", "set", "main", "-r", "@-")
        self.edit(self.two, 10, "branch")
        self.jj(self.two, "rebase", "-r", "@", "-d", "main")
        done = self.swai(self.two, "overlap", "--peer", *self.flags, code=1)
        self.assertIn("unresolved conflicts", done.stderr)

    def test_missing_jj_is_reported_cleanly(self):
        env = dict(self.env, PATH=os.path.dirname(shutil.which("git")))
        self.assertIsNone(shutil.which("jj", path=env["PATH"]))
        # Git still reads a colocated main workspace without jj. Secondary workspaces need it.
        if self.colocate:
            done = self.swai(self.one, "overlap", "--json", env=env)
            self.assertEqual(json.loads(done.stdout)["vcs"], "git")
            done = self.swai(self.one, "worktrees", env=env)
            self.assertIn("jj is not installed", done.stderr)
            self.assertIn("git", done.stdout)
        done = self.swai(self.two, "overlap", "--peer", *self.flags, env=env, code=1)
        self.assertIn("jj", done.stderr)
        self.assertIn("not installed", done.stderr)


@NEEDS_JJ
class ColocatedTests(Base):
    """In a colocated repository Git is the default. A workspace that Git cannot read is the exception."""

    def setUp(self):
        super().setUp()
        self.one, self.two, self.three = (self.base/name for name in ("one", "two", "three"))
        self.run_in(self.base, "jj", "git", "init", "--colocate", "one")
        (self.one/"code.txt").write_text(LINES)
        self.run_in(self.one, "jj", "commit", "-m", "base")
        self.run_in(self.one, "jj", "bookmark", "create", "main", "-r", "@-")
        self.run_in(self.one, "jj", "workspace", "add", "-r", "main", str(self.two))
        # jj puts a workspace made without -r on its root commit, where Git has no HEAD.
        self.run_in(self.one, "jj", "workspace", "add", str(self.three))

    def test_git_is_the_default_in_a_colocated_workspace(self):
        (self.one/"code.txt").write_text(LINES.replace("line 5\n", "mine\n"))
        for cwd in (self.one, self.two):
            self.assertEqual(self.overlap(cwd, "--target", "main")["vcs"], "git")   # Git is the default
        # Git lists the jj workspace that has no commit among its worktrees. It skips that one.
        done = self.swai(self.one, "overlap", "--peer", "--json")
        self.assertIn("Jujutsu workspace", done.stderr)
        self.assertEqual(json.loads(done.stdout)["vcs"], "git")
        self.swai(self.one, "overlap", "--peer", str(self.three), code=1)
        # Asking for Jujutsu reads the same checkout through jj, and sees every workspace.
        self.assertEqual(self.overlap(self.one, "--vcs", "jj", "--peer")["vcs"], "jj")
        env = dict(self.env, SWAI_VCS="jj")
        self.assertEqual(json.loads(self.swai(self.one, "overlap", "--json", env=env).stdout)["vcs"], "jj")

    def test_a_workspace_without_a_git_commit_reads_as_jujutsu(self):
        self.assertEqual(self.overlap(self.three, "--peer")["vcs"], "jj")
        self.assertEqual(self.before(self.three, "code.txt")["vcs"], "jj")
        self.swai(self.three, "overlap", "--vcs", "git", code=1)
        rows = json.loads(self.swai(self.one, "worktrees", "--json").stdout)["worktrees"]
        self.assertEqual(sorted(r["name"] for r in rows), ["default", "three", "two"])
        self.assertEqual({r["vcs"] for r in rows}, {"jj+git"})

    def test_unrelated_workspaces_compare_whole_files(self):
        # Changes that share no Git commit still merge through jj's virtual root.
        (self.three/"code.txt").write_text("other\n")
        report = self.overlap(self.three, "--peer", str(self.one), "--check", code=2)
        self.assertEqual(report["paths"], ["code.txt"])
        report = self.overlap(self.three, "--precise", "--target", "main", "--check", code=2)
        self.assertEqual(report["paths"], ["code.txt"])


@NEEDS_JJ
class PlainJjTests(JjTests):
    """The same checks where the primary workspace has no .git beside .jj."""
    colocate = False

    def test_workspaces_are_listed_like_worktrees(self):
        for cwd in (self.one, self.two):
            rows = json.loads(self.swai(cwd, "worktrees", "--json").stdout)["worktrees"]
            self.assertEqual({r["vcs"] for r in rows}, {"jj"})

    def test_missing_jj_is_reported_cleanly(self):
        super().test_missing_jj_is_reported_cleanly()
        env = dict(self.env, PATH=os.path.dirname(shutil.which("git")))
        self.swai(self.one, "worktrees", env=env, code=1)
        self.swai(self.one, "status", code=1)    # Git-only commands say so


class NoJjNeededTests(Base):
    """Git behaves as before and jj-shaped folders fail with a clear message, with or without jj."""

    def setUp(self):
        super().setUp()
        self.one = self.base/"one"
        self.run_in(self.base, "git", "init", "-qb", "main", "one")
        for key, value in (("user.name", "swai"), ("user.email", "example.invalid")):
            self.run_in(self.one, "git", "config", key, value)
        (self.one/"code.txt").write_text(LINES)
        self.run_in(self.one, "git", "add", ".")
        self.run_in(self.one, "git", "commit", "-qm", "base")
        self.env["PATH"] = os.path.dirname(shutil.which("git"))

    def test_git_checkout_never_looks_for_jj(self):
        text = self.swai(self.one, "worktrees").stdout
        self.assertEqual(len(text.splitlines()), 1)
        self.assertIn("git", text)
        report = self.overlap(self.one, "--peer")
        self.assertEqual(report["vcs"], "git")

    def test_a_colocated_shape_without_jj_lists_git_and_says_so(self):
        (self.one/".jj").mkdir()
        done = self.swai(self.one, "worktrees")
        self.assertIn("jj is not installed", done.stderr)
        self.assertEqual(len(done.stdout.splitlines()), 1)
        self.assertEqual(json.loads(self.swai(self.one, "overlap", "--json").stdout)["vcs"], "git")

    def test_a_jj_only_folder_needs_jj(self):
        folder = self.base/"plain"
        (folder/".jj/repo/store").mkdir(parents=True)
        (folder/".jj/repo/store/git_target").write_text("git")
        done = self.swai(folder, "overlap", "--peer", code=1)
        self.assertIn("not installed", done.stderr)
        done = self.swai(folder, "status", code=1)
        self.assertIn("Jujutsu", done.stderr)
        self.swai(folder, "overlap", "--vcs", "bogus", code=1)
        self.swai(self.one, "overlap", "--vcs", "jj", code=1)

    def test_agent_hook_finds_a_jj_only_checkout(self):
        folder = self.base/"plain"
        (folder/"src").mkdir(parents=True)
        (folder/".jj").mkdir()
        found = AGENT["locate"](folder/"src/new.py")
        self.assertEqual(found, (folder, "src/new.py"))
        self.assertIsNone(AGENT["locate"](folder/".jj/repo/x"))
        # A jj workspace inside an unrelated Git checkout is still its own checkout.
        inner = self.one/"nested"
        (inner/".jj").mkdir(parents=True)
        self.assertEqual(AGENT["locate"](inner/"a.txt"), (inner, "a.txt"))
        self.assertEqual(AGENT["locate"](self.one/"code.txt"), (self.one, "code.txt"))

    def test_the_v0_tag_does_not_draft_a_release(self):
        text = (CLI.parent/".github/workflows/release.yml").read_text()
        self.assertNotIn("'v*'", text)


if __name__ == "__main__":
    unittest.main()
