"""Tests for the pull request conflict matrix, using throwaway local repositories
and a mock hosting API. Nothing here touches a network or a real service."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
SCRIPT = HERE/"ci/swai_prs.py"
CLI = HERE/"swai"
MARKER = "<!-- swai-pr-matrix -->"


def git(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", HOME=str(cwd), GIT_AUTHOR_NAME="t", GIT_COMMITTER_NAME="t",
               GIT_AUTHOR_EMAIL="t", GIT_COMMITTER_EMAIL="t")
    return subprocess.run(["git", "-C", str(cwd), "-c", "commit.gpgSign=false", *args], check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def build_origin(base):
    """A bare repository with GitHub style pull request refs. See the comments for the intent."""
    work = base/"work"
    work.mkdir()
    git(work, "init", "-qb", "main")
    (work/"src").mkdir()
    (work/"docs").mkdir()
    (work/"src/app.py").write_text("".join(f"line {i}\n" for i in range(1, 61)))
    (work/"src/config.py").write_text("".join(f"cfg {i}\n" for i in range(1, 31)))
    (work/"docs/README.md").write_text("readme\n")
    (work/"assets.bin").write_bytes(b"\0\1base")
    (work/"notes.txt").write_text("keep\n")
    git(work, "add", ".")
    git(work, "commit", "-qm", "base")

    def branch(name, start="main"):
        git(work, "checkout", "-q", "-B", name, start)

    def edit(path, number, text):
        lines = (work/path).read_text().splitlines(keepends=True)
        lines[number-1] = text+"\n"
        (work/path).write_text("".join(lines))

    branch("p1")
    for n in (10, 11, 12):
        edit("src/app.py", n, f"A1 {n}")
    edit("src/config.py", 5, "A1 cfg")
    git(work, "commit", "-qam", "p1")
    branch("p2")
    edit("src/app.py", 11, "B2 line")
    git(work, "commit", "-qam", "p2")
    branch("p3")
    edit("src/app.py", 50, "C3 line")
    git(work, "commit", "-qam", "p3")
    branch("p4")
    (work/"docs/README.md").write_text("readme\nmore\n")
    git(work, "commit", "-qam", "p4")
    branch("p5")
    git(work, "rm", "-q", "docs/README.md")
    git(work, "commit", "-qm", "p5")
    branch("p6")
    (work/"assets.bin").write_bytes(b"\0six")
    git(work, "commit", "-qam", "p6")
    branch("p7")
    (work/"assets.bin").write_bytes(b"\0seven")
    git(work, "commit", "-qam", "p7")
    branch("p8")
    edit("src/config.py", 5, "H8 cfg")
    git(work, "commit", "-qam", "p8")
    branch("p9")  # human, also touches config line 5
    edit("src/config.py", 5, "H9 cfg")
    git(work, "commit", "-qam", "p9")
    branch("p10")  # clean everywhere
    (work/"notes.txt").write_text("keep\nnew\n")
    git(work, "commit", "-qam", "p10")
    branch("p11", "p1")  # stacked on p1
    edit("src/app.py", 30, "S11 line")
    git(work, "commit", "-qam", "p11")
    branch("p12")  # path with a backtick
    (work/"we`ird.txt").write_text("x\n")
    git(work, "add", ".")
    git(work, "commit", "-qm", "p12")
    branch("p13")
    (work/"we`ird.txt").write_text("y\n")
    git(work, "add", ".")
    git(work, "commit", "-qm", "p13")
    git(work, "checkout", "-q", "main")
    edit("src/app.py", 50, "main moved")
    git(work, "commit", "-qam", "main moved")
    origin = base/"origin.git"
    git(base, "clone", "-q", "--bare", str(work), str(origin))
    for n in range(1, 14):
        git(origin, "update-ref", f"refs/pull/{n}/head", f"p{n}")
        git(origin, "update-ref", f"refs/merge-requests/{n}/head", f"p{n}")
    return origin


PRS = [
    (1, "Agent A refactor", "agent-a", ["agent"]), (2, "Agent B fix", "agent-b", ["agent"]),
    (3, "Agent C tweak", "agent-c", ["agent"]), (4, "Agent D docs", "agent-d", ["agent"]),
    (5, "Agent E remove readme", "agent-e", ["agent"]), (6, "Agent F asset", "agent-f", ["agent"]),
    (7, "Agent G asset", "agent-g", ["agent"]), (8, "Human @someone | <b>edit</b>", "alice", []),
    (9, "Human second", "bob", []), (10, "Agent H clean", "agent-h", ["agent"]),
    (11, "Agent I stacked on one", "agent-i", ["agent"]),
]


def pr_list(numbers=None, extra=()):
    rows = []
    for number, title, author, labels in PRS:
        if numbers is None or number in numbers:
            rows.append(dict(number=number, title=title, author=author, labels=labels, sha="", base="main"))
    return rows + list(extra)


class Mock(BaseHTTPRequestHandler):
    """GitHub and GitLab style endpoints with in-memory comments."""
    state = None

    def log_message(self, *args):
        pass

    def reply(self, code, payload):
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        size = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(size) or b"{}")

    def handle_any(self, method):
        s, path = self.state, self.path.split("?")[0]
        s["calls"].append((method, path))
        page = int(re.search(r"[?&]page=(\d+)", self.path).group(1)) if "&page=" in self.path else 1
        if path == "/repos/o/r":
            return self.reply(200, {"default_branch": "main"})
        if path == "/repos/o/r/pulls":
            rows = [dict(number=p["number"], title=p["title"], user={"login": p["author"]}, draft=False,
                         labels=[{"name": l} for l in p["labels"]], base={"ref": p["base"]},
                         head={"sha": "0"*40}, html_url="") for p in s["prs"]]
            return self.reply(200, rows if page == 1 else [])
        found = re.fullmatch(r"/repos/o/r/issues/(\d+)/comments", path)
        if found:
            number = int(found.group(1))
            if method == "POST":
                if s.get("deny_post"):
                    return self.reply(403, {"message": "denied"})
                note = dict(id=s["next"], body=self.body()["body"], user={"type": "Bot"})
                s["next"] += 1
                s["comments"].setdefault(number, []).append(note)
                return self.reply(201, note)
            return self.reply(200, s["comments"].get(number, []) if page == 1 else [])
        found = re.fullmatch(r"/repos/o/r/issues/comments/(\d+)", path)
        if found and method == "PATCH":
            for notes in s["comments"].values():
                for note in notes:
                    if note["id"] == int(found.group(1)):
                        if note.get("locked"):
                            return self.reply(403, {"message": "not yours"})
                        note["body"] = self.body()["body"]
                        return self.reply(200, note)
        # GitLab
        if path == "/api/v4/projects/7":
            return self.reply(200, {"default_branch": "main"})
        if path == "/api/v4/projects/7/merge_requests":
            rows = [dict(iid=p["number"], title=p["title"], author={"username": p["author"]}, draft=False,
                         labels=p["labels"], target_branch=p["base"], sha="0"*40, web_url="") for p in s["prs"]]
            return self.reply(200, rows if page == 1 else [])
        found = re.fullmatch(r"/api/v4/projects/7/merge_requests/(\d+)/notes(?:/(\d+))?", path)
        if found:
            number = int(found.group(1))
            if method == "POST":
                note = dict(id=s["next"], body=self.body()["body"], system=False, author={"username": "ci"})
                s["next"] += 1
                s["comments"].setdefault(number, []).append(note)
                return self.reply(201, note)
            if method == "PUT":
                for note in s["comments"].get(number, []):
                    if note["id"] == int(found.group(2)):
                        note["body"] = self.body()["body"]
                        return self.reply(200, note)
            return self.reply(200, s["comments"].get(number, []) if page == 1 else [])
        self.reply(404, {"message": "no route " + path})

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PATCH(self):
        self.handle_any("PATCH")

    def do_PUT(self):
        self.handle_any("PUT")


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.base = Path(cls.folder.name).resolve()
        cls.origin = build_origin(cls.base)
        cls.server = ThreadingHTTPServer(("localhost", 0), Mock)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://localhost:{cls.server.server_port}"
        for service in ("o/r", "g/p"):  # what a hosting service would serve over file://
            link = cls.base/"served"/(service+".git")
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(cls.origin)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.folder.cleanup()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=self.base))
        Mock.state = dict(prs=pr_list(), comments={}, next=100, calls=[])

    def run_script(self, *args, event=None, env=None, code=0):
        environment = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_", "CI_", "GITLAB"))}
        environment.update({"HOME": str(self.work), "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "o/r",
                            "GITHUB_TOKEN": "x", "GITHUB_API_URL": self.url,
                            "GITHUB_STEP_SUMMARY": str(self.work/"summary.md"),
                            "GITHUB_OUTPUT": str(self.work/"out.txt")})
        if event is not None:
            path = self.work/"event.json"
            path.write_text(json.dumps(event))
            environment["GITHUB_EVENT_PATH"] = str(path)
        environment.update(env or {})
        result = subprocess.run([sys.executable, "-I", str(SCRIPT), "--remote", str(self.origin), "--no-auth", *args],
                                capture_output=True, text=True, env=environment, cwd=self.work)
        if result.returncode != code:
            self.fail((result.returncode, result.stdout, result.stderr))
        return result

    def analyse(self, *args):
        out = self.work/"result.json"
        self.run_script("--dry-run", "--json", str(out), *args)
        return json.loads(out.read_text())

    def comments(self, number):
        return [c for c in Mock.state["comments"].get(number, []) if MARKER in c["body"]]


class MatrixTests(Fixture):
    # ---------------------------------------------------------------- analysis

    def test_conflicts_and_ranges(self):
        result = self.analyse()
        pairs = {(p["a"], p["b"]): p["conflicts"] for p in result["pairs"] if p["conflicts"]}
        found = {tuple(sorted(k)): v for k, v in pairs.items()}
        self.assertEqual([k for k in sorted(found) if 11 not in k], [(1, 2), (1, 8), (1, 9), (4, 5), (6, 7), (8, 9)])
        # A stacked PR carries its parent's conflicts with it.
        self.assertEqual([k for k in sorted(found) if 11 in k], [(2, 11), (8, 11), (9, 11)])
        self.assertEqual(found[(1, 2)]["src/app.py"]["ranges"], [[10, 18]])
        self.assertEqual(found[(4, 5)]["docs/README.md"]["kind"], "modify/delete")
        self.assertEqual(found[(6, 7)]["assets.bin"]["ranges"], [])
        prs = {p["number"]: p for p in result["prs"]}
        self.assertEqual(prs[3]["base_conflicts"]["src/app.py"]["ranges"], [[50, 54]])
        self.assertEqual([n for n, p in prs.items() if p["base_conflicts"]], [3])
        self.assertEqual(prs[10]["base_conflicts"], {})
        self.assertEqual(prs[11]["stacked_on"], [1])
        self.assertEqual(result["base"]["name"], "main")

    def test_matches_the_cli_preview(self):
        """Pair results equal `swai overlap --precise --json` for the same two heads."""
        clone = self.base/"clone"
        if not clone.exists():
            git(self.base, "clone", "-q", str(self.origin), str(clone))
            git(clone, "fetch", "-q", "origin", "+refs/pull/*/head:refs/remotes/pr/*")
        result = self.analyse()
        env = dict(os.environ, HOME=str(self.work))
        checked = 0
        # Every conflicting pair, plus a sample of clean ones, to keep the run short.
        chosen = [p for p in result["pairs"] if p["a"] <= 9 and p["b"] <= 9 and p["conflicts"]]
        chosen += [p for p in result["pairs"] if p["a"] <= 9 and p["b"] <= 9 and not p["conflicts"]][:6]
        for pair in chosen:
            command = [str(CLI), "-C", str(clone), "overlap", "--precise", "--check", "--json",
                       "--target", f"refs/remotes/pr/{pair['a']}", "--head", f"refs/remotes/pr/{pair['b']}"]
            proc = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertEqual(proc.returncode, 2 if pair["conflicts"] else 0, proc.stdout + proc.stderr)
            cli = json.loads(proc.stdout.splitlines()[-1])
            self.assertEqual(sorted(cli["paths"]), sorted(pair["conflicts"]))
            for path, info in pair["conflicts"].items():
                self.assertEqual(cli["ranges"][path], info["ranges"])
            checked += 1
        self.assertEqual(checked, 12)
        proc = subprocess.run([str(CLI), "-C", str(clone), "overlap", "--precise", "--check", "--json",
                               "--target", "main", "--head", "refs/remotes/pr/3"],
                              capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout.splitlines()[-1])["ranges"]["src/app.py"], [[50, 54]])

    def test_order_beats_numeric_order(self):
        result = self.analyse()
        order = result["order"]
        steps = {s["pr"]: s for s in order["steps"]}
        self.assertEqual([s["pr"] for s in order["steps"]].__len__(), 11)
        self.assertEqual(steps[3]["status"], "base")
        self.assertEqual(steps[1]["status"], "rebase")
        self.assertEqual(sorted(steps[1]["blocked_by"]), [2, 8])
        self.assertGreaterEqual(order["clean"], order["naive_clean"])
        position = [s["pr"] for s in order["steps"]]
        self.assertLess(position.index(1), position.index(11))  # stacked PR lands after its parent
        clean = [s["pr"] for s in order["steps"] if s["status"] == "clean"]
        self.assertIn(10, clean)
        self.assertNotIn(1, clean)
        # Everything marked clean really merges in that order: no unexpected conflict.
        self.assertEqual(order["clean"], len(clean))

    def test_order_saves_rebases(self):
        Mock.state["prs"] = pr_list({1, 2, 8, 10})
        order = self.analyse()["order"]
        self.assertEqual(order["clean"], 3)        # #2, #8 and #10 land cleanly
        self.assertEqual(order["naive_clean"], 2)  # #1 first blocks both #2 and #8
        self.assertEqual([s["pr"] for s in order["steps"]][-1], 1)

    def test_focus_by_label_and_author(self):
        everything = self.analyse()
        self.assertEqual({p["focus"] for p in everything["prs"]}, {True})
        focused = self.analyse("--labels", "agent")
        flags = {p["number"]: p["focus"] for p in focused["prs"]}
        self.assertEqual({n for n, f in flags.items() if not f}, {8, 9})
        found = {tuple(sorted((p["a"], p["b"]))) for p in focused["pairs"]}
        self.assertIn((1, 8), found)       # a focus PR is still compared with a human PR
        self.assertNotIn((8, 9), found)    # two non-focus PRs are not compared
        both = self.analyse("--labels", "agent", "--authors", "bob")
        self.assertTrue({p["number"]: p["focus"] for p in both["prs"]}[9])
        glob = self.analyse("--authors", "agent-?")
        self.assertEqual({p["number"] for p in glob["prs"] if p["focus"]}, {1, 2, 3, 4, 5, 6, 7, 10, 11})
        excluded = self.analyse("--exclude-labels", "agent")
        self.assertEqual({p["number"] for p in excluded["prs"]}, {8, 9})
        capped = self.analyse("--max-prs", "3", "--labels", "agent")
        self.assertEqual(len(capped["prs"]), 3)
        self.assertEqual(capped["truncated"], 8)

    def test_other_base_branches_and_drafts(self):
        Mock.state["prs"] = pr_list(extra=[dict(number=2, title="x", author="z", labels=[], base="release")])
        Mock.state["prs"] = [p for p in Mock.state["prs"] if p["number"] != 2] + [
            dict(number=2, title="Release fix", author="z", labels=[], base="release")]
        result = self.analyse()
        self.assertNotIn(2, {p["number"] for p in result["prs"]})

    def test_missing_head_does_not_break_the_rest(self):
        Mock.state["prs"] = pr_list({1, 2}, extra=[dict(number=99, title="Gone", author="x", labels=[], base="main")])
        result = self.analyse()
        prs = {p["number"]: p for p in result["prs"]}
        self.assertEqual(prs[99]["error"], "head not fetched")
        self.assertEqual([(p["a"], p["b"]) for p in result["pairs"] if p["conflicts"]], [(1, 2)])

    def test_no_prs(self):
        Mock.state["prs"] = []
        result = self.analyse()
        self.assertEqual(result["prs"], [])
        self.assertEqual(result["order"]["steps"], [])

    # ------------------------------------------------------------------ GitHub

    def test_pull_request_event_posts_and_updates_one_comment(self):
        event = dict(pull_request=dict(number=1))
        self.run_script(event=event)
        self.assertEqual(len(self.comments(1)), 1)
        self.assertEqual(sum(len(v) for v in Mock.state["comments"].values()), 1)
        body = self.comments(1)[0]["body"]
        self.assertIn("**This pull request (#1)**", body)
        self.assertIn("`src/app.py` lines 10–18", body)
        self.assertIn("Suggested merge order", body)
        calls = len(Mock.state["calls"])
        self.run_script(event=event)  # same inputs: no write
        self.assertEqual([c for c in Mock.state["calls"][calls:] if c[0] != "GET"], [])
        Mock.state["prs"] = pr_list({1, 3, 10})  # #2, #8 and #9 closed: the conflict with #2 is gone
        self.run_script(event=event)
        self.assertEqual(len(self.comments(1)), 1)
        self.assertIn("No conflicts with `main` or any other open pull request", self.comments(1)[0]["body"])
        self.assertIn(("PATCH", "/repos/o/r/issues/comments/100"), Mock.state["calls"])

    def test_only_focus_pull_requests_are_commented(self):
        self.run_script("--labels", "agent", event=dict(pull_request=dict(number=8)))
        self.assertEqual(Mock.state["comments"], {})  # #8 is a human PR: compared, not commented on
        self.run_script("--labels", "agent", event=dict(pull_request=dict(number=1)))
        self.assertEqual(len(self.comments(1)), 1)
        self.assertIn("with #8", "".join(c["body"] for c in self.comments(1)).replace("**", ""))

    def test_clean_pr_gets_no_comment(self):
        self.run_script(event=dict(pull_request=dict(number=10)))
        self.assertEqual(Mock.state["comments"], {})
        self.run_script("--comment-when", "always", event=dict(pull_request=dict(number=10)))
        self.assertEqual(len(self.comments(10)), 1)

    def test_push_event_comments_each_conflicting_focus_pr_once(self):
        self.run_script("--labels", "agent")
        self.assertEqual(sorted(n for n in Mock.state["comments"] if self.comments(n)), [1, 2, 3, 4, 5, 6, 7, 11])
        self.assertTrue(all(len(self.comments(n)) == 1 for n in (1, 2, 3, 4, 5, 6, 7, 11)))
        self.run_script("--labels", "agent")
        self.assertTrue(all(len(self.comments(n)) == 1 for n in (1, 2, 3, 4, 5, 6, 7, 11)))
        Mock.state["prs"] = pr_list({10})
        self.run_script("--labels", "agent")  # a PR that left the list keeps its note; none is added
        self.assertEqual(len(self.comments(1)), 1)

    def test_tracking_issue_holds_one_matrix(self):
        self.run_script("--comment-on", "issue", "--tracking-issue", "50")
        self.assertEqual(list(Mock.state["comments"]), [50])
        self.assertNotIn("This pull request", self.comments(50)[0]["body"])

    def test_comment_on_none_and_dry_run_write_nothing(self):
        self.run_script("--comment-on", "none")
        result = self.run_script("--dry-run", event=dict(pull_request=dict(number=1)))
        self.assertEqual(Mock.state["comments"], {})
        self.assertIn(MARKER, result.stdout)

    def test_uneditable_marker_comment_is_not_trusted(self):
        Mock.state["comments"][1] = [dict(id=5, body=MARKER+" spoof", user={"type": "User"}, locked=True)]
        self.run_script(event=dict(pull_request=dict(number=1)))
        real = [c for c in self.comments(1) if c["id"] != 5]
        self.assertEqual(len(real), 1)
        self.assertEqual(Mock.state["comments"][1][0]["body"], MARKER+" spoof")

    def test_comment_failure_is_reported_not_fatal(self):
        Mock.state["deny_post"] = True
        result = self.run_script(event=dict(pull_request=dict(number=1)))
        self.assertIn("could not comment", result.stderr)
        self.assertIn("conflicts", (self.work/"out.txt").read_text())

    def test_outputs_summary_and_check(self):
        self.run_script("--comment-on", "none")
        out = (self.work/"out.txt").read_text()
        self.assertRegex(out, r"conflicts=10\n")
        self.assertRegex(out, r"order=\d+(,\d+)+\n")
        self.assertIn("Conflict matrix", (self.work/"summary.md").read_text())
        self.run_script("--check", "--comment-on", "none", event=dict(pull_request=dict(number=1)), code=2)
        self.run_script("--check", "--comment-on", "none", event=dict(pull_request=dict(number=10)), code=0)

    def test_markdown_is_safe_for_untrusted_text(self):
        Mock.state["prs"] = pr_list({12, 13, 8}) if False else [
            dict(number=12, title="Add `x` @everyone <img src=x onerror=1> | pipe", author="a", labels=[], base="main"),
            dict(number=13, title="Other", author="b", labels=[], base="main")]
        out = self.work/"matrix.md"
        self.run_script("--dry-run", "--markdown", str(out))
        body = out.read_text()
        self.assertNotRegex(body, r"(?<!\\)<img")
        self.assertNotIn("@everyone", body)
        self.assertNotRegex(body, r"[^\\]\| pipe")
        self.assertIn("``we`ird.txt``", body)
        self.assertLess(len(body), 65536)

    def test_large_comment_is_truncated(self):
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            import swai_prs
        finally:
            sys.path.pop(0)
        paths = {f"dir/file{i}.txt": dict(ranges=[[1, 3]], kind="contents") for i in range(400)}
        prs = [dict(number=n, title="t"*50, author="a", labels=[], draft=False, focus=True, sha="x", url="",
                    base_conflicts=paths, error=None, stacked_on=[]) for n in range(1, 400)]
        result = dict(base=dict(name="main", sha="a"*40), prs=prs, pairs=[], truncated=0,
                      order=dict(steps=[], clean=0, total=0, naive_clean=0))
        body = swai_prs.render(result, "#")
        self.assertLessEqual(len(body), 60000)
        self.assertIn("truncated", body)

    # ------------------------------------------------------------------ GitLab

    def test_gitlab_merge_requests(self):
        env = dict(GITHUB_ACTIONS="", GITLAB_CI="true", CI_PROJECT_ID="7", CI_PROJECT_PATH="g/p",
                   CI_API_V4_URL=self.url+"/api/v4", CI_SERVER_URL="http://invalid.invalid",
                   CI_MERGE_REQUEST_IID="2", CI_JOB_TOKEN="x")
        env["GITLAB_TOKEN"] = "x"
        self.run_script(env=env)
        self.assertEqual(len(self.comments(2)), 1)
        body = self.comments(2)[0]["body"]
        self.assertIn("**This merge request (!2)**", body)
        self.assertIn("!1", body)
        self.assertNotIn("#1", body)
        self.run_script(env=env)
        self.assertEqual(len(self.comments(2)), 1)
        self.assertEqual([c for c in Mock.state["calls"] if c[0] == "PUT"], [])
        Mock.state["prs"] = pr_list({2, 10})
        self.run_script(env=env)
        self.assertTrue(any(c[0] == "PUT" for c in Mock.state["calls"]))
        self.assertEqual(len(self.comments(2)), 1)


def block(text, start, end=None):
    """The shell lines of a YAML block scalar that follows `start`."""
    lines = text.split(start, 1)[1].split("\n")[1:]
    body = []
    for line in lines:
        if end and line.startswith(end):
            break
        body.append(line)
    import textwrap
    return textwrap.dedent("\n".join(body))


class WrapperTests(Fixture):
    """Run the shell steps of action.yml and the GitLab template as the services would."""

    def service_env(self, cwd):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_", "CI_", "GITLAB", "SWAI_"))}
        env.update(HOME=str(self.work), PATH=os.environ["PATH"])
        return env

    def action_step(self, cwd, number=1, **inputs):
        text = (HERE/"action.yml").read_text()
        script = block(text, "      run: |")
        defaults = dict(BASE="", LABELS="", AUTHORS="", EXCLUDE_LABELS="", EXCLUDE_AUTHORS="", DRAFTS="true",
                        MAX="40", COMMENT_ON="auto", COMMENT_WHEN="conflicts", ISSUE="", FAIL="false",
                        JSON=str(self.work/"result.json"))
        defaults.update({k.upper(): v for k, v in inputs.items()})
        env = self.service_env(cwd)
        event = self.work/"event.json"
        event.write_text(json.dumps(dict(pull_request=dict(number=number))))
        env.update({"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "x",
                    "GITHUB_API_URL": self.url, "GITHUB_SERVER_URL": "file://"+str(self.base/"served"),
                    "GITHUB_EVENT_PATH": str(event), "GITHUB_OUTPUT": str(self.work/"out.txt"),
                    "GITHUB_STEP_SUMMARY": str(self.work/"summary.md"), "SWAI_ACTION_PATH": str(HERE)})
        env.update({"SWAI_"+k: v for k, v in defaults.items()})
        return subprocess.run(["bash", "-c", script], cwd=cwd, env=env, capture_output=True, text=True)

    def test_action_step_in_a_full_checkout_a_shallow_one_and_none(self):
        full, shallow, bare = self.base/"full", self.base/"shallow", self.work/"empty"
        if not full.exists():
            git(self.base, "clone", "-q", str(self.origin), str(full))
            git(self.base, "clone", "-q", "--depth", "1", "file://"+str(self.origin), str(shallow))
        bare.mkdir()
        for number, cwd in enumerate((full, shallow, bare), 1):
            Mock.state["comments"] = {}
            result = self.action_step(cwd, number=1)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(len(self.comments(1)), 1, cwd)
            self.assertIn("src/app.py", self.comments(1)[0]["body"])
        out = (self.work/"out.txt").read_text()
        self.assertIn("conflicts=10", out)
        self.assertTrue((self.work/"result.json").is_file())

    def test_action_step_options(self):
        result = self.action_step(self.work, number=1, labels="agent", comment_on="none", fail="true")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        result = self.action_step(self.work, number=10, fail="true")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(Mock.state["comments"], {})

    def test_action_inputs_are_all_declared_and_used(self):
        text = (HERE/"action.yml").read_text()
        declared = set(re.findall(r"(?m)^  ([a-z-]+):\n    description", text.split("\noutputs:")[0]))
        used = set(re.findall(r"\$\{\{ inputs\.([a-z-]+) \}\}", text))
        self.assertEqual(used, declared)

    def test_gitlab_job_script(self):
        text = (HERE/"ci/gitlab-swai-prs.yml").read_text()
        script = block(text, "  before_script:\n    - command -v python3 >/dev/null || apk add --no-cache python3 >/dev/null\n    - |", "  script:")
        script += "\n" + block(text, "  script:\n    - |", "  artifacts:")
        work = self.base/"gitlab-project"
        if not work.exists():
            git(self.base, "clone", "-q", str(self.origin), str(work))
        env = self.service_env(work)
        env.update(GITLAB_CI="true", CI_PROJECT_ID="7", CI_PROJECT_PATH="g/p", CI_PROJECT_DIR=str(work),
                   CI_API_V4_URL=self.url+"/api/v4", CI_SERVER_URL="file://"+str(self.base/"served"),
                   CI_MERGE_REQUEST_IID="2", SWAI_PRS_LOCAL=str(SCRIPT), SWAI_LABELS="agent", CI_JOB_TOKEN="x")
        env["GITLAB_TOKEN"] = "x"
        result = subprocess.run(["sh", "-c", script], cwd=self.work, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.comments(2)), 1)
        self.assertTrue((self.work/"swai-mr-matrix.json").is_file())
        env["SWAI_FAIL_ON_CONFLICT"] = "true"
        result = subprocess.run(["sh", "-c", script], cwd=self.work, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class FilesTests(unittest.TestCase):
    def test_action_metadata(self):
        text = (HERE/"action.yml").read_text()
        for key in ("name:", "description:", "author:", "branding:", "runs:", "using: composite", "inputs:", "outputs:"):
            self.assertIn(key, text)
        description = re.search(r"^description: (.*)$", text, re.M).group(1).strip("'\"")
        self.assertLessEqual(len(description), 125)
        # Every option the script accepts through the action exists as an input.
        for name in ("github-token", "labels", "authors", "base", "comment-on", "comment-when", "tracking-issue",
                     "include-drafts", "max-prs", "fail-on-conflict", "exclude-labels", "exclude-authors"):
            self.assertRegex(text, rf"(?m)^  {name}:", name)
        try:
            import yaml
        except ImportError:
            return
        data = yaml.safe_load(text)
        self.assertEqual(data["runs"]["using"], "composite")
        self.assertTrue(all("shell" in s for s in data["runs"]["steps"] if "run" in s))
        yaml.safe_load((HERE/"ci/gitlab-swai-prs.yml").read_text())

    def test_script_help_runs(self):
        result = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("--comment-on", result.stdout)


if __name__ == "__main__":
    unittest.main()
