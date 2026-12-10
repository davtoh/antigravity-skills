#!/usr/bin/env python3
"""Polyglot Shadow Prober, Defect Scanner & JIT Scaffolder (system-diagnostics).

Scans codebases for latent bugs, vulnerabilities, callable mismatches,
exception smells, and modularity/resource defects across Python, JS/TS, CSS, and Dart.
Ground-truth state is stored in <workspace>/.diagnostics/defect_catalog.json (SSOT).
"""

import ast
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Optional

try:
    from cross_module_rules import check_mixed_clock_domains, scan_cross_module_defects
    from defect_catalog import ACTIVE_STATUSES, IGNORED_WORKSPACE_DIRS as IGNORED_DIRS, cmd_scaffold_defect, cmd_status_transition, load_catalog, save_catalog  # noqa: F401
    from js_guard_rules import scan_js_runtime_guards
except ImportError:
    from .cross_module_rules import check_mixed_clock_domains, scan_cross_module_defects  # type: ignore[no-redef]
    from .defect_catalog import ACTIVE_STATUSES, IGNORED_WORKSPACE_DIRS as IGNORED_DIRS, cmd_scaffold_defect, cmd_status_transition, load_catalog, save_catalog  # type: ignore[no-redef]  # noqa: F401
    from .js_guard_rules import scan_js_runtime_guards  # type: ignore[no-redef]

SECRET_REGEX = re.compile(r"""(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key|password)\s*[:=]\s*['"][a-zA-Z0-9_\-\.]{16,}['"]""")
DUMMY_SECRET_WORDS = frozenset({"test", "fake", "dummy", "example", "placeholder", "xxx", "sample"})
SKIP_ARITY_DECORATORS = frozenset({"property", "setter", "deleter", "overload", "abstractmethod"})
TIMING_MODULE_RE = re.compile(r"(?:worker|scheduler|timing|capture|replay|heartbeat|watchdog)", re.IGNORECASE)

@dataclass
class DefectFinding:
    """Authoritative representation of a discovered latent defect."""
    id: str; fingerprint: str; rule_id: str; category: str; severity: str
    track: str; file: str; line: int; symbol: str; message: str; suggested_fix: str; status: str = "quarantined"
    def to_dict(self) -> dict[str, Any]: return asdict(self)


def compute_fingerprint(rule_id: str, symbol: str, normalized_code: str) -> str:
    """Generate immutable content-addressable hash DEF-<RULE_PREFIX>-<6HEX>."""
    prefix = rule_id.split("_")[0][:7].upper()
    h = hashlib.sha256(f"{rule_id}:{symbol}:{normalized_code.strip()}".encode("utf-8")).hexdigest()[:6]
    return f"DEF-{prefix}-{h}"

def _find_source_files(target: Path, extensions: tuple[str, ...]) -> list[Path]:
    """Find source files matching extensions while filtering ignored directories."""
    if target.is_file():
        return [target] if target.suffix in extensions else []
    return [p for p in target.rglob("*") if p.is_file() and p.suffix in extensions and not any(part in IGNORED_DIRS for part in p.parts)] if target.is_dir() else []

def _extract_callable_sig(node: Any, is_method: bool = False) -> Optional[dict[str, Any]]:
    """Build parameter arity contract for a function or method, accounting for bound self/cls."""
    dec_names = {d.id if isinstance(d, ast.Name) else (d.attr if isinstance(d, ast.Attribute) else "") for d in getattr(node, "decorator_list", [])}
    if dec_names & SKIP_ARITY_DECORATORS:
        return None
    all_pos = [a.arg for a in getattr(node.args, "posonlyargs", [])] + [a.arg for a in node.args.args]
    req_total = len(all_pos) - len(node.args.defaults)
    is_bound = is_method and ("staticmethod" not in dec_names)
    pos_params = all_pos[1:] if (is_bound and all_pos) else all_pos
    req_count = max(0, req_total - 1) if (is_bound and all_pos) else req_total
    kwonly = [a.arg for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is None]
    return {"min": req_count, "max": len(pos_params) if node.args.vararg is None else 999, "pos_params": pos_params, "req_pos_names": pos_params[:req_count], "kwonly": kwonly}


