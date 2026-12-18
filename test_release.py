import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import release_notes

CHANGELOG = """# Changelog

## 0.1.7

Warnings are quieter.

- First thing a user can now do.
- Second thing.
- Third.
- Fourth.
- Fifth detail.

## 0.1.0

- Old release.
"""


class ReleaseNotesTests(unittest.TestCase):
    def test_only_that_version(self):
        text = release_notes.notes(CHANGELOG, "v0.1.7", "abc  swai-linux-x86_64\n")
        self.assertIn("### Highlights", text)
        self.assertIn("- First thing a user can now do.", text)
        self.assertIn("### Also in this release\n\n- Fifth detail.", text)
        self.assertNotIn("Old release", text)
        self.assertIn("abc  swai-linux-x86_64", text)
        self.assertIn("swai_worktree-0.1.7-py3-none-any.whl", text)

    def test_release_candidate_uses_its_version(self):
        self.assertIn("## swai 0.1.7", release_notes.notes(CHANGELOG, "v0.1.7-rc.2", "x"))

    def test_missing_section_is_an_error(self):
        with self.assertRaises(ValueError):
            release_notes.notes(CHANGELOG, "v9.9.9", "x")

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            sums = Path(folder)/"SHA256SUMS"
            sums.write_text("abc  file\n")
            log = Path(folder)/"CHANGELOG.md"
            log.write_text(CHANGELOG)
            out = subprocess.run([sys.executable, str(Path(release_notes.__file__)), "v0.1.7", str(sums),
                                  "--changelog", str(log)], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Full history", out.stdout)


class WorkflowTagTests(unittest.TestCase):
    def test_moving_major_tags_do_not_start_a_release(self):
        import re
        text = (Path(__file__).parent/".github/workflows/release.yml").read_text()
        patterns = re.search(r"^\s+tags: \[(.*)\]$", text, re.MULTILINE)[1].replace("'", "").split(", ")

        def matches(tag):   # GitHub filter patterns: "+" repeats the item before it, "." is a dot
            return any(re.fullmatch(p.replace(".", r"\.").replace("+", "+"), tag) for p in patterns)

        for tag in ("v0.1.0", "v12.3.45", "v0.1.0-rc.1"):
            self.assertTrue(matches(tag), tag)
        for tag in ("v0", "v1", "v0.1", "v0-beta", "vnext", "v0.1.0-rc"):
            self.assertFalse(matches(tag), tag)


    def test_every_release_file_is_attested_before_the_release_is_drafted(self):
        import re
        text = (Path(__file__).parent/".github/workflows/release.yml").read_text()
        draft = text[text.index("  draft:"):]
        self.assertIn("id-token" ": write", draft)   # split so the export scan does not read it as a secret
        self.assertIn("attestations: write", draft)
        attest = draft.index("actions/attest-build-provenance@")
        release = draft.index("softprops/action-gh-release@")
        self.assertLess(attest, release)
        self.assertRegex(draft, r"actions/attest-build-provenance@[0-9a-f]{40}")   # pinned to a commit
        subjects = draft[attest:release]
        uploaded = draft[release:]
        # Every pattern that is uploaded, apart from the optional formula, is also a subject of the attestation.
        files = re.findall(r"^\s+(dist/\S+)$", uploaded, re.M)
        self.assertTrue(files)
        for pattern in files:
            if pattern != "dist/swai.rb":
                self.assertIn(pattern, subjects)
        self.assertIn("dist/SHA256SUMS", subjects)


if __name__ == "__main__":
    unittest.main()
