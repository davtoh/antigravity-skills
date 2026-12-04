import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

SCRIPTS = __import__("pathlib").Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from native_exec import run_native  # noqa: E402


class RunNativeTests(unittest.TestCase):
    def test_merges_stderr_into_stdout_as_utf8(self):
        code = "import sys; sys.stdout.buffer.write('ok é\\n'.encode()); sys.stderr.buffer.write('err ü\\n'.encode()); sys.exit(3)"
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = run_native([sys.executable, "-c", code])
        self.assertEqual(rc, 3)
        self.assertIn("ok é", buf.getvalue())
        self.assertIn("err ü", buf.getvalue())

    def test_timeout_returns_124(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = run_native([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)
        self.assertEqual(rc, 124)
        self.assertIn("[TIMEOUT]", out.getvalue())
        self.assertEqual(err.getvalue(), "")  # zero stderr keeps PowerShell NativeCommandError away


if __name__ == "__main__":
    unittest.main()
