#!/usr/bin/env python3
"""Generated block of ``ARCHITECTURE.md``: counts, largest files and the ``diagnose.py`` subcommand list.

``arch_block.py --write`` rewrites the block between the markers; ``--check`` exits 1 when the
committed block differs from the repo (used as a ``diagnose.py ci`` step in skills monorepos).
"""

import argparse
import sys
from pathlib import Path

BEGIN = "<!-- BEGIN GENERATED: arch-block (python system-diagnostics/scripts/arch_block.py --write) -->"
END = "<!-- END GENERATED: arch-block -->"
SKILLS = ("system-diagnostics", "frontier-architect", "app-debugger", "refactor-monolith")


def _scripts(root: Path, skill: str) -> list[Path]:
    d = root / skill / "scripts"
    return sorted(d.glob("*.py")) if d.is_dir() else []


def _lines(p: Path) -> int:
    return len(p.read_text(encoding="utf-8", errors="replace").splitlines())


def subcommands(root: Path) -> list[str]:
    """Top-level ``diagnose.py`` subcommands, read from the real argparse tree (aliases excluded)."""
    scripts = str(root / "system-diagnostics" / "scripts")
    sys.path.insert(0, scripts)
    try:
        import diagnose
        for act in diagnose.build_parser()._actions:
            if isinstance(act, argparse._SubParsersAction):
                return sorted({act._name_parser_map[n].prog.split()[-1] for n in act._name_parser_map})
    finally:
        sys.path.remove(scripts)
    return []


def render_block(root: Path) -> str:
    """Deterministic markdown for the generated block (no dates, no git state)."""
    rows = ["| Skill | Python scripts | Lines |", "| :--- | ---: | ---: |"]
    sized: list[tuple[int, str]] = []
    for skill in SKILLS:
        files = _scripts(root, skill)
        counts = [(_lines(p), f"{skill}/scripts/{p.name}") for p in files]
        sized += counts
        rows.append(f"| `{skill}` | {len(files)} | {sum(n for n, _ in counts)} |")
    top = sorted(sized, key=lambda t: (-t[0], t[1]))[:6]
    out = [BEGIN, "", *rows, "", "Largest scripts (budget: 350 warn, 500 hard): " + ", ".join(f"`{p}` {n}" for n, p in top) + ".", ""]
    subs = subcommands(root)
    out += [f"`diagnose.py` subcommands ({len(subs)}): " + ", ".join(f"`{s}`" for s in subs) + ".", "", END]
    return "\n".join(out)


def _splice(text: str, block: str) -> str | None:
    s, e = text.find(BEGIN), text.find(END)
    if s < 0 or e < s:
        return None
    return text[:s] + block + text[e + len(END):]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check or refresh the generated ARCHITECTURE.md block")
    ap.add_argument("--root", default=".")
    ap.add_argument("--file", default="ARCHITECTURE.md")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    target = root / args.file
    if not target.is_file():
        print(f"[arch-block] {args.file} not found", file=sys.stderr)
        return 2
    text = target.read_text(encoding="utf-8")
    new = _splice(text, render_block(root))
    if new is None:
        print(f"[arch-block] markers missing in {args.file}; add the BEGIN/END lines", file=sys.stderr)
        return 2
    if args.check:
        if new != text:
            print(f"[arch-block] STALE generated block in {args.file}; run: python system-diagnostics/scripts/arch_block.py --write", file=sys.stderr)
            return 1
        print("[arch-block] up to date")
        return 0
    target.write_text(new, encoding="utf-8", newline="\n")
    print(f"[arch-block] wrote {args.file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
