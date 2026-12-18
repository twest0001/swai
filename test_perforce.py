"""Perforce awareness: files another user has opened are reported like LFS locks. Read-only, tested with a fake p4."""
import json
import os
from pathlib import Path
import runpy
import stat
import sys
import unittest
from unittest.mock import patch

import test_claims
from test_claims import CLI, command, swai

FAKE_P4 = """#!{python}
import os, sys
with open(os.environ["FAKE_P4_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
if os.environ.get("FAKE_P4_ERR"):
    sys.stderr.write(os.environ["FAKE_P4_ERR"] + "\\n")
sys.stdout.write(open(os.environ["FAKE_P4_OUT"]).read() if os.environ.get("FAKE_P4_OUT") else "")
sys.exit(int(os.environ.get("FAKE_P4_CODE", "0")))
"""


def record(path, *others, head="text", lock=False):
    """p4 -ztag fstat output for one file that others have opened, laid out as a real server prints it."""
    lines = [f"... depotFile //depot/{Path(path).name}", f"... clientFile {path}", "... isMapped ",
             f"... headType {head}"]
    for i, (who, action, change) in enumerate(others):
        lines += [f"... ... otherOpen{i} {who}", f"... ... otherAction{i} {action}", f"... ... otherChange{i} {change}"]
        if lock:
            lines.append(f"... ... otherLock{i} {who}")
    lines.append(f"... ... otherOpen {len(others)}")
    if lock:
        lines.append("... ... otherLock ")
    return "\n".join(lines) + "\n\n"


class Base(test_claims.Base):
    def setUp(self):
        super().setUp()
        self.bin = self.base/"fakebin"
        self.bin.mkdir()
        self.p4 = self.bin/"p4"
        self.p4.write_text(FAKE_P4.format(python=sys.executable))
        self.p4.chmod(self.p4.stat().st_mode | stat.S_IXUSR)
        self.log = self.base/"p4.log"
        self.out = self.base/"p4.out"
        self.env = patch.dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                              FAKE_P4_LOG=str(self.log), FAKE_P4_OUT=str(self.out), P4CLIENT="ws1")
        self.env.start()
        self.addCleanup(self.env.stop)
        for name in ("P4CONFIG", "P4PORT", "SWAI_PERFORCE", "FAKE_P4_ERR", "FAKE_P4_CODE"):
            os.environ.pop(name, None)

    def opened(self, *others, **kw):
        self.out.write_text(record(str(self.one/"code.txt"), *others, **kw))

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []


