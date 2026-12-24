"""Headless Chrome over ``--remote-debugging-pipe`` for tests that load an unpacked extension.

Branded Chrome only accepts ``Extensions.loadUnpacked`` over the pipe, never over a debug port. POSIX only (inherited fds 3 and 4).
"""

import json
import os
import subprocess
import threading
import time

TIMEOUT_S = 60.0
# Chrome slows the timers of tabs it takes for hidden and lowers their priority; on a busy machine they then barely run.
FULL_SPEED = ("--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows")


class PipeBrowser:
    """Minimal CDP client. ``close()`` ends only the browser it started."""

    def __init__(self, binary, profile, *extra_args):
        child_read, self._write_fd = os.pipe()
        self._read_fd, child_write = os.pipe()
        args = [binary, "--headless=new", "--remote-debugging-pipe", "--enable-unsafe-extension-debugging", f"--user-data-dir={profile}",
                "--no-first-run", "--no-default-browser-check", "--window-size=1200,900", *FULL_SPEED, *extra_args]
        if os.environ.get("CI"):
            args.append("--no-sandbox")
        self.proc = subprocess.Popen(["/bin/sh", "-c", f'exec "$0" "$@" 3<&{child_read} 4>&{child_write}', *args, "about:blank"],
                                     pass_fds=(child_read, child_write), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(child_read)
        os.close(child_write)
        self._id, self._replies, self.events, self._cv = 0, {}, [], threading.Condition()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        buf = b""
        while chunk := os.read(self._read_fd, 1 << 20):
            *messages, buf = (buf + chunk).split(b"\0")
            with self._cv:
                for msg in map(json.loads, messages):
                    if "id" in msg:
                        self._replies[msg["id"]] = msg
                    else:
                        self.events.append(msg)
                self._cv.notify_all()

    def send(self, method, params=None, session=None, timeout=TIMEOUT_S):
        self._id += 1
        call = self._id
        msg = {"id": call, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        data = json.dumps(msg).encode() + b"\0"
        while data:
            data = data[os.write(self._write_fd, data):]
        with self._cv:
            if not self._cv.wait_for(lambda: call in self._replies, timeout):
                raise TimeoutError(method)
            reply = self._replies.pop(call)
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error']}")
        return reply["result"]

    def attach(self, target_id):
        session = self.send("Target.attachToTarget", {"targetId": target_id, "flatten": True})["sessionId"]
        self.send("Runtime.enable", session=session)
        return session

    def target(self, kind, url_part):
        """Session of the first target of ``kind`` whose URL contains ``url_part``; waits for it to appear."""
        found = wait_for(lambda: next((t for t in self.send("Target.getTargets")["targetInfos"]
                                       if t["type"] == kind and url_part in t["url"]), None))
        return self.attach(found["targetId"])

    def js(self, session, expression, context=None):
        params = {"expression": expression, "returnByValue": True, "awaitPromise": True}
        if context:
            params["contextId"] = context
        out = self.send("Runtime.evaluate", params, session)
        if "exceptionDetails" in out:
            detail = out["exceptionDetails"]
            raise AssertionError((detail.get("exception") or {}).get("description") or detail.get("text"))
        return out["result"].get("value")

    def isolated_context(self, session, origin, frame_id):
        """Newest live execution context of ``origin`` (an extension's content-script world) in one frame; a page's frame id is its target id."""
        live = {}
        with self._cv:
            for event in (e for e in self.events if e.get("sessionId") == session):
                if event["method"] == "Runtime.executionContextsCleared":
                    live = {}
                elif event["method"] == "Runtime.executionContextCreated":
                    context = event["params"]["context"]
                    live[context["id"]] = (context["origin"], (context.get("auxData") or {}).get("frameId"))
        return next((cid for cid in reversed(live) if live[cid] == (origin, frame_id)), None)

    def close(self):
        try:
            self.send("Browser.close", timeout=10)
            self.proc.wait(15)
        except Exception:
            self.proc.kill()
            self.proc.wait(15)
        self._reader.join(5)
        os.close(self._write_fd)
        os.close(self._read_fd)


def wait_for(check, timeout=TIMEOUT_S):
    """First truthy ``check()``; fails the test when it never comes."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError(f"condition not met within {timeout:.0f} s")
