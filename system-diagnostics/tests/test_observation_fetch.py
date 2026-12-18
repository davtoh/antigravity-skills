"""Tier 3 sidecar fetch (`fetch_url`): SSRF guards, content checks, redirects and route wiring. No Chrome needed."""
import json
import ssl
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_fetch as F
import observation_routes as R
import observation_store as S

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
JSON_H = {"Content-Type": "application/json"}
ROUTES = {
    "/ok.png": (200, "image/png", PNG), "/ok.jpg": (200, "image/jpeg", JPG),
    "/text": (200, "text/plain", b"hello"), "/lie.png": (200, "image/png", b"<html>not an image</html>"),
    "/pic.svg": (200, "image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
}


class _H(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/redir", "/redir-file", "/loop"):
            self.send_response(302)
            self.send_header("Location", {"/redir": "/ok.png", "/redir-file": "file:///etc/passwd", "/loop": "/loop"}[path])
            self.send_header("Content-Length", "0")
            return self.end_headers()
        status, ctype, body = ROUTES.get(path, (404, "text/plain", b"missing"))
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def allow_loopback(self):
        original = F._is_public
        F._is_public = lambda ip: True
        self.addCleanup(setattr, F, "_is_public", original)

    def assertRefused(self, url, status, code, **kw):
        with self.assertRaises(F.FetchError) as ctx:
            F.fetch_image(url, **kw)
        self.assertEqual((ctx.exception.status, ctx.exception.code), (status, code))

    def test_guard_refuses_non_public_targets_without_connecting(self):
        for host in ("127.0.0.1", "localhost", "10.0.0.5", "169.254.169.254", "192.168.1.1", "[::1]"):
            self.assertRefused(f"http://{host}:{self.srv.server_address[1]}/ok.png", 403, "forbidden_target")

    def test_scheme_credentials_and_empty_values_are_rejected(self):
        for bad in ("file:///etc/passwd", "ftp://example.com/a.png", "javascript:alert(1)", "//example.com/a.png", "http://user:pw@example.com/a.png"):
            self.assertRefused(bad, 400, "invalid_record")
        for bad in ("", None, 5):
            self.assertRefused(bad, 400, "invalid_record")

    def test_images_are_returned_with_sniffed_extension(self):
        self.allow_loopback()
        self.assertEqual(F.fetch_image(self.base + "/ok.png"), (PNG, "png"))
        self.assertEqual(F.fetch_image(self.base + "/ok.jpg"), (JPG, "jpg"))

    def test_non_images_are_refused(self):
        self.allow_loopback()
        self.assertRefused(self.base + "/text", 415, "unsupported_media_type")
        self.assertRefused(self.base + "/lie.png", 415, "unsupported_media_type")
        self.assertRefused(self.base + "/pic.svg", 415, "unsupported_media_type")
        self.assertRefused(self.base + "/missing", 502, "fetch_failed")

    def test_size_cap(self):
        self.allow_loopback()
        self.assertRefused(self.base + "/ok.png", 413, "payload_too_large", max_bytes=10)

    def test_redirects_are_followed_validated_and_bounded(self):
        self.allow_loopback()
        self.assertEqual(F.fetch_image(self.base + "/redir")[1], "png")
        self.assertRefused(self.base + "/redir-file", 400, "invalid_record")
        self.assertRefused(self.base + "/loop", 502, "fetch_failed")

    def test_unreachable_host_is_a_clean_failure(self):
        self.allow_loopback()
        self.assertRefused("http://127.0.0.1:1/a.png", 502, "fetch_failed")


class TlsContextTests(unittest.TestCase):
    """Only the RFC 5280 strict flag (default since Python 3.13) is relaxed; trust and hostname checks stay on."""

    def setUp(self):
        F._tls_context.cache_clear()
        self.addCleanup(F._tls_context.cache_clear)

    def test_only_the_strict_flag_is_cleared(self):
        default = ssl.create_default_context()
        default.verify_flags |= ssl.VERIFY_X509_STRICT  # same starting point on Python < 3.13
        before = default.verify_flags
        with mock.patch.object(F.ssl, "create_default_context", return_value=default):
            ctx = F._tls_context()
        self.assertEqual(ctx.verify_flags, before & ~ssl.VERIFY_X509_STRICT)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_connect_uses_the_shared_context_pinned_ip_and_server_name(self):
        raw, ctx = mock.Mock(), mock.Mock()
        with mock.patch.object(F.ssl, "create_default_context", return_value=ctx) as build, \
                mock.patch.object(F.socket, "create_connection", return_value=raw) as dial:
            ctx.verify_flags = ssl.VERIFY_X509_STRICT
            for _ in range(2):
                F._Pinned("img.example", 443, "203.0.113.7", 1.0, True).connect()
        build.assert_called_once_with()
        dial.assert_called_with(("203.0.113.7", 443), 1.0)
        ctx.wrap_socket.assert_called_with(raw, server_hostname="img.example")


class FetchRouteTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.ws, ignore_errors=True))
        self.obs, _ = S.add_observation(self.ws, {"kind": "element", "message": "shot", "selector": "img"})

    def post(self, body):
        st, _, out = R.handle("POST", f"/observations/{self.obs['id']}/screenshot", "", JSON_H, "127.0.0.1",
                              json.dumps(body).encode(), self.ws, {R.ENABLE_ENV: "1"})
        return st, json.loads(out)

    def test_route_refuses_loopback_and_writes_nothing(self):
        st, res = self.post({"fetch_url": "http://127.0.0.1:9/a.png"})
        self.assertEqual((st, res["error"]), (403, "forbidden_target"))
        self.assertFalse((self.ws / ".diagnostics" / "screenshots").exists())
        self.assertNotIn("screenshots", S.load_catalog(self.ws)["observations"][0])

    def test_route_stores_a_fetched_image_as_tier_3(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)  # cleanups run last-in first-out: stop serving, then release the socket
        self.addCleanup(srv.shutdown)
        original = F._is_public
        F._is_public = lambda ip: True
        self.addCleanup(setattr, F, "_is_public", original)
        st, res = self.post({"fetch_url": f"http://127.0.0.1:{srv.server_address[1]}/ok.jpg", "tier": 1})
        self.assertEqual((st, res["tier"], res["bytes"]), (201, 3, len(JPG)))
        self.assertTrue(res["path"].endswith("-1.jpg"))
        self.assertEqual((self.ws / res["path"]).read_bytes(), JPG)
        st2, res2 = self.post({"fetch_url": f"http://127.0.0.1:{srv.server_address[1]}/ok.png"})
        self.assertEqual((st2, res2["n"]), (201, 2))


if __name__ == "__main__":
    unittest.main()
