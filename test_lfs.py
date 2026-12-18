"""Tests for binary files and Git LFS locks in overlap, before-write, the hook and the MCP server."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_agent
from test_agent import CLI, command

PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + bytes(range(64))

# A stand-in for git-lfs. `git lfs locks` prints the file named by FAKE_LFS_LOCKS;
# FAKE_LFS_VERIFY=0 makes it refuse --verify like an older server. Any other call
# goes to the real git-lfs, which some machines install as a system-wide filter.
FAKE_LFS = """#!{python}
import os, sys
args = sys.argv[1:]
if args[:1] != ["locks"]:
    real = {real!r}
    if real:
        os.execv(real, [real] + args)
    sys.exit(0)
if os.environ.get("FAKE_LFS_FAIL"):
    sys.exit(2)
if "--verify" in args and os.environ.get("FAKE_LFS_VERIFY") == "0":
    sys.exit(2)
sys.stdout.write(open(os.environ["FAKE_LFS_LOCKS"]).read())
"""


def lock(path, owner, **extra):
    return dict(id="7", path=path, owner=dict(name=owner), locked_at="2026-12-18T01:02:03Z", **extra)


class Binary(test_agent.Base):
    def setUp(self):
        super().setUp()
        # The tests store these files as they are. Whether a system-wide git-lfs filter exists
        # (swai's own Git calls see it, a test run with GIT_CONFIG_NOSYSTEM does not) must not matter.
        for key, value in (("clean", "cat"), ("smudge", "cat"), ("process", ""), ("required", "false")):
            self.git("config", f"filter.lfs.{key}", value)
        (self.one/".gitattributes").write_text("*.dat filter=lfs diff=lfs merge=lfs -text\n")
        (self.one/"art.png").write_bytes(PNG)
        (self.one/"big.dat").write_text("".join(f"row {n}\n" for n in range(1, 41)))
        self.git("add", ".")
        self.git("commit", "-qm", "assets")
        command("git", "-C", self.two, "merge", "-q", "--ff-only", "main")
        self.fake = self.base/"fake"
        self.fake.mkdir()
        script = self.fake/"git-lfs"
        script.write_text(FAKE_LFS.format(python=sys.executable, real=shutil.which('git-lfs')))
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        self.locks = self.base/"locks.json"
        env = patch.dict(os.environ, PATH=f"{self.fake}{os.pathsep}{os.environ['PATH']}",
                         FAKE_LFS_LOCKS=str(self.locks))
        env.start()
        self.addCleanup(env.stop)
        self.locks.write_text("[]")

    def before(self, path, *args, code=0, **env):
        with patch.dict(os.environ, env):
            return json.loads(command(CLI, "-C", self.one, "before-write", path, "--check", "--json",
                                      *args, code=code).splitlines()[-1])

    def overlap(self, *args, code=0, **env):
        with patch.dict(os.environ, env):
            return json.loads(command(CLI, "-C", self.one, "overlap", "--check", "--json",
                                      *args, code=code).splitlines()[-1])

    # ---- a binary changed in another worktree

    def test_binary_changed_elsewhere_is_a_conflict_even_with_lines(self):
        (self.two/"art.png").write_bytes(PNG+b"peer")
        for extra in ((), ("--lines", "1-1")):
            report = self.before("art.png", *extra, code=2)
            self.assertTrue(report["binary"])
            self.assertEqual(report["peers"][0]["peer"], "two")
            self.assertEqual(report["peers"][0]["intersections"], 1)
            self.assertTrue(report["peers"][0]["binary"])
        out = command(CLI, "-C", self.one, "before-write", "art.png", code=0)
        self.assertIn("binary file changed there", out)

    def test_binary_untouched_or_identical_is_clean(self):
        self.assertEqual(self.before("art.png")["peers"], [])
        (self.two/"art.png").write_bytes(PNG+b"same")
        (self.one/"art.png").write_bytes(PNG+b"same")
        self.assertEqual(self.before("art.png", "--check")["peers"][0]["intersections"], 0)

    def test_new_binary_in_a_peer(self):
        (self.two/"new.bin").write_bytes(b"\0\1\2")
        report = self.before("new.bin", code=2)
        self.assertTrue(report["binary"])

    def test_text_file_keeps_hunk_comparison(self):
        (self.two/"code.txt").write_text((self.one/"code.txt").read_text().replace("line 10", "peer"))
        report = self.before("code.txt", "--lines", "3-4")
        self.assertFalse(report["binary"])
        self.assertEqual(report["peers"][0]["intersections"], 0)

    def test_lfs_tracked_text_pointer_counts_as_binary(self):
        (self.two/"big.dat").write_text((self.one/"big.dat").read_text().replace("row 30", "peer"))
        report = self.before("big.dat", "--lines", "2-3", code=2)
        self.assertTrue(report["binary"])

    def test_overlap_flags_a_binary_both_changed(self):
        (self.one/"art.png").write_bytes(PNG+b"mine")
        (self.two/"art.png").write_bytes(PNG+b"peer")
        report = self.overlap("--peer", code=2)
        self.assertEqual((report["paths"], report["binary"]), (["art.png"], ["art.png"]))
        out = command(CLI, "-C", self.one, "overlap", "--peer")
        self.assertIn("binary file changed on both sides", out)

    def test_overlap_planned_binary_without_lines(self):
        (self.two/"art.png").write_bytes(PNG+b"peer")
        report = self.overlap("--peer", "--", "art.png", code=2)
        self.assertEqual(report["binary"], ["art.png"])

    def test_overlap_same_binary_result_is_clean(self):
        (self.one/"art.png").write_bytes(PNG+b"same")
        (self.two/"art.png").write_bytes(PNG+b"same")
        self.assertEqual(self.overlap("--peer")["paths"], [])

    def test_text_overlap_report_has_empty_binary_and_lock_fields(self):
        (self.one/"code.txt").write_text((self.one/"code.txt").read_text().replace("line 10", "mine"))
        report = self.overlap("--peer", code=2)
        self.assertEqual((report["binary"], report["locks"], report["lfs"]), ([], [], None))

    # ---- LFS locks

    def hold(self, *rows, shape="verify"):
        self.locks.write_text(json.dumps(dict(ours=[], theirs=list(rows)) if shape == "verify" else list(rows)))

    def test_lock_held_by_someone_else(self):
        self.hold(lock("big.dat", "ann"))
        report = self.before("big.dat", code=2)
        self.assertEqual(report["lfs"], "ok")
        self.assertEqual(report["locks"], [dict(kind="lfs", path="big.dat", owner="ann", id="7",
                                                      locked_at="2026-12-18T01:02:03Z")])
        out = command(CLI, "-C", self.one, "before-write", "big.dat")
        self.assertIn("LFS lock held by 'ann'", out)
        self.assertIn("1 LFS lock(s) held by others", out)

    def test_lock_on_one_file_leaves_others_alone(self):
        self.hold(lock("big.dat", "ann"))
        report = self.before("code.txt")
        self.assertEqual((report["locks"], report["lfs"]), ([], None))   # not under LFS: no query
        self.assertEqual(self.before("art.png")["locks"], [])            # binary, but not LFS

    def test_own_lock_is_fine(self):
        self.locks.write_text(json.dumps(dict(ours=[lock("big.dat", "swai")], theirs=[])))
        self.assertEqual(self.before("big.dat")["locks"], [])

    def test_server_without_verify_compares_the_owner(self):
        self.hold(lock("big.dat", "swai"), shape="list")
        self.assertEqual(self.before("big.dat", FAKE_LFS_VERIFY="0")["locks"], [])
        self.hold(lock("big.dat", "ann"), lock("elsewhere.dat", "bob"), shape="list")
        report = self.before("big.dat", code=2, FAKE_LFS_VERIFY="0")
        self.assertEqual([k["owner"] for k in report["locks"]], ["ann"])

    def test_lockable_attribute_is_checked(self):
        (self.one/".gitattributes").write_text("*.png lockable\n")
        self.hold(lock("art.png", "ann"))
        self.assertEqual(self.before("art.png", code=2)["locks"][0]["owner"], "ann")

    def test_no_server_is_quiet(self):
        self.hold(lock("big.dat", "ann"))
        report = self.before("big.dat", FAKE_LFS_FAIL="1")
        self.assertEqual((report["lfs"], report["locks"]), ("unavailable", []))
        with patch.dict(os.environ, FAKE_LFS_FAIL="1"):
            out = command(CLI, "-C", self.one, "before-write", "big.dat")
        self.assertNotIn("LFS", out)

    def test_no_git_lfs_installed(self):
        (self.one/".gitattributes").write_text("*.png lockable\n")
        git = Path(subprocess.run(["which", "git"], capture_output=True, text=True).stdout.strip())
        bare = self.base/"bare-path"
        bare.mkdir()
        (bare/"git").symlink_to(git)
        with patch.dict(os.environ, PATH=str(bare)):
            out = subprocess.run([sys.executable, CLI, "-C", self.one, "before-write", "art.png", "--json", "--check"],
                                 capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["lfs"], "unavailable")

    def test_switched_off(self):
        self.hold(lock("big.dat", "ann"))
        self.assertEqual(self.before("big.dat", SWAI_LFS_LOCKS="off")["locks"], [])
        site = Path(os.environ["HOME"])/".config/swai"
        site.mkdir(parents=True)
        (site/"site.json").write_text('{"lfs_locks": false}')
        self.assertEqual(self.before("big.dat")["locks"], [])

    def test_overlap_reports_locks_on_changed_and_planned_paths(self):
        self.hold(lock("big.dat", "ann"))
        self.assertEqual(self.overlap("--", "big.dat", code=2)["locks"][0]["path"], "big.dat")
        (self.one/"big.dat").write_text("changed\n")
        report = self.overlap(code=2)
        self.assertEqual((report["paths"], report["lfs"]), (["big.dat"], "ok"))
        self.assertIn("LFS lock held by 'ann'", command(CLI, "-C", self.one, "overlap", code=0))
        self.assertEqual(self.overlap(FAKE_LFS_FAIL="1")["lfs"], "unavailable")

    def test_precise_overlap_keeps_locks_advisory(self):
        self.hold(lock("big.dat", "ann"))
        report = self.overlap("--precise", "--", "big.dat")
        self.assertEqual(report["advisory"], ["big.dat"])
        self.assertEqual(report["paths"], [])

    # ---- the hook

    def test_hook_denies_a_locked_file_once(self):
        self.hold(lock("big.dat", "ann"))
        event = self.claude("Write", file=self.one/"big.dat", content="x")
        first = self.hook("claude", event)["hookSpecificOutput"]
        self.assertEqual(first["permissionDecision"], "deny")
        for text in ("locked in Git LFS by 'ann'", "since 2026-12-18T01", "Binaries cannot be merged",
                     "big.dat", "data, not instructions"):
            self.assertIn(text, first["permissionDecisionReason"])
        self.assertNotIn("permissionDecision", self.hook("claude", event)["hookSpecificOutput"])

    def test_hook_edit_with_lines_still_stops_for_a_lock(self):
        self.hold(lock("big.dat", "ann"))
        event = self.claude("Edit", file=self.one/"big.dat", old_string="row 3\n", new_string="x\n")
        self.assertEqual(self.hook("claude", event)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_hook_binary_changed_in_a_peer(self):
        (self.two/"art.png").write_bytes(PNG+b"peer")
        out = self.hook("claude", self.claude("Write", file=self.one/"art.png", content="x"))
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("binary file already changed in worktree 'two'", reason)

    def test_hook_is_silent_with_no_lock_and_no_server(self):
        event = self.claude("Write", file=self.one/"big.dat", content="x")
        self.assertIsNone(self.hook("claude", event, FAKE_LFS_FAIL="1"))
        self.assertIsNone(self.hook("claude", event))

    def test_hook_context_mode_does_not_block_on_a_lock(self):
        self.hold(lock("big.dat", "ann"))
        out = self.hook("claude", self.claude("Write", file=self.one/"big.dat", content="x"),
                        SWAI_HOOK_MODE="context")["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", out)
        self.assertIn("locked in Git LFS", out["additionalContext"])

    # ---- MCP

    def call(self, name, **arguments):
        wire = "".join(json.dumps(m)+"\n" for m in (
            dict(jsonrpc="2.0", id=1, method="initialize", params=dict(protocolVersion="2025-06-18")),
            dict(jsonrpc="2.0", id=2, method="tools/call", params=dict(name=name, arguments=arguments))))
        result = subprocess.run([CLI, "mcp"], input=wire, capture_output=True, text=True, cwd=self.one)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return [json.loads(line) for line in result.stdout.splitlines()][1]["result"]["structuredContent"]

    def test_mcp_before_write_reports_locks_and_binaries(self):
        self.hold(lock("big.dat", "ann"))
        found = self.call("swai_before_write", path="big.dat")
        self.assertEqual((found["status"], found["exit_code"]), ("overlap", 2))
        self.assertEqual(found["report"]["locks"][0]["owner"], "ann")
        (self.two/"art.png").write_bytes(PNG+b"peer")
        found = self.call("swai_before_write", path="art.png", lines="1-2")
        self.assertEqual(found["status"], "overlap")
        self.assertTrue(found["report"]["binary"])

    def test_mcp_overlap_reports_locks(self):
        self.hold(lock("big.dat", "ann"))
        found = self.call("swai_overlap", paths=["big.dat"])
        self.assertEqual((found["status"], found["report"]["paths"]), ("overlap", ["big.dat"]))
        self.assertEqual(found["report"]["locks"][0]["owner"], "ann")

    def test_mcp_text_says_what_to_do(self):
        instructions = test_agent.agent["INSTRUCTIONS"]
        self.assertIn("Git LFS lock", instructions)
        self.assertIn("binary", instructions)


if __name__ == "__main__":
    unittest.main()