class PythonAstScanner(ast.NodeVisitor):
    """Scope- and receiver-aware AST visitor scanning Python code for latent bugs and smells."""

    def __init__(self, rel_path: str, code: str):
        self.rel_path, self.findings = rel_path, []
        self.func_sigs, self.async_funcs = {}, set()
        self.class_methods, self.class_async, self.current_class = {}, {}, None
        self.current_func: Optional[str] = None
        self._imported_time_fns: dict[str, str] = {}
        self._time_calls: list[tuple[int, str]] = []
        self._monotonic_calls: list[tuple[int, str]] = []

    def _add(self, rule: str, cat: str, sev: str, track: str, line: int, sym: str, msg: str, fix: str, fp: str = "") -> None:
        self.findings.append(DefectFinding("", compute_fingerprint(rule, sym, fp or str(line)), rule, cat, sev, track, self.rel_path, line, sym, msg, fix))

    def scan(self, tree: ast.AST) -> list[DefectFinding]:
        for stmt in getattr(tree, "body", []):
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if isinstance(stmt, ast.AsyncFunctionDef):
                    self.async_funcs.add(stmt.name)
                if sig := _extract_callable_sig(stmt, is_method=False):
                    self.func_sigs[stmt.name] = sig
            elif isinstance(stmt, ast.ClassDef):
                c_sigs, c_async = {}, set()
                for m in stmt.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if isinstance(m, ast.AsyncFunctionDef):
                            c_async.add(m.name)
                        if msig := _extract_callable_sig(m, is_method=True):
                            c_sigs[m.name] = msig
                self.class_methods[stmt.name], self.class_async[stmt.name] = c_sigs, c_async
        self.visit(tree)
        check_mixed_clock_domains(self.rel_path, self._time_calls, self._monotonic_calls, self._add, TIMING_MODULE_RE)
        return self.findings

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "time":
            for alias in node.names:
                if alias.name in ("time", "monotonic"):
                    self._imported_time_fns[alias.asname or alias.name] = alias.name
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        prev, self.current_class = self.current_class, node.name
        self.generic_visit(node)
        self.current_class = prev

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        prev_fn = self.current_func
        self.current_func = f"{self.current_class}.{node.name}" if self.current_class else node.name
        self._check_func_def(node)
        self.generic_visit(node)
        self.current_func = prev_fn
    visit_AsyncFunctionDef = visit_FunctionDef

    def _check_func_def(self, node: Any) -> None:
        for d, p in zip(reversed(node.args.defaults), reversed(node.args.args)):
            if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                t_name = "[]" if isinstance(d, ast.List) else ("{}" if isinstance(d, ast.Dict) else "set()")
                self._add("MUTABLE_DEFAULT_ARG", "BAD_LOGIC", "HIGH", "tactical", node.lineno, node.name,
                          f"Mutable default argument '{p.arg}={t_name}' persists mutated state across calls.",
                          f"Replace '{p.arg}={t_name}' with '{p.arg}=None' and initialize inside '{node.name}()'.", f"{node.name}.{p.arg}:{t_name}")
        for i, stmt in enumerate(node.body[:-1]):
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                dead = node.body[i + 1]
                self._add("UNREACHABLE_CODE", "BAD_LOGIC", "MEDIUM", "tactical", dead.lineno, node.name,
                          f"Statement at line {dead.lineno} is unreachable after '{type(stmt).__name__.lower()}'.",
                          f"Remove unreachable statement at line {dead.lineno} or guard prior branch.", f"{dead.lineno}")
                break

    def _resolve_target(self, node: ast.Call) -> tuple[str, Optional[dict[str, Any]], bool]:
        if isinstance(node.func, ast.Name):
            name = node.func.id
            return name, self.func_sigs.get(name), (name in self.async_funcs)
        if isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if isinstance(node.func.value, ast.Name) and node.func.value.id in ("self", "cls") and self.current_class:
                return attr, self.class_methods.get(self.current_class, {}).get(attr), (attr in self.class_async.get(self.current_class, set()))
            return attr, None, False
        return "", None, False

    def visit_Expr(self, node: ast.Expr) -> None:
        if isinstance(node.value, ast.Call):
            call_name, _, is_async = self._resolve_target(node.value)
            if is_async:
                self._add("UNHANDLED_ASYNC_COROUTINE", "BAD_LOGIC", "HIGH", "architectural", node.lineno, call_name,
                          f"Call to async coroutine '{call_name}' is not awaited or scheduled as a task.",
                          f"Prepend 'await {call_name}(...)' or schedule via 'asyncio.create_task({call_name}(...))'.", f"expr:{call_name}")
        self.generic_visit(node)

    def _record_clock_call(self, node: ast.Call) -> None:
        scope = self.current_func or ""
        orig = None
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "time":
            orig = node.func.attr
        elif isinstance(node.func, ast.Name):
            orig = self._imported_time_fns.get(node.func.id)
        if orig == "time":
            self._time_calls.append((node.lineno, scope))
        elif orig == "monotonic":
            self._monotonic_calls.append((node.lineno, scope))

    def visit_Call(self, node: ast.Call) -> None:
        self._record_clock_call(node)
        call_name, sig, _ = self._resolve_target(node)
        if isinstance(node.func, ast.Name) and call_name in ("eval", "exec"):
            self._add("UNSAFE_EVAL_EXEC", "VULNERABILITY", "HIGH", "architectural", node.lineno, call_name,
                      f"Call to dynamic '{call_name}()' introduces code injection hazards.", "Use safe parsing (ast.literal_eval() / json.loads()) or structured dispatch per Rule 2.", f"{node.lineno}")
        elif sig is not None and not (any(isinstance(a, ast.Starred) for a in node.args) or any(kw.arg is None for kw in node.keywords)):
            num_pos, kw_names = len(node.args), {kw.arg for kw in node.keywords if kw.arg}
            missing_pos = [p for p in sig["req_pos_names"][num_pos:] if p not in kw_names]
            supplied = num_pos + sum(1 for p in sig["pos_params"][num_pos:] if p in kw_names)
            if missing_pos or num_pos > sig["max"]:
                self._add("CALL_ARG_COUNT_MISMATCH", "CALLABLE_MISMATCH", "HIGH", "tactical", node.lineno, call_name,
                          f"Call '{call_name}()' expects {sig['min']}-{sig['max']} arg(s), but {supplied} given.",
                          f"Update call to '{call_name}()' at line {node.lineno} to supply required arguments.", f"{supplied}:{sig['min']}")
            for req_kw in sig["kwonly"]:
                if req_kw not in kw_names:
                    self._add("MISSING_REQUIRED_KWARG", "CALLABLE_MISMATCH", "HIGH", "tactical", node.lineno, call_name,
                              f"Call '{call_name}()' is missing required keyword argument '{req_kw}'.",
                              f"Pass required parameter '{req_kw}=...' in call to '{call_name}()' at line {node.lineno}.", f"{call_name}.{req_kw}:{node.lineno}")
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        for h in node.handlers:
            sym = f"{self.rel_path}:{h.lineno}"
            if h.type is None:
                self._add("SILENT_BARE_EXCEPT", "EXCEPTION_SMELL", "MEDIUM", "tactical", h.lineno, sym,
                          "Silent bare 'except:' clause suppresses unexpected errors and interrupts.", "Catch specific exception types (e.g. 'except (ValueError, KeyError):') and log failures.")
            elif isinstance(h.type, ast.Name) and h.type.id == "BaseException" and not (h.body and isinstance(h.body[-1], ast.Raise) and h.body[-1].exc is None):  # cleanup-and-reraise is safe
                self._add("OVERBROAD_SHADOW_CATCH", "EXCEPTION_SMELL", "HIGH", "architectural", h.lineno, sym,
                          "Catching 'BaseException' intercepts SystemExit and KeyboardInterrupt.",
                          "Catch 'Exception' instead of 'BaseException', or re-raise with 'raise ... from err'.")
        self.generic_visit(node)


