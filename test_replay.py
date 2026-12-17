import contextlib
import io
from unittest.mock import patch
from pathlib import Path
import subprocess
import json
import sys
import unittest

from test_swai import Tests as _Base
from experiments.structured import mapping_merge


class Replay(unittest.TestCase):
    setUp = _Base.setUp
    tearDown = _Base.tearDown
    git = _Base.git

    def test_mapping(self):
        docs = [b'{}\n', b'{\n  "a": 1\n}\n', b'{\n  "b": 2\n}\n']
        self.assertEqual(json.loads(mapping_merge(".json", docs)), dict(a=1, b=2))
        self.assertIsNone(mapping_merge(".json", [docs[0], docs[1], docs[1]]))
        self.assertIsNone(mapping_merge(".meta", docs))
        self.assertIsNone(mapping_merge(".yaml", [b'%YAML 1.1\n--- !u!1 &1\n']*3))
        self.assertEqual(mapping_merge(".yaml", [b'{}\n', b'a: 1\n', b'b: 2\n']), b'a: 1\nb: 2\n')

    def test_replay(self):
        def commit(text, *parents):
            oid = subprocess.check_output(["git", "-C", self.one, "hash-object", "-w", "--stdin"],
                                          input=text.encode()).strip()
            tree = subprocess.check_output(["git", "-C", self.one, "mktree"],
                                           input=b"100644 blob "+oid+b"\tf.cs\n").strip()
            return self.git("commit-tree", tree, "-m", text.strip(),
                            *(opt for p in parents for opt in ("-p", p))).strip()
        head = commit("base\n")
        for _ in range(2):
            left, right = commit("left\n", head), commit("right\n", head)
            head = commit("chosen\n", left, right)
        # These tiny fixtures fit on CI runners with less space than the
        # multi-gigabyte field experiments. Leave production guards intact.
        with patch.object(sys, "path", [str(Path(__file__).parent/"experiments"), *sys.path]):
            import replay
        stream = io.StringIO()
        with patch.object(replay, "guard"), contextlib.redirect_stdout(stream):
            replay.replay(self.one, self.one/"scratch", head, "@1000000000", None, 10)
        output = stream.getvalue()
        results = json.loads(output.splitlines()[-1])["summary"]
        self.assertEqual(results["merges"], 2)
        self.assertEqual(results["rerere_exact"], 1)
        self.assertFalse((self.one/".git/rr-cache").exists())



del _Base
