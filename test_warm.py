import contextlib
import errno
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

CLI = Path(__file__).with_name("swai").resolve()
swai = runpy.run_path(str(CLI))
G = swai["warm"].__globals__
store = swai["store_tools"]()   # the swai-store module: block_clone, can_reflink, the editor run
S = store["warm_apply"].__globals__

LOG = """\
Asset Pipeline Refresh (id=fcc021666e1d06c569aa6549d8a97a3e): Total: 46.147 seconds - Initiated by InitialRefreshV2(ForceSynchronousImport)
\t(Values over 0.05ms)
\tSummary:
\t\tImports: total=%d (actual=%d, local cache=%d, cache server=%d)
\t\tAsset DB Process Time: managed=0 ms, native=30363 ms
\t\tScripting: domain reloads=1, domain reload time=5726 ms, compile time=6313 ms, other=0 ms
Batchmode quit successfully invoked - shutting down!
"""


def xfs_root():
    """A writable folder on a reflink filesystem, or None."""
    for candidate in (os.environ.get("SWAI_TEST_XFS"), "/mnt/swai-replay"):
        if candidate and os.access(candidate, os.W_OK):
            base = Path(tempfile.mkdtemp(prefix="swai-warm-", dir=candidate))
            try:
                if store["can_reflink"](base, base):
                    return base
            except OSError:
                pass
            shutil.rmtree(base)
    return None


def copy_clone(src, dst, st=None):
    shutil.copy2(src, dst)


def args(source, target, **kw):
    values = dict(source=source, target=target, engine=None, apply=True, replace=False, force=False,
                  max_changed=None, no_diff=False, measure=False, allow_copy=False, allow_live_source=False, verify=False,
                  editor=None, runner=None, timeout=60, threads=4)
    values.update(kw)
    return SimpleNamespace(**values)


def project(root, name, version="6000.7.0f1", extra=None):
    folder = Path(root)/name
    (folder/"ProjectSettings").mkdir(parents=True)
    (folder/"ProjectSettings/ProjectVersion.txt").write_text(f"m_EditorVersion: {version}\n")
    (folder/"Packages").mkdir()
    (folder/"Packages/manifest.json").write_text("{}")
    (folder/"Assets").mkdir()
    for index in range(4):
        (folder/f"Assets/a{index}.png").write_bytes(bytes([index])*5000)
        (folder/f"Assets/a{index}.png.meta").write_text(f"guid: {index}\n")
    for path, data in (extra or {}).items():
        (folder/path).parent.mkdir(parents=True, exist_ok=True)
        (folder/path).write_bytes(data)
    return folder


def library(folder):
    lib = folder/"Library"
    (lib/"Artifacts/00").mkdir(parents=True)
    (lib/"Artifacts/00/obj").write_bytes(os.urandom(3 << 20))
    (lib/"Artifacts/00/empty").write_bytes(b"")
    (lib/"ArtifactDB").write_bytes(os.urandom(100000))
    (lib/"EditorInstance.json").write_text('{"process_id": 1}')
    (lib/"Temp").mkdir()
    (lib/"Temp/scratch").write_text("x")
    os.symlink("ArtifactDB", lib/"link")
    os.link(lib/"ArtifactDB", lib/"hard")
    os.utime(lib/"ArtifactDB", ns=(1_500_000_000_000_000_000, 1_500_000_000_000_000_000))
    return lib


