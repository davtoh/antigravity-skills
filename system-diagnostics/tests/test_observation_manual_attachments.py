#!/usr/bin/env python3
"""Tests for OBS-179-1 Milestone 1: multi-format manual image uploads, filename sanitization, and HUD manual attach wiring."""

import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_assets  # noqa: E402
import observation_routes as R  # noqa: E402
import observation_screenshots as SS  # noqa: E402
import observation_store as S  # noqa: E402

JSON_H = {"Content-Type": "application/json"}
ENV = {R.ENABLE_ENV: "1"}
SAMPLES = {
    "png": (SS.PNG_MAGIC + b"\x00" * 24, "image/png"),
    "jpg": (b"\xff\xd8\xff\xe0" + b"\x00" * 24, "image/jpeg"),
    "webp": (b"RIFF\x24\x00\x00\x00WEBP" + b"\x00" * 20, "image/webp"),
    "gif": (b"GIF89a" + b"\x00" * 24, "image/gif"),
}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class TestMultiFormatScreenshotBackend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)
        self.obs, _ = S.add_observation(self.ws, {"kind": "note", "message": "manual attach"})

    def post(self, body, oid=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        st, _, out = R.handle("POST", f"/observations/{oid or self.obs['id']}/screenshot", "", JSON_H, "127.0.0.1", raw, self.ws, ENV)
        return st, json.loads(out)

    def test_accepts_png_jpeg_webp_and_gif_magic_bytes(self):
        for idx, (ext, (data, mime)) in enumerate(SAMPLES.items(), start=1):
            with self.subTest(ext):
                st, res = self.post({"image": f"data:{mime};base64,{b64(data)}", "tier": 1, "origin": "manual", "filename": f"shot.{ext}"})
                self.assertEqual(st, 201)
                self.assertTrue(res["path"].endswith(f"-{idx}.{ext}"), res["path"])
                self.assertEqual(res["origin"], "manual")
                self.assertEqual(res["filename"], f"shot.{ext}")
                self.assertEqual((self.ws / res["path"]).read_bytes(), data)
                gst, _, gbody = R.handle("GET", f"/observations/{self.obs['id']}/screenshot/{idx}", "", {}, "127.0.0.1", b"", self.ws, ENV)
                self.assertEqual((gst, json.loads(gbody)["type"]), (200, mime))

    def test_accepts_gif87a_and_legacy_png_and_data_url_keys(self):
        st1, r1 = self.post({"data_url": "data:image/gif;base64," + b64(b"GIF87a" + b"\x00" * 16), "tier": 1})
        st2, r2 = self.post({"png": b64(SAMPLES["jpg"][0]), "tier": 1, "origin": "capture"})
        self.assertEqual((st1, st2), (201, 201))
        self.assertTrue(r1["path"].endswith(".gif"))
        self.assertTrue(r2["path"].endswith(".jpg"))
        self.assertEqual(r2["origin"], "capture")

    def test_filename_sanitization_and_invalid_origin_ignored(self):
        for raw_name, expected in (
            ("../../etc/passwd.png", "passwd.png"),
            (r"C:\Users\bob\..\..\evil:shot?.png", "evil_shot_.png"),
            ("...hidden.png", "hidden.png"),
            ("a" * 150 + ".webp", "a" * 115 + ".webp"),
        ):
            st, res = self.post({"image": b64(SAMPLES["png"][0]), "tier": 1, "origin": "evil", "filename": raw_name})
            self.assertEqual(st, 201)
            self.assertNotIn("origin", res)
            self.assertEqual(res["filename"], expected)
            self.assertNotIn("/", res["filename"])
            self.assertNotIn("\\", res["filename"])
            self.assertNotIn("..", res["filename"])

    def test_rejects_svg_random_bytes_and_oversized_images(self):
        for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", b"<html>hi</html>", b"RIFF\x00\x00\x00\x00WAVEfmt "):
            st, res = self.post({"image": b64(bad), "tier": 1})
            self.assertEqual((st, res["error"]), (415, "unsupported_media_type"))
        big = SAMPLES["webp"][0] + b"\x00" * SS.MAX_IMAGE_BYTES
        self.assertEqual(self.post({"image": b64(big), "tier": 1})[0], 413)
        self.assertEqual(self.post(b"{" + b" " * SS.MAX_BODY_BYTES + b"}")[0], 413)


class TestManualAttachBundle(unittest.TestCase):
    def test_module_registration_es5_and_mime_validation(self):
        files = observation_assets.HUD_FILES
        self.assertIn("hud_manual_attach.js", files)
        self.assertEqual(files.index("hud_manual_attach.js"), files.index("hud_attach.js") + 1)
        src = (ROOT / "assets" / "hud_manual_attach.js").read_text(encoding="utf-8")
        for token in ("async ", "await ", "=>", "const ", "let "):
            self.assertNotIn(token, src)
        self.assertLessEqual(len(src.splitlines()), 300)
        for asset in ("hud_shot_thumbs.js", "hud_shot_viewer.js"):
            txt = (ROOT / "assets" / asset).read_text(encoding="utf-8")
            self.assertIn("/^image\\/(png|jpeg|jpg|webp|gif)$/", txt, asset)
        styles = (ROOT / "assets" / "hud_styles.js").read_text(encoding="utf-8")
        self.assertIn('data-a="att-upload"', styles)
        self.assertIn(".fh-drop-active", styles)
        drawer = (ROOT / "assets" / "hud_drawer_render.js").read_text(encoding="utf-8")
        self.assertIn("H.renderAttachments(it, open)", drawer)


NODE_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const bundle = fs.readFileSync(process.argv[2], 'utf8');

function makeClassList() {
  const s = new Set();
  return { add: c => s.add(c), remove: c => s.delete(c), contains: c => s.has(c) };
}
function makeEl(tag) {
  const attrs = {};
  const listeners = {};
  const el = {
    tagName: String(tag || 'DIV').toUpperCase(),
    attrs,
    children: [],
    parentNode: null,
    style: {},
    hidden: false,
    value: '',
    innerHTML: '',
    textContent: '',
    files: [],
    classList: makeClassList(),
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k] !== undefined ? attrs[k] : null; },
    appendChild(c) { c.parentNode = el; el.children.push(c); return c; },
    addEventListener(t, fn) { (listeners[t] = listeners[t] || []).push(fn); },
    dispatch(t, ev) { (listeners[t] || []).forEach(fn => fn(ev)); },
    contains(other) { return other === el || el.children.some(c => c === other || (c.contains && c.contains(other))); },
    insertAdjacentHTML() {},
    querySelector(sel) {
      if (sel === '[data-a=att-file]') return el.children.find(c => c.getAttribute('data-a') === 'att-file') || null;
      return null;
    },
    querySelectorAll() { return []; },
    click() { el.__clicked = (el.__clicked || 0) + 1; },
  };
  return el;
}