class BeforeWrite(Base):
    def test_a_file_opened_by_someone_else_is_reported_and_stops_the_edit(self):
        self.opened(("bob@ws2", "edit", "12345"))
        out = self.cli(self.one, "before-write", "code.txt", "--check", code=2)
        self.assertIn("Perforce file opened for edit by 'bob' on client 'ws2', change 12345", out)
        self.assertIn("ask them to submit or revert it before you edit", out)
        self.assertIn("1 Perforce file(s) opened by others", out)
        report = json.loads(self.cli(self.one, "before-write", "code.txt", "--json").strip().splitlines()[-1])
        self.assertEqual(report["perforce"], "ok")
        self.assertEqual(report["locks"], [dict(kind="perforce", path="code.txt", owner="bob", client="ws2",
                                                change="12345", action="edit", locked=False, exclusive=False)])

    def test_lock_and_exclusive_checkout_and_two_openers(self):
        self.opened(("bob@ws2", "edit", "default"), ("amy@ws3", "edit", "77"), head="binary+l", lock=True)
        report = self.js(self.one, "before-write", "code.txt")
        rows = report["locks"]
        self.assertEqual([r["owner"] for r in rows], ["amy", "bob"])
        self.assertTrue(all(r["locked"] and r["exclusive"] for r in rows))
        self.assertIn("Perforce file locked for edit by 'amy'", self.cli(self.one, "before-write", "code.txt"))
        self.assertIn("(exclusive checkout)", self.cli(self.one, "before-write", "code.txt"))

    def test_nothing_opened_is_quiet(self):
        self.out.write_text("")
        out = self.cli(self.one, "before-write", "code.txt", "--check")
        self.assertNotIn("Perforce", out)
        self.assertEqual(self.js(self.one, "before-write", "code.txt")["perforce"], "ok")

    def test_only_fstat_is_ever_run(self):
        self.opened(("bob@ws2", "edit", "1"))
        self.cli(self.one, "before-write", "code.txt", "--check", code=2)
        (self.one/"code.txt").write_text("changed\n")
        self.cli(self.one, "overlap", "--peer", str(self.two), code=0)
        calls = self.calls()
        self.assertTrue(calls)
        for call in calls:
            words = call.split()
            self.assertEqual(words[:2], ["-ztag", "fstat"], call)
            self.assertFalse(any(w.startswith("-") for w in words[2:]), call)
            for banned in ("edit", "lock", "unlock", "submit", "revert", "add", "delete", "sync", "reopen"):
                self.assertNotIn(banned, words, call)
        with self.assertRaises(ValueError):   # the guard itself
            with patch.dict(swai["perforce_locks"].__globals__, P4_READ_ONLY=frozenset()):
                swai["perforce_locks"](self.one, ["code.txt"])

    def test_without_perforce_settings_p4_is_not_run(self):
        os.environ.pop("P4CLIENT")
        self.opened(("bob@ws2", "edit", "1"))
        out = self.cli(self.one, "before-write", "code.txt", "--check")
        self.assertNotIn("Perforce", out)
        self.assertIsNone(self.js(self.one, "before-write", "code.txt")["perforce"])
        self.assertEqual(self.calls(), [])

    def test_p4config_file_above_the_checkout_counts(self):
        os.environ.pop("P4CLIENT")
        os.environ["P4CONFIG"] = ".p4config"
        (self.base/".p4config").write_text("P4CLIENT=ws1\n")
        self.opened(("bob@ws2", "edit", "1"))
        self.assertEqual(self.js(self.one, "before-write", "code.txt")["perforce"], "ok")
        (self.base/".p4config").unlink()
        self.assertIsNone(self.js(self.one, "before-write", "code.txt")["perforce"])

    def test_site_json_can_switch_it_on_and_the_environment_can_switch_it_off(self):
        os.environ.pop("P4CLIENT")
        site = Path(os.environ["HOME"])/".config/swai/site.json"
        site.parent.mkdir(parents=True)
        site.write_text('{"perforce": true}')
        self.opened(("bob@ws2", "edit", "1"))
        self.assertEqual(self.js(self.one, "before-write", "code.txt")["perforce"], "ok")
        os.environ["SWAI_PERFORCE"] = "off"
        self.assertIsNone(self.js(self.one, "before-write", "code.txt")["perforce"])
        os.environ.pop("SWAI_PERFORCE")
        site.write_text('{"perforce": false}')
        os.environ["P4CLIENT"] = "ws1"
        self.assertIsNone(self.js(self.one, "before-write", "code.txt")["perforce"])

    def test_missing_p4_or_server_is_unavailable_not_an_error(self):
        with patch.dict(os.environ, PATH=os.defpath):
            report = self.js(self.one, "before-write", "code.txt")
            self.cli(self.one, "before-write", "code.txt", "--check")
        self.assertEqual((report["perforce"], report["locks"]), ("unavailable", []))
        os.environ.update(FAKE_P4_CODE="1", FAKE_P4_ERR="Connect to server failed; check $P4PORT.")
        self.cli(self.one, "before-write", "code.txt", "--check")
        self.assertEqual(self.js(self.one, "before-write", "code.txt")["perforce"], "unavailable")
        os.environ["FAKE_P4_ERR"] = "Perforce password (P4PASSWD) invalid or unset."
        self.assertEqual(self.js(self.one, "before-write", "code.txt")["perforce"], "unavailable")

    def test_a_file_outside_the_client_view_is_not_an_outage(self):
        os.environ.update(FAKE_P4_CODE="1", FAKE_P4_ERR=f"{self.one}/code.txt - file(s) not in client view.")
        self.out.write_text("")
        report = self.js(self.one, "before-write", "code.txt")
        self.assertEqual((report["perforce"], report["locks"]), ("ok", []))


class Overlap(Base):
    def test_overlap_lists_opened_files_with_the_locks(self):
        (self.one/"code.txt").write_text("changed\n")
        self.opened(("bob@ws2", "edit", "9"))
        out = self.cli(self.one, "overlap", "--peer", str(self.two))
        self.assertIn("Perforce file opened for edit by 'bob'", out)
        report = self.js(self.one, "overlap", "--peer", str(self.two))
        self.assertEqual(report["perforce"], "ok")
        self.assertEqual(report["paths"], ["code.txt"])
        self.assertEqual(report["locks"][0]["kind"], "perforce")
        self.cli(self.one, "overlap", "--peer", str(self.two), "--check", code=2)

    def test_the_hook_text_and_the_mcp_instructions_mention_it(self):
        self.opened(("bob@ws2", "edit", "9"))
        agent = runpy.run_path(str(CLI.with_name("swai-agent")))
        found = agent["check_file"](lambda argv: swai["run_cli"](argv), self.one, "code.txt")
        self.assertEqual(found["code"], 2)
        text = agent["describe"]({"code.txt": found})
        self.assertIn("opened in Perforce by 'bob' on client 'ws2', change 9", text)
        self.assertIn("swai never changes Perforce", text)
        self.assertIn("opened or locked by someone else in Perforce", text)
        self.assertNotIn("Git LFS", text)
        self.assertIn("Perforce", agent["INSTRUCTIONS"])


if __name__ == "__main__":
    unittest.main()
