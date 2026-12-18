"""Unity checks in the conflict preview: .meta pairs, GUID clashes, orphans and YAML conflicts.

Everything is synthetic: tiny Unity-shaped files in throwaway repositories. UnityYAMLMerge is
replaced by a small script that follows its command line (merge -p BASE THEIRS OURS MERGED)
and merges Unity YAML one property at a time. Portable like test_preview.py.
"""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

CLI = Path(__file__).with_name("swai").resolve()

HERO, ROCK, CUBE, FRESH = ("%032x" % n for n in (0x1111, 0x2222, 0x3333, 0x4444))
SPARE = "%032x" % 0x9999

PREFAB = """%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!1 &100
GameObject:
  m_Name: Cube
  m_Layer: 0
  m_IsActive: 1
--- !u!4 &200
Transform:
  m_LocalPosition: {x: 0, y: 0, z: 0}
  m_Father: {fileID: 0}
"""

# Stands in for UnityYAMLMerge: the same arguments, exit 0 when it merged everything.
FAKE_TOOL = '''
import sys
base, theirs, ours, merged = sys.argv[-4:]
def read(path):
    docs, current = {}, None
    for line in open(path, newline="").read().splitlines(True):
        if line.startswith("---"):
            current = docs.setdefault(line.strip(), {})
        elif current is not None and line.strip():
            current[line.split(":", 1)[0]] = line
    return docs
b, o, t = read(base), read(ours), read(theirs)
def pick(one, two, three):
    return two if two == three else three if two == one else two if three == one else NotImplemented
out, clean = [open(ours, newline="").read().splitlines(True)[0], open(ours, newline="").read().splitlines(True)[1]], True
for head in list(o) + [h for h in t if h not in o]:
    out.append(head + "\\n")
    keys = list(o.get(head, {})) + [k for k in t.get(head, {}) if k not in o.get(head, {})]
    for key in keys:
        line = pick(b.get(head, {}).get(key), o.get(head, {}).get(key), t.get(head, {}).get(key))
        if line is NotImplemented:
            clean = False
        elif line:
            out.append(line)
open(merged, "w", newline="").write("".join(out))
sys.exit(0 if clean else 1)
'''


def load_cli():
    """The command as a module, so a test can swap one of its functions."""
    loader = importlib.machinery.SourceFileLoader("swai_cli_under_test", str(CLI))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def run(*args, cwd=None, code=0, env=None):
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env)
    if done.returncode != code:
        raise AssertionError((args, done.returncode, done.stdout, done.stderr))
    return done.stdout


def meta(guid, size=1024):
    return f"fileFormatVersion: 2\nguid: {guid}\nTextureImporter:\n  maxTextureSize: {size}\n"


class UnityTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-unity-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.home = self.base/"home"
        self.home.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), GIT_CONFIG_NOSYSTEM="1",
                        GIT_TERMINAL_PROMPT="0", ProgramFiles=str(self.base/"none"))
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "SWAI_UNITYYAMLMERGE"):
            self.env.pop(name, None)
        self.one, self.two = self.base/"one", self.base/"two"
        self.init(self.one)
        self.write(self.one, "ProjectSettings/ProjectVersion.txt", "m_EditorVersion: 6000.0.1f1\n")
        self.write(self.one, "Assets/Dir.meta", "fileFormatVersion: 2\nguid: %032x\nfolderAsset: yes\n" % 0xd1)
        self.asset(self.one, "Assets/Dir/Hero.png", HERO, b"hero")
        self.asset(self.one, "Assets/Dir/Rock.png", ROCK, b"rock")
        self.write(self.one, "Assets/Prefabs.meta", "fileFormatVersion: 2\nguid: %032x\nfolderAsset: yes\n" % 0xd2)
        self.asset(self.one, "Assets/Prefabs/Cube.prefab", CUBE, PREFAB)
        self.git(self.one, "add", ".")
        self.git(self.one, "commit", "-qm", "base")
        self.git(self.one, "worktree", "add", "-qb", "peer", str(self.two))

    def init(self, path):
        self.git(self.base, "init", "-qb", "main", str(path))
        for key, value in (("user.name", "swai"), ("user.email", "example.invalid"),
                           ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
            self.git(path, "config", key, value)

    def git(self, cwd, *args, code=0):
        return run("git", "-C", str(cwd), *args, env=self.env, code=code)

    def swai(self, *args, root=None, code=0):
        return run(sys.executable, str(CLI), "-C", str(root or self.one), *args, env=self.env, code=code)

    def json(self, *args, root=None, code=0):
        return json.loads(self.swai(args[0], "--json", *args[1:], root=root, code=code).strip().splitlines()[-1])

    @staticmethod
    def write(root, name, text):
        path = Path(root)/name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, str):
            text = text.encode()
        path.write_bytes(text)

    def asset(self, root, name, guid, data=b"data", size=1024):
        self.write(root, name, data)
        self.write(root, name+".meta", meta(guid, size))

    def site(self, **values):
        folder = self.home/".config/swai"
        folder.mkdir(parents=True, exist_ok=True)
        (folder/"site.json").write_text(json.dumps(values))

    def fake_tool(self):
        path = self.base/"fake_unity_yaml_merge.py"
        path.write_text(FAKE_TOOL)
        return [sys.executable, str(path)]

    def prefab_conflict(self, ours, theirs):
        """Our working file and the peer's commit change the prefab; Git sees touching edits."""
        self.write(self.two, "Assets/Prefabs/Cube.prefab", PREFAB.replace("m_Layer: 0", theirs))
        self.git(self.two, "commit", "-qam", "peer prefab")
        self.write(self.one, "Assets/Prefabs/Cube.prefab", PREFAB.replace("m_Name: Cube", ours))

    # ---- orphans

    def test_asset_without_meta_and_meta_without_asset(self):
        self.write(self.one, "Assets/Dir/New.png", b"new")
        self.git(self.one, "rm", "-q", "Assets/Dir/Rock.png")
        out = self.swai("overlap", "--precise", "--target", "main", "--check", code=2)
        self.assertIn("Unity asset has no .meta: 'Assets/Dir/New.png'", out)
        self.assertIn("Unity .meta has no asset: 'Assets/Dir/Rock.png.meta'", out)
        self.assertIn("0 conflicting", out)
        found = self.json("overlap", "--precise", "--target", "main", "--check", code=2)["unity"]["orphans"]
        self.assertEqual({(f["path"], f["kind"]) for f in found},
                         {("Assets/Dir/New.png", "asset-without-meta"),
                          ("Assets/Dir/Rock.png.meta", "meta-without-asset")})
        # Moving the asset together with its .meta is clean.
        self.write(self.one, "Assets/Dir/New.png.meta", meta(FRESH))
        self.git(self.one, "rm", "-q", "Assets/Dir/Rock.png.meta")
        self.assertIn("0 conflicting", self.swai("overlap", "--precise", "--target", "main", "--check"))

    def test_new_folder_needs_its_own_meta(self):
        self.asset(self.one, "Assets/Fresh/Tree.png", FRESH)
        out = self.swai("overlap", "--precise", "--target", "main", "--check", code=2)
        self.assertIn("Unity asset has no .meta: 'Assets/Fresh'", out)
        self.assertNotIn("Tree.png", out)
        self.write(self.one, "Assets/Fresh.meta", "fileFormatVersion: 2\nguid: %032x\nfolderAsset: yes\n" % 0xd3)
        self.swai("overlap", "--precise", "--target", "main", "--check")

    def test_removed_last_file_leaves_folder_meta(self):
        self.git(self.one, "rm", "-q", "Assets/Prefabs/Cube.prefab", "Assets/Prefabs/Cube.prefab.meta")
        out = self.swai("overlap", "--precise", "--target", "main", "--check", code=2)
        self.assertIn("Unity .meta has no asset: 'Assets/Prefabs.meta'", out)

    def test_orphans_only_in_unity_projects(self):
        other = self.base/"web"
        self.init(other)
        self.write(other, "Assets/logo.png", b"x")
        self.write(other, "readme.txt", "a\n")
        self.git(other, "add", ".")
        self.git(other, "commit", "-qm", "base")
        self.write(other, "Assets/banner.png", b"y")
        out = self.swai("overlap", "--precise", "--target", "main", "--check", root=other)
        self.assertNotIn("Unity", out)
        self.assertEqual(self.json("overlap", "--precise", "--target", "main", root=other)["unity"],
                         dict(pairs=[], guid_clashes=[], orphans=[], meta_conflicts=[], yaml=[]))

    def test_unity_checks_can_be_turned_off(self):
        self.write(self.one, "Assets/Dir/New.png", b"new")
        self.swai("overlap", "--precise", "--target", "main", "--check", "--no-unity")
        self.site(unity=False)
        self.swai("overlap", "--precise", "--target", "main", "--check")

    # ---- GUID clashes

    def test_copied_asset_repeats_a_guid_in_this_checkout(self):
        self.write(self.one, "Assets/Dir/Copy.png", b"hero")
        self.write(self.one, "Assets/Dir/Copy.png.meta", meta(HERO))
        out = self.swai("overlap", "--check", code=2)
        self.assertIn(f"Unity GUID clash: {HERO} is the GUID of 'Assets/Dir/Copy.png.meta' and "
                      "'Assets/Dir/Hero.png.meta' (this checkout)", out)
        clash = self.json("overlap", "--check", code=2)["unity"]["guid_clashes"]
        self.assertEqual((clash[0]["guid"], clash[0]["paths"], clash[0]["advisory"]),
                         (HERO, ["Assets/Dir/Copy.png.meta", "Assets/Dir/Hero.png.meta"], False))

    def test_same_guid_in_two_worktrees(self):
        self.asset(self.one, "Assets/Dir/Mine.png", SPARE)
        self.asset(self.two, "Assets/Other/Theirs.png", SPARE)
        out = self.swai("overlap", "--peer", str(self.two), "--check", code=2)
        self.assertIn("'Assets/Dir/Mine.png.meta' and 'Assets/Other/Theirs.png.meta' (worktree 'two')", out)
        self.assertEqual(len(self.json("overlap", "--peer", str(self.two), code=0)["unity"]["guid_clashes"]), 1)
        # Seen from the other side too, once.
        self.assertEqual(out.count("Unity GUID clash"), 1)
        self.swai("overlap", "--peer", str(self.two), "--check", "--no-unity")

    def test_moved_asset_is_not_a_clash(self):
        self.git(self.one, "mv", "Assets/Dir/Hero.png", "Assets/Dir/Knight.png")
        self.git(self.one, "mv", "Assets/Dir/Hero.png.meta", "Assets/Dir/Knight.png.meta")
        self.write(self.two, "Assets/Dir/Rock.png", b"rock, edited")
        out = self.swai("overlap", "--peer", str(self.two), "--check")
        self.assertNotIn("clash", out)
        # The same move seen by the peer that still has the old file.
        self.assertNotIn("clash", self.swai("overlap", "--peer", str(self.one), "--check", root=self.two))

    def test_merged_tree_clash(self):
        self.asset(self.two, "Assets/Other/Theirs.png", SPARE)
        self.git(self.two, "add", ".")
        self.git(self.two, "commit", "-qm", "theirs")
        self.git(self.two, "add", ".")
        self.asset(self.one, "Assets/Dir/Mine.png", SPARE)
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn(f"Unity GUID clash: {SPARE}", out)
        self.assertIn("(merged tree)", out)
        self.assertIn("0 conflicting", out)

    # ---- asset and .meta as a pair

    def test_pair_changed_in_two_worktrees(self):
        self.write(self.one, "Assets/Dir/Hero.png", b"hero, repainted")
        self.write(self.two, "Assets/Dir/Hero.png.meta", meta(HERO, size=2048))
        out = self.swai("overlap", "--peer", str(self.two), "--check", "--", "Assets/Dir/Hero.png")
        self.assertIn("'two'  'Assets/Dir/Hero.png.meta'  unity note: the .meta of 'Assets/Dir/Hero.png'", out)
        self.assertIn("0 overlap", out)
        data = self.json("overlap", "--peer", str(self.two), "--", "Assets/Dir/Hero.png")
        self.assertEqual(data["unity"]["pairs"], [dict(source="two", path="Assets/Dir/Hero.png",
                                                       companion="Assets/Dir/Hero.png.meta")])
        self.assertEqual(data["paths"], [])
        # The other direction: we edit the .meta, they repaint the texture.
        self.write(self.one, "Assets/Dir/Hero.png", b"hero")
        self.write(self.two, "Assets/Dir/Hero.png", b"hero, theirs")
        self.git(self.two, "checkout", "-q", "Assets/Dir/Hero.png.meta")
        self.write(self.one, "Assets/Dir/Hero.png.meta", meta(HERO, size=4096))
        self.assertIn("unity note: the asset of 'Assets/Dir/Hero.png.meta'",
                      self.swai("overlap", "--peer", str(self.two), "--check"))

    def test_before_write_treats_the_meta_as_part_of_the_asset(self):
        self.write(self.two, "Assets/Dir/Hero.png.meta", meta(HERO, size=2048))
        out = self.swai("before-write", "Assets/Dir/Hero.png", "--check")
        self.assertIn("unity note: the .meta of 'Assets/Dir/Hero.png' changed there", out)
        self.swai("before-write", "Assets/Dir/Hero.png", "--by-path", "--check", code=2)
        data = self.json("before-write", "Assets/Dir/Hero.png")
        self.assertEqual([(p["path"], p["intersections"], p["unity"]) for p in data["peers"]],
                         [("Assets/Dir/Hero.png.meta", 0, True)])
        self.assertNotIn("unity note", self.swai("before-write", "Assets/Dir/Hero.png", "--no-unity"))
        self.assertNotIn("unity note", self.swai("before-write", "Assets/Dir/Rock.png"))

    def test_moved_asset_overlaps_an_edit_of_the_old_path(self):
        self.git(self.two, "mv", "Assets/Dir/Rock.png", "Assets/Dir/Boulder.png")
        self.git(self.two, "mv", "Assets/Dir/Rock.png.meta", "Assets/Dir/Boulder.png.meta")
        self.write(self.one, "Assets/Dir/Rock.png.meta", meta(ROCK, size=512))
        out = self.swai("overlap", "--peer", str(self.two), "--check", code=2)
        self.assertIn("'Assets/Dir/Rock.png.meta'", out)

    # ---- conflicts

    def test_yaml_conflict_that_unityyamlmerge_resolves(self):
        self.prefab_conflict("m_Name: Hero", "m_Layer: 5")
        self.site(unity_yaml_merge=self.fake_tool())
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("Conflict 'Assets/Prefabs/Cube.prefab'", out)
        self.assertIn("Unity YAML 'Assets/Prefabs/Cube.prefab': UnityYAMLMerge would resolve this", out)
        self.assertIn("1 Unity YAML conflict(s), 1 that UnityYAMLMerge would resolve", out)
        data = self.json("overlap", "--precise", "--target", "peer")
        self.assertEqual([(y["path"], y["verdict"]) for y in data["unity"]["yaml"]],
                         [("Assets/Prefabs/Cube.prefab", "auto")])
        self.assertEqual(data["paths"], ["Assets/Prefabs/Cube.prefab"])

    def test_yaml_conflict_that_needs_a_person(self):
        self.prefab_conflict("m_Name: Hero", "m_Name: Villain")
        self.site(unity_yaml_merge=self.fake_tool())
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("UnityYAMLMerge cannot resolve this (UnityYAMLMerge left conflicts", out)
        self.assertIn("0 that UnityYAMLMerge would resolve", out)

    def test_yaml_conflict_without_the_tool(self):
        self.prefab_conflict("m_Name: Hero", "m_Layer: 5")
        self.env["SWAI_UNITYYAMLMERGE"] = str(self.base/"missing")
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("cannot tell whether UnityYAMLMerge resolves this (UnityYAMLMerge not found", out)
        verdict = self.json("overlap", "--precise", "--target", "peer")["unity"]["yaml"][0]["verdict"]
        self.assertEqual(verdict, "unknown")
        self.assertIn("UnityYAMLMerge not found at", out)

    def test_one_sided_and_binary_yaml_conflicts_are_manual(self):
        self.site(unity_yaml_merge=self.fake_tool())
        self.write(self.two, "Assets/Prefabs/New.prefab", PREFAB)
        self.write(self.two, "Assets/Prefabs/Data.asset", b"\0\1binary one")
        self.git(self.two, "add", ".")
        self.git(self.two, "commit", "-qm", "theirs")
        self.write(self.one, "Assets/Prefabs/New.prefab", PREFAB.replace("Cube", "Other"))
        self.write(self.one, "Assets/Prefabs/Data.asset", b"\0\1binary two")
        self.asset(self.one, "Assets/Prefabs/Data.asset", FRESH, b"\0\1binary two")
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("'Assets/Prefabs/New.prefab': UnityYAMLMerge cannot resolve this (one side added", out)
        self.assertIn("'Assets/Prefabs/Data.asset': UnityYAMLMerge cannot resolve this (one side added", out)

    def test_meta_conflicts(self):
        self.asset(self.two, "Assets/Dir/Same.png", SPARE)
        self.git(self.two, "add", ".")
        self.git(self.two, "commit", "-qm", "theirs")
        self.asset(self.one, "Assets/Dir/Same.png", FRESH)
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn(f"Unity .meta conflict 'Assets/Dir/Same.png.meta': the same .meta has GUID {SPARE} on one "
                      f"side and {FRESH} on the other", out)
        self.assertEqual(self.json("overlap", "--precise", "--target", "peer")["unity"]["meta_conflicts"][0]["path"],
                         "Assets/Dir/Same.png.meta")
        # The asset removed on one side and its .meta edited on the other.
        self.git(self.two, "reset", "-q", "--hard", "main")
        self.git(self.one, "reset", "-q", "--hard", "main")
        self.git(self.one, "clean", "-fdq")
        self.git(self.two, "rm", "-q", "Assets/Dir/Rock.png", "Assets/Dir/Rock.png.meta")
        self.git(self.two, "commit", "-qm", "remove")
        self.write(self.one, "Assets/Dir/Rock.png.meta", meta(ROCK, size=64))
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("Unity .meta conflict 'Assets/Dir/Rock.png.meta': deleted on one side", out)

    # ---- finding UnityYAMLMerge

    def test_finding_the_tool(self):
        swai = load_cli()
        find = swai.unity_merge_tool
        hub = self.home/"Unity/Hub/Editor"
        swai.unity_editor_options = lambda: [(hub, "*/Editor/Data/Tools/UnityYAMLMerge")]
        args = types.SimpleNamespace(unity_merge=None)
        env = dict(HOME=str(self.home), USERPROFILE=str(self.home), PATH=str(self.base/"empty"))
        with patch.dict(os.environ, env):
            os.environ.pop("SWAI_UNITYYAMLMERGE", None)
            self.assertIn("not found", find(args)[1])
            for version in ("2022.3.5f1", "6000.0.10f1", "6000.0.9f1"):
                tool = hub/version/"Editor/Data/Tools/UnityYAMLMerge"
                tool.parent.mkdir(parents=True)
                tool.write_text("")
            found, _ = find(args)
            self.assertEqual(Path(found[0]).parts[-5], "6000.0.10f1")  # the newest editor
            self.site(unity_yaml_merge=["python3", "-I", "tool.py"])
            self.assertEqual(find(args)[0], ["python3", "-I", "tool.py"])
            self.site(unity_yaml_merge=7)
            self.assertIn("must be a path", find(args)[1])
            self.assertEqual(find(types.SimpleNamespace(unity_merge=found[0]))[0], found)

    @unittest.skipUnless(load_cli().unity_merge_tool(None)[0], "no UnityYAMLMerge installed")
    def test_installed_unityyamlmerge(self):
        """The real tool agrees with the command line we give it, when this machine has one."""
        self.prefab_conflict("m_Name: Hero", "m_Layer: 5")
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("UnityYAMLMerge would resolve this", out)
        self.git(self.one, "checkout", "-q", "Assets/Prefabs/Cube.prefab")
        self.write(self.one, "Assets/Prefabs/Cube.prefab", PREFAB.replace("m_Layer: 0", "m_Layer: 7"))
        out = self.swai("overlap", "--precise", "--target", "peer", "--check", code=2)
        self.assertIn("UnityYAMLMerge cannot resolve this", out)

    def test_merge_setup_names_the_tool_when_there_is_one(self):
        self.env["SWAI_UNITYYAMLMERGE"] = str(self.base/"missing")
        self.assertNotIn("unityyamlmerge", self.swai("merge-setup"))
        tool = self.base/"UnityYAMLMerge"
        tool.write_text("")
        self.env["SWAI_UNITYYAMLMERGE"] = str(tool)
        out = self.swai("merge-setup")
        self.assertIn("mergetool.unityyamlmerge.cmd", out)
        self.assertIn("No merge drivers installed", out)


if __name__ == "__main__":
    unittest.main()
