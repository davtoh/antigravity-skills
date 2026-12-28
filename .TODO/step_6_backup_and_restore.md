# Step 6: Backup and a Tested Restore (OBS-058)

Parent: `obs_projects_and_safe_data_master_roadmap`, Milestone 6.

Rules: write the failing test before each change. `observation_store.py` (349 lines) must not grow, `observation_cli.py` (328) must stay under 350. Tests use temporary stores and `example.test` only.

## Architectural Pre-Flight

- **What is copied:** a fixed list of names, so the access token and anything unknown can never enter: the catalog, both raw logs, the project rules, the relink undo record and the images in `screenshots/`. Bytes are copied, not rewritten.
- **Complete or absent:** the backup is built in a temporary folder next to `--out`, hashed, and renamed at the end.
- **Nothing is lost on restore:** the files that a restore replaces are first copied to `.diagnostics/replaced-<time>/` and stay there. The catalog is replaced last. A failure puts the old files back.
- **Two confirmations:** `--apply` saves; a store that holds data also needs `--replace`. The preview names the observations that only the current store has.
- **The backup is untrusted input:** each path must be on the fixed list, no links, hashes are checked on the copy that will be installed.

| Scenario | Expected |
| :--- | :--- |
| Back up, delete the store, restore | same catalog and image bytes |
| Store with a token | no file of the backup holds the token; a restore keeps the store's own token |
| `--out` has files, or is inside `.diagnostics/` | refused |
| Damaged catalog, or no observations | backup refused, never an empty backup |
| Image named in the catalog but gone from disk | backup made, the image is named |
| Changed, missing or unlisted-path file in the backup | restore refused, store unchanged |
| Restore without `--apply` | preview, nothing written |
| Restore over a store with data, `--apply` only | refused; with `--replace` it works and the old files are kept |
| Failure half way through a restore | old files are back |
| Linked store | backup reads it; `restore --apply` without `--path` refused |

## Milestone 1: Back up and restore from the command line

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_observation_backup.py** (new): the rows of the table.
- [x] **system-diagnostics/scripts/observation_backup.py** (new): write and check a backup, preview and restore it.
- [x] **system-diagnostics/scripts/observation_cli_backup.py** (new) and **observation_cli.py**: the `backup` and `restore` commands.
- [x] **system-diagnostics/references/** and **ARCHITECTURE.md**: the workflow, the privacy warning and the command reference.
- [x] **Live check**: back up the real store and restore it into an empty temporary one. Then resolve OBS-058 in the linked store.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
