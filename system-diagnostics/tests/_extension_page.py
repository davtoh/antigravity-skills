"""Base case for the extension browser tests: the built extension, a strict page and a real store that requires its token."""

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cdp_inspect  # noqa: E402
import observation_extension  # noqa: E402
import observation_routes as routes  # noqa: E402
import observation_token  # noqa: E402
from _cdp_page import stop_servers  # noqa: E402
from _cdp_pipe import PipeBrowser, wait_for  # noqa: E402

STRICT = ("default-src 'none'; script-src 'nonce-abc'; style-src 'nonce-abc'; connect-src 'self'; frame-src 'self'; "
          "require-trusted-types-for 'script'; trusted-types 'none'")
PAGE = """<!doctype html><meta charset=utf-8><title>strict</title><button id=target>Page button</button><iframe id=frame src=/inner></iframe>
<script nonce=abc>document.getElementById('target').onclick = function () {
  fetch('/ping?secret=1'); console.error('page-err'); console.warn('page-warn'); history.pushState({}, '', '#pushed');
  var x = new XMLHttpRequest(); x.open('POST', '/xhr'); x.send(); setTimeout(function () { throw new Error('boom'); }, 0);
  var end = performance.now() + 120; while (performance.now() < end) {} };</script>"""
FONT_PAGE = """<!doctype html><meta charset=utf-8><style nonce=abc>@font-face{font-family:Near;src:url(/font.ttf)}
#words{width:130px;padding-bottom:90px;font:20px/30px Near;background:#fff;color:#000}</style><div id=words>mmmm mmmm mmmm mmmm</div>"""
ENV = {"FRONTIER_DEBUG_OBSERVATIONS": "1", "FRONTIER_OBS_REQUIRE_TOKEN": "1"}
HUD = "document.querySelector('#__frontier_hud__')"


def browser_binary():
    try:
        path = Path(cdp_inspect.find_chrome_executable())
        return str(path) if path.exists() and os.name == "posix" else None
    except Exception:
        return None


class QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, headers, body):
        self.send_response(code)
        for key, value in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


class PageHandler(QuietHandler):
    calls = []
    font = b""  # set by the test that opens /font-page
    gate = threading.Event()  # while cleared, /slow never finishes loading: its frame waits here
    gate.set()

    def _any(self):
        path = self.path.split("?")[0]
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if path in ("/ping", "/xhr"):
            type(self).calls.append((path, self.headers.get("X-Debug-Recording-Id")))
            return self.reply(200, {"Content-Type": "application/json"}, b"{}")
        if path == "/own-hud":
            return self.reply(200, {"Content-Type": "text/html"}, b"<div id=__frontier_hud__></div>")
        if path == "/slow":
            return self.reply(200, {"Content-Type": "text/html"}, b"<p>slow</p><iframe src=/slow-frame></iframe>")
        if path == "/slow-frame":
            type(self).gate.wait(30)
            return self.reply(200, {"Content-Type": "text/html"}, b"done")
        if path == "/font.ttf":
            return self.reply(200, {"Content-Type": "font/ttf"}, type(self).font)
        if path == "/font-page":
            return self.reply(200, {"Content-Type": "text/html", "Content-Security-Policy": STRICT + "; font-src 'self'"}, FONT_PAGE.encode())
        body = b"<button id=inner>Inner</button>" if path == "/inner" else PAGE.encode()
        return self.reply(200, {"Content-Type": "text/html", "Content-Security-Policy": STRICT}, body)

    do_GET = do_POST = _any


def store_handler(ws):
    class Store(QuietHandler):
        """The real routes, with no CORS headers at all: the service worker must not need them."""

        def _any(self):
            url, size = urlsplit(self.path), int(self.headers.get("Content-Length") or 0)
            self.reply(*routes.handle(self.command, url.path[len(routes.BASE_PATH):], url.query, dict(self.headers.items()),
                                      self.client_address[0], self.rfile.read(size) if size else b"", ws, ENV))

        do_GET = do_POST = do_PATCH = do_DELETE = _any
    return Store


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@unittest.skipUnless(browser_binary(), "Chrome/Chromium not available (or no POSIX debugging pipe)")
class ExtensionCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        cls.ws = root / "ws"
        cls.ws.mkdir()
        cls.token = observation_token.load_or_create(cls.ws)
        pages, cls.site = serve(PageHandler)
        stores, cls.store_url = serve(store_handler(cls.ws))
        cls.addClassCleanup(stop_servers, pages, stores)
        observation_extension.build(root / "ext")
        cls.browser = PipeBrowser(browser_binary(), root / "profile", "--host-resolver-rules=MAP *.test 127.0.0.1")
        cls.addClassCleanup(cls.browser.close)
        try:
            cls.ext_id = cls.browser.send("Extensions.loadUnpacked", {"path": str(root / "ext")})["id"]
        except RuntimeError as exc:
            raise unittest.SkipTest(f"this browser cannot load an unpacked extension: {exc}")
        cls.worker = cls.browser.target("service_worker", cls.ext_id)
        wait_for(lambda: cls.browser.js(cls.worker, "typeof toggle === 'function'"))

    def setUp(self):
        PageHandler.calls.clear()
        self.frames = {}
        self.configure(self.store_url, self.token)

    def sw(self, expression):
        return self.browser.js(self.worker, expression)

    def configure(self, address, token):
        self.sw(f"FHUD.save({json.dumps(address)}, {json.dumps(token)})")

    def open(self, path):
        target = self.browser.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.addCleanup(self.browser.send, "Target.closeTarget", {"targetId": target})
        page = self.browser.attach(target)
        self.frames[page] = target
        # HUD drafts and options live in the site's localStorage, so they would carry over from the test before.
        self.browser.send("Storage.clearDataForOrigin", {"origin": self.site, "storageTypes": "local_storage"}, page)
        self.browser.send("Page.navigate", {"url": self.site + path}, page)
        wait_for(lambda: self.browser.js(page, "document.readyState === 'complete' && location.href !== 'about:blank'"))
        tab = self.sw(f"chrome.tabs.query({{}}).then(ts => ts.filter(t => t.url && t.url.indexOf({json.dumps(self.site + path)}) === 0).pop().id)")
        return page, tab

    def open_with_hud(self, path="/strict"):
        page, tab = self.open(path)
        self.sw(f"toggle({tab})")
        return page, tab

    def hud(self, page, expression):
        """Evaluate in the content-script world with ``H`` bound to the HUD."""
        context = self.browser.isolated_context(page, f"chrome-extension://{self.ext_id}", self.frames[page])
        self.assertIsNotNone(context, "the HUD's isolated world is missing")
        return self.browser.js(page, f"(async () => {{ const H = window.__FRONTIER_HUD__; {expression} }})()", context)

    def badge(self, tab):
        return self.sw(f"Promise.all([chrome.action.getBadgeText({{tabId: {tab}}}), chrome.action.getTitle({{tabId: {tab}}})])")

    def reload(self, page, tab):
        self.browser.js(page, "window.beforeReload = true")
        self.browser.send("Page.reload", session=page)
        wait_for(lambda: self.browser.js(page, f"!window.beforeReload && document.readyState === 'complete' && !!{HUD}"))
        wait_for(lambda: self.badge(tab)[0] == "on")
