"""The JSON contract of overlap, before-write and report (docs/JSON.md).

Every result carries "schema" and "vcs". A field is never removed or renamed, and never changes
type, while the schema number stays the same: to do that, raise JSON_SCHEMA in swai, add a new
entry to CONTRACT and describe the change in docs/JSON.md. New fields do not need a new number,
but docs/JSON.md must list them (the last test fails otherwise).
"""
import json
from pathlib import Path
import re
import unittest

import test_claims
from test_claims import CLI, command, swai

NONE = type(None)
DOCS = Path(__file__).with_name("docs")/"JSON.md"

# Field name -> allowed types, per schema number. Nested objects are listed under "name[]" (each
# element of a list) or "name." (the members of an object).
CONTRACT = {
    1: {
        "overlap": {
            "schema": int, "vcs": str, "paths": list, "precise": bool, "scan": str, "notes": list,
            "duplicate": bool, "provisional": bool, "ranges": dict, "semantic": (str, NONE),
            "onto": (str, NONE), "blocked_first": (bool, NONE), "advisory": list, "binary": list,
            "locks": list, "lfs": (str, NONE), "perforce": (str, NONE), "unity": dict,
            "unity.": {"pairs": list, "guid_clashes": list, "orphans": list, "meta_conflicts": list,
                       "yaml": list},
        },
        "before-write": {
            "schema": int, "vcs": str, "peers": list, "locks": list, "binary": bool, "lfs": (str, NONE),
            "perforce": (str, NONE), "claims": list,
            "peers[]": {"peer": str, "path": str, "intersections": int, "theirs": str, "binary": bool},
            "claims[]": {"id": str, "peer": str, "worktree": str, "branch": str, "agent": (str, NONE),
                         "note": (str, NONE), "created": int, "expires": int, "expires_in": int,
                         "mine": bool, "entries": list, "severity": str},
        },
        "report": {
            "schema": int, "vcs": str, "integration": dict, "provisional_pairs": int,
            "false_candidates": int, "reviewed_candidates": int, "ordered_peers": dict, "branch": str,
            "runs": int, "warnings": int, "merges": int, "conflicts": int, "warned": int, "skipped": int,
            "false_alarms": int, "unmatched": int, "semantic": dict,
            "integration.": {"heads": int, "matched": int, "true": int, "false": int, "missed": int,
                             "duplicates": int, "precision": (int, float, NONE),
                             "median_seconds": (int, float, NONE)},
            "ordered_peers.": {"pairs": int, "blocked_first": int, "warnings": int, "matched": int,
                               "false_alarms": int, "pending": int},
        },
    },
}


class Contract(test_claims.Base):
    def results(self):
        """One real result of each command, from a state that fills the lists."""
        (self.one/"code.txt").write_text("".join(f"line {n:02}\n" for n in range(1, 31)).replace("line 05", "mine"))
        (self.two/"code.txt").write_text("".join(f"line {n:02}\n" for n in range(1, 31)).replace("line 05", "theirs"))
        command("git", "-C", self.two, "commit", "-qam", "peer")
        self.claim(self.two, "code.txt:3-8")
        return {
            "overlap": self.js(self.one, "overlap", "--peer", str(self.two)),
            "overlap precise": self.js(self.one, "overlap", "--target", "other", "--precise"),
            "before-write": self.js(self.one, "before-write", "code.txt", "--lines", "5-6"),
            "report": self.js(self.one, "report"),
        }

    def check(self, name, row, spec, schema):
        for field, types in spec.items():
            if field.endswith(("[]", ".")):
                continue
            self.assertIn(field, row, f"{name}: field {field!r} was removed or renamed; raise JSON_SCHEMA "
                                      f"(now {schema}) and add a new CONTRACT entry")
            self.assertIsInstance(row[field], types, f"{name}: {field!r} changed type")

    def test_every_result_has_schema_and_vcs_and_keeps_its_fields(self):
        schema = swai["JSON_SCHEMA"]
        self.assertIn(schema, CONTRACT, "a new schema number needs a CONTRACT entry")
        for name, row in self.results().items():
            command_name = name.split()[0]
            spec = CONTRACT[schema][command_name]
            self.assertEqual(row["schema"], schema, name)
            self.assertEqual(row["vcs"], "git", name)
            self.assertEqual(list(row)[:2], ["schema", "vcs"], name)
            self.check(name, row, spec, schema)
            for field, nested in spec.items():
                if field.endswith("."):
                    self.check(f"{name} {field}", row[field[:-1]], nested, schema)
                elif field.endswith("[]") and row[field[:-2]]:
                    for item in row[field[:-2]]:
                        self.check(f"{name} {field}", item, nested, schema)
            if command_name == "overlap":
                self.assertEqual(row["paths"], ["code.txt"])

    def test_the_peer_and_claim_rows_are_present(self):
        rows = self.results()
        self.assertEqual(rows["before-write"]["peers"][0]["peer"], "two")
        self.assertEqual(rows["before-write"]["claims"][0]["severity"], "overlap")

    def test_other_json_is_not_wrapped(self):
        # Only the three commands promise "schema" and "vcs"; claim and worktrees keep their own shapes.
        self.assertNotIn("schema", self.js(self.one, "claim", "list"))

    def test_docs_list_every_field(self):
        text = DOCS.read_text(encoding="utf-8")
        self.assertIn(f"Schema {swai['JSON_SCHEMA']}", text)
        for schema, commands in CONTRACT.items():
            for name, spec in commands.items():
                self.assertIn(f"`{name}`", text)
                for field, nested in spec.items():
                    names = nested if field.endswith(("[]", ".")) else {field: None}
                    for key in names:
                        self.assertTrue(re.search(rf"`{re.escape(key)}`", text), f"docs/JSON.md must describe {key!r} of {name}")


if __name__ == "__main__":
    unittest.main()
