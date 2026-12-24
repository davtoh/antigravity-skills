#!/usr/bin/env python3
"""``ast.walk`` that remembers its answer, for scanners where a dozen rules walk the same trees."""

import ast

_KEPT = "_walked_nodes"


def walk(node: ast.AST) -> tuple[ast.AST, ...]:
    """The nodes ``ast.walk(node)`` yields, in the same order, kept on ``node``. Only for trees that nobody changes."""
    kept = node.__dict__.get(_KEPT)
    if kept is None:
        kept = tuple(ast.walk(node))
        setattr(node, _KEPT, kept)
    return kept
