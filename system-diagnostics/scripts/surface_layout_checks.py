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


def check_hidden_attr_specificity(
    html_files: list[Path],
    css_files: list[Path],
    js_texts: list[tuple[str, str]],
    target_path: Path,
) -> list[dict[str, str]]:
    """Flag `#id { display: block|flex|... }` rules lacking an `[hidden]` override while JS sets `.hidden = true` (AUD-09)."""
    hidden_ids = _hidden_assigned_ids(js_texts)
    if not hidden_ids:
        return []
    html_texts = [hp.read_text(encoding="utf-8", errors="replace") for hp in html_files]
    sources = [(cp, cp.read_text(encoding="utf-8", errors="replace")) for cp in css_files]
    sources += [(hp, blk) for hp, ht in zip(html_files, html_texts) for blk in _HTML_STYLE_BLOCK_RE.findall(ht)]
    selectors = {s.strip() for _, css in sources for sel, _b in _CSS_RULE_RE.findall(css) for s in sel.split(",")}
    findings: list[dict[str, str]] = []
    seen: set[str] = set()
    for src, css in sources:
        for sel_group, body in _CSS_RULE_RE.findall(css):
            if not _CSS_DISPLAY_RE.search(body):
                continue
            for sel in (s.strip() for s in sel_group.split(",")):
                m = re.fullmatch(r"(?:[a-zA-Z][\w-]*)?#([\w-]+)", sel)
                if not m or m.group(1) not in hidden_ids or m.group(1) in seen:
                    continue
                eid = m.group(1)
                classes = {c for ht in html_texts for c in _element_classes(ht, eid)}
                overridden = any(
                    s.endswith("[hidden]") and (f"#{eid}" in s or any(f".{c}" in s for c in classes))
                    for s in selectors
                ) or "[hidden]" in selectors
                if not overridden:
                    seen.add(eid)
                    rel = str(src.relative_to(target_path)).replace("\\", "/") if src.is_relative_to(target_path) else src.name
                    findings.append({"id": eid, "file": rel})
    return findings


def _element_classes(html_text: str, eid: str) -> list[str]:
    """Return class tokens on the HTML tag carrying id=<eid>."""
    for tag in re.findall(r"<[^>]*\bid\s*=\s*[\"']%s[\"'][^>]*>" % re.escape(eid), html_text):
        m = _HTML_CLASS_ATTR_RE.search(tag)
        if m:
            return m.group(1).split()
    return []