const panel = makeEl('div');
const docListeners = {};
const doc = {
  createElement: makeEl,
  addEventListener(t, fn) { (docListeners[t] = docListeners[t] || []).push(fn); },
  querySelector() { return null; },
  body: makeEl('body'),
};
const sent = [];
const sandbox = {
  window: null,
  document: doc,
  devicePixelRatio: 1,
  Promise,
  setTimeout,
  clearTimeout,
  setInterval: () => 0,
  clearInterval: () => {},
  requestAnimationFrame: () => 0,
  cancelAnimationFrame: () => {},
  console,
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  history: { pushState() {}, replaceState() {} },
  CSS: { escape: s => s },
  addEventListener() {},
  removeEventListener() {},
  innerWidth: 1000,
  innerHeight: 800,
  fetch: () => Promise.resolve({ status: 200, json: () => Promise.resolve({ observations: [], count: 0 }) }),
  FileReader: function () {
    this.readAsDataURL = function (file) {
      this.result = 'data:' + (file.type || 'image/png') + ';base64,' + Buffer.from(file.bytes || 'abc').toString('base64');
      if (this.onload) this.onload();
    };
  },
  location: { origin: 'http://127.0.0.1', href: 'http://127.0.0.1/', pathname: '/', search: '', hash: '' },
};
sandbox.window = sandbox;
sandbox.__FRONTIER_DEBUG__ = true;
sandbox.__FRONTIER_OBS_ENDPOINT__ = '/api/diagnostics';
vm.runInNewContext(bundle, sandbox);

const H = sandbox.__FRONTIER_HUD__;
H.panelEl = panel;
H.req = async (url, method, body) => { sent.push({ url, method, body }); return { http: 201, n: 1 }; };
const statusLog = [];
H.updateUi = (t, err) => statusLog.push({ t, err: !!err });
H.renderPendingShots = () => {};
H.refreshCounts = () => {};
H.refreshSavedShots = () => {};
const origBuild = H.buildPanel;
const fakeBuild = () => panel;
// Re-wire maWire by re-invoking buildPanel with a clean panel stub
H.drawerEl = makeEl('div');
const built = origBuild ? (() => {
  const prev = doc.createElement;
  const wrap = makeEl('div');
  doc.createElement = (t) => {
    const e = prev(t);
    return e;
  };
  try { return origBuild(); } finally { doc.createElement = prev; }
})() : panel;
const p = built;
H.panelEl = p;

