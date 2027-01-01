"""Ledger-overwrite regressions: corrupt-file quarantine and lost-update locking."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from unittest.mock import patch

from plan_state import load_json, save_json  # noqa: E402
from plan_state_io import ledger_lock, locked_update, patch_plan_state  # noqa: E402


class LedgerIoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.p = self.dir / "retrospectives.json"

    def test_corrupt_ledger_is_quarantined_not_destroyed(self) -> None:
        self.p.write_text('[{"a": 1}', encoding="utf-8")
        data = load_json(self.p, [])
        self.assertEqual(data, [])
        save_json(self.p, [{"b": 2}])
        kept = list(self.dir.glob("retrospectives.json.corrupt-*"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_text(encoding="utf-8"), '[{"a": 1}')

    def test_empty_file_is_not_quarantined(self) -> None:
        self.p.write_text("", encoding="utf-8")
        self.assertEqual(load_json(self.p, []), [])
        self.assertEqual(list(self.dir.glob("*.corrupt-*")), [])

    def test_concurrent_updates_keep_every_entry(self) -> None:
        save_json(self.p, [])

        def worker(i: int) -> None:
            def fn(rows):
                time.sleep(0.02)
                rows.append(i)
            locked_update(self.p, fn, [])

        ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(load_json(self.p, [])), list(range(6)))

    def test_stale_lock_is_broken(self) -> None:
        lock = self.dir / ".retrospectives.json.lock"
        lock.write_text("", encoding="utf-8")
        old = time.time() - 120
        import os
        os.utime(lock, (old, old))
        with ledger_lock(self.p, timeout=1.0):
            pass
        self.assertFalse(lock.exists())

    def test_ledger_lock_uses_monotonic_clock_only(self) -> None:
        import ast
        import inspect
        import plan_state_io
        tree = ast.parse(inspect.getsource(plan_state_io.ledger_lock))
        attrs = {
            f"{node.value.id}.{node.attr}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        }
        self.assertIn("time.monotonic", attrs)
        self.assertNotIn("time.time", attrs)

    def test_patch_keeps_concurrent_disk_changes(self) -> None:
        sp = self.dir / "state.json"
        save_json(sp, {"status": "in_progress", "followup_cids": [], "milestones": [{"index": 1, "commit_sha": "pending:a"}]})
        stale = load_json(sp, {})
        save_json(sp, {**stale, "status": "completed"})  # another session finishes the plan
        stale["followup_cids"] = ["abc"]
        stale["milestones"][0]["commit_sha"] = "deadbeef"
        patch_plan_state(sp, stale, keys=("followup_cids",), shas=True)
        cur = load_json(sp, {})
        self.assertEqual(cur["status"], "completed")
        self.assertEqual(cur["followup_cids"], ["abc"])
        self.assertEqual(cur["milestones"][0]["commit_sha"], "deadbeef")

    def test_ledger_lock_retries_transient_permission_error(self) -> None:
        import os
        real_open = os.open
        calls = 0

        def flaky_open(path_str: str, flags: int, *args):
            nonlocal calls
            calls += 1
            if calls <= 2:
                raise PermissionError(13, "Access denied")
            return real_open(path_str, flags, *args)

        with patch("plan_state_io.os.open", side_effect=flaky_open):
            with ledger_lock(self.p, timeout=2.0):
                pass
        self.assertEqual(calls, 3)
        self.assertFalse((self.dir / ".retrospectives.json.lock").exists())

    def test_ledger_lock_reraises_persistent_permission_error(self) -> None:
        with patch("plan_state_io.os.open", side_effect=PermissionError(13, "Read-only")) as mock_open:
            with self.assertRaises(PermissionError):
                with ledger_lock(self.p, timeout=5.0):
                    pass
        self.assertLessEqual(mock_open.call_count, 6)
        self.assertGreaterEqual(mock_open.call_count, 2)


if __name__ == "__main__":
    unittest.main()
