import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cdp_navigation as nav  # noqa: E402


class FakeCDP:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    async def send(self, method, params=None, session_id=None, timeout=15.0):
        self.calls += 1
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return {"result": {"value": r}}


def run(coro):
    return asyncio.run(coro)


class WaitForLoadTests(unittest.TestCase):
    def test_waits_past_initial_about_blank_and_context_loss(self):
        cdp = FakeCDP([
            {"ready": True, "href": "about:blank"},
            RuntimeError("CDP error: Execution context was destroyed."),
            {"ready": False, "href": "http://x/"},
            {"ready": True, "href": "http://x/"},
        ])
        self.assertTrue(run(nav.wait_for_load(cdp, None, "http://x/", timeout=5, interval=0.01)))
        self.assertEqual(cdp.calls, 4)

    def test_timeout_is_non_fatal(self):
        cdp = FakeCDP([{"ready": False, "href": "about:blank"}])
        self.assertFalse(run(nav.wait_for_load(cdp, None, "http://x/", timeout=0.05, interval=0.01)))

    def test_about_blank_target_accepts_blank(self):
        cdp = FakeCDP([{"ready": True, "href": "about:blank"}])
        self.assertTrue(run(nav.wait_for_load(cdp, None, "about:blank", timeout=1, interval=0.01)))

    def test_non_retryable_error_propagates(self):
        cdp = FakeCDP([RuntimeError("socket closed")])
        with self.assertRaises(RuntimeError):
            run(nav.wait_for_load(cdp, None, "http://x/", timeout=1, interval=0.01))


class EvaluateRetryTests(unittest.TestCase):
    def test_retries_once_on_context_destroyed(self):
        state = {"n": 0}

        async def ev(cdp, sid, expr):
            state["n"] += 1
            if state["n"] == 1:
                raise RuntimeError("Execution context was destroyed.")
            return {"ok": True}

        self.assertEqual(run(nav.evaluate_with_retry(ev, None, None, "1")), {"ok": True})
        self.assertEqual(state["n"], 2)

    def test_other_errors_not_retried(self):
        state = {"n": 0}

        async def ev(cdp, sid, expr):
            state["n"] += 1
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            run(nav.evaluate_with_retry(ev, None, None, "1"))
        self.assertEqual(state["n"], 1)

    def test_gives_up_after_retries(self):
        async def ev(cdp, sid, expr):
            raise RuntimeError("Execution context was destroyed.")

        with self.assertRaises(RuntimeError):
            run(nav.evaluate_with_retry(ev, None, None, "1", retries=1))


if __name__ == "__main__":
    unittest.main()
