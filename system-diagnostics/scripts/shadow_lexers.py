"""Defect finding model, fingerprinting, secret and polyglot lexer audits for the shadow prober."""

from dataclasses import asdict, dataclass
import hashlib
from pathlib import Path
import re
from typing import Any

try:
    from js_guard_rules import scan_js_runtime_guards
except ImportError:
    from .js_guard_rules import scan_js_runtime_guards  # type: ignore[no-redef]

SECRET_REGEX = re.compile(r"""(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key|password)\s*[:=]\s*['"][a-zA-Z0-9_\-\.]{16,}['"]""")
DUMMY_SECRET_WORDS = frozenset({"test", "fake", "dummy", "example", "placeholder", "xxx", "sample"})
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
