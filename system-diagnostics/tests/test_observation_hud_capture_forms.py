#!/usr/bin/env python3
"""Chrome-gated tests for OBS-015 F: values set by script or typed by the user, which live outside the markup, show in a capture.
Each case compares pixels with the same control written as static markup. Skips without Chrome."""
import unittest

from test_observation_hud_capture import _chrome_available
from test_observation_hud_capture_xml import HudPageMixin

HUD = "window.__FRONTIER_HUD__"
OPTIONS = "<option>one</option><option>two</option><option>three</option>"
# name -> (markup, script changing live state through `el`, static markup that looks the same)
CASES = {
    "select": (f"<select>{OPTIONS}</select>", "el.value = 'three'", f"<select>{OPTIONS.replace('<option>three', '<option selected>three')}</select>"),
    "select overriding its markup": ("<select><option selected>one</option><option>two</option></select>", "el.value = 'two'",
                                     "<select><option>one</option><option selected>two</option></select>"),
    "select with nothing chosen": ("<select style='width:80px'><option>one</option></select>", "el.selectedIndex = -1",
                                   "<select style='width:80px'><option selected></option><option>one</option></select>"),
    "multiple select": ("<select multiple size=3><option selected>a</option><option>b</option><option>c</option></select>",
                        "el.options[0].selected = false; el.options[2].selected = true",
                        "<select multiple size=3><option>a</option><option>b</option><option selected>c</option></select>"),
    "text input": ("<input>", "el.value = 'typed'", "<input value=typed>"),
    "cleared text input": ("<input value=old>", "el.value = ''", "<input>"),
    "range": ("<input type=range>", "el.value = 90", "<input type=range value=90>"),
    "checkbox on": ("<input type=checkbox>", "el.checked = true", "<input type=checkbox checked>"),
    "checkbox off": ("<input type=checkbox checked>", "el.checked = false", "<input type=checkbox>"),
    "radio": ("<input type=radio name=r>", "el.checked = true", "<input type=radio name=r checked>"),
    "textarea": ("<textarea>old</textarea>", r"el.value = 'a < b\nline 2'", "<textarea>a &lt; b\nline 2</textarea>"),
}
# Scrollbars that take space, as on Linux and Windows; macOS overlays them, which hid a CI failure.
CLASSIC_BARS = "<style>::-webkit-scrollbar{width:15px;height:15px}</style>"
CASES["multiple select, classic scrollbars"] = (
    CLASSIC_BARS + CASES["multiple select"][0], CASES["multiple select"][1], CLASSIC_BARS + CASES["multiple select"][2])
# The MUI outlined field: the label rests over the input and CSS hides the placeholder until it floats.
LABEL = """<style>.f{position:relative;width:200px;height:56px} .f input{width:200px;height:56px;box-sizing:border-box;padding:16px 14px;font:16px Arial}
.f label{position:absolute;left:0;top:0;transform:translate(14px,16px);font:16px Arial} .f.rest input::placeholder{opacity:0}</style>
<div class="f %s"><label>Name</label><input %s></div>"""
WATCH_XML = """(() => { const R = window.XMLSerializer; window.XMLSerializer = function () { return { serializeToString(n) {
  return window.__xml = new R().serializeToString(n); } }; }; })(); 0"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureForms(HudPageMixin, unittest.TestCase):
    def _shot(self, markup, script="", target="bad"):
        """PNG data URL of #bad holding `markup`, after `script` ran with `el` as its first control."""
        shot = self._run(f"bad.style.padding = '4px'; bad.innerHTML = {markup!r}; (el => {{ {script} }})(bad.querySelector('select,input,textarea')); 0",
                         f"{HUD}.capture({target}, {{}})")[1]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        return shot["png"]

    def test_live_state_renders_like_static_markup(self):
        for name, (markup, script, static) in CASES.items():
            with self.subTest(name):
                live, want = self._shot(markup, script), self._shot(static)
                self.assertNotEqual(want, self._shot(markup), "the case must be visible, or it proves nothing")
                self.assertTrue(live == want, "the live value is not what the capture shows")

    def test_a_picked_select_shows_its_own_value(self):
        markup, script, static = CASES["select"]
        self.assertTrue(self._shot(markup, script, "bad.firstChild") == self._shot(static, "", "bad.firstChild"))

    def test_hidden_placeholder_does_not_overlap_the_label(self):
        def shot(state, hint):  # only the field is captured: its CSS lives elsewhere in the page, as in a real app
            return self._shot(LABEL % (state, hint), "", "bad.lastChild")
        hint = "placeholder=placeholder"
        self.assertTrue(shot("rest", hint) == shot("rest", ""), "hidden placeholder painted over the label")
        self.assertFalse(shot("", hint) == shot("", ""), "a visible placeholder must stay")

    def test_the_page_is_unchanged_and_secrets_stay_out_of_the_clone(self):
        before, _, xml, after = self._run(
            "bad.innerHTML = '<input type=password><input type=hidden><input type=file><select><option>a</option></select>';"
            "bad.children[0].value = 'hunter2'; bad.children[1].value = 'tok'; bad.children[3].selectedIndex = -1; bad.outerHTML",
            WATCH_XML + f"; {HUD}.capture(bad, {{}}).then(() => 0)", "window.__xml", "bad.outerHTML")
        self.assertEqual(before, after)
        self.assertNotIn("hunter2", xml)
        self.assertIn('value="•••••••"', xml)


if __name__ == "__main__":
    unittest.main()
