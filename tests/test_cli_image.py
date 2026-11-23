import argparse
import hashlib
import io
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from regicide_update import cli_image, common as rc, image


_REAL_VERIFY_SHA256 = image.verify_sha256


class CliImageTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.cache_patch = mock.patch.object(image, "CACHE_DIR", Path(self.tmpdir.name))
        self.cache_patch.start()
        self.addCleanup(self.cache_patch.stop)

        self._orig_pretend = rc.PRETEND
        rc.PRETEND = True
        self.addCleanup(setattr, rc, "PRETEND", self._orig_pretend)

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("urllib.request.urlopen")
    def test_fetch_command_downloads_and_caches(self, mock_urlopen, _mock_root):
        response = mock.MagicMock()
        response.__enter__.return_value.headers.get.return_value = None
        response.__enter__.return_value.read.side_effect = [b"image data", b""]
        mock_urlopen.return_value = response
        url = "https://example.com/release.tar.xz"
        with mock.patch.object(sys, "argv", ["regicide-image", "fetch", url]):
            cli_image.main()
        mock_urlopen.assert_called_once_with(url, timeout=300)
        self.assertEqual((image.CACHE_DIR / "release.tar.xz").read_bytes(), b"image data")

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    def test_install_command_passes_staged_path_to_install_tarball(self, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        expected = hashlib.sha256(image_path.read_bytes()).hexdigest()
        argv = ["regicide-image", "install", str(image_path), "--checksum", expected]
        with mock.patch.object(sys, "argv", argv):
            cli_image.main()
        mock_install.assert_called_once_with(mock.ANY, "/roots", True)
        self.assertNotEqual(mock_install.call_args.args[0], image_path.resolve())

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.boot_entry.install_and_sync")
    def test_install_ab_command_uses_staged_path(self, mock_install_and_sync, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        mock_install_and_sync.return_value = "b"
        expected = hashlib.sha256(image_path.read_bytes()).hexdigest()
        argv = ["regicide-image", "install", "--ab", str(image_path), "--checksum", expected]
        with mock.patch.object(sys, "argv", argv):
            cli_image.main()
        mock_install_and_sync.assert_called_once_with(mock.ANY)
        self.assertNotEqual(mock_install_and_sync.call_args.args[0], image_path.resolve())

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.boot_entry.install_and_sync")
    def test_install_ab_with_empty_checksum_aborts_before_installing(self, mock_install_and_sync, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        argv = ["regicide-image", "install", "--ab", str(image_path), "--checksum", ""]
        stderr = io.StringIO()
        with mock.patch.object(sys, "argv", argv), redirect_stderr(stderr):
            with self.assertRaises(SystemExit):
                cli_image.main()
        self.assertIn("Invalid SHA256 digest", stderr.getvalue())
        mock_install_and_sync.assert_not_called()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.boot_entry.install_and_sync")
    def test_install_ab_with_bad_checksum_aborts_before_installing(self, mock_install_and_sync, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        argv = ["regicide-image", "install", "--ab", str(image_path), "--checksum", "0" * 64]
        with mock.patch.object(sys, "argv", argv):
            with self.assertRaises(SystemExit):
                cli_image.main()
        mock_install_and_sync.assert_not_called()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.boot_entry.install_and_sync")
    def test_install_ab_allows_explicit_unverified_override(self, mock_install_and_sync, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        mock_install_and_sync.return_value = "b"
        argv = ["regicide-image", "install", "--ab", str(image_path), "--allow-unverified"]
        with mock.patch.object(cli_image.rc, "warn") as mock_warn:
            with mock.patch.object(sys, "argv", argv):
                cli_image.main()
        self.assertIn("UNVERIFIED", mock_warn.call_args[0][0])
        mock_install_and_sync.assert_called_once_with(mock.ANY)

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    def test_install_without_verification_is_rejected(self, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        with mock.patch.object(sys, "argv", ["regicide-image", "install", str(image_path)]):
            with self.assertRaises(SystemExit):
                cli_image.main()
        mock_install.assert_not_called()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    def test_install_allows_explicit_unverified_override(self, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        argv = ["regicide-image", "install", str(image_path), "--allow-unverified"]
        with mock.patch.object(cli_image.rc, "warn") as mock_warn:
            with mock.patch.object(sys, "argv", argv):
                cli_image.main()
        self.assertIn("UNVERIFIED", mock_warn.call_args[0][0])
        mock_install.assert_called_once_with(mock.ANY, "/roots", True)

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    @mock.patch("regicide_update.image.verify_sha256")
    def test_install_with_checksum_verifies_before_installing(self, mock_verify, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        expected = hashlib.sha256(b"image data").hexdigest()
        calls = mock.Mock()
        calls.attach_mock(mock_verify, "verify_sha256")
        calls.attach_mock(mock_install, "install_tarball")
        argv = ["regicide-image", "install", str(image_path), "--checksum", expected]
        with mock.patch.object(sys, "argv", argv):
            cli_image.main()
        staged_path = mock_install.call_args.args[0]
        self.assertEqual(
            calls.mock_calls,
            [
                mock.call.verify_sha256(staged_path, expected),
                mock.call.install_tarball(staged_path, "/roots", True),
            ],
        )

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.boot_entry.install_and_sync")
    @mock.patch("regicide_update.image.verify_sha256")
    def test_install_ab_verifies_before_installing(self, mock_verify, mock_install_and_sync, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        mock_install_and_sync.return_value = "b"
        expected = hashlib.sha256(b"image data").hexdigest()
        calls = mock.Mock()
        calls.attach_mock(mock_verify, "verify_sha256")
        calls.attach_mock(mock_install_and_sync, "install_and_sync")
        argv = ["regicide-image", "install", "--ab", str(image_path), "--checksum", expected]
        with mock.patch.object(sys, "argv", argv):
            cli_image.main()
        staged_path = mock_install_and_sync.call_args.args[0]
        self.assertEqual(
            calls.mock_calls,
            [
                mock.call.verify_sha256(staged_path, expected),
                mock.call.install_and_sync(staged_path),
            ],
        )

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    def test_install_with_bad_checksum_aborts_before_installing(self, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        argv = ["regicide-image", "install", str(image_path), "--checksum", "0" * 64]
        with mock.patch.object(sys, "argv", argv):
            with self.assertRaises(SystemExit):
                cli_image.main()
        mock_install.assert_not_called()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    def test_install_with_empty_checksum_aborts_before_installing(self, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        argv = ["regicide-image", "install", str(image_path), "--checksum", ""]
        stderr = io.StringIO()
        with mock.patch.object(sys, "argv", argv), redirect_stderr(stderr):
            with self.assertRaises(SystemExit):
                cli_image.main()
        self.assertIn("Invalid SHA256 digest", stderr.getvalue())
        mock_install.assert_not_called()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.image.install_tarball")
    def test_install_verification_options_are_mutually_exclusive(self, mock_install, _mock_root):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        expected = hashlib.sha256(b"image data").hexdigest()
        argv = [
            "regicide-image", "install", str(image_path),
            "--checksum", expected, "--allow-unverified",
        ]
        with mock.patch.object(sys, "argv", argv):
            with self.assertRaises(SystemExit):
                cli_image.main()
        mock_install.assert_not_called()

    @mock.patch("regicide_update.image.install_tarball")
    @mock.patch("regicide_update.image.verify_sha256")
    def test_cmd_install_direct_uses_staged_bytes_after_source_replacement(
        self, mock_verify, mock_install
    ):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        original = b"original image data"
        image_path.write_bytes(original)
        expected = hashlib.sha256(original).hexdigest()
        staged_paths = []

        def verify_then_replace(path, checksum):
            self.assertIsNotNone(_REAL_VERIFY_SHA256)
            _REAL_VERIFY_SHA256(path, checksum)
            image_path.write_bytes(b"replacement image data")

        def capture_staged(path, _roots_mount, _reseed):
            staged_paths.append(path)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(path.parent.parent, Path("/var/tmp"))
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

        mock_verify.side_effect = verify_then_replace
        mock_install.side_effect = capture_staged
        args = argparse.Namespace(
            path=str(image_path),
            checksum=expected,
            allow_unverified=False,
            roots_mount="/roots",
            ab=False,
            reseed=True,
        )

        cli_image.cmd_install(args)

        self.assertEqual(len(staged_paths), 1)
        self.assertNotEqual(staged_paths[0], image_path.resolve())
        self.assertFalse(staged_paths[0].exists())

    @mock.patch("regicide_update.boot_entry.install_and_sync")
    @mock.patch("regicide_update.image.verify_sha256")
    def test_cmd_install_ab_uses_staged_bytes_after_source_replacement(
        self, mock_verify, mock_install_and_sync
    ):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        original = b"original image data"
        image_path.write_bytes(original)
        expected = hashlib.sha256(original).hexdigest()
        staged_paths = []

        def verify_then_replace(path, checksum):
            self.assertIsNotNone(_REAL_VERIFY_SHA256)
            _REAL_VERIFY_SHA256(path, checksum)
            image_path.write_bytes(b"replacement image data")

        def capture_staged(path):
            staged_paths.append(path)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(path.parent.parent, Path("/var/tmp"))
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            return "b"

        mock_verify.side_effect = verify_then_replace
        mock_install_and_sync.side_effect = capture_staged
        args = argparse.Namespace(
            path=str(image_path),
            checksum=expected,
            allow_unverified=False,
            roots_mount="/roots",
            ab=True,
            reseed=True,
        )

        cli_image.cmd_install(args)

        self.assertEqual(len(staged_paths), 1)
        self.assertNotEqual(staged_paths[0], image_path.resolve())
        self.assertFalse(staged_paths[0].exists())

    @mock.patch("regicide_update.image.install_tarball")
    def test_cmd_install_rejects_missing_verification_selection(self, mock_install):
        image_path = Path(self.tmpdir.name) / "release.tar.xz"
        image_path.write_bytes(b"image data")
        args = argparse.Namespace(
            path=str(image_path),
            checksum=None,
            allow_unverified=False,
            roots_mount="/roots",
            ab=False,
            reseed=True,
        )
        with self.assertRaises(SystemExit):
            cli_image.cmd_install(args)
        mock_install.assert_not_called()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("regicide_update.boot_entry.rollback_and_sync")
    def test_rollback_command_calls_rollback_and_sync(self, mock_rollback, _mock_root):
        mock_rollback.return_value = "a"
        with mock.patch.object(sys, "argv", ["regicide-image", "rollback"]):
            cli_image.main()
        mock_rollback.assert_called_once_with()

    @mock.patch("os.geteuid", return_value=0)
    @mock.patch("urllib.request.urlopen")
    def test_verify_command_checks_checksum(self, mock_urlopen, _mock_root):
        image_path = image.CACHE_DIR / "release.tar.xz"
        image_path.write_text("image data")
        expected = hashlib.sha256(image_path.read_bytes()).hexdigest()
        checksum_data = f"{expected}  {image_path.name}\n".encode()
        response = mock.MagicMock()
        response.__enter__.return_value.headers.get.return_value = str(len(checksum_data))
        response.__enter__.return_value.read.side_effect = [checksum_data, b""]
        mock_urlopen.return_value = response
        checksum_url = "https://example.com/checksums.sha256"
        argv = [
            "regicide-image", "verify", str(image_path),
            "--checksum-url", checksum_url,
        ]
        with mock.patch.object(sys, "argv", argv):
            cli_image.main()
        mock_urlopen.assert_called_once_with(checksum_url, timeout=60)


if __name__ == "__main__":
    unittest.main()