(async () => {
  // 1. Plain-text paste must NOT call preventDefault()
  let textPrevented = false;
  p.dispatch('paste', {
    target: { closest: () => null },
    clipboardData: { items: [{ kind: 'string', getAsFile: () => null }], files: [] },
    preventDefault() { textPrevented = true; },
  });

  // 2. Image paste with no editingId queues into H.pendingShots with origin='manual'
  let imgPrevented = false;
  H.editingId = null;
  H.pendingShots = [];
  p.dispatch('paste', {
    target: { closest: () => null },
    clipboardData: { items: [{ kind: 'file', getAsFile: () => ({ name: '../../clip.png', type: 'image/png', size: 12, bytes: 'PNGDATA' }) }] },
    preventDefault() { imgPrevented = true; },
  });
  await new Promise(r => setTimeout(r, 20));
  const queued = H.pendingShots.slice();

  // 3. Reject oversize and disallowed non-image file
  const rej = await H.manualUploadFiles([
    { name: 'huge.png', type: 'image/png', size: 6 * 1024 * 1024 },
    { name: 'evil.svg', type: 'image/svg+xml', size: 42 },
  ], null);

  // 4. Generic .log queued when no editingId, and rendered via H.renderAttachments
  H.pendingFiles = [];
  const docRes = await H.manualUploadFiles([
    { name: '../../trace.log', type: 'text/plain', size: 14, bytes: 'ERR line 1\n' },
  ], null);
  const pendingFileChips = H.pendingFileChips();
  const renderedAtt = H.renderAttachments({ id: 'OBS-042', attachments: [{ n: 3, filename: 'app.log', bytes: 2048 }] }, true);

  // 5. Drop onto an expanded drawer card uploads immediately with origin='manual' and sanitized filename
  const cardZone = makeEl('div');
  cardZone.setAttribute('data-obs-id', 'OBS-042');
  cardZone.closest = () => cardZone;
  p.appendChild(cardZone);
  p.dispatch('dragover', {
    target: cardZone,
    dataTransfer: { types: ['Files'], dropEffect: '' },
    preventDefault() {},
  });
  const activeDuringDrag = cardZone.classList.contains('fh-drop-active');
  p.dispatch('drop', {
    target: cardZone,
    dataTransfer: { files: [{ name: 'C:\\tmp\\cap.webp', type: 'image/webp', size: 20, bytes: 'WEBP' }] },
    preventDefault() {},
  });
  await new Promise(r => setTimeout(r, 20));
  const activeAfterDrop = cardZone.classList.contains('fh-drop-active');

  console.log(JSON.stringify({
    hasInput: !!p.querySelector('[data-a=att-file]'),
    textPrevented,
    imgPrevented,
    queuedLen: queued.length,
    queuedOrigin: queued[0] && queued[0].origin,
    queuedName: queued[0] && queued[0].filename,
    rejectedCount: rej.rejected.length,
    activeDuringDrag,
    activeAfterDrop,
    pendingFilesLen: H.pendingFiles.length,
    pendingFileName: H.pendingFiles[0] && H.pendingFiles[0].filename,
    docAdded: docRes.added,
    pendingFileChips,
    renderedAtt,
    sent,
  }));
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestManualAttachNode(unittest.TestCase):
    def test_paste_drop_queue_and_validation_in_node(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            driver = Path(td).resolve() / "driver.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            driver.write_text(NODE_HARNESS, encoding="utf-8")
            proc = subprocess.run(["node", str(driver), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertTrue(out["hasInput"])
        self.assertFalse(out["textPrevented"], "plain-text paste must pass through untouched")
        self.assertTrue(out["imgPrevented"])
        self.assertEqual((out["queuedLen"], out["queuedOrigin"], out["queuedName"]), (1, "manual", "clip.png"))
        self.assertEqual(out["rejectedCount"], 2)
        self.assertTrue(out["activeDuringDrag"])
        self.assertFalse(out["activeAfterDrop"])
        self.assertEqual(len(out["sent"]), 1)
        self.assertEqual(out["sent"][0]["url"], "/api/diagnostics/observations/OBS-042/screenshot")
        self.assertEqual(out["sent"][0]["body"]["origin"], "manual")
        self.assertEqual(out["sent"][0]["body"]["filename"], "cap.webp")
        self.assertEqual((out["pendingFilesLen"], out["pendingFileName"], out["docAdded"]), (1, "trace.log", 1))
        self.assertIn('data-a="att-file-drop"', out["pendingFileChips"])
        self.assertIn('data-da="att-open"', out["renderedAtt"])
        self.assertIn('data-da="att-del"', out["renderedAtt"])
        self.assertIn("app.log (2.0 KB)", out["renderedAtt"])


if __name__ == "__main__":
    unittest.main()
