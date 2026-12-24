"""Argument parsing helpers for the CDP inspector CLI."""

import argparse
import sys
from pathlib import Path

try:
    from cdp_viewport import parse_viewport
except ImportError:
    from scripts.cdp_viewport import parse_viewport  # type: ignore[no-redef]


def _resolve_eval_arg(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    eval_file = getattr(args, "eval_file", None)
    if args.eval and eval_file:
        parser.error("Use either --eval or --eval-file, not both.")
    if eval_file:
        try:
            args.eval = sys.stdin.read() if eval_file == "-" else Path(eval_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"[CDP] Error: Cannot read --eval-file '{eval_file}': {exc}", file=sys.stderr)
            sys.exit(2)

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Frontier Architect Cross-Platform CDP Browser Inspector")
    parser.add_argument("--url", default=None, help="Target URL to match or open (defaults to $APP_URL if set)")
    parser.add_argument("--list-tabs", action="store_true", help="List open tabs in live browser")
    parser.add_argument("--audit-layout", action="store_true", help="Run generic DOM/viewport/text overflow and media audit")
    parser.add_argument("--selectors", default=None, help="Comma-separated CSS selectors (e.g. '#app,.player,video')")
    parser.add_argument("--eval", default=None, help="JavaScript expression to evaluate in target page")
    parser.add_argument("--eval-file", default=None, help="Path to UTF-8 JS file (or '-' for stdin) to evaluate in target page")
    parser.add_argument("--click", default=None, help="CSS selector to click before auditing/evaluating")
    parser.add_argument("--screenshot", default=None, help="Path to save JPEG screenshot")
    parser.add_argument("--navigate", action="store_true", help="Force (re)navigation to target URL, e.g. a hard reload after a fix")
    parser.add_argument("--wait", type=float, default=1.5, help="Seconds to wait before inspection")
    parser.add_argument("--stability-ms", type=float, default=0, help="Sample DOMRect layout jitter over N ms during --audit-layout")
    parser.add_argument("--connect-timeout", type=float, default=30.0, help="Live CDP handshake timeout (seconds)")
    parser.add_argument("--strict", action="store_true", help="Exit code 1 if layout audit contains warnings or horizontal window scroll")
    parser.add_argument("--headless", action="store_true", help="Use isolated auto-cleaned headless browser")
    parser.add_argument("--no-fallback-headless", dest="fallback_headless", action="store_false", help="Fail if live browser unreachable")
    parser.add_argument("--allow-headless-fallback", action="store_true", help="Permit fallback to headless Chrome if live fails")
    parser.add_argument("--capture-runtime", dest="capture_runtime", action="store_true", default=None, help="Capture console errors, exceptions, HTTP>=400, and localStorage (default ON with --eval/--eval-file)")
    parser.add_argument("--no-capture-runtime", dest="capture_runtime", action="store_false", help="Disable runtime capture during --eval/--eval-file")
    parser.set_defaults(fallback_headless=True)
    parser.add_argument("--window-size", dest="viewport", type=parse_viewport, default=(1440, 900), help="Headless viewport (default: 1440x900)")
    parser.add_argument("--viewports", default=None, help="Comma-separated viewports for multi-viewport --audit-layout (e.g. 960x720,1280x800,1920x1080)")
    parser.add_argument("--port", type=int, default=0, help="Debugging port: connects to http://127.0.0.1:<port>/json/version in live mode, or binds headless Chrome (default: 0 = OS-assigned free port)")
    return parser
