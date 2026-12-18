import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import struct
import sys

CLI = Path(__file__).with_name("swai").resolve()
STORE = CLI.with_name("swai-store")
swai = runpy.run_path(str(CLI))
store = swai["store_tools"]()   # the swai-store module, bound to this core


def command(*args, code=0):
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != code:
        raise AssertionError((result.returncode, result.stdout, result.stderr))
    return result.stdout


class Tests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-test-"))
        home = patch.dict(os.environ, HOME=str(self.base/"one"/".git"/"test-home"))
        home.start()
        self.addCleanup(home.stop)
        self.one = self.base/"one"
        self.two = self.base/"two"
        command("git", "init", "-qb", "main", self.one)
        self.git("config", "user.email", "example.invalid")
        self.git("config", "user.name", "swai")
        self.git("config", "core.hooksPath", "/dev/null")
        (self.one/"a b").write_bytes(b"x"*80000)
        (self.one/".gitignore").write_text("ignored\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.git("worktree", "add", "-qb", "peer", self.two)

    def tearDown(self):
        # Inventory and verify the disposable test root before cleanup.
        preview = sorted(self.base.rglob("*"))
        self.assertTrue(self.base.name.startswith("swai-test-"))
        self.assertEqual(self.base.parent, Path(tempfile.gettempdir()))
        self.assertTrue(all(p.relative_to(self.base).parts[0] in {"one", "two"}
                            and not p.is_mount() for p in preview))
        self.assertEqual(preview, sorted(self.base.rglob("*")))
        shutil.rmtree(self.base)

    def git(self, *args):
        return command("git", "-C", self.one, *args)

    def cli(self, *args, **kw):
        return command(CLI, "-C", self.one, *args, **kw)

    def store(self, *args, **kw):
        return command(STORE, "-C", self.one, *args, **kw)

    def test_every_command_and_option_has_help(self):
        parser = swai["build_parser"]()
        top = next(a for a in parser._actions if isinstance(a, swai["argparse"]._SubParsersAction))
        moved = {"backup", "restore", "clone", "dedupe"}   # hidden aliases of swai-store
        self.assertEqual({a.dest for a in top._choices_actions}, set(top.choices)-moved)
        for action in parser._actions:
            if action is not top:
                self.assertTrue(action.help, action.option_strings)
        self.assertIn("examples:", parser.epilog)
        for name, sub in top.choices.items():
            self.assertTrue(sub.description, name)
            for action in sub._actions:
                self.assertTrue(action.help, (name, action.dest))
        self.assertIn("overlap", command(CLI, "--help"))

    def test_standalone_init(self):
        script = self.one/CLI.name
        shutil.copy2(CLI, script)
        self.assertEqual(command(script, "-C", self.one, "init"), (CLI.parent/"AGENTS.md").read_text())

    def test_closed_pipe(self):
        read, write = os.pipe()
        os.close(read)
        with os.fdopen(write, "wb") as stream:
            result = subprocess.run([CLI, "-C", self.one, "report"], stdout=stream, stderr=subprocess.PIPE)
        self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_plain_warning(self):
        self.git("init", "-q", "nested")
        with patch.dict(os.environ, SWAI_BACKUP_DIR=str(self.two/"vault"), SWAI_RCLONE_REMOTE=""):
            result = subprocess.run([STORE, "-C", self.one, "backup"], capture_output=True, text=True)
        # One comparison, so a rare failure under load shows the error text and not just the exit code.
        self.assertEqual((result.returncode, result.stderr.splitlines()),
                         (0, ["swai: warning: skipping nested Git repository 'nested'"]), result.stdout)

    def test_init(self):
        before = self.git("status", "--porcelain")
        guide = self.cli("init")
        self.assertEqual(guide, (CLI.parent/"AGENTS.md").read_text())
        for value in ("Codex", "Claude Code", "Cursor", "--target main --precise"):
            self.assertIn(value, guide)
        self.assertEqual(self.git("status", "--porcelain"), before)

    def test_documented_launcher(self):
        guide = (CLI.parent/"AGENTS.md").read_text()
        snippet = guide.split("```bash\n", 1)[1].split("```", 1)[0]
        (self.one/"a b").write_text("upstream\n")
        self.git("commit", "-qam", "upstream")
        (self.two/"a b").write_text("local\n")
        for wrapper, expected in [("", 0), ('swai() { command swai "$@" || true; return 2; }', 0),
                                  ('swai() { return 1; }', 1)]:
            proc = subprocess.run(["bash", "-ec", wrapper+"\n"+snippet], cwd=self.two,
                    env=dict(os.environ, PATH=str(CLI.parent)+os.pathsep+os.environ["PATH"],
                             path="a b", task="Original task"), capture_output=True, text=True)
            self.assertEqual(proc.returncode, expected, proc.stderr)
            if expected:
                self.assertEqual(proc.stdout, "")
            else:
                self.assertTrue(proc.stdout.startswith("Original task\n"))
                self.assertIn("Conflict 'a b'", proc.stdout)
                self.assertIn("1 overlap(s)", proc.stdout)

    def test_release_guide(self):
        import yaml
        workflow = yaml.safe_load((CLI.parent/".github/workflows/release.yml").read_text())
        steps = workflow["jobs"]["build"]["steps"]
        files = [step["with"]["path"] for step in steps if "upload-artifact" in step.get("uses","")]
        self.assertIn("dist/AGENTS.md", "\n".join(files).splitlines())
        verify = next(step["run"] for step in workflow["jobs"]["draft"]["steps"] if "run" in step)
        # 5 native programs, 2 wheels (swai-worktree, swai-store), 2 zipapps, the agent guide.
        self.assertIn("$count -eq 10", verify)
        self.assertIn("AGENTS.md > SHA256SUMS", verify)
        self.assertIn("swai_store-*.whl", verify)
        self.assertIn("swai-store.pyz", verify)
        python = next(step["with"]["path"] for step in steps
                      if step.get("with", {}).get("name") == "python")
        for name in ("dist/*.whl", "dist/swai.pyz", "dist/swai-store.pyz"):
            self.assertIn(name, python.splitlines())
        release = next(step["with"]["files"] for step in workflow["jobs"]["draft"]["steps"]
                       if "gh-release" in step.get("uses", ""))
        for name in ("dist/swai_store-*.whl", "dist/swai-*", "dist/swai_worktree-*.whl"):
            self.assertIn(name, release.splitlines())

    def test_overlap(self):
        (self.one/"a b").write_text("local")
        (self.two/"a b").write_text("peer")
        self.assertIn("1 overlap", self.cli("overlap", "--peer", self.two))
        command("git", "-C", self.two, "commit", "-qam", "peer")
        self.assertIn("a b", self.cli("overlap", "--check", code=2))
        self.assertIn("0 overlap", self.cli("overlap", "--target", "main"))
        self.assertIn("1 overlap", self.cli("overlap", "--target", "peer"))
        self.git("commit", "-qam", "local")
        self.assertIn("0 overlap", self.cli("overlap", "other"))

    def test_discovered_peers(self):
        for name in ("a b", "new\nfile", "[literal]", "ignored"):
            (self.one/name).write_text("mine")
            (self.two/name).write_text("theirs")
        command("git", "-C", self.two, "add", "a b")
        index = Path(command("git", "-C", self.two, "rev-parse",
                             "--absolute-git-dir").strip())/"index"
        before = (index.stat().st_mtime_ns, index.read_bytes())
        out = self.cli("overlap", "--target", "main", "--peer", "--peer",
                       self.two, "--check", code=2)
        self.assertIn("3 overlap", out)
        self.assertIn("'two'  'new\\nfile'", out)
        self.assertNotIn("'one'", out)
        self.assertEqual(before, (index.stat().st_mtime_ns, index.read_bytes()))
        self.assertIn("3 overlap", command(CLI, "-C", self.two, "overlap", "--peer"))

    def test_planned_preview(self):
        (self.two/"a b").write_text("incoming")
        command("git", "-C", self.two, "commit", "-qam", "incoming")
        out = self.cli("overlap", "--peer", "--precise", "--target", "peer", "--", "a b:1-1")
        self.assertIn("1 overlap", out)
        self.assertIn("0 conflicting", out)
        row = json.loads(swai["log_path"]().read_text().splitlines()[-1])
        self.assertEqual(row["paths"], [])
        self.assertEqual(row["advisory"], ["a b"])
        # A planned file with no lines is a note by default and a match by path.
        out = self.cli("overlap", "--peer", "--precise", "--target", "peer", "--", "a b")
        self.assertIn("0 overlap", out)
        self.assertIn("path-only note", out)
        self.assertIn("1 overlap", self.cli("overlap", "--by-path", "--peer", "--precise",
                                            "--target", "peer", "--", "a b"))

    def test_precise(self):
        (self.two/"a b").write_text("incoming\n")
        command("git", "-C", self.two, "commit", "-qam", "incoming")
        before = self.git("rev-parse", "HEAD")
        (self.one/"a b").write_text("working\n")
        index = (self.one/".git/index").read_bytes()
        out = self.cli("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertRegex(out, r"Conflict 'a b'  1-\d+")
        self.assertEqual(index, (self.one/".git/index").read_bytes())
        self.assertEqual(before, self.git("rev-parse", "HEAD"))
        self.git("commit", "-qam", "local")
        self.assertIn("1 conflicting", self.cli("overlap", "--precise", "--head", "peer"))
        self.assertIn("0 conflicting", self.cli("overlap", "--precise", "--head", "main"))
        (self.one/"new file").write_text("one")
        (self.two/"new file").write_text("two")
        command("git", "-C", self.two, "add", ".")
        command("git", "-C", self.two, "commit", "-qm", "new")
        self.assertIn("2 conflicting", self.cli("overlap", "--precise", "--target", "peer"))

    def test_semantic(self):
        (self.two/"incoming").write_text("merged")
        command("git", "-C", self.two, "add", ".")
        command("git", "-C", self.two, "commit", "-qm", "incoming")
        (self.one/"local").write_text("working")
        script = ("from pathlib import Path; assert Path('incoming').read_text()=='merged'; "
                  "assert Path('local').read_text()=='working'; Path('local').write_text('test')")
        out = self.cli("overlap", "--target", "peer", "--semantic", sys.executable, "-c", script)
        self.assertIn("Semantic check passed", out)
        self.assertFalse((self.one/"incoming").exists())
        self.assertEqual((self.one/"local").read_text(), "working")
        self.cli("overlap", "--semantic", sys.executable, "-c", "exit(7)", code=3)
        (self.one/"incoming").write_text("conflict")
        self.cli("overlap", "--target", "peer", "--semantic", "never-run", code=2)

    def test_before_write(self):
        (self.two/"a b").write_text("change")
        out = self.cli("before-write", "a b", "--lines", "1-1", "--check", code=2)
        self.assertIn("1 intersecting hunk pair", out)
        self.assertIn("0 intersecting hunk pair", self.cli("before-write", "a b", "--lines", "3-4"))
        self.cli("before-write", "../outside", code=1)

    def code(self, *edits):
        """Commit a 60-line file in both checkouts, then edit it in each as given."""
        (self.one/"code").write_text("".join(f"line {n}\n" for n in range(1, 61)))
        self.git("add", "code")
        self.git("commit", "-qm", "code")
        command("git", "-C", self.two, "merge", "-q", "--ff-only", "main")
        for root, number, text in edits:
            lines = (root/"code").read_text().splitlines(True)
            lines[number-1] = text+"\n"
            (root/"code").write_text("".join(lines))

    def test_distant_edits_are_not_overlaps(self):
        self.code((self.one, 2, "mine"), (self.two, 50, "theirs"))
        out = self.cli("overlap", "--peer", self.two, "--check")
        self.assertIn("0 overlap", out)
        out = self.cli("overlap", "--peer", self.two, "--by-path", "--check", code=2)
        self.assertIn("1 overlap", out)
        self.assertIn("0 intersecting hunk pair", self.cli("before-write", "code", "--check"))
        self.assertIn("1 peer path match", self.cli("before-write", "code", "--by-path", code=0))
        self.cli("before-write", "code", "--by-path", "--check", code=2)

    def test_touching_and_overlapping_edits_are_overlaps(self):
        self.code((self.one, 2, "mine"), (self.two, 3, "theirs"))
        out = self.cli("overlap", "--peer", self.two, "--check", code=2)
        self.assertIn("yours lines 2-2; theirs lines 3-3", out)
        (self.two/"code").write_text((self.two/"code").read_text().replace("theirs", "line 3"))
        self.assertIn("0 overlap", self.cli("overlap", "--peer", self.two, "--check"))
        data = json.loads(self.cli("overlap", "--peer", self.two, "--json"))
        self.assertEqual((data["paths"], data["scan"]), ([], "hunks"))

    def functions(self, mine, theirs):
        """Commit a Python file of three functions, then edit one line in each checkout."""
        body = "".join(f"def f{n}():\n    a = {n}\n    b = {n}\n    return a + b\n\n" for n in (1, 2, 3))
        (self.one/"m.py").write_text(body)
        self.git("add", "m.py")
        self.git("commit", "-qm", "m")
        command("git", "-C", self.two, "merge", "-q", "--ff-only", "main")
        for root, line in ((self.one, mine), (self.two, theirs)):
            lines = (root/"m.py").read_text().splitlines(True)
            lines[line-1] = f"    # {root.name}\n"
            (root/"m.py").write_text("".join(lines))

    @unittest.skipUnless(swai["symbol_parser"](".py"), "tree-sitter with the Python grammar is not installed")
    def test_symbols(self):
        self.functions(2, 4)             # two lines of f1, one clean line apart
        self.assertIn("0 overlap", self.cli("overlap", "--peer", self.two, "--check"))
        out = self.cli("overlap", "--peer", self.two, "--symbols", "--check", code=2)
        self.assertIn("in function f1", out)
        self.assertEqual(json.loads(self.cli("overlap", "--peer", self.two, "--symbols", "--json"))["scan"],
                         "symbols")
        self.assertIn("1 intersecting", self.cli("before-write", "m.py", "--symbols"))
        self.assertIn("0 intersecting", self.cli("before-write", "m.py"))

    @unittest.skipUnless(swai["symbol_parser"](".py"), "tree-sitter with the Python grammar is not installed")
    def test_symbols_in_different_functions(self):
        self.functions(2, 9)             # f1 against f2
        self.assertIn("0 overlap", self.cli("overlap", "--peer", self.two, "--symbols", "--check"))

    def test_symbols_without_tree_sitter(self):
        args = type("Args", (), {"symbols": True})()
        with patch("importlib.util.find_spec", return_value=None):
            self.assertFalse(swai["wants_symbols"](args))
        spans = [(1, 3, b"x")]
        self.assertEqual(swai["widen"](spans, []), spans)
        self.assertEqual(swai["widen"]([(2, 3, b"x"), (7, 7, b"y")], [(1, 4, "function f"), (10, 12, "function g")]),
                         [(0, 4, None, "function f"), (7, 7, b"y")])

    def test_identical_changes_are_not_overlaps(self):
        self.code((self.one, 5, "same"), (self.two, 5, "same"))
        for root in (self.one, self.two):
            (root/"added").write_text("identical")
        self.assertIn("0 overlap", self.cli("overlap", "--peer", self.two, "--check"))
        self.assertIn("2 overlap", self.cli("overlap", "--peer", self.two, "--by-path"))
        (self.two/"code").write_text((self.two/"code").read_text().replace("same", "other"))
        self.assertIn("1 overlap", self.cli("overlap", "--peer", self.two, "--check", code=2))

    def test_committed_peer_hunks(self):
        self.code((self.one, 2, "mine"))
        lines = (self.two/"code").read_text().splitlines(True)
        lines[49] = "theirs\n"
        (self.two/"code").write_text("".join(lines))
        command("git", "-C", self.two, "commit", "-qam", "far")
        self.assertIn("0 overlap", self.cli("overlap", "--target", "peer", "--check"))
        self.assertIn("1 overlap", self.cli("overlap", "--target", "peer", "--by-path"))
        lines[1] = "theirs\n"
        (self.two/"code").write_text("".join(lines))
        command("git", "-C", self.two, "commit", "-qam", "near")
        out = self.cli("overlap", "--target", "peer", "--check", code=2)
        self.assertIn("recent commits on peer", out)

    def test_planned_lines(self):
        self.code((self.two, 10, "theirs"))
        self.assertIn("1 overlap", self.cli("overlap", "--peer", self.two, "--", "code:9-11"))
        self.assertIn("0 overlap", self.cli("overlap", "--peer", self.two, "--", "code:30-31"))
        out = self.cli("overlap", "--peer", self.two, "--", "code")
        self.assertIn("note: your lines are unknown, theirs lines 10-10", out)
        self.cli("overlap", "--peer", self.two, "--check", "--", "code")
        self.assertIn("1 intersecting", self.cli("before-write", "code", "--lines", "10-12"))

    def test_spans(self):
        pairs, spans = swai["span_pairs"], swai["line_span"]
        self.assertEqual(spans(3, 3), (2, 5))
        self.assertEqual(spans(5, 0), (5, 5))
        self.assertEqual(pairs([(2, 5)], [(5, 7)]), 1)   # adjacent lines touch
        self.assertEqual(pairs([(2, 5)], [(6, 7)]), 0)   # one clean line between
        self.assertEqual(pairs([(5, 5)], [(2, 5)]), 1)   # insertion after a changed block
        self.assertEqual(pairs([(2, 3), (10, 12)], [(1, 2), (11, 11), (30, 31)]), 2)
        self.assertEqual(pairs(None, [(1, 2)]), 1)
        self.assertEqual(pairs(None, []), 0)
        self.assertEqual(pairs(None, None), 1)
        self.assertEqual(pairs([], None), 0)
        self.assertEqual(swai["parse_planned"](["a:2-4", "b", "c:9-3"]),
                         {b"a": (1, 4), b"b": None, b"c:9-3": None})

    def test_spans_against_merge_tree(self):
        import random
        rng = random.Random(3)
        original = [f"line {n}\n" for n in range(1, 25)]
        (self.one/"f").write_text("".join(original))
        self.git("add", "f")
        self.git("commit", "-qm", "f")
        origin = self.git("rev-parse", "HEAD").strip()
        agree = 0
        for trial in range(80):
            tips = []
            for name in ("left", "right"):
                lines = list(original)
                at, count = rng.randrange(len(lines)), rng.randint(1, 3)
                kind = rng.choice(("change", "insert", "delete"))
                if kind == "change":
                    lines[at:at+count] = [f"{name} {trial}\n"]*count
                elif kind == "insert":
                    lines[at:at] = [f"{name} {trial}\n"]*count
                else:
                    del lines[at:at+count]
                command("git", "-C", self.one, "checkout", "-q", "--detach", origin)
                (self.one/"f").write_text("".join(lines))
                self.git("commit", "-qam", name)
                tips.append(self.git("rev-parse", "HEAD").strip())
            merge = subprocess.run(["git", "-C", self.one, "merge-tree", "--write-tree", *tips],
                                   capture_output=True)
            sides = [swai["diff_spans"](self.one, origin, tip, "f") for tip in tips]
            agree += (merge.returncode == 1) == bool(swai["span_pairs"](*sides))
        self.assertEqual(agree, 80)

    def test_planned_path(self):
        (self.two/"[literal]").touch()
        (self.two/"l").touch()
        out = self.cli("overlap", "--by-path", "--peer", "--", "[literal]")
        self.assertIn("'two'  '[literal]'", out)
        self.assertIn("1 overlap", out)
        self.assertIn("0 overlap", self.cli("overlap", "--by-path", "--", "[literal]"))
        out = self.cli("overlap", "--peer", "--", "[literal]")
        self.assertIn("0 overlap", out)
        self.assertIn("1 path-only note", out)

    def test_picked_commits_skip_unselected_conflicting_ancestor(self):
        for root in (self.one, self.two):
            (root/"a b").write_text(root.name)
            command("git", "-C", root, "commit", "-qam", root.name)
        parent = self.git("rev-parse","peer").strip()
        (self.two/"new").write_text("addition")
        command("git","-C",self.two,"add","new")
        command("git","-C",self.two,"commit","-qm","addition")
        tip = self.git("rev-parse","peer").strip()
        def preview(picks):
            with patch.dict(os.environ,SWAI_EVENT="integration",SWAI_PICK_COMMITS=picks):
                return self.cli("overlap","--precise","--target","main","--head",tip)
        self.assertIn("Conflict",preview(""))
        self.assertIn("0 conflicting",preview(tip))
        self.assertIn("Conflict",preview(parent+" "+tip))
        self.assertEqual(self.git("status","--porcelain").strip(),"")
        self.git("cherry-pick",tip)
        self.assertEqual((self.one/"new").read_text(),"addition")

    def test_exact_train_pairs(self):
        for root in (self.one, self.two):
            (root/"a b").write_text(root.name)
            command("git", "-C", root, "commit", "-qam", root.name)
        base = self.git("rev-parse","main").strip()
        head = self.git("rev-parse","peer").strip()
        def preview(event):
            with patch.dict(os.environ,SWAI_EVENT=event):
                return self.cli("overlap","--precise","--target",base,"--head",head[:10])
        self.assertIn("Advisory",preview("train"))
        self.assertNotIn("Conflict",preview("train"))
        self.assertIn("Conflict",preview("integration"))
        self.assertIn("No new alert",preview("integration"))
        rows = [json.loads(line) for line in swai["log_path"]().read_text().splitlines()]
        self.assertEqual(len(rows),4)
        actual = dict(kind="merge",branch="other-name",head=head,base=base,
                      time=rows[-1]["time"]+1,conflict_paths=["a b"])
        measure = swai["integration_summary"]
        self.assertEqual(measure(rows,[dict(actual,base=head)])["matched"],0)
        self.assertEqual(measure(rows,[dict(actual,time=1)])["matched"],0)
        self.assertEqual(measure(rows[:2],[actual])["matched"],0)
        result = measure(rows,[actual,actual])
        self.assertEqual((result["matched"],result["true"],result["duplicates"]),(1,1,1))
        self.assertEqual(result["precision"],1)
        self.assertEqual(measure(rows,[dict(actual,conflict_paths=[])])["false"],1)

    def test_report(self):
        for root in (self.one, self.two):
            (root/"a b").write_text(root.name)
            (root/"added").write_text("identical")
        command(CLI, "-C", self.two, "overlap", "--peer", "--by-path", "--check", code=2)
        log = swai["log_path"]()
        row = json.loads(log.read_text())
        self.assertEqual(row["branch"], "peer")
        self.assertEqual(row["paths"], ["a b", "added"])
        self.assertTrue(row["complete"])
        self.assertEqual(row["committer_time"], int(self.git("show", "-s", "--format=%ct", "peer")))
        row["time"] -= 10
        log.write_text(json.dumps(row)+"\n")
        for root in (self.one, self.two):
            command("git", "-C", root, "add", ".")
            command("git", "-C", root, "commit", "-qm", root.name)
        command("git", "-C", self.one, "merge", "peer", code=1)
        self.git("add", "a b")
        self.git("commit", "-qm", "resolved")
        with log.open("a") as out:
            for branch in ("unrelated", "peer"):
                print(json.dumps(dict(kind="merge", ts=row["time"]+5, branch=branch,
                                      repository=row["repository"], conflicts=["a b"])), file=out)
        result = self.cli("report", "--since", "24h")
        self.assertIn("actual conflicting paths 2, warned beforehand 1", result)
        self.assertIn("Train false alarms 1, unmatched warnings 0", result)
        self.assertIn("Median advance warning 5.0 s", result)
        self.assertIn("uncommitted moot rate 1/2 (50.0%)", result)
        with log.open("w") as out:
            print(json.dumps(row), file=out)
            print(json.dumps(dict(kind="merge", ts=row["time"]+8, branch="peer",
                                  repository=row["repository"], conflicts=[], rebased=True)), file=out)
        self.assertIn("Possible conflicts avoided 1", self.cli("report"))
        self.assertIn("2 path warnings", result)
        self.assertIn("1 conflicting paths in Git replay, 1 warned", result)
        self.assertIn("false alarms 1, unmatched warnings 0", result)
        row["time"] -= 90000
        log.write_text(json.dumps(row)+"\n")
        self.assertIn("0 runs", self.cli("report"))
        self.cli("report", "--since", "0h", code=1)

    def test_committed_peer(self):
        (self.two/"a b").write_text("peer")
        command("git", "-C", self.two, "commit", "-qam", "peer")
        self.assertIn("1 intersecting", self.cli("before-write", "a b", "--lines", "1-1", "--check", code=2))

    def test_invalid_option(self):
        self.cli("overlap", "--invalid-option", code=1)

    def test_deleted_target(self):
        self.git("branch", "gone")
        self.git("branch", "-D", "gone")
        result = subprocess.run([CLI, "-C", self.one, "overlap", "--target", "gone",
                                 "--precise", "--check"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("fatal:", result.stderr)
        self.assertNotIn("('git',", result.stderr)

    def test_autocrlf(self):
        self.git("config", "core.autocrlf", "true")
        path = self.one/"f.txt"
        path.write_text("a\nb\nc\nd\ne\nf\ng\nh\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        command("git", "-C", self.two, "merge", "--ff-only", "main")
        (self.two/path.name).write_bytes(b"A\r\nb\r\nc\r\nd\r\ne\r\nf\r\ng\r\nh\r\n")
        command("git", "-C", self.two, "commit", "-qam", "first")
        path.write_bytes(b"a\r\nb\r\nc\r\nd\r\ne\r\nf\r\ng\r\nH\r\n")
        self.cli("overlap", "--precise", "--target", "peer", "--check")
        self.git("commit", "-qam", "last")
        self.git("merge", "--no-edit", "peer")

    def test_master_json(self):
        self.git("branch", "-m", "master")
        self.assertIn("0 conflicting", self.cli("overlap", "--precise"))
        self.assertIn("0 merges", self.cli("report"))
        for args in (("overlap", "--precise"), ("report",), ("before-write", "a b")):
            self.assertIsInstance(json.loads(self.cli(*args, "--json")), dict)

    def test_semantic_check_flag(self):
        self.cli("overlap", "--semantic", sys.executable, "-c",
                 "import sys; assert len(sys.argv)==1", "--check")

    def test_store_commands_moved(self):
        """swai-store owns the storage commands; the old names still run with a note."""
        # The export bumps the version, so read it from the tool rather than pinning it.
        version = command(CLI, "--version").split()[-1]
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertIn(f"swai-store {version}", command(STORE, "--version"))
        self.assertIn(f"swai-store {version}", command(CLI, "store", "--version"))
        self.assertNotIn("backup", command(CLI, "--help").split("commands:")[1].split("examples:")[0])
        self.assertIn("backup", command(STORE, "--help"))
        self.assertNotIn("overlap", command(STORE, "--help").split("commands:")[1].split("examples:")[0])
        env = dict(os.environ, SWAI_BACKUP_DIR=str(self.two/"vault"), SWAI_RCLONE_REMOTE="")
        def run(tool, **extra):
            return subprocess.run([tool, "-C", self.one, "backup"], capture_output=True, text=True,
                                  env=dict(env, **extra))
        old = run(CLI)
        self.assertEqual(old.returncode, 0, old.stderr)
        self.assertIn("deprecated", old.stderr)
        self.assertIn("swai-store backup", old.stderr)
        quiet = run(CLI, SWAI_NO_DEPRECATION_NOTE="1")
        self.assertEqual((quiet.returncode, quiet.stderr), (0, ""))
        new = run(STORE)
        self.assertEqual((new.returncode, new.stderr), (0, ""))
        self.assertIn("backup", command(CLI, "store", "--help"))

    def test_missing_helper(self):
        # The archive helper missing: the store says what to install.
        folder = self.two/"bin"
        folder.mkdir()
        for name in (CLI.name, STORE.name):
            shutil.copy2(CLI.with_name(name), folder/name)
        result = subprocess.run([folder/STORE.name, "-C", self.one, "backup"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("install", result.stderr)
        self.assertIn("swai-archive", result.stderr)

    def test_core_runs_without_the_store(self):
        """The core program alone: checks work, storage commands say what to install."""
        folder = self.two/"core-only"
        folder.mkdir()
        script = folder/CLI.name
        shutil.copy2(CLI, script)
        env = dict(os.environ, PATH=os.defpath, SWAI_NO_DEPRECATION_NOTE="")
        env.pop("SWAI_STORE", None)

        def swai(*args):
            return subprocess.run([sys.executable, script, "-C", self.one, *args], capture_output=True,
                                  text=True, env=env)
        self.assertEqual(swai("overlap", "--target", "main").returncode, 0)
        self.assertEqual(swai("claim", "list").returncode, 0)
        warm = swai("warm", self.one, self.two)
        self.assertEqual(warm.returncode, 1)   # not a Unity project, but not a storage failure either
        for command in (("backup",), ("restore", "a", "b"), ("clone", "x"), ("dedupe", "y"), ("store", "backup")):
            result = swai(*command)
            self.assertEqual(result.returncode, 1, command)
            self.assertIn("swai-store add-on", result.stderr)
            self.assertIn("not installed", result.stderr)
            self.assertNotIn("deprecated", result.stderr)
            self.assertEqual(result.stdout, "")
        # No storage code is loaded or even named by the core's imports.
        code = script.read_text()
        for stored in ("def dedupe(", "def block_clone(", "def backup(", "def restore(", "def clone("):
            self.assertNotIn(stored, code)

    def test_core_hands_commands_to_a_program_on_path(self):
        """A swai-store program elsewhere (a zipapp, another environment) still serves swai backup."""
        folder = self.two/"core-only"
        folder.mkdir()
        script = folder/CLI.name
        shutil.copy2(CLI, script)
        (folder/"elsewhere").mkdir()
        fake = folder/"elsewhere/swai-store"
        fake.write_text("#!/bin/sh\necho \"store got: $@\"\nexit 3\n")
        fake.chmod(0o755)
        for argv in (["backup", "--keep", "2"], ["store", "backup", "--keep", "2"]):
            result = subprocess.run([sys.executable, script, "-C", self.one, *argv], capture_output=True,
                                    text=True, env=dict(os.environ, SWAI_STORE=str(fake)))
            self.assertEqual(result.returncode, 3)
            self.assertIn("store got: -C", result.stdout)
            self.assertIn("backup --keep 2", result.stdout)

    def test_validate_all_dedupe_roots(self):
        from types import SimpleNamespace
        bad = self.two/"sub"
        bad.mkdir()
        args = SimpleNamespace(apply=True, peers=[self.two, bad], minimum=65536)
        with patch.dict(store["dedupe"].__globals__, fs=lambda p: "xfs",
                        backup=lambda *a: self.fail("premature backup")):
            with self.assertRaises(ValueError):
                store["dedupe"](self.one, args)

    def test_log_rotation(self):
        self.cli("overlap")
        log = swai["log_path"]()
        with log.open("ab") as out:
            out.truncate(10*1024**2)
        self.cli("overlap")
        self.assertTrue(Path(str(log)+".1").exists())

    def test_scripts_use_python3_fallback(self):
        import re
        root = Path(__file__).resolve().parent
        for name in ("experiments/review_replay.sh", "examples/demo/run-demo.sh"):
            text = (root/name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"^\s*python\s", text, re.M), name)

    def test_report_only(self):
        config = (self.one/".git/config").read_bytes()
        self.assertIn("Proposal only", self.cli("merge-setup"))
        self.assertIn("2 registered", self.cli("status"))
        self.assertEqual(config, (self.one/".git/config").read_bytes())

    def test_dedupe(self):
        self.assertIn("80000 bytes", self.store("dedupe", self.two))
        if swai["fs"](self.one) == "ext4":
            self.store("dedupe", self.two, "--apply", code=1)
        self.assertFalse(os.path.samefile(self.one/"a b", self.two/"a b"))
        (self.two/"a b").write_text("changed")
        self.assertIn("0 candidates", self.store("dedupe", self.two))
        self.assertEqual((self.one/"a b").stat().st_size, 80000)

    def test_portable(self):
        vault = self.two/".vault"
        dest = self.two/"restored"
        (self.one/"a b").write_text("staged")
        self.git("add", "a b")
        (self.one/"a b").write_text("uncommitted")
        (self.one/"untracked").write_text("extra")
        with patch.dict(os.environ, SWAI_BACKUP_DIR=str(vault), SWAI_RCLONE_REMOTE=""):
            archive = Path(self.store("backup").strip())
        self.assertIn("Dry run", self.store("restore", archive, dest))
        self.assertFalse(dest.exists())
        self.store("restore", archive, dest, "--apply")
        self.assertEqual((dest/"a b").read_text(), "uncommitted")
        self.assertEqual(command("git", "-C", dest, "show", ":a b"), "staged")
        self.assertEqual((dest/"untracked").read_text(), "extra")
        self.store("restore", archive, dest, "--apply", code=1)
        archive.write_bytes(b"bad")
        self.store("restore", archive, self.two/"corrupt", "--apply", code=1)
        self.assertFalse((self.two/"corrupt").exists())

    def test_backup_failure_prevents_ioctl(self):
        from types import SimpleNamespace
        args = SimpleNamespace(apply=True, peers=[self.two], minimum=65536)
        with patch.dict(store["dedupe"].__globals__, fs=lambda p: "xfs"), \
                patch.dict(os.environ, SWAI_BACKUP_DIR=str(self.one/"bad")), \
                patch("fcntl.ioctl") as ioctl:
            with self.assertRaises(ValueError):
                store["dedupe"](self.one, args)
            ioctl.assert_not_called()

    def test_range(self):
        offsets = []
        def kernel(fd, op, buf, mutable):
            offsets.append(struct.unpack_from("=Q", buf)[0])
            struct.pack_into("=Qi", buf, 40, 4096, int(len(offsets) == 3))
        with patch("fcntl.ioctl", kernel):
            self.assertEqual(store["share"](5, 6, 16384), 8192)
        self.assertEqual(offsets, [0, 4096, 8192])
