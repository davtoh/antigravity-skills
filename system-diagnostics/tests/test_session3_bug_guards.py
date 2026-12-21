#!/usr/bin/env python3
"""Unit tests for Session 3 bug-class guards in ast_guard_rules.py and js_guard_rules.py."""

import ast
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cross_module_rules import scan_cross_module_defects
from js_guard_rules import scan_js_runtime_guards
from shadow_prober import scan_path


class TestSession3BugGuards(unittest.TestCase):
    """Verify UNSAFE_IMWRITE_FILENAME, WIN_DSHOW_REGISTRY_ONLY_ENUM, JS_IMG_ONERROR_HIDE, and JS_VIDEO_SEEK_BEFORE_READY."""

    def test_unsafe_imwrite_filename_detected_and_sanitized_allowed(self):
        bad_src = (
            "import os, cv2\n"
            "def save_crop(crops_dir, camera_id, track_id, crop):\n"
            "    filename = f'review_{camera_id}_{track_id}.jpg'\n"
            "    out = os.path.join(crops_dir, filename)\n"
            "    cv2.imwrite(out, crop)\n"
        )
        good_src = (
            "import os, re, cv2\n"
            "def save_crop(crops_dir, camera_id, track_id, crop):\n"
            "    safe_cam = re.sub(r'[^A-Za-z0-9._-]+', '_', str(camera_id))\n"
            "    out = os.path.join(crops_dir, f'review_{safe_cam}_{track_id}.jpg')\n"
            "    cv2.imwrite(out, crop)\n"
        )
        bad_rules = [d["rule_id"] for d in scan_cross_module_defects([("triage.py", ast.parse(bad_src))])]
        good_rules = [d["rule_id"] for d in scan_cross_module_defects([("triage.py", ast.parse(good_src))])]
        self.assertEqual(bad_rules, ["UNSAFE_IMWRITE_FILENAME"])
        self.assertNotIn("UNSAFE_IMWRITE_FILENAME", good_rules)

    def test_win_dshow_registry_only_enum_detected_and_com_primary_allowed(self):
        bad_src = (
            "import winreg\n"
            "CLSID = r'CLSID\\{860BB310-5D01-11D0-BD3B-00A0C911CE86}\\Instance'\n"
            "def get_windows_device_names():\n"
            "    return winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, CLSID)\n"
        )
        com_sibling = (
            "def enumerate_dshow_com():\n"
            "    return 'CoCreateInstance'\n"
        )
        bad_rules = [d["rule_id"] for d in scan_cross_module_defects([("cam_enum.py", ast.parse(bad_src))])]
        self.assertEqual(bad_rules, ["WIN_DSHOW_REGISTRY_ONLY_ENUM"])

        good_rules = [
            d["rule_id"]
            for d in scan_cross_module_defects([
                ("cam_enum.py", ast.parse(bad_src)),
                ("_win_dshow_enum.py", ast.parse(com_sibling)),
            ])
        ]
        self.assertNotIn("WIN_DSHOW_REGISTRY_ONLY_ENUM", good_rules)

    def test_js_img_onerror_hide_detected_and_placeholder_allowed(self):
        bad = """
function renderCard(url) {
  return `<img src="${url}" onerror="this.style.display='none'">`;
}
"""
        good = """
function renderCard(url) {
  return `<img src="${url}" onerror="this.onerror=null;this.src='/static/avatar-placeholder.svg';">`;
}
"""
        bad_findings = scan_js_runtime_guards("gallery.js", bad)
        self.assertEqual([f["rule_id"] for f in bad_findings], ["JS_IMG_ONERROR_HIDE"])
        self.assertEqual(scan_js_runtime_guards("gallery.js", good), [])

    def test_js_video_seek_before_ready_detected_and_gated_allowed(self):
        bad = (
            "function openAt(videoPlayer, url, offsetSec) {\n"
            "  videoPlayer.src = url;\n"
            "  videoPlayer.load();\n"
            "  videoPlayer.currentTime = offsetSec;\n"
            "}\n"
        )
        good_event = (
            "function openAt(videoPlayer, url, offsetSec) {\n"
            "  videoPlayer.src = url;\n"
            "  videoPlayer.addEventListener('loadedmetadata', () => {\n"
            "    videoPlayer.currentTime = offsetSec;\n"
            "  }, { once: true });\n"
            "}\n"
        )
        good_zero_reset = (
            "function resetVideo(videoPlayer, url) {\n"
            "  videoPlayer.src = url;\n"
            "  videoPlayer.currentTime = 0;\n"
            "}\n"
        )
        bad_findings = scan_js_runtime_guards("scrubber.js", bad)
        self.assertEqual([f["rule_id"] for f in bad_findings], ["JS_VIDEO_SEEK_BEFORE_READY"])
        self.assertEqual(bad_findings[0]["line"], 4)
        self.assertEqual(scan_js_runtime_guards("scrubber.js", good_event), [])
        self.assertEqual(scan_js_runtime_guards("scrubber.js", good_zero_reset), [])

