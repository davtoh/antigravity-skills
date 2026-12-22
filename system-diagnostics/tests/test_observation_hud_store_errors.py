#!/usr/bin/env python3
"""Chrome-gated: when the drawer cannot load observations it says why (wrong token, no answer, the page's CSP), instead of
"Failed to load observations" alone or "0 active". Real bundle, fake store; the Chrome tests skip without Chrome.
Also: every request header the HUD sends is in observation_routes.CORS_ALLOW_HEADERS (a missing one broke every cross-origin sidecar)."""
import re
import unittest

from test_observation_hud_capture import _chrome_available
from test_observation_hud_capture_xml import HudPageMixin  # puts scripts/ on sys.path

import observation_assets  # noqa: E402
import observation_routes  # noqa: E402

# headers: { 'X-A': ... }, headers['X-A'] =, headers.set('X-A', ...), setRequestHeader('X-A', ...)
SENT = re.compile(r"""(?:headers\s*(?:\[|:\s*\{\s*|\.set\(\s*)|setRequestHeader\(\s*)['"]([A-Za-z-]+)['"]""")


class CorsHeaderList(unittest.TestCase):
    def test_every_header_the_hud_sends_is_allowed(self):
        sent = set(SENT.findall(observation_assets.hud_bundle()))
        self.assertTrue({"X-Diagnostics-Client", "X-Frontier-Obs-Token", "Content-Type"} <= sent, sent)
        self.assertEqual(sent - set(observation_routes.CORS_ALLOW_HEADERS), set())

HUD = "window.__FRONTIER_HUD__"
# Open the drawer with `fetch` as the store's answer and return the drawer's status line.
OPEN = f"""(async () => {{ const H = {HUD}; H.rawFetch = %s; H.toggleDrawer(true);
  await new Promise(k => setTimeout(k, 150)); return H.drawerEl.querySelector('[data-a=dstatus]').textContent; }})()"""
TOKEN = OPEN % "async () => ({ status: 401, json: async () => ({ error: 'unauthorized' }) })"
GONE = OPEN % "() => Promise.reject(new TypeError('Failed to fetch'))"
CSP = """document.dispatchEvent(new SecurityPolicyViolationEvent('securitypolicyviolation', { blockedURI: location.origin + '/x/observations',
  effectiveDirective: 'connect-src', violatedDirective: 'connect-src', originalPolicy: "connect-src 'none'", disposition: 'enforce', statusCode: 0 })); 0"""
FINE = OPEN % "async () => ({ status: 200, json: async () => ({ observations: [{ id: 'OBS-001', kind: 'note', status: 'open', message: 'm' }] }) })"


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudStoreErrors(HudPageMixin, unittest.TestCase):
    def test_wrong_token_names_the_token(self):
        said = self._run(TOKEN)[0]
        self.assertIn("(401)", said)
        self.assertIn("__FRONTIER_OBS_TOKEN__", said)
        self.assertNotIn("0 active", said)

    def test_no_answer_names_the_store_and_the_browser_error(self):
        said = self._run(GONE)[0]
        self.assertIn("no answer from /x", said)
        self.assertIn("Failed to fetch", said)
        self.assertIn("sidecar", said)

    def test_csp_block_names_the_directive(self):
        said = self._run(CSP, GONE)[1]
        self.assertIn("Content-Security-Policy (connect-src)", said)

    def test_a_good_answer_still_counts(self):
        self.assertEqual(self._run(FINE)[0], "1 active")


if __name__ == "__main__":
    unittest.main()
