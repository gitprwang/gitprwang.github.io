import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
from ftplib import error_perm
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("deploy_ftp", Path(__file__).parents[1] / "deploy_ftp.py")
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


class FakeFTP:
    def __init__(self, files=None, fail_retrieve=None, corrupt_upload=False):
        self.files = dict(files or {})
        self.directories = {"/", "/public_html"}
        for name in self.files:
            self.directories.update(str(parent) for parent in PurePosixPath(name).parents)
        self.directory = "/public_html"
        self.mutations = []
        self.fail_retrieve = fail_retrieve
        self.corrupt_upload = corrupt_upload

    def absolute(self, name):
        return str(PurePosixPath(self.directory) / name)

    def cwd(self, name):
        name = self.absolute(name)
        if name not in self.directories:
            raise error_perm("550 Directory does not exist")
        self.directory = name

    def mlsd(self):
        children = {}
        for name in self.files:
            if str(PurePosixPath(name).parent) == self.directory:
                children[PurePosixPath(name).name] = {"type": "file"}
        for name in self.directories:
            if name != "/" and str(PurePosixPath(name).parent) == self.directory:
                children[PurePosixPath(name).name] = {"type": "dir"}
        return children.items()

    def retrbinary(self, command, callback):
        name = self.absolute(command[5:])
        if name == self.fail_retrieve or name not in self.files:
            raise error_perm("550 Cannot read existing file")
        callback(self.files[name])

    def storbinary(self, command, data):
        name = self.absolute(command[5:])
        self.mutations.append(("upload", name))
        self.files[name] = data.read() + (b"corrupt" if self.corrupt_upload else b"")

    def mkd(self, name):
        name = self.absolute(name)
        self.mutations.append(("mkdir", name))
        self.directories.add(name)

    def rename(self, source, target):
        source, target = self.absolute(source), self.absolute(target)
        self.mutations.append(("rename", target))
        self.files[target] = self.files.pop(source)

    def delete(self, name):
        name = self.absolute(name)
        self.mutations.append(("delete", name))
        self.files.pop(name, None)

    def close(self):
        pass


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.site = self.root / "site"
        self.site.mkdir()
        (self.site / "index.html").write_bytes(b"new home")
        (self.site / "assets").mkdir()
        (self.site / "assets" / "main.css").write_bytes(b"new css")
        self.config = {"protocol": "ftp", "host": "example.invalid", "port": 21,
                       "username": "user", "password": "private-password", "directory": "/public_html"}

    def tearDown(self):
        self.temp.cleanup()

    def test_backups_precede_writes_and_homepage_is_last(self):
        ftp = FakeFTP({"/public_html/index.html": b"old home",
                       "/public_html/assets/main.css": b"old css",
                       "/public_html/unrelated.pdf": b"leave alone"})
        names = deploy.site_files(self.site)
        saved = deploy.backup(ftp, self.config, names, self.root / "backups")
        self.assertEqual(ftp.mutations, [])
        self.assertEqual((saved / "files" / "index.html").read_bytes(), b"old home")
        self.assertEqual(deploy.restore_files(saved, self.config), names)
        deploy.upload_files(ftp, self.config, self.site, names)
        self.assertEqual(ftp.files["/public_html/index.html"], b"new home")
        self.assertEqual(ftp.files["/public_html/unrelated.pdf"], b"leave alone")
        self.assertEqual(ftp.mutations[-1], ("rename", "/public_html/index.html"))
        self.assertFalse(any(action == "delete" for action, _ in ftp.mutations))

    def test_unreadable_existing_file_stops_before_remote_writes(self):
        ftp = FakeFTP({"/public_html/index.html": b"old"}, fail_retrieve="/public_html/index.html")
        with self.assertRaises(error_perm):
            deploy.backup(ftp, self.config, deploy.site_files(self.site), self.root / "backups")
        self.assertEqual(ftp.mutations, [])
        manifest = next((self.root / "backups").glob("*/manifest.json"))
        self.assertEqual(json.loads(manifest.read_text())["status"], "incomplete")

    def test_listing_permission_error_is_not_assumed_to_mean_missing_file(self):
        ftp = FakeFTP({"/public_html/index.html": b"old"})
        with patch.object(ftp, "mlsd", side_effect=error_perm("550 Permission denied")):
            with self.assertRaises(error_perm):
                deploy.backup(ftp, self.config, ["index.html"], self.root / "backups")
        self.assertEqual(ftp.mutations, [])

    def test_corrupted_upload_does_not_replace_original(self):
        ftp = FakeFTP({"/public_html/index.html": b"old"}, corrupt_upload=True)
        with self.assertRaises(RuntimeError):
            deploy.upload_files(ftp, self.config, self.site, ["index.html"])
        self.assertEqual(ftp.files["/public_html/index.html"], b"old")
        self.assertEqual(set(ftp.files), {"/public_html/index.html"})

    def test_missing_remote_directories_created_only_during_upload(self):
        ftp = FakeFTP()
        saved = deploy.backup(ftp, self.config, deploy.site_files(self.site), self.root / "backups")
        self.assertEqual(ftp.mutations, [])
        manifest = json.loads((saved / "manifest.json").read_text())
        self.assertEqual(manifest["files"], [])
        self.assertEqual(len(manifest["new_files"]), 2)
        deploy.upload_files(ftp, self.config, self.site, deploy.site_files(self.site))
        self.assertIn("/public_html/assets", ftp.directories)

    def test_restore_rejects_tampered_backup_and_wrong_destination(self):
        ftp = FakeFTP({"/public_html/index.html": b"old"})
        saved = deploy.backup(ftp, self.config, ["index.html"], self.root / "backups")
        with self.assertRaises(ValueError):
            deploy.restore_files(saved, dict(self.config, directory="/other"))
        (saved / "files" / "index.html").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            deploy.restore_files(saved, self.config)

    def test_private_paths_and_sources_rejected(self):
        for name in ["server.md", "terminal_proxy.txt", ".git/config", "../outside", "/outside", "a/../b", "C:\\file", "scripts/publish.py", "_config.yml", "name\nfile"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                deploy.safe_relative(name)
        (self.site / "server.md").write_text("never upload")
        with self.assertRaises(ValueError):
            deploy.site_files(self.site)

    def test_symlinked_file_is_rejected(self):
        link = self.site / "linked.html"
        try:
            link.symlink_to(self.site / "index.html")
        except OSError:
            self.skipTest("Symlink creation is not available on this system")
        with self.assertRaises(ValueError):
            deploy.site_files(self.site)

    def test_dry_run_does_not_read_config_or_connect(self):
        with patch.object(deploy, "read_config", side_effect=AssertionError("config read")), \
             patch.object(deploy, "connect", side_effect=AssertionError("connected")), \
             patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(deploy.main(["--site", str(self.site), "--dry-run"]), 0)

    def test_environment_settings_override_file(self):
        path = self.root / "config.md"
        path.write_text("# local\nhost: example.invalid\nusername: user\npassword: local-secret\ndirectory: /public_html\n")
        with patch.dict(os.environ, {"FTP_PASSWORD": "environment-secret", "FTP_PROTOCOL": "ftps"}, clear=True):
            config = deploy.read_config(path)
        self.assertEqual(config["password"], "environment-secret")
        self.assertEqual(config["protocol"], "ftps")
        self.assertEqual(config["encoding"], "gb18030")

    def test_error_messages_redact_password(self):
        with patch.object(deploy, "read_config", return_value=self.config), \
             patch.object(deploy, "connect", side_effect=RuntimeError("private-password failed")), \
             patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.assertEqual(deploy.main(["--check"]), 1)
        self.assertNotIn("private-password", errors.getvalue())
        self.assertIn("[redacted]", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