class TestSession3GuardEdgeCases(unittest.TestCase):
    """FP/FN edge cases: sanitizer tracing, DShow scoping, shape-skip narrowing, JS lexer/gates."""

    @staticmethod
    def _rules(src: str, rel: str = "m.py", rule: str | None = None) -> list[str]:
        ids = [d["rule_id"] for d in scan_cross_module_defects([(rel, ast.parse(src))])]
        return [i for i in ids if rule is None or i == rule]

    def test_imwrite_unrelated_sanitizer_name_no_longer_suppresses(self):
        src = (
            "import cv2, re\n"
            "def save(camera_id, img):\n"
            "    other = re.sub('a', 'b', 'unrelated')\n"
            "    cv2.imwrite(f'crops/{camera_id}.jpg', img)\n"
        )
        self.assertEqual(self._rules(src, rule="UNSAFE_IMWRITE_FILENAME"), ["UNSAFE_IMWRITE_FILENAME"])

    def test_imwrite_module_level_and_inline_sanitizer(self):
        bad = "import cv2\ncv2.imwrite(f'{camera_id}.jpg', img)\n"
        good = "import cv2, re\ncv2.imwrite(f\"{re.sub('[^A-Za-z0-9]', '_', camera_id)}.jpg\", img)\n"
        self.assertEqual(self._rules(bad, rule="UNSAFE_IMWRITE_FILENAME"), ["UNSAFE_IMWRITE_FILENAME"])
        self.assertEqual(self._rules(good, rule="UNSAFE_IMWRITE_FILENAME"), [])

    def test_dshow_list_devices_and_bare_flag_do_not_suppress(self):
        reg = (
            "import winreg\nCLSID = '860BB310-5D01-11D0-BD3B-00A0C911CE86'\n"
            "def names():\n    return winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, CLSID)\n"
        )
        for sibling in ("def list_devices():\n    return []\n", "MODE = 'dshow'\n"):
            got = scan_cross_module_defects([("cam.py", ast.parse(reg)), ("other.py", ast.parse(sibling))])
            self.assertIn("WIN_DSHOW_REGISTRY_ONLY_ENUM", [d["rule_id"] for d in got])
        ffmpeg = "ARGS = ['ffmpeg', '-f', 'dshow', '-list_devices', 'true', '-i', 'dummy']\n"
        got = scan_cross_module_defects([("cam.py", ast.parse(reg)), ("ff.py", ast.parse(ffmpeg))])
        self.assertNotIn("WIN_DSHOW_REGISTRY_ONLY_ENUM", [d["rule_id"] for d in got])

    def test_dshow_primary_enum_in_other_directory_does_not_suppress(self):
        reg = "import winreg\nCLSID = '860BB310-5D01-11D0-BD3B-00A0C911CE86'\nwinreg.OpenKey(0, CLSID)\n"
        com = "def enumerate_dshow_com():\n    return 'CoCreateInstance'\n"
        got = scan_cross_module_defects([("a/cam.py", ast.parse(reg)), ("b/com.py", ast.parse(com))])
        self.assertIn("WIN_DSHOW_REGISTRY_ONLY_ENUM", [d["rule_id"] for d in got])

    def test_shape_skip_len_narrowing_and_nested_with_try(self):
        plain = "def f(items):\n    for x in items:\n        if len(x) < 3:\n            continue\n"
        nested = (
            "def f(items):\n    for x in items:\n        with ctx():\n            try:\n"
            "                if x.shape[0] != 4:\n                    continue\n            except ValueError:\n                pass\n"
        )
        self.assertEqual(self._rules(plain, rule="SILENT_SHAPE_SKIP"), [])
        self.assertEqual(self._rules(nested, rule="SILENT_SHAPE_SKIP"), ["SILENT_SHAPE_SKIP"])

    def test_js_regex_literal_with_quote_does_not_break_stripping(self):
        src = (
            "const q = /['\"]/g;\n"
            "function seek(video, url, t) {\n"
            "  video.src = url;\n"
            "  video.currentTime = t; // note\n"
            "}\n"
        )
        self.assertEqual([f["rule_id"] for f in scan_js_runtime_guards("a.js", src)], ["JS_VIDEO_SEEK_BEFORE_READY"])

    def test_js_video_seek_gates_and_long_distance(self):
        for gate in ("if (v.duration > 0) v.currentTime = t;", "v.addEventListener('loadeddata', () => { v.currentTime = t; });"):
            self.assertEqual(scan_js_runtime_guards("a.js", f"v.src = u;\n{gate}\n"), [])
        far = "v.src = u;\n" + "step();\n" * 120 + "v.currentTime = t;\n"
        self.assertEqual([f["rule_id"] for f in scan_js_runtime_guards("a.js", far)], ["JS_VIDEO_SEEK_BEFORE_READY"])

    def test_js_onerror_escaped_quotes_and_sibling_fallback(self):
        escaped = "const h = `<img onerror=\\\"this.style.display='none'\\\">`;\n"
        sibling = "<img onerror=\"this.style.display='none';this.nextElementSibling.style.display='block'\">\n"
        self.assertEqual([f["rule_id"] for f in scan_js_runtime_guards("a.js", escaped)], ["JS_IMG_ONERROR_HIDE"])
        self.assertEqual(scan_js_runtime_guards("a.js", sibling), [])

    def test_shadow_prober_scan_path_surfaces_all_session3_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "crop_writer.py").write_text(
                "import cv2\n"
                "def write_crop(camera_id, img):\n"
                "    cv2.imwrite(f'crops/{camera_id}.jpg', img)\n",
                encoding="utf-8",
            )
            (root / "win_cam.py").write_text(
                "import winreg\n"
                "KEY = '{860BB310-5D01-11D0-BD3B-00A0C911CE86}'\n"
                "def list_cams():\n"
                "    return winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, KEY)\n",
                encoding="utf-8",
            )
            (root / "ui.js").write_text(
                "const html = `<img src=\"x\" onerror=\"this.style.display='none'\">`;\n"
                "function seek(video, url, t) {\n"
                "  video.src = url;\n"
                "  video.currentTime = t;\n"
                "}\n",
                encoding="utf-8",
            )
            rule_ids = {d.rule_id for d in scan_path(root)}
            self.assertIn("UNSAFE_IMWRITE_FILENAME", rule_ids)
            self.assertIn("WIN_DSHOW_REGISTRY_ONLY_ENUM", rule_ids)
            self.assertIn("JS_IMG_ONERROR_HIDE", rule_ids)
            self.assertIn("JS_VIDEO_SEEK_BEFORE_READY", rule_ids)

    def test_mixed_clock_domain_exempts_epoch_serialization_but_flags_math(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "status_worker.py").write_text(
                "import time\n"
                "def snapshot(start):\n"
                "    return {'ts': time.time(), 'uptime': time.monotonic() - start}\n"
                "def heartbeat(start):\n"
                "    event_ts = time.time()\n"
                "    elapsed = time.monotonic() - start\n"
                "    return dict(ts=event_ts, elapsed=elapsed)\n",
                encoding="utf-8",
            )
            self.assertNotIn("MIXED_CLOCK_DOMAIN", {d.rule_id for d in scan_path(root)})

            (root / "bad_worker.py").write_text(
                "import time\n"
                "def bad():\n"
                "    start = time.monotonic()\n"
                "    ts = time.time()\n"
                "    return ts - start\n",
                encoding="utf-8",
            )
            bad_hits = [d for d in scan_path(root) if d.rule_id == "MIXED_CLOCK_DOMAIN"]
            self.assertEqual(len(bad_hits), 1)
            self.assertEqual(bad_hits[0].file, "bad_worker.py")

    def test_unsafe_eval_exec_exempts_template_tests_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_connector_bridge_templates.py").write_text(
                "def test_tpl(tpl):\n"
                "    ns = {}\n"
                "    exec(tpl.observation_block('generic'), ns)\n",
                encoding="utf-8",
            )
            self.assertNotIn("UNSAFE_EVAL_EXEC", {d.rule_id for d in scan_path(root)})

            (tests_dir / "test_bad.py").write_text(
                "def test_dyn(user_input):\n"
                "    exec(user_input)\n",
                encoding="utf-8",
            )
            (root / "prod.py").write_text(
                "def run(tpl):\n"
                "    exec(tpl.observation_block('generic'), {})\n",
                encoding="utf-8",
            )
            exec_files = {d.file for d in scan_path(root) if d.rule_id == "UNSAFE_EVAL_EXEC"}
            self.assertEqual(exec_files, {"tests/test_bad.py", "prod.py"})

    def test_celery_bind_true_does_not_false_positive_signature_drift(self):
        from signature_drift_rules import check_callable_signature_drift
        src = (
            "from celery import shared_task\n"
            "@shared_task(bind=True, max_retries=3)\n"
            "def sync_job(self, item_id, mode='fast'):\n"
            "    return item_id, mode\n"
            "@app.task(bind=True)\n"
            "def app_job(self, payload):\n"
            "    return payload\n"
            "@shared_task\n"
            "def plain_job(x):\n"
            "    return x\n"
            "def caller():\n"
            "    try:\n"
            "        sync_job(1)\n"
            "        app_job({})\n"
            "        plain_job(1, 2)\n"
            "    except Exception:\n"
            "        pass\n"
        )
        out = check_callable_signature_drift([("tasks.py", ast.parse(src))], {}, set(), lambda *_: {})
        self.assertEqual([(f["rule_id"], f["symbol"]) for f in out], [("CALLABLE_SIGNATURE_DRIFT", "plain_job")])

    def test_scan_default_excludes_skip_noise_dirs(self):
        from surface_scanners import walk_source_files
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in (
                ".frontier/scratch/a.py", ".diagnostics/b.py",
                ".TODO/archive/c.py", "evals/d.py", "app.py",
            ):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("def f(x=[]):\n    pass\n", encoding="utf-8")
            self.assertEqual({d.file for d in scan_path(root)}, {"app.py"})
            walked = [p.relative_to(root).as_posix() for p in walk_source_files(root)["py"]]
            self.assertEqual(walked, ["app.py"])

    def test_scan_changed_only_reports_dirty_files_without_clobbering_catalog(self):
        import argparse, io, json, subprocess
        from contextlib import redirect_stdout
        from shadow_prober import cmd_scan, scan_and_save
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            (root / "clean_a.py").write_text("def a(x=[]):\n    pass\n", encoding="utf-8")
            subprocess.run(["git", "add", "clean_a.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)
            scan_and_save(root)
            (root / "new_b.py").write_text("def b(y=[]):\n    pass\n", encoding="utf-8")
            buf = io.StringIO()
            args = argparse.Namespace(path=[str(root)], deep=False, changed_only=True, json=True, strict=True, prune=False)
            with redirect_stdout(buf):
                rc = cmd_scan(args)
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload.get("changed_only"))
            self.assertEqual({d["file"] for d in payload["defects"]}, {"new_b.py"})
            cat = json.loads((root / ".diagnostics" / "defect_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual({d["file"] for d in cat["defects"]}, {"clean_a.py"})


if __name__ == "__main__":
    unittest.main()
