# Leak scrub recipe (`leak-scan --rewrite-kit`)

Use when `leak-scan --range A..B` finds client data in commits that are already pushed or about to be. The kit rewrites a **clone**; your repository and branches are never changed.

1. **Find it**: `diagnose.py leak-scan --range main..<tip>` (add `--messages` for messages only). Identity hits show as `commit:<sha> author`.
2. **Build the kit** (the dir must be under `.diagnostics/`, it holds the leaking text and is never printed):
   `diagnose.py leak-scan --range main..<tip> --branches <b1>,<b2>,<tip> --rewrite-kit .diagnostics/scrub`
   `--branches` lists a stack oldest first; each must sit on the one before and the last must be the range tip. Without it the tip branch alone is used.
3. **Fill in the drafts**: `leaks.txt` shows each unique leaking line and its first commit. In `replacements.txt` uncomment each `literal==>FILL_IN` line and set a neutral placeholder; do the same in `mailmap` for identities.
4. **Run it**: `sh .diagnostics/scrub/run.sh` (POSIX, needs `git filter-repo`) or `run_kit.py` in the same folder on Windows hosts without POSIX `sh`/`awk`/`mktemp` (it needs `git filter-repo` too). It clones the branches into a temp dir, rewrites the clone, writes a `format-patch` series per branch and one `scrubbed.bundle` into the kit, and records the clone in `clone_path.txt`.
5. **Check it**: `diagnose.py leak-scan --check-kit .diagnostics/scrub` (or `--clone <path>`). It checks commit counts per branch, the tip tree (equal to the old one when the scrub is already committed), a per-commit scan with zero hits, and that the patches applied with `git am` reproduce each branch's tree. Exit 1 on any `FAIL`.
6. **Publish**: fetch the rewritten branches from the clone (or apply the patches onto a fresh branch) and force-push them yourself.

**Old SHAs stay reachable.** GitHub keeps the pre-rewrite commits reachable by SHA (and in any PR or fork) after a force-push until GitHub support purges them. Treat the leaked text as published; rotate or rename what you can.

Never commit the kit. Use `--net` only for a quick look: it misses a line a later commit removes.
