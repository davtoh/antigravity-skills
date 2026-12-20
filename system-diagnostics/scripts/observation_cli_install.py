#!/usr/bin/env python3
"""`observations install` handler with framework auto-detection (hooked into `observation_cli`)."""

import json
from pathlib import Path
import re
from typing import Any

try:
    import connector_scaffolder as scaffolder
    import observation_vendor as vendor_mod
except ImportError:  # pragma: no cover - package-style import
    from . import connector_scaffolder as scaffolder
    from . import observation_vendor as vendor_mod

ACTIONS = ["install"]
FRAMEWORKS = ("auto", "django", "fastapi", "flask", "generic")
_SKIP_DIRS = frozenset({".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".diagnostics", "dist", "build"})
_MAX_SCAN_BYTES = 65536
_DEP_GLOBS = ("pyproject.toml", "requirements*.txt", "Pipfile", "setup.cfg", "setup.py")
_ROOT_URLCONF_RE = re.compile(r"""^\s*ROOT_URLCONF\s*=\s*['"]([A-Za-z_][A-Za-z0-9_.]*)['"]""", re.MULTILINE)
_SETTINGS_MOD_RE = re.compile(r"""DJANGO_SETTINGS_MODULE['"]\s*,\s*['"]([A-Za-z_][A-Za-z0-9_.]*)['"]""")
_DIAGNOSTICS_IGNORE_RE = re.compile(r"^/?\.diagnostics(?:/.*)?$")
_PY_IMPORT_RE = {
    "django": re.compile(r"^\s*(?:from\s+django\b|import\s+django\b)", re.MULTILINE),
    "fastapi": re.compile(r"^\s*(?:from\s+fastapi\b|import\s+fastapi\b)", re.MULTILINE),
    "flask": re.compile(r"^\s*(?:from\s+flask\b|import\s+flask\b)", re.MULTILINE),
}
_DEP_PKG_RE = {
    "django": re.compile(r"""(?:^[\s"']*|["'])django(?:[-_][a-z0-9]+)?(?:\s*[<>=!~;@\[,"']|$)""", re.IGNORECASE | re.MULTILINE),
    "fastapi": re.compile(r"""(?:^[\s"']*|["'])fastapi(?:\s*[<>=!~;@\[,"']|$)""", re.IGNORECASE | re.MULTILINE),
    "flask": re.compile(r"""(?:^[\s"']*|["'])flask(?:[-_][a-z0-9]+)?(?:\s*[<>=!~;@\[,"']|$)""", re.IGNORECASE | re.MULTILINE),
}


def add_flags(p: Any) -> None:
    p.add_argument("--framework", choices=FRAMEWORKS, default="auto", help="install: target framework (default: auto)")
    p.add_argument("--dest", default=None, help="install: relative destination directory for diagnostic_bridge.py")
    p.add_argument("--write", action="store_true", help="install: write diagnostic_bridge.py (default: dry-run preview)")
    p.add_argument("--vendor", action="store_true", help="install: vendor stdlib observation_*.py runtime and hud_*.js into <dest>/_diagnostics_vendor/")
    p.add_argument("--force", action="store_true", help="install: overwrite an existing diagnostic_bridge.py")


def _read_capped(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(_MAX_SCAN_BYTES)
    except OSError:
        return ""


def _iter_shallow_py(ws: Path, max_depth: int = 2) -> list[Path]:
    found: list[Path] = []
    for item in sorted(ws.rglob("*.py")):
        try:
            rel = item.relative_to(ws)
        except ValueError:
            continue
        if len(rel.parts) - 1 > max_depth or any(part in _SKIP_DIRS for part in rel.parts[:-1]):
            continue
        found.append(item)
        if len(found) >= 80:
            break
    return found


def _find_root_urlconf(ws: Path, py_files: list[Path]) -> str | None:
    candidates = [p for p in py_files if "settings" in p.name or "settings" in p.parts]
    for path in candidates:
        m = _ROOT_URLCONF_RE.search(_read_capped(path))
        if m:
            return m.group(1)
    manage = ws / "manage.py"
    if manage.is_file():
        m = _SETTINGS_MOD_RE.search(_read_capped(manage))
        if m and "." in m.group(1):
            return f"{m.group(1).split('.', 1)[0]}.urls"
    return None


def _collect_dep_evidence(ws: Path) -> dict[str, list[str]]:
    evidence: dict[str, list[str]] = {"django": [], "fastapi": [], "flask": []}
    seen: set[Path] = set()
    for pat in _DEP_GLOBS:
        for path in sorted(ws.glob(pat)):
            if not path.is_file() or path in seen:
                continue
            seen.add(path)
            lines = "\n".join(ln for ln in _read_capped(path).splitlines() if not ln.lstrip().startswith("#"))
            for fw, rx in _DEP_PKG_RE.items():
                if rx.search(lines):
                    evidence[fw].append(f"{path.name}: declares {fw}")
    return evidence


def _suggested_django_dest(ws: Path, root_urlconf: str | None) -> str:
    if root_urlconf:
        pkg = root_urlconf.split(".", 1)[0]
        if pkg and (ws / pkg).is_dir():
            return pkg
    return "services"


def detect_framework(ws: Path) -> dict[str, Any]:
    """Detect target web framework from manage.py, dependency files, and shallow imports."""
    py_files = _iter_shallow_py(ws)
    evidence = _collect_dep_evidence(ws)
    root_urlconf = _find_root_urlconf(ws, py_files)
    if (ws / "manage.py").is_file():
        evidence["django"].insert(0, "manage.py present")
    if root_urlconf:
        evidence["django"].append(f"ROOT_URLCONF={root_urlconf}")
    for path in py_files:
        text = _read_capped(path)
        for fw, rx in _PY_IMPORT_RE.items():
            if len(evidence[fw]) < 4 and rx.search(text):
                evidence[fw].append(f"{path.relative_to(ws).as_posix()}: imports {fw}")
    ranked = sorted(((fw, len(evidence[fw])) for fw in ("django", "fastapi", "flask")), key=lambda x: x[1], reverse=True)
    top_fw, top_score = ranked[0]
    if top_score == 0:
        return {"framework": "generic", "confidence": "low", "evidence": [], "suggested_dest": "services", "root_urlconf": None}
    conf = "high" if top_score >= 2 or (top_fw == "django" and (ws / "manage.py").is_file()) else "medium"
    dest = _suggested_django_dest(ws, root_urlconf) if top_fw == "django" else "services"
    return {"framework": top_fw, "confidence": conf, "evidence": evidence[top_fw], "suggested_dest": dest, "root_urlconf": root_urlconf}


def check_gitignore(ws: Path) -> dict[str, Any]:
    """Check whether `.gitignore` ignores `.diagnostics/` without modifying it."""
    gi = ws / ".gitignore"
    if not gi.is_file():
        return {"exists": False, "ignores_diagnostics": False, "entry": ".diagnostics/"}
    ignored = any(
        _DIAGNOSTICS_IGNORE_RE.match(line.strip())
        for line in _read_capped(gi).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    return {"exists": True, "ignores_diagnostics": ignored, "entry": ".diagnostics/"}


def _normalize_dest(raw_dest: str) -> str:
    cleaned = raw_dest.replace("\\", "/").strip().strip("/")
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if not parts or raw_dest.startswith(("/", "\\")) or ".." in parts or ":" in parts[0]:
        raise ValueError(f"invalid --dest {raw_dest!r}: must be a relative directory inside the workspace")
    return "/".join(parts)


def build_install_plan(
    ws: Path, framework: str = "auto", dest: str | None = None, url: str | None = None, vendor: bool = False,
) -> dict[str, Any]:
    """Build a non-destructive install plan for the observation connector."""
    detected = detect_framework(ws)
    resolved_fw = detected["framework"] if framework == "auto" else framework
    dest_dir = _normalize_dest(dest) if dest else (detected["suggested_dest"] if framework == "auto" else "services")
    target_rel = f"{dest_dir}/diagnostic_bridge.py"
    target_exists = (ws / dest_dir / "diagnostic_bridge.py").exists()
    vendor_rel = f"{dest_dir}/{vendor_mod.VENDOR_DIR_NAME}"
    vendor_exists = (ws / dest_dir / vendor_mod.VENDOR_DIR_NAME).exists()
    gitignore = check_gitignore(ws)
    warnings: list[str] = []
    if framework == "auto" and resolved_fw == "generic":
        warnings.append("Could not detect a specific framework; falling back to 'generic'. Pass --framework django|fastapi|flask to override.")
    if not gitignore["ignores_diagnostics"]:
        why = ".gitignore does not ignore `.diagnostics/`" if gitignore["exists"] else "No .gitignore found"
        warnings.append(f"{why}; add `.diagnostics/` to .gitignore so local observations/screenshots stay untracked.")
    if target_exists:
        warnings.append(f"{target_rel} already exists; pass --force with --write to overwrite.")
    if vendor and vendor_exists:
        warnings.append(f"{vendor_rel}/ already exists; pass --force with --write to replace.")
    verify_url = (url or "http://127.0.0.1:8000").rstrip("/")
    plan: dict[str, Any] = {
        "workspace": str(ws), "framework": resolved_fw, "detected": detected,
        "dest": dest_dir, "target_file": target_rel, "target_exists": target_exists,
        "vendor": vendor, "vendor_dir": vendor_rel if vendor else None, "vendor_exists": vendor_exists,
        "gitignore": gitignore,
        "setup_lines": scaffolder.format_setup_instructions(resolved_fw, dest=dest_dir, with_observations=True),
        "verify_command": f"diagnose.py observations verify-connector --url {verify_url}",
        "warnings": warnings, "mode": "dry-run", "written": False,
    }
    if vendor:
        plan["vendored_counts"] = {
            "scripts": len(vendor_mod.collect_runtime_modules()),
            "assets": len(vendor_mod.collect_hud_assets()),
        }
    return plan


def _print_plan(plan: dict[str, Any]) -> None:
    det = plan["detected"]
    header = "Installed" if plan["written"] else "Dry-run install plan"
    print(f"[diagnose observations install] {header} ({plan['framework']}, confidence={det['confidence']})")
    if det["evidence"]:
        print(f"  Detected from: {', '.join(det['evidence'])}")
    print(f"  Target: {plan['target_file']}" + (" (already exists)" if plan["target_exists"] and not plan["written"] else ""))
    if plan.get("vendor") and plan.get("vendor_dir"):
        vc = plan.get("vendored_counts") or {}
        print(f"  Vendor: {plan['vendor_dir']}/ ({vc.get('scripts', 0)} scripts, {vc.get('assets', 0)} assets, README.md)")
    if not plan["written"]:
        vflag = " --vendor" if plan.get("vendor") else ""
        print(f"  Apply:  diagnose.py observations install --framework {plan['framework']} --dest {plan['dest']}{vflag} --write")
    print("")
    print("\n".join(plan["setup_lines"]))
    print("")
    print(f"Verify: {plan['verify_command']}")
    for warn in plan["warnings"]:
        print(f"Warning: {warn}")


def _install(ws: Path, a: Any) -> int:
    if not ws.is_dir():
        print(f"[diagnose observations install] Error: workspace '{ws}' does not exist", flush=True)
        return 2
    vendor = bool(getattr(a, "vendor", False))
    try:
        plan = build_install_plan(
            ws, framework=getattr(a, "framework", "auto") or "auto",
            dest=getattr(a, "dest", None), url=getattr(a, "url", None), vendor=vendor,
        )
    except ValueError as exc:
        print(f"[diagnose observations install] Error: {exc}", flush=True)
        return 2
    if getattr(a, "write", False):
        if (plan["target_exists"] or (vendor and plan["vendor_exists"])) and not getattr(a, "force", False):
            which = plan["target_file"] if plan["target_exists"] else f"{plan['vendor_dir']}/"
            plan["error"] = f"{which} already exists; refusing to overwrite without --force"
            if a.json:
                print(json.dumps(plan, indent=2))
            else:
                print(f"[diagnose observations install] Error: {plan['error']}", flush=True)
            return 1
        scaffolder.scaffold_connector(ws, framework=plan["framework"], dest_dir=plan["dest"], with_observations=True)
        if vendor:
            plan["vendored"] = vendor_mod.vendor_runtime(ws, dest_dir=plan["dest"], framework=plan["framework"])
            plan["vendored_counts"] = {"scripts": len(plan["vendored"]["scripts"]), "assets": len(plan["vendored"]["assets"])}
        plan["mode"] = "write"
        plan["written"] = True
        plan["warnings"] = [w for w in plan["warnings"] if "already exists" not in w]
    if a.json:
        print(json.dumps(plan, indent=2))
    else:
        _print_plan(plan)
    return 0


HANDLERS = {"install": _install}