def audit_hardcoded_secrets(target: Path, rel_path: str, text: str) -> list[DefectFinding]:
    """Scan code text for hardcoded credentials, API keys, and sensitive tokens."""
    if "test" in rel_path.lower():
        return []
    findings: list[DefectFinding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if "# pragma: allow-defect" in line or "# noqa" in line:
            continue
        m = SECRET_REGEX.search(line)
        if m and not any(w in m.group(0).lower() for w in DUMMY_SECRET_WORDS):
            fp = compute_fingerprint("HARDCODED_SECRET_PATTERN", rel_path, str(lineno))
            findings.append(DefectFinding(
                "", fp, "HARDCODED_SECRET_PATTERN", "VULNERABILITY", "HIGH", "tactical", rel_path, lineno, rel_path,
                f"Possible hardcoded secret or API key pattern detected at line {lineno}.",
                "Extract secret to .env file and resolve via os.getenv() per Rule 1.",
            ))
    return findings


def audit_polyglot_lexer(file_path: Path, rel_path: str, text: str, deep: bool = False) -> list[DefectFinding]:
    """Static lexer checks for JavaScript/TypeScript, CSS, and Dart files."""
    findings: list[DefectFinding] = []
    suffix = file_path.suffix.lower()

    def _add(rule: str, cat: str, sev: str, trk: str, ln: int, msg: str, fix: str) -> None:
        findings.append(DefectFinding("", compute_fingerprint(rule, rel_path, str(ln)), rule, cat, sev, trk, rel_path, ln, rel_path, msg, fix))

    for ln, line in enumerate(text.splitlines(), start=1):
        if suffix in (".js", ".ts", ".jsx", ".tsx"):
            if re.search(r"\beval\s*\(", line):
                _add("UNSAFE_EVAL_EXEC", "VULNERABILITY", "HIGH", "architectural", ln, f"Unsafe 'eval()' call at line {ln} introduces remote code execution risks.", "Replace eval() with JSON.parse() or typed property lookups per Rule 2.")
            if re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", line):
                _add("SILENT_BARE_EXCEPT", "EXCEPTION_SMELL", "MEDIUM", "tactical", ln, f"Empty catch block at line {ln} suppresses errors silently.", "Log errors to console or rethrow with contextual information.")
        elif suffix in (".css", ".scss") and deep and "!important" in line:
            _add("CSS_IMPORTANT_OVERRUN", "RESOURCE_LEAK", "MEDIUM", "architectural", ln, f"'!important' declared at line {ln} breaches specificity budgets.", "Remove '!important' and use structured CSS specificity per Rule 6.")
        elif suffix == ".dart" and re.search(r"\bcatch\s*\([^)]*\)\s*\{\s*\}", line):
            _add("SILENT_BARE_EXCEPT", "EXCEPTION_SMELL", "MEDIUM", "tactical", ln, f"Empty catch block at line {ln} suppresses Dart exceptions silently.", "Log the caught object/StackTrace or narrow error handling.")
    if suffix in (".js", ".ts", ".jsx", ".tsx"):
        for g in scan_js_runtime_guards(rel_path, text):
            _add(g["rule_id"], g["category"], g["severity"], g["track"], g["line"], g["message"], g["suggested_fix"])
    return findings


def run_isolated_python_sandbox(file_path: Path, symbol: str, timeout_sec: float = 2.0) -> Optional[str]:
    """Execute Python candidate callable under isolated 2-second PEP 578 audit sandbox."""
    probe_script = (
        "import sys, importlib, pathlib\n"
        "sys.addaudithook(lambda e, a: (_ for _ in ()).throw(PermissionError(e)) if e in ('os.system', 'subprocess.Popen', 'socket.connect') else None)\n"
        f"mp = pathlib.Path(r'{file_path}').resolve(); sys.path.insert(0, str(mp.parent))\n"
        f"t = getattr(importlib.import_module(mp.stem), '{symbol}', None)\nif t and callable(t): t()\n"
    )
    try:
        proc = subprocess.run([sys.executable, "-I", "-c", probe_script], capture_output=True, text=True, timeout=timeout_sec, check=False)
        if proc.returncode != 0 and "TypeError" in proc.stderr:
            return proc.stderr.strip().splitlines()[-1]
    except Exception:
        pass
    return None


def scan_path(target: Path, deep: bool = False) -> list[DefectFinding]:
    """Scan path across Python, JS/TS, CSS, and Dart for latent defects with dual-key IDs."""
    root = target if target.is_dir() else target.parent
    files = _find_source_files(target, (".py", ".js", ".ts", ".jsx", ".tsx", ".css", ".scss", ".dart"))
    findings: list[DefectFinding] = []
    parsed_py: list[tuple[str, ast.AST]] = []
    for f in files:
        rel_str = str(f.relative_to(root)).replace("\\", "/") if f.is_relative_to(root) else f.name
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        findings.extend(audit_hardcoded_secrets(f, rel_str, content))
        findings.extend(audit_polyglot_lexer(f, rel_str, content, deep=deep))
        if f.suffix == ".py":
            try:
                tree = ast.parse(content, filename=str(f))
                parsed_py.append((rel_str, tree))
                findings.extend(PythonAstScanner(rel_str, content).scan(tree))
            except SyntaxError:
                pass
    for raw in scan_cross_module_defects(parsed_py):
        fp = compute_fingerprint(raw["rule_id"], raw["symbol"], raw.get("fp", str(raw["line"])))
        findings.append(DefectFinding(
            "", fp, raw["rule_id"], raw["category"], raw["severity"], raw["track"],
            raw["file"], raw["line"], raw["symbol"], raw["message"], raw["suggested_fix"],
        ))
    for idx, defect in enumerate(findings, start=1):
        defect.id = f"DEFECT-{idx:03d}"
    return findings


def _resolve_scan_targets(raw_path: Any) -> tuple[list[Path], Path]:
    """Normalize `--path` (None, str, or list[str]) to resolved targets and workspace root."""
    if not raw_path:
        cwd = Path.cwd()
        return [cwd], cwd
    items = [raw_path] if isinstance(raw_path, (str, Path)) else list(raw_path)
    targets = [Path(p).resolve() for p in items]
    ws = (targets[0] if targets[0].is_dir() else targets[0].parent) if len(targets) == 1 else Path.cwd()
    return targets, ws


def scan_and_save(
    target: Path | list[Path], workspace: Optional[Path] = None, deep: bool = False,
    reconcile_scan: bool = True, prune: bool = False,
) -> tuple[list[DefectFinding], Path, Path]:
    """Scan target path(s) for defects and persist reconciled results to .diagnostics/ SSOT catalog."""
    targets = list(target) if isinstance(target, list) else [target]
    findings = [d for t in targets for d in scan_path(t, deep=deep)]
    for idx, defect in enumerate(findings, start=1):
        defect.id = f"DEFECT-{idx:03d}"
    single = targets[0] if len(targets) == 1 else None
    ws = workspace or ((single if single.is_dir() else single.parent) if single else Path.cwd())
    json_path, md_path = save_catalog(ws, findings, reconcile_scan=reconcile_scan, prune=prune)
    return findings, json_path, md_path


def register_parsers(subparsers: Any) -> tuple[Any, Any]:
    """Delegate scan/defect subparser registration to diagnose_cli (keeps module <350L)."""
    from diagnose_cli import register_scan_parsers
    return register_scan_parsers(subparsers)


def cmd_scan(args: Any) -> int:
    """CLI handler for `diagnose.py scan`."""
    targets, workspace = _resolve_scan_targets(getattr(args, "path", None))
    _, json_path, md_path = scan_and_save(targets, workspace=workspace, deep=getattr(args, "deep", False), reconcile_scan=True, prune=getattr(args, "prune", False))
    catalog = load_catalog(workspace)
    active = [d for d in catalog.get("defects", []) if d.get("status", "quarantined") in ACTIVE_STATUSES]
    summary = catalog.get("summary", {})
    if getattr(args, "json", False):
        print(json.dumps(catalog, indent=2))
        return 1 if (getattr(args, "strict", False) and active) else 0
    tactical = sum(1 for d in active if d.get("track") == "tactical")
    arch = sum(1 for d in active if d.get("track") == "architectural")
    rel_json = json_path.relative_to(workspace).as_posix() if json_path.is_relative_to(workspace) else json_path.name
    rel_md = md_path.relative_to(workspace).as_posix() if md_path.is_relative_to(workspace) else md_path.name
    print(f"\n=== Polyglot Latent Defect & Smell Scan ({', '.join(t.name for t in targets)}) ===\nCatalog SSOT: {rel_json} (Report: {rel_md})\nActive Defects: {len(active)} (Tactical: {tactical}, Architectural: {arch} | Resolved: {summary.get('resolved', 0)}, Dismissed: {summary.get('dismissed', 0)})")
    for d in active[:5]:
        print(f"  [{d.get('id')}] [{d.get('severity')}] {d.get('rule_id')} -> {d.get('file')}:{d.get('line')} ({d.get('symbol')}) [{d.get('track')}]\n         Fix: {d.get('suggested_fix')}")
    if not active:
        print("  ✓ Zero active latent defects.")
    return 1 if (getattr(args, "strict", False) and active) else 0
