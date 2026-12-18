"""site() reads and parses the site file once per process, not on every call."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

CLI = Path(__file__).with_name("swai").resolve()
swai = runpy.run_path(str(CLI))


class SiteCache(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="swai-site-"))
        env = patch.dict(os.environ, HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.path = self.home/".config/swai/site.json"
        self.path.parent.mkdir(parents=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(self.home, ignore_errors=True))

    def test_one_parse_for_many_calls(self):
        self.path.write_text('{"git_timeout": 7, "since": "fork"}')
        real = json.loads
        with patch.object(json, "loads", side_effect=real) as parsed:
            for _ in range(200):
                self.assertEqual(swai["site"]()["git_timeout"], 7)
        self.assertEqual(parsed.call_count, 1)

    def test_a_changed_file_is_read_again(self):
        self.path.write_text('{"since": "24h"}')
        self.assertEqual(swai["site"]()["since"], "24h")
        self.path.write_text('{"since": "fork", "perforce": true}')
        self.assertEqual(swai["site"]()["since"], "fork")

    def test_no_file_is_an_empty_site_and_a_new_file_is_noticed(self):
        self.assertEqual(swai["site"](), {})
        self.path.write_text('{"since": "fork"}')
        self.assertEqual(swai["site"](), {"since": "fork"})
        self.path.unlink()
        self.assertEqual(swai["site"](), {})

    def test_a_broken_file_is_still_an_error(self):
        self.path.write_text("{not json")
        with self.assertRaises(ValueError):
            swai["site"]()

    def test_a_command_reads_the_file_once(self):
        # run() consults the site file for the Git timeout on every Git call; a whole command parses it once.
        self.path.write_text('{"git_timeout": 60}')
        root = self.home/"repo"
        root.mkdir()
        os.system(f"git -C {root} init -qb main")
        reads = []
        real = Path.read_text
        def counting(self, *a, **k):
            if self.name == "site.json":
                reads.append(1)
            return real(self, *a, **k)
        helper = runpy.run_path(str(CLI))   # a fresh process-like namespace with its own cache
        with patch.object(Path, "read_text", counting):
            for _ in range(5):
                helper["git"](root, "status", "--porcelain")
        self.assertEqual(len(reads), 1)


if __name__ == "__main__":
    unittest.main()
