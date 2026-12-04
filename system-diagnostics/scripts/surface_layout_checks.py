#!/usr/bin/env python3
"""HTML-to-CSS layout class verification helper for surface_verifier."""

import re
from pathlib import Path

_HTML_CLASS_ATTR_RE = re.compile(r"""\bclass\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_HTML_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>([\s\S]*?)</style>", re.IGNORECASE)
_CSS_CLASS_SEL_RE = re.compile(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)")

_LAYOUT_TOKENS = frozenset({
    "grid", "flex", "layout", "split", "pane", "stack",
    "row", "col", "cols", "rows", "wide", "resizable", "sidebar", "wrapper",
})


def _is_layout_class(cls_name: str) -> bool:
    """Return True if a hyphen-delimited class token denotes a structural layout class."""
    return bool(set(cls_name.lower().split("-")) & _LAYOUT_TOKENS)


def check_undefined_layout_classes(
    html_files: list[Path],
    css_files: list[Path],
    target_path: Path,
) -> list[dict[str, str]]:
    """Flag HTML layout classes that have no matching .class selector in CSS."""
    css_classes: set[str] = set()
    for cp in css_files:
        text = cp.read_text(encoding="utf-8", errors="replace")
        css_classes.update(_CSS_CLASS_SEL_RE.findall(text))
    for hp in html_files:
        htext = hp.read_text(encoding="utf-8", errors="replace")
        for blk in _HTML_STYLE_BLOCK_RE.findall(htext):
            css_classes.update(_CSS_CLASS_SEL_RE.findall(blk))
    if not css_classes:
        return []

    findings: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for hp in html_files:
        rel = str(hp.relative_to(target_path)).replace("\\", "/") if hp.is_relative_to(target_path) else hp.name
        htext = hp.read_text(encoding="utf-8", errors="replace")
        for raw_attr in _HTML_CLASS_ATTR_RE.findall(htext):
            for cls_name in raw_attr.split():
                if "{{" in cls_name or "{%" in cls_name:
                    continue
                if _is_layout_class(cls_name) and cls_name not in css_classes:
                    key = (cls_name, rel)
                    if key not in seen:
                        seen.add(key)
                        findings.append({"class": cls_name, "file": rel})
    return findings


_APP_NAVIGATE_RE = re.compile(r"""\bApp\.navigate\s*\(\s*['"]([a-zA-Z0-9_\-]+)['"]""")


def check_app_navigate_targets(
    html_files: list[Path],
    js_texts: list[tuple[str, str]],
    all_html_ids: set[str],
    target_path: Path,
) -> list[dict[str, str]]:
    """Verify App.navigate('<tabId>') jump calls target existing HTML tab IDs."""
    if not all_html_ids:
        return []
    invalid: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for hp in html_files:
        rel = str(hp.relative_to(target_path)).replace("\\", "/") if hp.is_relative_to(target_path) else hp.name
        for tab_id in _APP_NAVIGATE_RE.findall(hp.read_text(encoding="utf-8", errors="replace")):
            if tab_id not in all_html_ids and (tab_id, rel) not in seen:
                seen.add((tab_id, rel))
                invalid.append({"target": tab_id, "file": rel})
    for rel, cleaned in js_texts:
        for tab_id in _APP_NAVIGATE_RE.findall(cleaned):
            if tab_id not in all_html_ids and (tab_id, rel) not in seen:
                seen.add((tab_id, rel))
                invalid.append({"target": tab_id, "file": rel})
    return invalid


_CSS_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_CSS_DISPLAY_RE = re.compile(r"\bdisplay\s*:\s*(?:block|flex|grid|inline-block)\b", re.IGNORECASE)
_JS_ID_BIND_RE = re.compile(
    r"""(\w+)\s*=\s*(?:document\.getElementById\(\s*['"]([\w-]+)['"]|document\.querySelector\(\s*['"]#([\w-]+)['"])"""
)
_JS_DIRECT_HIDDEN_RE = re.compile(
    r"""(?:getElementById\(\s*['"]([\w-]+)['"]\s*\)|querySelector\(\s*['"]#([\w-]+)['"]\s*\))\s*\.hidden\s*=\s*true"""
)
_JS_VAR_HIDDEN_RE = re.compile(r"\b(\w+)\.hidden\s*=\s*true")


def _hidden_assigned_ids(js_texts: list[tuple[str, str]]) -> set[str]:
    """Return element ids that JS hides via `.hidden = true` (direct or through a bound variable)."""
    ids: set[str] = set()
    for _rel, text in js_texts:
        binds = {m.group(1): m.group(2) or m.group(3) for m in _JS_ID_BIND_RE.finditer(text)}
        ids.update(a or b for a, b in _JS_DIRECT_HIDDEN_RE.findall(text))
        ids.update(binds[v] for v in _JS_VAR_HIDDEN_RE.findall(text) if v in binds)
    return ids


_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_CSS_NONE_RE = re.compile(r"\bdisplay\s*:\s*none\b", re.IGNORECASE)
_HIDDEN_SEL_RE = re.compile(r"(?:[a-zA-Z][\w-]*)?#([\w-]+)\[hidden\]")


def _hidden_override_ids(sources: list[tuple[Path, str]]) -> set[str]:
    """Ids with an `#id[hidden] { display: none }` rule; `[hidden]`/`.cls[hidden]` lose to `#id` on specificity."""
    ids: set[str] = set()
    for _src, css in sources:
        for sel_group, body in _CSS_RULE_RE.findall(css):
            if not _CSS_NONE_RE.search(body):
                continue
            ids.update(m.group(1) for s in sel_group.split(",") if (m := _HIDDEN_SEL_RE.fullmatch(s.strip())))
    return ids


def check_hidden_attr_specificity(
    html_files: list[Path],
    css_files: list[Path],
    js_texts: list[tuple[str, str]],
    target_path: Path,
) -> list[dict[str, str]]:
    """Flag `#id { display: block|flex|... }` rules lacking an `#id[hidden] { display: none }` override while JS sets `.hidden = true` (AUD-09)."""
    hidden_ids = _hidden_assigned_ids(js_texts)
    if not hidden_ids:
        return []
    html_texts = [hp.read_text(encoding="utf-8", errors="replace") for hp in html_files]
    raw = [(cp, cp.read_text(encoding="utf-8", errors="replace")) for cp in css_files]
    raw += [(hp, blk) for hp, ht in zip(html_files, html_texts) for blk in _HTML_STYLE_BLOCK_RE.findall(ht)]
    sources = [(src, _CSS_COMMENT_RE.sub("", css)) for src, css in raw]
    overridden = _hidden_override_ids(sources)
    findings: list[dict[str, str]] = []
    seen: set[str] = set()
    for src, css in sources:
        for sel_group, body in _CSS_RULE_RE.findall(css):
            if not _CSS_DISPLAY_RE.search(body):
                continue
            for sel in (s.strip() for s in sel_group.split(",")):
                m = re.fullmatch(r"(?:[a-zA-Z][\w-]*)?#([\w-]+)", sel)
                if not m or m.group(1) not in hidden_ids or m.group(1) in seen or m.group(1) in overridden:
                    continue
                seen.add(m.group(1))
                rel = str(src.relative_to(target_path)).replace("\\", "/") if src.is_relative_to(target_path) else src.name
                findings.append({"id": m.group(1), "file": rel})
    return findings


