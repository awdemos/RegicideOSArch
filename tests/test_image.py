import hashlib
import http.client
import http.server
import os
import socket
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from regicide_update import common as rc, image


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.cache_patch = mock.patch.object(image, "CACHE_DIR", Path(self.tmpdir.name))
        self.cache_patch.start()
        self.addCleanup(self.cache_patch.stop)
        self._orig_pretend = rc.PRETEND
        rc.PRETEND = True
        self.addCleanup(setattr, rc, "PRETEND", self._orig_pretend)

    def _response(self, chunks, content_length=None):
        response = mock.MagicMock()
        entered = response.__enter__.return_value
        entered.headers.get.return_value = content_length
        entered.read.side_effect = chunks
        return response

    def _serve(self, path_map: dict[str, bytes]) -> str:
        root = Path(self.tmpdir.name)
        for name, data in path_map.items():
            (root / name).write_bytes(data)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self2):
                target = root / self2.path.lstrip("/")
                if not target.is_file():
                    self2.send_error(404)
                    return
                self2.send_response(200)
                self2.send_header("Content-Length", str(target.stat().st_size))
                self2.end_headers()
                with target.open("rb") as source:
                    while chunk := source.read(65536):
                        self2.wfile.write(chunk)

            def log_message(self2, *args, **kwargs):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def _assert_no_temporary_files(self, destination):
        self.assertEqual(list(destination.parent.glob(f".{destination.name}.*.tmp")), [])

    def test_ensure_cache_creates_directory(self):
        image.ensure_cache()
        self.assertTrue(image.CACHE_DIR.is_dir())

    def test_fetch_downloads_to_cache(self):
        response = self._response([b"image payload", b""])
        with mock.patch("urllib.request.urlopen", return_value=response) as mock_urlopen:
            dest = image.fetch("https://example.com/regicide/release.tar.xz")
        self.assertEqual(dest, image.CACHE_DIR / "release.tar.xz")
        self.assertEqual(dest.read_bytes(), b"image payload")
        mock_urlopen.assert_called_once_with(
            "https://example.com/regicide/release.tar.xz", timeout=300
        )
        self.assertEqual(
            response.__enter__.return_value.read.call_args_list,
            [mock.call(1024 * 1024), mock.call(1024 * 1024)],
        )
        self._assert_no_temporary_files(dest)

    def test_fetch_rejects_url_without_filename(self):
        with self.assertRaises(SystemExit):
            image.fetch("https://example.com/regicide/")

    def test_download_interrupted_read_preserves_existing_file_and_cleans_temporary_data(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([b"partial", OSError("interrupted")])
        with mock.patch("urllib.request.urlopen", return_value=response):
            with self.assertRaises(SystemExit):
                image._download("https://example.com/release.tar.xz", destination)
        self.assertEqual(destination.read_bytes(), b"known good")
        self._assert_no_temporary_files(destination)

    def test_download_write_failure_preserves_existing_file_and_cleans_temporary_data(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([b"partial", b""], content_length="7")
        write = mock.Mock(side_effect=OSError("write failed"))
        real_named_temporary_file = tempfile.NamedTemporaryFile

        def failing_named_temporary_file(*args, **kwargs):
            temporary = real_named_temporary_file(*args, **kwargs)
            temporary.write = write
            return temporary

        with mock.patch("urllib.request.urlopen", return_value=response):
            with mock.patch.object(
                image.tempfile, "NamedTemporaryFile", side_effect=failing_named_temporary_file
            ):
                with mock.patch.object(rc, "die", wraps=rc.die) as mock_die:
                    with self.assertRaises(SystemExit) as raised:
                        image._download("https://example.com/release.tar.xz", destination)
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("write failed", mock_die.call_args.args[0])
        write.assert_called_once_with(b"partial")
        response.__enter__.return_value.read.assert_called_once_with(1024 * 1024)
        self.assertEqual(destination.read_bytes(), b"known good")
        self._assert_no_temporary_files(destination)

    def test_download_truncated_response_preserves_existing_file(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([b"partial", b""], content_length="20")
        with mock.patch("urllib.request.urlopen", return_value=response):
            with self.assertRaises(SystemExit):
                image._download("https://example.com/release.tar.xz", destination)
        self.assertEqual(destination.read_bytes(), b"known good")
        self._assert_no_temporary_files(destination)

    def test_download_rejects_malformed_and_negative_content_lengths(self):
        for content_length in ("not-a-length", "-1"):
            with self.subTest(content_length=content_length):
                destination = image.CACHE_DIR / "release.tar.xz"
                destination.write_bytes(b"known good")
                response = self._response([b"partial", b""], content_length=content_length)
                with mock.patch("urllib.request.urlopen", return_value=response):
                    with self.assertRaises(SystemExit):
                        image._download("https://example.com/release.tar.xz", destination)
                self.assertEqual(destination.read_bytes(), b"known good")
                self._assert_no_temporary_files(destination)

    def test_download_replace_failure_preserves_existing_file(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([b"new data", b""])
        with mock.patch("urllib.request.urlopen", return_value=response):
            with mock.patch.object(image.os, "replace", side_effect=OSError("replace failed")):
                with self.assertRaises(SystemExit):
                    image._download("https://example.com/release.tar.xz", destination)
        self.assertEqual(destination.read_bytes(), b"known good")
        self._assert_no_temporary_files(destination)

    def test_download_cleanup_failure_reports_original_and_cleanup_errors(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([b"partial", OSError("interrupted")])
        with mock.patch("urllib.request.urlopen", return_value=response):
            with mock.patch.object(Path, "unlink", side_effect=OSError("cleanup failed")):
                with mock.patch.object(rc, "die", wraps=rc.die) as mock_die:
                    with self.assertRaises(SystemExit):
                        image._download("https://example.com/release.tar.xz", destination)
        message = mock_die.call_args.args[0]
        self.assertIn("interrupted", message)
        self.assertIn("cleanup failed", message)
        self.assertEqual(destination.read_bytes(), b"known good")

    def test_download_parent_creation_failure_is_managed(self):
        destination = image.CACHE_DIR / "nested" / "release.tar.xz"
        with mock.patch("urllib.request.urlopen") as mock_urlopen:
            with mock.patch.object(Path, "mkdir", side_effect=OSError("mkdir failed")):
                with mock.patch.object(rc, "die", wraps=rc.die) as mock_die:
                    with self.assertRaises(SystemExit):
                        image._download("https://example.com/release.tar.xz", destination)
        self.assertIn("mkdir failed", mock_die.call_args.args[0])
        mock_urlopen.assert_not_called()

    def test_download_manages_network_protocol_and_value_errors(self):
        errors = (
            urllib.error.URLError("network failed"),
            TimeoutError("timed out"),
            http.client.HTTPException("protocol failed"),
            OSError("I/O failed"),
            ValueError("invalid value"),
        )
        for error in errors:
            with self.subTest(error=error):
                destination = image.CACHE_DIR / "release.tar.xz"
                destination.write_bytes(b"known good")
                with mock.patch("urllib.request.urlopen", side_effect=error):
                    with self.assertRaises(SystemExit):
                        image._download("https://example.com/release.tar.xz", destination)
                self.assertEqual(destination.read_bytes(), b"known good")
                self._assert_no_temporary_files(destination)

    def test_download_manages_value_error_during_read(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([ValueError("invalid read")])
        with mock.patch("urllib.request.urlopen", return_value=response):
            with self.assertRaises(SystemExit):
                image._download("https://example.com/release.tar.xz", destination)
        self.assertEqual(destination.read_bytes(), b"known good")
        self._assert_no_temporary_files(destination)

    def test_download_uses_unique_same_directory_temporary_file_and_fsync(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        destination.write_bytes(b"known good")
        response = self._response([b"new data", b""], content_length="8")
        replaced = []
        real_replace = os.replace

        def capture_replace(source, target):
            replaced.append((Path(source), Path(target)))
            return real_replace(source, target)

        with mock.patch("urllib.request.urlopen", return_value=response):
            with mock.patch.object(image.os, "replace", side_effect=capture_replace):
                with mock.patch.object(image.os, "fsync", wraps=os.fsync) as mock_fsync:
                    image._download("https://example.com/release.tar.xz", destination)
        self.assertEqual(destination.read_bytes(), b"new data")
        mock_fsync.assert_called_once()
        self.assertEqual(len(replaced), 1)
        temporary, target = replaced[0]
        self.assertEqual(target, destination)
        self.assertEqual(temporary.parent, destination.parent)
        self.assertNotEqual(temporary, destination)
        self.assertTrue(temporary.name.startswith(f".{destination.name}."))
        self._assert_no_temporary_files(destination)

    def test_download_does_not_change_global_socket_timeout(self):
        destination = image.CACHE_DIR / "release.tar.xz"
        response = self._response([b"new data", b""])
        original_timeout = socket.getdefaulttimeout()
        with mock.patch("urllib.request.urlopen", return_value=response):
            with mock.patch("socket.setdefaulttimeout", wraps=socket.setdefaulttimeout) as mock_timeout:
                image._download("https://example.com/release.tar.xz", destination, timeout=12)
        mock_timeout.assert_not_called()
        self.assertEqual(socket.getdefaulttimeout(), original_timeout)

    def test_verify_checksum_downloads_checksum_file_and_normalizes_digest(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_text("image data")
        expected = hashlib.sha256(image_file.read_bytes()).hexdigest()
        url_root = self._serve(
            {"checksums.sha256": f"  {expected.upper()}  {image_file.name}  \n".encode()}
        )
        result = image.verify_checksum(image_file, f"{url_root}/checksums.sha256")
        self.assertTrue(result)

    def test_verify_checksum_mismatch_dies(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_text("image data")
        url_root = self._serve(
            {"checksums.sha256": f"{'0' * 64}  {image_file.name}\n".encode()}
        )
        with self.assertRaises(SystemExit):
            image.verify_checksum(image_file, f"{url_root}/checksums.sha256")

    def test_verify_checksum_rejects_malformed_digest(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_bytes(b"image data")
        for expected in ("not-a-sha256", "0" * 63, "0" * 65, "g" * 64):
            with self.subTest(expected=expected):
                url_root = self._serve(
                    {f"checksums-{len(expected)}.sha256": f"{expected}  {image_file.name}\n".encode()}
                )
                with mock.patch.object(rc, "die", wraps=rc.die) as mock_die:
                    with self.assertRaises(SystemExit):
                        image.verify_checksum(
                            image_file, f"{url_root}/checksums-{len(expected)}.sha256"
                        )
                mock_die.assert_called_once_with(f"Invalid SHA256 digest for {image_file.name}")

    def test_verify_checksum_skips_when_url_none(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        self.assertTrue(image.verify_checksum(image_file, None))

    def test_verify_sha256_matches_normalized_digest(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_bytes(b"image data")
        expected = hashlib.sha256(image_file.read_bytes()).hexdigest()
        self.assertTrue(image.verify_sha256(image_file, f"  {expected.upper()}\n"))

    def test_verify_sha256_mismatch_dies(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_bytes(b"image data")
        with self.assertRaises(SystemExit):
            image.verify_sha256(image_file, "0" * 64)

    def test_verify_sha256_rejects_malformed_digest(self):
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_bytes(b"image data")
        for expected in ("", "not-a-sha256", "0" * 63, "0" * 65, "g" * 64):
            with self.subTest(expected=expected):
                with mock.patch.object(rc, "die", wraps=rc.die) as mock_die:
                    with self.assertRaises(SystemExit):
                        image.verify_sha256(image_file, expected)
                mock_die.assert_called_once_with(f"Invalid SHA256 digest for {image_file.name}")

    def test_install_tarball_dies_when_not_btrfs(self):
        roots_mount = self.tmpdir.name
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_text("")
        with mock.patch.object(rc, "is_btrfs", return_value=False):
            with self.assertRaises(SystemExit):
                image.install_tarball(image_file, roots_mount)

    def test_install_tarball_extracts_xz_tarball(self):
        roots_mount = self.tmpdir.name
        image_file = image.CACHE_DIR / "release.tar.xz"
        image_file.write_text("")
        with mock.patch.object(rc, "is_btrfs", return_value=True):
            with mock.patch.object(rc, "execute") as mock_execute:
                image.install_tarball(image_file, roots_mount, reseed=False)
        mock_execute.assert_any_call(
            "tar", ["-C", roots_mount, "-x", "-p", "-J", "-f", str(image_file)]
        )

    def test_install_tarball_runs_seed_script_when_present(self):
        roots_mount = self.tmpdir.name
        seed_dir = os.path.join(roots_mount, "usr", "lib", "regicide-update")
        os.makedirs(seed_dir)
        seed_script = os.path.join(seed_dir, "seed-overlays.sh")
        Path(seed_script).touch()
        image_file = image.CACHE_DIR / "release.tar"
        image_file.write_text("")
        with mock.patch.object(rc, "is_btrfs", return_value=True):
            with mock.patch.object(rc, "execute") as mock_execute:
                image.install_tarball(image_file, roots_mount, reseed=True)
        mock_execute.assert_any_call("bash", [seed_script, roots_mount, "/overlay"])


if __name__ == "__main__":
    unittest.main()
