import os
import io
from contextlib import redirect_stderr
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

archive = runpy.run_path(str(Path(__file__).with_name("swai-archive")))


class ArchiveTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                archive["snapshot"].__globals__, guard=lambda *args: None):
            root = Path(folder)
            src, base, tmp = [root/name for name in ("source", "published", "scratch")]
            tmp.mkdir()
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")

            def git(*args, repo=src):
                return subprocess.check_output(["git", "-c", "user.name=swai",
                                                "-c", "user.email=example.invalid", *args],
                                               cwd=repo, env=env, stderr=subprocess.PIPE)

            src.mkdir()
            base.mkdir()
            git("init", "-q", "-b", "main")
            (src/"a").write_text("base")
            (src/"b").write_text("delete me")
            git("add", ".")
            git("commit", "-qm", "base")
            git("init", "--bare", "-q", "-b", "main", repo=base)
            git("fetch", str(src), "main:refs/heads/main", repo=base)
            git("switch", "-qc", "changes")
            (src/"a").write_text("unpublished")
            git("commit", "-qam", "private")
            (src/"a").write_text("index")
            git("add", "a")
            (src/"a").write_text("worktree")
            (src/"b").unlink()
            (src/"untracked file").write_text("new")
            (src/"Library").mkdir()
            (src/"Library/data").write_text("cache")
            output = archive["snapshot"](src, None, tmp)
            saved = root/(archive["digest"](output)+".tar")
            output.rename(saved)
            target = root/"restored"
            archive["portable_restore"](saved, target)
            with self.assertRaises(ValueError):
                archive["portable_restore"](saved, target)
            self.assertEqual(git("rev-parse", "HEAD"), git("rev-parse", "HEAD", repo=target))
            self.assertEqual(git("show", ":a", repo=target), b"index")
            self.assertEqual((target/"a").read_text(), "worktree")
            self.assertFalse((target/"b").exists())
            self.assertEqual((target/"untracked file").read_text(), "new")
            self.assertEqual((target/"Library/data").read_text(), "cache")

class PortableTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.src = self.root/"src"
        self.src.mkdir()
        self.dest = self.root/"dest"
        self.vault = self.root/"vault"
        env = patch.dict(os.environ, SWAI_BACKUP_DIR=str(self.vault), SWAI_RCLONE_REMOTE="",
                         HOME=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-qb", "main")
        (self.src/"d").mkdir()
        (self.src/"d/x").write_text("original")
        self.commit()

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
                                        "user.email=test.invalid", *args], cwd=cwd or self.src)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test")

    def recover(self):
        saved = archive["portable_backup"](self.src)
        archive["portable_restore"](saved, self.dest)
        return saved

    def test_windows_archive_flush(self):
        # Windows requires write access for fsync and cannot open a
        # directory descriptor. Keep pathlib on the host filesystem.
        windows = Mock(wraps=os)
        windows.name = "nt"
        windows.environ = os.environ
        windows.open.side_effect = AssertionError("unexpected directory descriptor")

        def flush(fd):
            os.write(fd, b"")  # fails with EBADF for a read-only descriptor
            os.fsync(fd)

        windows.fsync.side_effect = flush
        with patch.dict(archive["portable_backup"].__globals__, os=windows):
            saved = archive["portable_backup"](self.src)
        windows.fsync.assert_called_once()
        windows.open.assert_not_called()
        archive["portable_restore"](saved, self.dest)
        self.assertEqual((self.dest/"d/x").read_text(), "original")

    def test_directory_becomes_file(self):
        (self.src/"d/x").unlink()
        (self.src/"d").rmdir()
        (self.src/"d").write_text("file")
        self.recover()
        self.assertEqual((self.dest/"d").read_text(), "file")
        self.assertEqual(self.git("show", ":d/x", cwd=self.dest), b"original")

    def test_trial_and_atomic_restore(self):
        saved = archive["portable_backup"](self.src)
        def fail(output, dest, *args):
            dest.mkdir()
            raise ValueError("trial failed")
        with patch.dict(archive["portable_backup"].__globals__, unpack=fail):
            with self.assertRaises(ValueError):
                archive["portable_restore"](saved, self.dest)
            self.assertFalse(self.dest.exists())
            (self.src/"new").touch()
            with self.assertRaises(ValueError):
                archive["portable_backup"](self.src)
        self.assertEqual(list(self.vault.glob("*.tar")), [saved])

    def test_links_and_nested(self):
        (self.src/".gitignore").write_text("node_modules/\n")
        tracked = self.src/"tracked"
        tracked.symlink_to("old")
        self.commit()
        tracked.unlink()
        tracked.symlink_to("new")
        (self.src/"node_modules").mkdir()
        (self.src/"node_modules/.bin").symlink_to("/missing")
        (self.src/"other").symlink_to("../outside")
        self.git("init", "-q", "nested")
        with redirect_stderr(io.StringIO()) as stderr:
            self.recover()
        self.assertIn("nested", stderr.getvalue())
        for name in ("tracked", "node_modules/.bin", "other"):
            self.assertEqual(os.readlink(self.src/name), os.readlink(self.dest/name))
        self.assertFalse((self.dest/"nested").exists())

    def test_missing_lfs(self):
        pointer = "version https://git-lfs.github.com/spec/v1\noid sha256:"+"a"*64+"\nsize 12\n"
        (self.src/"pointer").write_text(pointer)
        self.commit()
        with redirect_stderr(io.StringIO()) as stderr:
            self.recover()
        self.assertIn("LFS", stderr.getvalue())
        self.assertEqual((self.dest/"pointer").read_text(), pointer)

    def test_submodule(self):
        self.git("-c", "protocol.file.allow=always", "submodule", "add", str(self.src), "sub")
        self.commit()
        self.recover()
        self.assertEqual(self.git("ls-files", "-s", "sub"), self.git("ls-files", "-s", "sub", cwd=self.dest))

    def test_skip_worktree(self):
        self.git("update-index", "--skip-worktree", "d/x")
        (self.src/"d/x").unlink()
        self.recover()
        self.assertEqual(self.git("ls-files", "-v", cwd=self.dest), b"S d/x\n")
        self.assertFalse((self.dest/"d/x").exists())

    def test_sparse_detached(self):
        self.git("switch", "--detach")
        self.git("sparse-checkout", "set", "other")
        self.recover()
        self.assertEqual(self.git("ls-files", "-v"), self.git("ls-files", "-v", cwd=self.dest))
        self.assertFalse((self.dest/"d/x").exists())
        self.assertEqual(self.git("branch", "--show-current", cwd=self.dest), b"")

    def test_empty_and_unity(self):
        (self.src/"empty").mkdir()
        (self.src/"Library").mkdir()
        (self.src/"Library/data").touch()
        self.recover()
        self.assertTrue((self.dest/"empty").is_dir())
        self.assertTrue((self.dest/"Library/data").exists())
        (self.src/"Assets").mkdir()
        (self.src/"ProjectSettings").mkdir()
        (self.src/"ProjectSettings/ProjectVersion.txt").touch()
        self.dest = self.root/"unity"
        self.recover()
        self.assertFalse((self.dest/"Library").exists())

    def test_history_cost_and_reuse(self):
        (self.src/"large").write_bytes(os.urandom(40*1024**2))
        self.commit()
        (self.src/"d/x").write_text("12345")
        saved = self.recover()
        self.assertLess(saved.stat().st_size, 65536)
        for _ in range(2):
            self.assertEqual(archive["portable_backup"](self.src), saved)
        self.assertEqual(len(list(self.vault.glob("*.tar"))), 1)
        self.assertEqual((self.dest/"large").read_bytes(), (self.src/"large").read_bytes())

    def test_published_delta_and_retention(self):
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        (self.src/"committed").write_text("new")
        self.commit()
        for i in range(6):
            (self.src/"d/x").write_text(str(i))
            saved = archive["portable_backup"](self.src)
        self.assertEqual(len(list(self.vault.glob("*.tar"))), 5)
        archive["portable_backup"](self.src, keep=2, prune=True)
        self.assertEqual(len(list(self.vault.glob("*.tar"))), 2)
        alternate = self.root/"alternate"
        self.src.rename(alternate)
        archive["portable_restore"](saved, self.dest, alternate)
        self.assertEqual((self.dest/"committed").read_text(), "new")
        self.assertFalse((self.dest/".git/objects/info/alternates").exists())

    def test_macos_high_load_backup_and_restore(self):
        # Exercise both archive steps of clone --apply under the runner load
        # condition without requiring APFS or changing the host platform.
        (self.src/"extra").write_text("private change")
        with patch.dict(archive["guard"].__globals__, sys=Mock(platform="darwin"),
                        SITE={"guard_timeout": 0}), \
                patch("os.getloadavg", return_value=(40, 0, 0), create=True) as load:
            self.recover()
            load.assert_not_called()
            self.assertEqual((self.dest/"extra").read_text(), "private change")
            with patch("shutil.disk_usage") as usage:
                usage.return_value.free = 0
                with self.assertRaisesRegex(ValueError, "insufficient free space"):
                    archive["guard"]()
                usage.assert_called_once_with(self.vault)

    def test_guard_volume_and_timeout(self):
        self.vault.mkdir()
        with patch("shutil.disk_usage") as usage, \
                patch("os.getloadavg", return_value=(40, 0, 0), create=True), \
                patch("time.sleep", side_effect=AssertionError), \
                patch.dict(archive["guard"].__globals__, sys=Mock(platform="linux"),
                           SITE={"guard_timeout": 0}):
            usage.return_value.free = 10**12
            with self.assertRaisesRegex(ValueError, "load"):
                archive["guard"]()
            usage.assert_called_with(self.vault)

    def test_moved_clone(self):
        clone = self.root/"clone"
        self.git("clone", "-q", str(self.src), str(clone))
        (clone/"edit").write_text("private")
        saved = archive["portable_backup"](clone)
        clone.rename(self.root/"moved")
        cli = Path(__file__).with_name("swai-store").resolve()
        subprocess.check_output([cli, "restore", saved, self.dest, "--apply", "--fetch-base"])
        self.assertEqual((self.dest/"edit").read_text(), "private")
        self.assertFalse((self.dest/".git/objects/info/alternates").exists())
        self.src.rename(self.root/"gone")
        with self.assertRaisesRegex(ValueError, r"missing base .*clone.*restore --base"):
            archive["portable_restore"](saved, self.root/"retry")
        self.assertFalse((self.root/"retry").exists())
        archive["portable_restore"](saved, self.root/"retry", self.root/"moved")
        self.assertEqual((self.root/"retry/d/x").read_text(), "original")

    def test_shared_untracked_payloads(self):
        (self.src/".gitignore").write_text("ignored\n")
        self.commit()
        data = os.urandom(2**20)
        (self.src/"ignored").write_bytes(data)
        (self.src/"untracked").write_bytes(data)
        first = archive["portable_backup"](self.src)
        (self.src/"d/x").write_text("change")
        second = archive["portable_backup"](self.src)
        self.assertNotEqual(first, second)
        self.assertLess(first.stat().st_size + second.stat().st_size, 65536)
        blobs = [p for p in self.vault.rglob("*") if p.is_file() and p.stat().st_size == len(data)]
        self.assertEqual(len(blobs), 1)
        for saved in (first, second):
            dest = self.root/saved.stem
            archive["portable_restore"](saved, dest)
            self.assertEqual((dest/"ignored").read_bytes(), data)
            self.assertEqual((dest/"untracked").read_bytes(), data)
        blobs[0].write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            archive["portable_restore"](second, self.dest)
        self.assertFalse(self.dest.exists())

    def test_verified_noop(self):
        (self.src/"extra").write_text("data")
        saved = archive["portable_backup"](self.src)
        def unexpected(*args, **kwargs):
            self.fail("unchanged state ran another snapshot or trial")
        with patch.dict(archive["portable_backup"].__globals__, snapshot=unexpected, staged_restore=unexpected):
            self.assertEqual(archive["portable_backup"](self.src), saved)
        (self.src/"extra").write_text("edit")
        self.assertNotEqual(archive["portable_backup"](self.src), saved)

    def test_prune_keeps_referenced_objects(self):
        twin = self.root/"twin"
        self.git("clone", "-q", str(self.src), str(twin))
        for folder in (self.src, twin):
            (folder/"local").write_bytes(b"shared")
            saved = archive["portable_backup"](folder)
        (self.src/"local").write_bytes(b"replacement")
        archive["portable_backup"](self.src, keep=1)
        archive["portable_restore"](saved, self.dest)
        self.assertEqual((self.dest/"local").read_bytes(), b"shared")
        (twin/"local").unlink()
        archive["portable_backup"](twin, keep=1)
        self.assertEqual([p.read_bytes() for p in (self.vault/"objects").iterdir()], [b"replacement"])

    def test_restore_offline_by_default(self):
        import json
        import tarfile
        import threading
        from http.server import HTTPServer, BaseHTTPRequestHandler

        class Listener(HTTPServer):
            contacted = False

            def process_request(self, request, address):
                self.contacted = True
                self.shutdown_request(request)

        with Listener(("localhost", 0), BaseHTTPRequestHandler) as listener:
            host, port = listener.server_address
            base = dict(oid="a"*40, repository=str(self.root/"missing"),
                        remote=f"https://{host}:{port}/repo")
            manifest = dict(base=base, published=base["oid"], files={}, branch="main")
            raw = json.dumps(manifest).encode()
            header = tarfile.TarInfo("manifest.json")
            header.size = len(raw)
            path = self.root/"forged"
            with tarfile.open(path, "w") as tar:
                tar.addfile(header, io.BytesIO(raw))
            saved = path.rename(self.root/(archive["digest"](path)+".tar"))
            cli = Path(__file__).with_name("swai-store").resolve()
            thread = threading.Thread(target=listener.serve_forever, args=(0.02,))
            thread.start()
            try:
                result = subprocess.run([cli, "restore", saved, self.dest, "--apply"],
                                        capture_output=True, text=True, timeout=15,
                                        env=dict(os.environ, NO_PROXY="*", no_proxy="*"))
            finally:
                listener.shutdown()
                thread.join()
            self.assertFalse(listener.contacted)
            self.assertEqual(result.returncode, 1)
            self.assertIn("--fetch-base", result.stderr)
            self.assertIn("--base", result.stderr)
            self.assertFalse(self.dest.exists())

    def test_prune_interrupted_payloads(self):
        for i in range(4):
            (self.src/str(i)).write_text(str(i))
        with patch.dict(archive["portable_backup"].__globals__,
                        staged_restore=Mock(side_effect=KeyboardInterrupt)):
            with self.assertRaises(KeyboardInterrupt):
                archive["portable_backup"](self.src)
        for i in range(4):
            (self.src/str(i)).unlink()
        archive["portable_backup"](self.src, prune=True)
        self.assertEqual(list((self.vault/"objects").iterdir()), [])

    def test_repair_payload(self):
        (self.src/"local").write_bytes(b"original")
        saved = archive["portable_backup"](self.src)
        obj, = (self.vault/"objects").iterdir()
        for changed in (False, True):
            obj.write_bytes(b"damaged!")
            if changed:
                (self.src/"d/x").write_text("new state")
            archive["portable_backup"](self.src)
            self.assertEqual(obj.read_bytes(), b"original")
        archive["portable_restore"](saved, self.dest)
        self.assertEqual((self.dest/"local").read_bytes(), b"original")

    def test_mid_backup_edit(self):
        import shutil
        path = self.src/"draft.txt"
        path.write_text("before")
        copy = shutil.copyfileobj
        def change(src, dst):
            path.write_text("during")
            copy(src, dst)
        with patch.object(shutil, "copyfileobj", change):
            with self.assertRaisesRegex(ValueError, r"workspace changed during backup: draft.txt.*retry"):
                archive["portable_backup"](self.src)
        self.assertFalse(list(self.vault.glob("*.tar")))
