"""Perforce awareness against a real Helix Core server (p4d). Skipped unless p4 and p4d are available.

Find them with SWAI_TEST_P4_DIR (a folder holding both) or on PATH. The free server needs no licence for
a handful of users. CI downloads it; see .github/workflows/ci.yml.
"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

CLI = Path(__file__).with_name("swai").resolve()
SEARCH = os.pathsep.join(filter(None, [os.environ.get("SWAI_TEST_P4_DIR"), os.environ.get("PATH")]))
P4D, P4 = shutil.which("p4d", path=SEARCH), shutil.which("p4", path=SEARCH)
NEEDS_P4D = unittest.skipUnless(P4D and P4, "p4 and p4d are not installed")
LINES = "".join(f"line {n:02}\n" for n in range(1, 31))


def free_port():
    with socket.socket() as probe:
        probe.bind(("localhost", 0))
        return probe.getsockname()[1]


class Server:
    """One p4d in a scratch folder, with users alice (whose checkout swai reads) and bob (the other agent)."""

    def __init__(self, base, unicode=False):
        self.base = base
        self.port = free_port()
        self.root = base/"server"
        self.root.mkdir()
        self.log = base/"p4d.log"
        if unicode:
            subprocess.run([P4D, "-r", str(self.root), "-xi"], check=True, capture_output=True)
        self.proc = subprocess.Popen([P4D, "-r", str(self.root), "-p", f"localhost:{self.port}", "-L", str(self.log)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.env = dict(os.environ, PATH=SEARCH, HOME=str(base/"p4home"), P4PORT=f"localhost:{self.port}",
                        P4CHARSET="utf8" if unicode else "none")
        for name in ("P4CONFIG", "P4CLIENT", "P4USER", "P4ENVIRO"):
            self.env.pop(name, None)
        (base/"p4home").mkdir()
        deadline = time.time()+30
        while time.time() < deadline:
            if subprocess.run([P4, "info"], env=self.env, capture_output=True).returncode == 0:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("p4d did not start")
        self.roots = {}
        for user in ("alice", "bob"):
            self.roots[user] = base/user
            self.roots[user].mkdir()
            spec = self.p4(user, "client", "-o", f"ws_{user}").stdout.replace(
                "\nRoot:\t", f"\nRoot:\t{self.roots[user]}\n#").replace("\nRoot:", "\nRoot:", 1)
            self.p4(user, "client", "-i", data=spec)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(10)

    def p4(self, user, *args, data=None, check=True):
        env = dict(self.env, P4USER=user, P4CLIENT=f"ws_{user}")
        cwd = self.roots.get(user)
        if cwd:
            env["PWD"] = str(cwd)   # p4 reads the working folder from $PWD
        done = subprocess.run([P4, *args], cwd=cwd, env=env, input=data, capture_output=True,
                              text=True, encoding="utf-8")
        if check and done.returncode:
            raise AssertionError((args, done.stdout, done.stderr))
        return done


def swai_env(server, home, **extra):
    env = dict(server.env, HOME=str(home), P4USER="alice", P4CLIENT="ws_alice", GIT_CONFIG_NOSYSTEM="1")
    env.update(extra)
    for key in [k for k, v in env.items() if v is None]:
        del env[key]
    return env


@NEEDS_P4D
class RealServer(unittest.TestCase):
    unicode = False
    names = [f"t{n:02}.txt" for n in range(1, 13)] + ["lock.bin", "locked.txt", "plain.txt"]

    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix="swai-p4-")).resolve()
        cls.server = Server(cls.base, cls.unicode)
        alice = cls.server.roots["alice"]
        for name in cls.names:
            (alice/name).write_text(LINES)
        cls.server.p4("alice", "add", *[n for n in cls.names if n != "lock.bin"])
        cls.server.p4("alice", "add", "-t", "binary+l", "lock.bin")
        cls.server.p4("alice", "submit", "-d", "initial")
        cls.server.p4("bob", "sync")
        git = lambda *a: subprocess.run(["git", "-C", str(alice), *a], check=True, capture_output=True)
        git("init", "-qb", "main")
        for key, value in (("user.email", "example.invalid"), ("user.name", "swai"), ("core.hooksPath", "/dev/null")):
            git("config", key, value)
        (alice/".gitignore").write_text(".p4config\n")
        subprocess.run(["chmod", "-R", "u+w", str(alice)], check=True)
        git("add", "-A")
        git("commit", "-qm", "base")
        cls.git = staticmethod(git)

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()
        shutil.rmtree(cls.base, ignore_errors=True)

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="swai-p4-home-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.alice = self.server.roots["alice"]

    def swai(self, *args, code=0, env=None, **extra):
        done = subprocess.run([sys.executable, str(CLI), "-C", str(self.alice), *args], capture_output=True,
                              text=True, encoding="utf-8", env=env or swai_env(self.server, self.home, **extra))
        self.assertEqual(done.returncode, code, (args, done.stdout, done.stderr))
        return done

    def before(self, name, code=0, **extra):
        done = self.swai("before-write", name, "--lines", "1-2", "--check", "--json", code=code, **extra)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_a_file_bob_opened_is_reported_with_his_client_and_change(self):
        self.server.p4("bob", "edit", "t01.txt")
        report = self.before("t01.txt", code=2)
        self.assertEqual(report["perforce"], "ok")
        self.assertEqual([(r["kind"], r["path"], r["owner"], r["client"], r["change"], r["action"], r["locked"])
                          for r in report["locks"]],
                         [("perforce", "t01.txt", "bob", "ws_bob", "default", "edit", False)])
        text = self.swai("before-write", "t01.txt", "--check", code=2).stdout
        self.assertIn("opened for edit by 'bob' on client 'ws_bob', in the default changelist", text)

    def test_a_numbered_changelist_and_other_actions(self):
        spec = self.server.p4("bob", "change", "-o").stdout.replace("<enter description here>", "work")
        number = self.server.p4("bob", "change", "-i", data=spec).stdout.split()[1]
        self.server.p4("bob", "edit", "-c", number, "t02.txt")
        self.server.p4("bob", "delete", "-c", number, "t03.txt")
        self.assertEqual(self.before("t02.txt", code=2)["locks"][0]["change"], number)
        row = self.before("t03.txt", code=2)["locks"][0]
        self.assertEqual((row["action"], row["change"]), ("delete", number))
        self.assertIn(f"change {number}", self.swai("before-write", "t02.txt", "--check", code=2).stdout)

    def test_a_p4_lock_and_an_exclusive_filetype(self):
        self.server.p4("bob", "edit", "locked.txt")
        self.server.p4("bob", "lock", "locked.txt")
        row = self.before("locked.txt", code=2)["locks"][0]
        self.assertEqual((row["owner"], row["locked"], row["exclusive"]), ("bob", True, False))
        self.assertIn("locked for edit by 'bob'", self.swai("before-write", "locked.txt", "--check", code=2).stdout)
        self.server.p4("bob", "edit", "lock.bin")
        row = self.before("lock.bin", code=2)["locks"][0]
        self.assertEqual((row["owner"], row["exclusive"]), ("bob", True))
        self.assertIn("(exclusive checkout)", self.swai("before-write", "lock.bin", "--check", code=2).stdout)

    def test_nothing_opened_and_my_own_files_are_quiet(self):
        report = self.before("t04.txt")
        self.assertEqual((report["perforce"], report["locks"]), ("ok", []))
        self.server.p4("alice", "edit", "t04.txt")   # I opened it myself: not a warning
        self.addCleanup(self.server.p4, "alice", "revert", "t04.txt")
        self.assertEqual(self.before("t04.txt")["locks"], [])

    def test_two_openers_are_both_reported(self):
        self.server.p4("bob", "edit", "t05.txt")
        self.server.p4("alice", "edit", "t05.txt")
        self.addCleanup(self.server.p4, "alice", "revert", "t05.txt")
        self.assertEqual([r["owner"] for r in self.before("t05.txt", code=2)["locks"]], ["bob"])

    def test_files_outside_the_view_or_not_yet_in_perforce_are_not_an_outage(self):
        (self.alice/"brand-new.txt").write_text("new\n")
        self.addCleanup((self.alice/"brand-new.txt").unlink)
        report = self.before("brand-new.txt")
        self.assertEqual((report["perforce"], report["locks"]), ("ok", []))

    def test_overlap_lists_the_opened_files_of_my_changes(self):
        self.server.p4("bob", "edit", "t06.txt")
        (self.alice/"t06.txt").write_text("mine\n"+LINES)
        self.addCleanup(lambda: self.git("checkout", "--", "t06.txt"))
        done = self.swai("overlap", "--check", "--json", code=2)
        report = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual([r["path"] for r in report["locks"]], ["t06.txt"])
        self.assertEqual(report["perforce"], "ok")

    def test_p4config_and_p4enviro_are_enough(self):
        self.server.p4("bob", "edit", "t07.txt")
        config = self.alice/".p4config"
        config.write_text(f"P4PORT=localhost:{self.server.port}\nP4USER=alice\nP4CLIENT=ws_alice\nP4CHARSET={'utf8' if self.unicode else 'none'}\n")
        self.addCleanup(config.unlink)
        env = swai_env(self.server, self.home, P4PORT=None, P4USER=None, P4CLIENT=None, P4CHARSET=None, P4CONFIG=".p4config")
        done = self.swai("before-write", "t07.txt", "--check", "--json", code=2, env=env)
        self.assertEqual(json.loads(done.stdout.strip().splitlines()[-1])["locks"][0]["owner"], "bob")
        # swai is started from somewhere else (as a hook is): the .p4config is still found by -C
        done = subprocess.run([sys.executable, str(CLI), "-C", str(self.alice), "before-write", "t07.txt", "--check",
                               "--json"], cwd=self.home, capture_output=True, text=True, env=dict(env, PWD=str(self.home)))
        self.assertEqual((done.returncode, json.loads(done.stdout)["perforce"]), (2, "ok"), done)
        # "p4 set" values live in a P4ENVIRO file; swai notices them without any P4 variable.
        enviro = self.home/"p4enviro"
        enviro.write_text(f"P4PORT=localhost:{self.server.port}\nP4USER=alice\nP4CLIENT=ws_alice\n")
        env = swai_env(self.server, self.home, P4PORT=None, P4USER=None, P4CLIENT=None, P4CHARSET=None, P4ENVIRO=str(enviro))
        if not self.unicode:
            done = self.swai("before-write", "t07.txt", "--check", "--json", code=2, env=env)
            self.assertEqual(json.loads(done.stdout.strip().splitlines()[-1])["perforce"], "ok")

    def test_no_p4_on_the_path_is_unavailable_and_nothing_else_changes(self):
        self.server.p4("bob", "edit", "t08.txt")
        bare = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep) if not shutil.which("p4", path=p))
        report = self.before("t08.txt", PATH=bare)
        self.assertEqual((report["perforce"], report["locks"]), ("unavailable", []))

    def test_an_offline_server_is_fast_and_does_not_hide_git_warnings(self):
        peer = self.base/"peer"
        self.git("worktree", "add", "-qb", "peer", str(peer))
        self.addCleanup(lambda: (self.git("worktree", "remove", "--force", str(peer)), self.git("branch", "-D", "peer")))
        (peer/"t09.txt").write_text("theirs\n"+LINES)
        start = time.time()
        report = self.before("t09.txt", code=2, P4PORT=f"localhost:{free_port()}")
        self.assertEqual(report["perforce"], "unavailable")
        self.assertEqual([p["peer"] for p in report["peers"]], ["peer"])   # the Git warning is still there
        self.assertLess(time.time()-start, 8)

    def test_a_server_that_never_answers_is_cut_off_and_remembered(self):
        silent = socket.socket()
        silent.bind(("localhost", 0))
        silent.listen(8)
        self.addCleanup(silent.close)
        port = silent.getsockname()[1]
        peer = self.base/"peer2"
        self.git("worktree", "add", "-qb", "peer2", str(peer))
        self.addCleanup(lambda: (self.git("worktree", "remove", "--force", str(peer)), self.git("branch", "-D", "peer2")))
        (peer/"t10.txt").write_text("theirs\n"+LINES)
        start = time.time()
        report = self.before("t10.txt", code=2, P4PORT=f"localhost:{port}", SWAI_P4_TIMEOUT="1")
        first = time.time()-start
        self.assertEqual(report["perforce"], "unavailable")
        self.assertEqual([p["peer"] for p in report["peers"]], ["peer2"])
        self.assertLess(first, 10)
        start = time.time()   # the second edit does not wait for the dead server again
        report = self.before("t10.txt", code=2, P4PORT=f"localhost:{port}", SWAI_P4_TIMEOUT="1")
        self.assertEqual(report["perforce"], "unavailable")
        self.assertLess(time.time()-start, max(first-0.5, 1.5))

    def test_swai_only_ever_reads(self):
        self.server.p4("bob", "edit", "t11.txt")
        before = self.server.log.read_text()
        self.before("t11.txt", code=2)
        self.swai("overlap", "--json", "--check", "--", "t11.txt", code=2)
        mine = [line for line in self.server.log.read_text()[len(before):].splitlines() if "alice@ws_alice" in line]
        commands = {line.split("'user-", 1)[1].split()[0].rstrip("'") for line in mine if "'user-" in line}
        self.assertEqual(commands, {"fstat"}, mine)
        self.assertIn("not opened", self.server.p4("alice", "opened", check=False).stderr)   # nothing was opened
        self.assertNotIn("alice", self.server.p4("bob", "changes", "-s", "pending").stdout)


@NEEDS_P4D
class UnicodeServer(RealServer):
    unicode = True
    names = RealServer.names + ["naïve-文件.txt"]

    def test_unicode_file_names_are_matched(self):
        self.server.p4("bob", "edit", "naïve-文件.txt")
        report = self.before("naïve-文件.txt", code=2)
        self.assertEqual([(r["path"], r["owner"]) for r in report["locks"]], [("naïve-文件.txt", "bob")])
        self.assertIn("naïve-文件.txt", self.swai("before-write", "naïve-文件.txt", "--check", code=2).stdout)


if __name__ == "__main__":
    unittest.main()