def run(**kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        a = args(**kw)
        try:
            swai["warm"](None, a)
        finally:
            text = out.getvalue()
    return a.output, text


@unittest.skipIf(os.name == "nt", "uses POSIX process listing and shell scripts")
class Warm(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="swai-warm-test-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.src = project(self.base, "src")
        library(self.src)
        self.dst = project(self.base, "dst")
        patcher = patch.dict(S, block_clone=copy_clone)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Editor logs from --verify land inside the test folder and go with it.
        folder = patch("tempfile.tempdir", str(self.base))
        folder.start()
        self.addCleanup(folder.stop)

    def clone(self, **kw):
        return run(source=self.src, target=self.dst, **kw)

    def test_dry_run_writes_nothing(self):
        out, text = self.clone(apply=False)
        self.assertIn("Dry run only", text)
        self.assertFalse((self.dst/"Library").exists())
        self.assertEqual(out["files"], 4)
        self.assertEqual(out["divergence"]["reimport"], 0)

    def test_clone_content_links_times_and_skips(self):
        out, text = self.clone()
        lib = self.dst/"Library"
        self.assertTrue(out["applied"])
        self.assertEqual((lib/"Artifacts/00/obj").read_bytes(), (self.src/"Library/Artifacts/00/obj").read_bytes())
        self.assertEqual((lib/"Artifacts/00/empty").read_bytes(), b"")
        self.assertFalse((lib/"EditorInstance.json").exists())
        self.assertFalse((lib/"Temp").exists())
        self.assertEqual(os.readlink(lib/"link"), "ArtifactDB")
        self.assertTrue(os.path.samestat(os.stat(lib/"ArtifactDB"), os.stat(lib/"hard")))
        self.assertEqual((lib/"ArtifactDB").stat().st_mtime_ns, 1_500_000_000_000_000_000)
        marker = json.loads((lib/".swai-warm.json").read_text())
        self.assertEqual(marker["source"], str(self.src.resolve()))
        self.assertEqual(list(self.dst.glob(".Library.swai-*")), [])
        # The source is untouched.
        self.assertTrue((self.src/"Library/EditorInstance.json").exists())

    def test_divergence_counts(self):
        (self.dst/"Assets/a0.png").write_bytes(b"new bytes of other size")
        (self.dst/"Assets/a1.png").write_bytes(bytes([9])*5000)
        (self.dst/"Assets/a1.png.meta").write_text("guid: 1\nchanged: yes\n")
        (self.dst/"Assets/added.png").write_bytes(b"1")
        (self.src/"Assets/gone.png").write_bytes(b"1")
        (self.src/"Assets/gone.png.meta").write_bytes(b"1")
        (self.dst/"Packages/manifest.json").write_text('{"a":1}')
        out, text = self.clone(apply=False)
        d = out["divergence"]
        self.assertEqual((d["added"], d["removed"], d["changed"]), (1, 2, 4))
        self.assertEqual(d["reimport"], 4)
        self.assertEqual(d["stale"], 1)
        self.assertEqual(d["packages"], ["Packages/manifest.json"])
        self.assertIn("package manifest changed", text)
        self.assertIn("1 stale cache entries", text)
        with self.assertRaisesRegex(ValueError, "--max-changed 3"):
            self.clone(apply=False, max_changed=3)
        self.clone(apply=False, max_changed=3, force=True)
        self.clone(apply=False, max_changed=4)

    def test_no_diff_skips_the_comparison(self):
        (self.dst/"Assets/a0.png").write_bytes(b"different")
        out, text = self.clone(no_diff=True)
        self.assertIsNone(out["divergence"])
        self.assertIn("not measured", text)
        with self.assertRaisesRegex(ValueError, "needs the comparison"):
            self.clone(no_diff=True, max_changed=1, replace=True)

    def test_refuses_where_sharing_is_impossible(self):
        def fail(src, dst, st=None):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        with patch.dict(S, block_clone=fail):
            with self.assertRaisesRegex(ValueError, "cannot share storage"):
                self.clone()
            self.assertFalse((self.dst/"Library").exists())
            out, _ = self.clone(allow_copy=True)
        self.assertGreater(out["copied_bytes"], 3 << 20)
        self.assertEqual((self.dst/"Library/ArtifactDB").stat().st_size, 100000)

    def test_failure_midway_leaves_no_partial_folder(self):
        calls = []

        def flaky(src, dst, st=None):
            calls.append(src)
            if len(calls) > 2:
                raise OSError(errno.EIO, "disk error")
            shutil.copy2(src, dst)
        # The probe in can_reflink uses the same function, so allow it to pass.
        with patch.dict(S, block_clone=flaky):
            with self.assertRaises(OSError):
                self.clone()
        self.assertFalse((self.dst/"Library").exists())
        self.assertEqual([p.name for p in self.dst.iterdir() if p.name.startswith(".Library")], [])

    def test_corrupt_clone_is_caught(self):
        def bad(src, dst, st=None):
            data = Path(src).read_bytes()
            if Path(src).name == "obj":
                data = data[:-1] + bytes([data[-1] ^ 1])
            Path(dst).write_bytes(data)
            shutil.copystat(src, dst)
        with patch.dict(S, block_clone=bad):
            with self.assertRaisesRegex(ValueError, "verification failed"):
                self.clone()
        self.assertFalse((self.dst/"Library").exists())

    def test_source_changed_while_cloning(self):
        count = []

        def touching(src, dst, st=None):
            shutil.copy2(src, dst)
            if len(count) == 3:
                (self.src/"Library/ArtifactDB").write_bytes(b"changed under us")
            count.append(1)
        with patch.dict(S, block_clone=touching):
            with self.assertRaises(ValueError):
                self.clone()
        self.assertFalse((self.dst/"Library").exists())

    def test_existing_library_is_kept_aside(self):
        (self.dst/"Library").mkdir()
        (self.dst/"Library/mine").write_text("keep me")
        with self.assertRaisesRegex(ValueError, "already has"):
            self.clone()
        self.assertEqual((self.dst/"Library/mine").read_text(), "keep me")
        out, _ = self.clone(replace=True)
        aside = Path(out["moved_aside"])
        self.assertEqual((aside/"mine").read_text(), "keep me")
        self.assertTrue((self.dst/"Library/Artifacts/00/obj").exists())

    def test_empty_target_library_folder_is_replaced_without_flag(self):
        (self.dst/"Library").mkdir()
        self.clone()
        self.assertTrue((self.dst/"Library/ArtifactDB").exists())

    def test_version_mismatch(self):
        (self.dst/"ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 6000.8.1f1\n")
        with self.assertRaisesRegex(ValueError, "editor versions differ"):
            self.clone()
        self.assertFalse((self.dst/"Library").exists())
        self.clone(force=True)
        self.assertTrue((self.dst/"Library").is_dir())

    def test_refuses_open_editor(self):
        editor = self.base/"Unity"
        editor.write_text("#!/bin/sh\nsleep 5\n")
        editor.chmod(0o755)
        proc = subprocess.Popen([editor, "-batchmode", "-projectPath", str(self.dst)])
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        time.sleep(0.3)
        with self.assertRaisesRegex(ValueError, "target is open in an editor"):
            self.clone()
        proc.kill()
        proc.wait()
        proc = subprocess.Popen([editor, "-batchmode", "-projectPath", str(self.src) + "/"])
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        time.sleep(0.3)
        with self.assertRaisesRegex(ValueError, "source is open in an editor"):
            self.clone()
        self.clone(allow_live_source=True)

    def test_open_editor_found_through_a_link(self):
        link = self.base/"link-to-dst"
        os.symlink(self.dst, link)
        editor = self.base/"Unity"
        editor.write_text("#!/bin/sh\nsleep 5\n")
        editor.chmod(0o755)
        proc = subprocess.Popen([editor, "-batchmode", "-projectPath", str(link)])
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        time.sleep(0.3)
        with self.assertRaisesRegex(ValueError, "target is open in an editor"):
            run(source=self.src, target=link)

    def test_paths_must_be_projects(self):
        with self.assertRaises(ValueError):
            run(source=self.src, target=self.src/"Library")
        bare = self.base/"bare"
        bare.mkdir()
        with self.assertRaisesRegex(ValueError, "not a Unity or Unreal"):
            run(source=bare, target=self.dst)
        with self.assertRaisesRegex(ValueError, "no warm Library"):
            run(source=self.dst, target=self.src)
        with self.assertRaisesRegex(ValueError, "not a Unity or Unreal"):
            run(source=self.src, target=bare)

    def test_unreal(self):
        for name in ("a", "b"):
            folder = self.base/name
            (folder/"Content").mkdir(parents=True)
            (folder/"Game.uproject").write_text("{}")
            (folder/"Content/x.uasset").write_bytes(b"x"*10)
        (self.base/"a/DerivedDataCache").mkdir()
        (self.base/"a/DerivedDataCache/c.udd").write_bytes(b"cache"*1000)
        out, _ = run(source=self.base/"a", target=self.base/"b")
        self.assertEqual(out["engine"], "unreal")
        self.assertEqual((self.base/"b/DerivedDataCache/c.udd").read_bytes(), b"cache"*1000)
        with self.assertRaisesRegex(ValueError, "supports Unity"):
            run(source=self.base/"a", target=self.base/"b", verify=True)

    def test_macos_clones_the_whole_folder_in_one_call(self):
        def native(src, dst):
            shutil.copytree(src, dst, symlinks=True)
        with patch("sys.platform", "darwin"), patch.dict(S, clone_dir_native=native, fs=lambda p: "apfs"), patch.dict(G, fs=lambda p: "apfs"):
            out, _ = self.clone()
        self.assertFalse((self.dst/"Library/Temp").exists())
        self.assertFalse((self.dst/"Library/EditorInstance.json").exists())
        self.assertEqual(out["files"], 4)
        self.assertEqual(out["copied_bytes"], 0)
        # Without the native call the file by file path still works.
        shutil.rmtree(self.dst/"Library")
        def unavailable(src, dst):
            raise OSError(errno.ENOTSUP, "no clonefile")
        with patch("sys.platform", "darwin"), patch.dict(S, clone_dir_native=unavailable, fs=lambda p: "apfs"), patch.dict(G, fs=lambda p: "apfs"):
            self.clone()
        self.assertTrue((self.dst/"Library/ArtifactDB").exists())

    def fake_editor(self, imports, actual):
        script = self.base/"fake-editor"
        script.write_text("#!/bin/sh\nwhile [ $# -gt 0 ]; do [ \"$1\" = -logFile ] && log=$2; shift; done\n"
                          f"cat > \"$log\" <<'EOF'\n{LOG % (imports, actual, 0, 0)}EOF\n")
        script.chmod(0o755)
        return script

    def test_verify_accepts_a_warm_library(self):
        out, text = self.clone(verify=True, editor=str(self.fake_editor(0, 0)))
        self.assertEqual(out["verify"]["verdict"], "accepted")
        self.assertEqual(out["verify"]["refresh_seconds"], 46.147)
        self.assertIn("accepted", text)

    def test_verify_allows_a_few_generated_imports(self):
        out, _ = self.clone(verify=True, editor=str(self.fake_editor(19, 19)))
        self.assertEqual(out["verify"]["verdict"], "accepted")

    def test_verify_flags_a_full_reimport(self):
        with self.assertRaises(SystemExit) as caught:
            self.clone(verify=True, editor=str(self.fake_editor(900, 900)))
        self.assertEqual(caught.exception.code, 2)

    def test_parse_log(self):
        row = store["parse_unity_log"](LOG % (12, 7, 3, 2))
        self.assertEqual((row["imports"], row["imports_actual"], row["cache_server"]), (12, 7, 2))
        self.assertEqual((row["compile_ms"], row["reloads"]), (6313, 1))
        self.assertTrue(row["quit_clean"])
        self.assertIsNone(store["parse_unity_log"]("nothing useful")["imports"])


@unittest.skipUnless(sys.platform.startswith("linux"), "FIEMAP is Linux only")
class Reflink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = xfs_root()
        if cls.base is None:
            raise unittest.SkipTest("no writable reflink filesystem (set SWAI_TEST_XFS)")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, True)

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=self.base))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.src = project(self.work, "src")
        library(self.src)
        self.dst = project(self.work, "dst")

    def test_real_reflink_shares_every_block(self):
        out, text = run(source=self.src, target=self.dst, measure=True)
        self.assertTrue(out["sharing"])
        self.assertEqual(out["copied_bytes"], 0)
        again = swai["tree_sharing"](self.dst/"Library")
        # Every byte in the clone is shared with the source, none is new.
        self.assertGreater(again["shared"], 3 << 20)
        self.assertLessEqual(again["unique"], 4096)  # only the small marker file
        self.assertLess(out["disk_delta"], 1 << 20)
        self.assertLessEqual(out["unique_bytes"], 4096)
        # Writing to the clone diverges only the written blocks.
        with open(self.dst/"Library/Artifacts/00/obj", "r+b") as stream:
            stream.write(b"z"*4096)
            stream.flush()
            os.fsync(stream.fileno())
        after = swai["tree_sharing"](self.dst/"Library")
        self.assertGreaterEqual(after["unique"], 4096)
        self.assertLessEqual(after["unique"], 8192+4096)
        self.assertEqual((self.src/"Library/Artifacts/00/obj").read_bytes()[:1] != b"z", True)

    def test_reflinked_inputs_are_not_hashed(self):
        for name in ("Assets", "Packages", "ProjectSettings"):
            shutil.rmtree(self.dst/name)
            subprocess.run(["cp", "-a", "--reflink=always", self.src/name, self.dst/name], check=True)
        big = self.src/"Assets/big.bin"
        big.write_bytes(os.urandom(1 << 20))
        subprocess.run(["cp", "--reflink=always", big, self.dst/"Assets/big.bin"], check=True)
        self.assertTrue(swai["same_blocks"](big, self.dst/"Assets/big.bin", 1 << 20))
        hashed = []
        real = swai["digest_file"]
        def spy(path):
            hashed.append(path)
            return real(path)
        with patch.dict(G, digest_file=spy):
            d = swai["divergence"](self.src, self.dst, ("Assets", "Packages", "ProjectSettings"))
        self.assertEqual(hashed, [])
        self.assertEqual((d["added"], d["changed"], d["removed"]), (0, 0, 0))
        # A write unshares the blocks, so the file is hashed and found different.
        with open(self.dst/"Assets/big.bin", "r+b") as stream:
            stream.write(b"z"*10)
            stream.flush()
            os.fsync(stream.fileno())
        self.assertFalse(swai["same_blocks"](big, self.dst/"Assets/big.bin", 1 << 20))
        with patch.dict(G, digest_file=spy):
            d = swai["divergence"](self.src, self.dst, ("Assets", "Packages", "ProjectSettings"))
        self.assertEqual(d["changed"], 1)
        self.assertEqual(len(hashed), 2)

    def test_command_line(self):
        text = subprocess.run([CLI, "warm", self.src, self.dst], capture_output=True, text=True, check=True).stdout
        self.assertIn("storage sharing: yes", text)
        self.assertIn("Dry run only", text)
        self.assertFalse((self.dst/"Library").exists())
        text = subprocess.run([CLI, "warm", self.src, self.dst, "--apply", "--json"],
                              capture_output=True, text=True, check=True).stdout
        self.assertTrue(json.loads(text)["applied"])
        self.assertTrue((self.dst/"Library/ArtifactDB").exists())

    def test_sharing_report_and_history(self):
        log = self.work/"history.jsonl"
        cmd = [CLI, "sharing", self.src, self.dst, "--subdir", "Library", "--record", log, "--compare"]
        first = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        self.assertIn("0.0", first)
        run(source=self.src, target=self.dst)
        second = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        self.assertIn("since last record", second)
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(len(rows), 2)
        library_now = next(r for r in rows[1]["rows"] if r["path"] == str(self.dst/"Library"))
        self.assertLessEqual(library_now["unique"], 4096)
        self.assertGreater(library_now["shared"], 0)
        # Nothing recorded without the flags.
        plain = self.work/"none.jsonl"
        subprocess.run([CLI, "sharing", self.dst], capture_output=True, text=True, check=True,
                       env=dict(os.environ, HOME=str(self.work)))
        self.assertFalse(plain.exists())
        self.assertFalse((self.work/".local/share/swai/sharing.jsonl").exists())

    def test_plain_copy_has_no_sharing(self):
        shutil.copytree(self.src/"Library", self.dst/"Library", symlinks=True)
        share = swai["tree_sharing"](self.dst/"Library")
        self.assertEqual(share["shared"], 0)
        self.assertGreater(share["unique"], 3 << 20)


if __name__ == "__main__":
    unittest.main()
