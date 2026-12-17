#!/usr/bin/env python3
"""Function length as every modularity check counts it, so ``audit`` and ``regress-audit`` never disagree about a budget."""

import ast


def code_lines(src: str, node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Lines of ``node`` in ``src`` from ``def`` to its end, without blank and comment-only lines: comments cost no budget."""
    body = src.split("\n")[node.lineno - 1:node.end_lineno or node.lineno]
    return sum(1 for line in body if line.strip() and not line.lstrip().startswith("#"))
