"""The Homebrew formula template and the script that renders it for a release."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import update_formula

ROOT = Path(__file__).resolve().parent
FORMULA = ROOT/"packaging/homebrew/Formula/swai.rb"
DIGEST = "ab"*32
STORE_DIGEST = "12"*32
SUMS = (f"{'cd'*32}  swai-linux-x86_64\n{DIGEST}  swai.pyz\n{STORE_DIGEST}  swai-store.pyz\n"
        f"{'ef'*32}  AGENTS.md\n")


def cli_version():
    text = next(p for p in (ROOT/"swai", ROOT/"swai") if p.exists()).read_text(encoding="utf-8")
    return re.search(r'"swai (\d+\.\d+\.\d+)"', text.replace("swai", "swai"))[1]


class FormulaTemplateTests(unittest.TestCase):
    def setUp(self):
        self.text = FORMULA.read_text(encoding="utf-8")

    def test_template_matches_this_version(self):
        version = cli_version()
        self.assertIn(f"/releases/download/v{version}/swai.pyz", self.text)
        self.assertIn(f"/releases/download/v{version}/swai-store.pyz", self.text)

    def test_has_what_brew_audit_expects(self):
        for needle in ('desc "', 'homepage "https://github.com/', 'license "Apache-2.0"',
                       'depends_on "git"', "  test do\n", "class Swai < Formula"):
            self.assertIn(needle, self.text)
        self.assertNotIn("\n  version ", self.text)  # brew reads it from the URL
        self.assertLess(len(re.search(r'desc "(.*)"', self.text)[1]), 80)
        self.assertIsNone(re.search(r'desc "(?i:an?|the|swai)\b', self.text))
        # One url and checksum for swai.pyz, one pair inside the swai-store resource.
        self.assertEqual(self.text.count("\n  url "), 1)
        self.assertEqual(self.text.count("\n  sha256 "), 1)
        self.assertEqual(self.text.count("\n    url "), 1)
        self.assertEqual(self.text.count("\n    sha256 "), 1)
        self.assertIn('resource "swai-store" do', self.text)

    def test_installs_both_commands_and_runs_the_same_checks(self):
        self.assertIn('(bin/"swai")', self.text)
        self.assertIn('(bin/"swai-store")', self.text)
        # The core program holds no storage code: swai-store is its own zipapp, and swai finds it.
        self.assertRegex(self.text, r'swai-store\.pyz" "\$@"')
        self.assertRegex(self.text, r'SWAI_STORE="#\{bin\}/swai-store" exec .*swai\.pyz" "\$@"')
        self.assertIn("--check", self.text)

    def test_python_dependency_is_one_version(self):
        versions = set(re.findall(r"python@(3\.\d+)", self.text)) | set(re.findall(r"python(3\.\d+)\"", self.text))
        self.assertEqual(len(versions), 1, versions)
        self.assertGreaterEqual(tuple(map(int, versions.pop().split("."))), (3, 10))

    def test_brew_style_rules_we_can_check_without_brew(self):
        # Rules from rubocop-homebrew and Homebrew's .rubocop.yml, checked by hand.
        lines = self.text.splitlines()
        self.assertTrue(self.text.endswith("}\n") or self.text.endswith("end\n"))
        for number, line in enumerate(lines, 1):
            self.assertLessEqual(len(line), 118, f"line {number} is too long")
            self.assertEqual(line, line.rstrip(), f"trailing space on line {number}")
            self.assertNotIn("\t", line)
        # Homebrew/FormulaPathMethods: no Formula["x"].opt_bin; use formula_opt_bin("x").
        self.assertIsNone(re.search(r'Formula\[[^\]]*\]\s*\.\s*opt_', self.text))
        python = re.search(r'formula_opt_bin\("python@(3\.\d+)"\)/"python(3\.\d+)"', self.text)
        self.assertTrue(python, "expected formula_opt_bin for the python dependency")
        self.assertEqual(python[1], python[2])
        self.assertIn(f'depends_on "python@{python[1]}"', self.text)
        # Homebrew/ShellCommands: arguments of system are separate strings, no splats.
        for call in re.findall(r"^\s*system\b(.*)$", self.text, re.M):
            self.assertNotIn("*", call)
            self.assertRegex(call, r'^\s*"[^" ]+"(, "[^"]*")*$')
        # Heredocs use EOS like the rest of Homebrew; stanzas in Homebrew's order.
        self.assertEqual(set(re.findall(r"<<~(\w+)", self.text)), {"EOS"})
        order = ["desc ", "homepage ", "url ", "sha256 ", "license ", "depends_on ", "resource ", "def install",
                 "def caveats", "test do"]
        positions = [self.text.index("\n  "+word) for word in order]
        self.assertEqual(positions, sorted(positions))

    def test_brew_test_block_replayed_in_a_clean_directory(self):
        """Run the `test do` commands as brew test would: empty directory, empty HOME, no Git config."""
        body = self.text[self.text.index("  test do\n")+len("  test do\n"):].rsplit("  end\nend", 1)[0]
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            shim = base/"bin"
            shim.mkdir()
            # The same two programs the formula installs: swai (which finds swai-store) and swai-store.
            store = next(p for p in (ROOT/"swai-store", ROOT/"swai-store") if p.exists())
            (shim/"swai").write_text(f'#!/bin/sh\nSWAI_STORE="{shim/"swai-store"}" exec "{sys.executable}" "{ROOT/"swai"}" "$@"\n')
            (shim/"swai-store").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{store}" "$@"\n')
            for name in ("swai", "swai-store"):
                (shim/name).chmod(0o755)
            testpath = base/"testpath"
            testpath.mkdir()
            (base/"home").mkdir()
            env = {"PATH": str(shim)+":/usr/bin:/bin", "HOME": str(base/"home"), "GIT_CONFIG_NOSYSTEM": "1",
                   "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"}
            if not (ROOT/"swai").exists():  # the private checkout names the script swai
                self.skipTest("swai script not found")
            ruby = lambda text: text.replace("#{bin}", str(shim)).replace("#{version}", cli_version())
            steps = 0
            for line in body.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                steps += 1
                if match := re.fullmatch(r'assert_match "([^"]*)", shell_output\("([^"]*)"(?:, (\d))?\)', line):
                    run = subprocess.run(ruby(match[2]), shell=True, cwd=testpath, env=env, text=True,
                                         capture_output=True)
                    self.assertEqual(run.returncode, int(match[3] or 0), (line, run.stdout, run.stderr))
                    self.assertIn(ruby(match[1]), run.stdout, line)
                elif match := re.fullmatch(r"system ((?:\"[^\"]*\"(?:, )?)+)", line):
                    args = re.findall(r'"([^"]*)"', match[1])
                    run = subprocess.run(args, cwd=testpath, env=env, text=True, capture_output=True)
                    self.assertEqual(run.returncode, 0, (line, run.stderr))
                elif match := re.fullmatch(r'\(testpath/"([^"]+)"\)\.write "([^"]*)"', line):
                    # Homebrew's Pathname#write raises "Will not overwrite" for an existing file.
                    self.assertFalse((testpath/match[1]).exists(), "Pathname#write would not overwrite: "+line)
                    (testpath/match[1]).write_text(match[2].replace("\\n", "\n"))
                elif match := re.fullmatch(r'File\.write\(testpath/"([^"]+)", "([^"]*)"\)', line):
                    (testpath/match[1]).write_text(match[2].replace("\\n", "\n"))
                else:
                    self.fail("the replay does not understand: "+line)
            self.assertGreater(steps, 10)

    @unittest.skipUnless(shutil.which("ruby"), "ruby is not installed")
    def test_ruby_syntax(self):
        subprocess.run(["ruby", "-c", str(FORMULA)], check=True, capture_output=True)


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.template = FORMULA.read_text(encoding="utf-8")

    def test_sets_url_and_checksum_only(self):
        text = update_formula.render(self.template, "v0.4.2", SUMS)
        self.assertIn('url "https://github.com/twest0001/swai/releases/download/v0.4.2/swai.pyz"', text)
        self.assertIn(f'sha256 "{DIGEST}"', text)
        self.assertIn('formula_opt_bin("python@', text)
        self.assertEqual(len(text.splitlines()), len(self.template.splitlines()))
        old, new = self.template.splitlines(), text.splitlines()
        self.assertEqual(sum(a != b for a, b in zip(old, new)), 4)
        self.assertIn('url "https://github.com/twest0001/swai/releases/download/v0.4.2/swai-store.pyz"', text)
        self.assertIn(f'sha256 "{STORE_DIGEST}"', text)

    def test_local_url_for_testing(self):
        text = update_formula.render(self.template, "v0.1.0", SUMS, "file:///tmp/dist/swai.pyz",
                                     "file:///tmp/dist/swai-store.pyz")
        self.assertIn('url "file:///tmp/dist/swai.pyz"', text)
        self.assertIn('url "file:///tmp/dist/swai-store.pyz"', text)

    def test_rendering_twice_is_stable(self):
        once = update_formula.render(self.template, "v0.4.2", SUMS)
        self.assertEqual(update_formula.render(once, "v0.4.2", SUMS), once)

    def test_rejects_candidates_and_odd_tags(self):
        for tag in ("v0.1.0-rc.1", "0.1.0", "v0", "v0.1.0 ", "v0.1.0\nx"):
            with self.assertRaises(ValueError, msg=tag):
                update_formula.render(self.template, tag, SUMS)

    def test_checksum_must_be_present_once_and_valid(self):
        for sums in ("", f"{'ab'*32}  swai-macos-arm64\n", f"{DIGEST}  swai.pyz\n{DIGEST}  swai.pyz\n",
                     "abc  swai.pyz\n", f"{'zz'*32}  swai.pyz\n",
                     f"{DIGEST}  swai.pyz\n",   # no swai-store.pyz line
                     f"{DIGEST}  swai.pyz\n{STORE_DIGEST}  swai-store.pyz\n{STORE_DIGEST}  swai-store.pyz\n"):
            with self.assertRaises(ValueError, msg=sums):
                update_formula.render(self.template, "v0.1.0", sums)
        self.assertEqual(update_formula.checksum(f"{DIGEST.upper()} *swai.pyz\n"), DIGEST)

    def test_unsafe_url_and_broken_template(self):
        for url in ('https://x/"; system "id', "https://x/#{1}", "https://x/\n"):
            with self.assertRaises(ValueError, msg=url):
                update_formula.render(self.template, "v0.1.0", SUMS, url)
        with self.assertRaises(ValueError):
            update_formula.render("class Swai < Formula\nend\n", "v0.1.0", SUMS)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = Path(folder)/"SHA256SUMS"
            sums.write_text(SUMS)
            out = Path(folder)/"tap/Formula/swai.rb"
            def run(*args):
                return subprocess.run([sys.executable, str(ROOT/"tools/update_formula.py"), *args],
                                      capture_output=True, text=True)
            printed = run("v0.1.0", str(sums))
            self.assertEqual(printed.returncode, 0, printed.stderr)
            self.assertIn(DIGEST, printed.stdout)
            self.assertEqual(run("v0.1.0", str(sums), "--out", str(out)).returncode, 0)
            self.assertEqual(out.read_text(), printed.stdout)
            bad = run("v0.1.0-rc.1", str(sums))
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("update_formula:", bad.stderr)


class WorkflowTests(unittest.TestCase):
    def test_release_ignores_the_moving_major_tag(self):
        text = (ROOT/".github/workflows/release.yml").read_text(encoding="utf-8")
        patterns = re.findall(r"'([^']+)'", re.search(r"^    tags: \[(.*)\]$", text, re.M)[1])
        # GitHub filter patterns: * is any run of characters except /, + repeats the previous one.
        def glob(pattern):
            # [0-9] and + pass through, * is any run except /, everything else is literal.
            return re.compile(re.sub(r"\\\[0\\-9\\\]", "[0-9]", re.escape(pattern))
                              .replace(r"\+", "+").replace(r"\*", "[^/]*"))
        regexes = [glob(p) for p in patterns]
        def starts(tag):
            return any(r.fullmatch(tag) for r in regexes)
        for tag in ("v0.1.0", "v0.1.12", "v1.20.3", "v0.1.0-rc.1"):
            self.assertTrue(starts(tag), tag)
        for tag in ("v0", "v1", "v0.1", "v0.1.0"+".1", "latest", "v0.1.0-beta"):
            self.assertFalse(starts(tag), tag)

    def test_release_attaches_the_formula_and_ci_builds_it(self):
        release = (ROOT/".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn("tools/update_formula.py", release)
        self.assertIn("dist/swai.rb", release)
        ci = (ROOT/".github/workflows/ci.yml").read_text(encoding="utf-8")
        for needle in ("  homebrew:\n", "runs-on: macos-latest", "brew audit --strict", "brew install --build-from-source",
                       "brew test"):
            self.assertIn(needle, ci)
        self.assertIn("brew trust --formula local/swai/swai", ci)
        self.assertNotIn("brew style local/swai\n", ci)
        # Without the API the runner cannot find shellcheck (brew style) or python@3.13.
        self.assertNotIn("HOMEBREW_NO_INSTALL_FROM_API", ci)

    def test_publish_uses_trusted_publishing_on_release(self):
        text = (ROOT/".github/workflows/publish.yml").read_text(encoding="utf-8")
        for needle in ("release:\n    types: [published]", "environment: pypi", "id-"+"token"+": write",
                       "pypa/gh-action-pypi-publish@release/v1", "twine check --strict", "--sdist --wheel"):
            self.assertIn(needle, text)
        self.assertNotIn("password", text)
        self.assertNotIn("secrets.", text)


if __name__ == "__main__":
    unittest.main()
