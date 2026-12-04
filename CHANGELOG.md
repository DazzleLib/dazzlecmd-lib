# Changelog -- dazzlecmd-lib

All notable changes to the `dazzlecmd-lib` package are documented here.

The library is a standalone framework for building dazzlecmd-pattern tool aggregators. Existing consumers include [dazzlecmd](https://github.com/DazzleTools/dazzlecmd) itself, [amdead](https://github.com/DazzleTools/amdead), and `wtf-windows`. The library does not require dazzlecmd to be installed; it is meant to stand alone.

Format follows [Keep a Changelog](https://keepachangelog.com/). Versions use [Semantic Versioning](https://semver.org/). The library is pre-1.0 and reserves the right to make breaking changes during MINOR bumps until 1.0.

This repository is the standalone home of the library, extracted from the dazzlecmd monorepo at v0.8.55 (2026-06-24). Commit history through 0.8.55 lives in the [dazzlecmd](https://github.com/DazzleTools/dazzlecmd) repository's git log (under `packages/dazzlecmd-lib/`); this CHANGELOG and all subsequent history continue here.

## [0.10.62-alpha] - 2026-12-04

### Fixed
- **A folder delete no longer reports success with files left behind.** After a cross-drive copy into the trash, the original folder is removed; a file that could not be removed (held open by another program, say) was skipped silently and the step reported success, so only the after-check noticed, without naming the file. The failure is now reported with the file's name, and everything else that can be removed still is.
- **Recovering a single read-only file across drives completes.** The file was put back, then removing the stored copy failed on its read-only flag, so recovery reported an error and a second attempt said the target already exists. This is the single-file case of the folder fix in 0.10.61.
- **A delete that moves nothing no longer leaves an empty batch.** When every item failed (a copy-first copy that did not verify, for example), the batch folder stayed in the trash listing a delete that never happened. It is now removed, and the result names no batch.
- **A batch removed while settle was starting is no longer recreated.** Settle lists batches before it takes the store's lock; a batch cleaned in between came back as a folder holding only a manifest. Settle now reports it as gone, and a manifest is never written into a batch folder that no longer exists.
- **One failing batch no longer stops settle.** An unexpected error in one batch is reported as that batch's outcome (`error`), and the others are still settled.
- **`clean` waits for settle.** Removing a batch now takes the store's lock for the step that unlists it, so it cannot land while settle is verifying or releasing that batch. If settle holds the lock past the wait, nothing is removed and the reason is printed.
- **Copy-first is no longer turned off when free space cannot be checked.** An unreadable free-space figure was treated as a full drive; the copies are now made, with a warning that the space could not be checked.
- **`clean`'s reminder to check a link's target now appears for symbolic links.** It tested for a file type no manifest records, so it only ever appeared for junctions.
- **The settle ramp's start date and the default config file are written atomically,** so an interrupted write cannot leave an empty or half-written file.

### Changed
- **Requires `dazzle-filekit>=0.5.4`** (was `>=0.5.1`). Settle, `acknowledge` and recovery's marks use filekit's `exclusive_lock`, which first shipped in 0.5.3; 0.5.0 to 0.5.2 were never published to PyPI.
- **safedel's internals have one home for each job:** two removal helpers (a folder, a file) that clear read-only flags; one module for a batch's manifest (its path, reading, writing, and changing it under the store's lock); one list of link file types; one SHA-256 helper, and each copied file is hashed once rather than twice; one byte formatter; one mapping between a trash entry (and a volume registry entry) and its saved form. No change to what is stored on disk beyond the order of keys in a manifest entry.

## [0.10.61-alpha] - 2026-12-04

### Fixed
- **Recovering a folder with read-only files across drives no longer fails halfway.** A cross-drive recovery copies the folder back, then removes the stored copy; that removal stopped at the first read-only file (a git repository's objects are read-only), so the recovery reported an error with the stored copy half-removed. The cleanup of a failed staging copy had the same flaw. Both now use one removal helper that clears read-only flags and refuses to remove a link as a folder.
- **copy-first and settle no longer read an online-only file inside a folder.** 0.10.53 kept copy-first from reading an online-only OneDrive file or an app alias, but only when that file was deleted on its own; inside a deleted folder it was still copied (which downloads it), and settle hashed it. Both folder walks now ask the link catalogue: such a file is not copied, is listed in the copy's record as not copied, moves into the trash with its folder, and settle checks the same set.
- **A recovery during settle no longer loses its record.** Settle took a lock, but recovery and `acknowledge` rewrote manifests without it, so settle could save an older copy over a recovery's `recovered_at`. Every manifest read-modify-write now takes the store's lock, and settle re-reads each manifest after taking it. A store whose lock cannot be taken at all is now reported as an error, not as "busy".

## [0.10.60-alpha] - 2026-12-02

### Added
- **The person's controls for settle** ([#8](https://github.com/DazzleLib/dazzlecmd-lib/issues/8)): `settle`, `acknowledge` and `settle_enabled` are exported from `dazzlecmd_lib.core.safedel`. `acknowledge(store, batch)` clears a batch's settle flag after a person looked; its copy is then kept and settle stops re-checking it. `copy_first.settle: off` in `~/.safedel/config.json` switches the automatic pass off (`settle_enabled` reads it). `cmd_list` shows a flagged batch as `COPY KEPT, settle flagged it: <reason>`, and `cmd_status` counts them.

### Tests
- **A measurement of which deleting tools follow a junction inside a tree** (`tests/one-offs/measure_junction_deletes.py`, Windows): `shutil.rmtree`, Git Bash `rm -rf`, `Remove-Item -Recurse -Force` (PowerShell 7 and 5.1) and `rd /s /q` leave the junction's target alone; `robocopy /MIR` deletes through it. A control that follows links on purpose shows the probe can see a delete-through.

## [0.10.59-alpha] - 2026-12-02

### Changed
- **Copy-first no longer uses up a drive that is short of space** ([#8](https://github.com/DazzleLib/dazzlecmd-lib/issues/8)). When the trash's drive lacks room for the extra copies (with filekit's 10% safety margin), they are skipped with a warning naming the drive (`copy-first skipped: C: is short of space ...`), and the items are still moved into the trash.

### Fixed
- **The free-space warning no longer fires for a same-drive delete.** It counted the moved items' size as space needed, though a move on one drive is a rename that needs none; now only a cross-drive move (which copies) and copy-first's copies are counted.

## [0.10.58-alpha] - 2026-12-01

### Added
- **Copy-first records each file's hash, size and modified time when it makes the copy** ([#8](https://github.com/DazzleLib/dazzlecmd-lib/issues/8)), and settle verifies the stored item against that record rather than against the copy. A damaged copy can no longer stop a correct release, and a changed modified time of a file *inside* a folder is now caught too. Batches made before this release, which have no such record, are still verified against their copy.

## [0.10.57-alpha] - 2026-12-01

### Added
- **Settle's window steps down over time** ([#8](https://github.com/DazzleLib/dazzlecmd-lib/issues/8)). A copy-first copy may be released 24 hours after its delete at first; the window shrinks by one hour each day after the store's first copy-first delete, down to 2 hours (from day 22). Each copy's release time is recorded in UTC when it is made, so a later, shorter setting never shortens a copy already in the trash, while a longer setting does lengthen a pending one. A recorded time implausibly far ahead is clamped to the window it was made under. Copies made before this release get the full 24 hours. Configure with `copy_first.release_after` in `~/.safedel/config.json`: `start_hours` (24; 0 means release as soon as settle runs), `floor_hours` (2), `step_hours_per_day` (1).

## [0.10.56-alpha] - 2026-12-01

### Added
- **`core.safedel._settle.settle()`: copy-first copies are released once the moved item is proven identical** ([#8](https://github.com/DazzleLib/dazzlecmd-lib/issues/8), engine part). After a batch's window has passed (24 hours for now; the stepped-down window comes next), each stored item is compared with its copy: the same files, sizes and SHA-256, every recorded link still a link to the same target, the top-level modified time unchanged. When they match, the copy is removed and the manifest records `released_at`; when they don't, the copy is kept and the batch is flagged with the reason, and not re-checked until a person acknowledges it. A stored item that is missing releases its copy only when the entry is marked recovered. Settle never touches a stored item. It takes one lock per trash store (the automatic pass skips a busy store rather than waiting), settles only finished batches, smallest first, within a time cap that still handles at least one batch per run, and leaves copies larger than the automatic pass's ceiling for an explicit run. Removing a copy writes an intent to the manifest first, refuses a link anywhere inside the copy or a copy folder that resolves outside its batch, and is finished by the next run if it was interrupted. Not yet wired to the CLI: the `settle` verb, the automatic pass on every command and the flag in `list` come in a later release.

## [0.10.55-alpha] - 2026-12-01

### Changed
- **Copy-first's size limit is a budget, not a refusal.** Copy-first (the verified extra copy made before an agent's delete) used to refuse the whole delete when the items were larger than its limit (10 MB by default). Now items are copied in order while they fit, and an item that would go past the limit is still moved into the trash, recoverable as always, without the extra copy, with a warning naming it (`copy-first skipped for ...`). `--copy-first-max <size>` still raises the limit for one call. Copy-first stays on by default when nobody is at the keyboard; `copy_first.mode` in `~/.safedel/config.json` or `SAFEDEL_COPY_FIRST` changes it.
- **The command guard's refusals no longer point at `dz guarded`**, a command that was never built. They now say to run the deletion as one call on its own, or to use `dz safedel --yes <path>` for a folder that may hold links.

### Fixed
- **Re-saving a batch's record no longer erases its recovery marks.** `recovered_at` and `recovered_to` were read from a batch's manifest but not written back, so any re-save lost them.

### Tests
- The copy-first default and both budget cases (an oversize item moved without a copy; small items copied, the rest moved); the recovery marks surviving a re-save; no refusal naming `dz guarded`; and the installed hook copy compared with the library file, so a change that was never re-copied to the hook fails the suite.

## [0.10.54-alpha] - 2026-11-23

### Fixed
- **Reading a link's target no longer crashes on a WSL symlink, an app execution alias or a cloud (OneDrive) entry.** `core.links.get_link_target` treated any reparse point as a link, and the link scanner can take one it cannot read for a junction; both then read the target with `os.readlink`, which raises `ValueError` for these kinds, and only `OSError` was caught. A tool folder of one of these kinds now reports no target instead of raising. Same fault as safedel's copy-first in 0.10.52.

### Tests
- `tests/test_core_links_foreign_reparse.py` (5; 4 fail on 0.10.53). A lone directory link (a junction on Windows) deleted and recovered across drives comes back as a link with its target untouched.

## [0.10.53-alpha] - 2026-11-23

### Added
- **`core.safedel._linkkinds`, one catalogue of link and reparse-point kinds.** For symlinks, junctions, WSL symlinks, app execution aliases, cloud (OneDrive) placeholders, deduplicated files and unknown kinds it says whether the target can be read, whether the contents are safe to read, and whether the entry is a link to move as is. Unknown kinds fail safe. Standard library only; it never follows a link. It lives in safedel for now and is meant to move into a DazzleLib library.

### Fixed
- **Copy-first no longer reads what it must not.** Deleting an online-only OneDrive file with copy-first on would have downloaded it to make the extra copy; deleting an app execution alias would have been refused because it cannot be opened. Copy-first now skips such an item with a warning, and the item is moved into the trash as is.

## [0.10.52-alpha] - 2026-11-23

### Fixed
- **A folder holding a WSL symlink could not be deleted with copy-first on.** Copy-first records each link inside a folder by reading its target; for a WSL symlink (and other reparse points that are not symlinks or junctions) Python raises `ValueError`, which was not expected, so the copy, and the whole delete, was refused. Such a link is now recorded with its reparse tag and not copied, like every other link; it moves with its folder untouched. A Python virtual environment made under WSL is the common case.
- **A copy-first failure now names the file inside the folder that failed**, instead of only the folder, and says "copy-first failed for" once instead of twice.

## [0.10.51-alpha] - 2026-11-20

The two known issues of 0.10.50 that were safedel's own.

### Fixed
- **A broken directory symlink was recovered as a file symlink.** Its target being gone, safedel recorded it as a file link, and recovery recreated it as one (`<SYMLINK>` instead of `<SYMLINKD>`); once the target folder existed again, the link could not be opened as a folder. safedel now reads the directory flag from the link itself, which Windows keeps whether or not the target exists. (A broken directory symlink deleted with 0.10.50 or earlier is still recorded as a file link.)
- **If copy-first failed partway, its cleanup could leave the partial copy in the trash.** The cleanup stopped at the first read-only file and hid the failure. It now clears read-only flags as it goes; a cleanup that still fails is named in the error. The original was never affected: it does not move when copy-first fails.

### Tests
- A broken directory symlink round trip; a copy-first failure inside a folder holding a read-only file; a cleanup that cannot finish is reported.

## [0.10.50-alpha] - 2026-11-20

### Fixed
- **Removing a recovered batch could half-delete its copy-first copies.** After every item of a batch is recovered, safedel removes the batch folder, which still holds the verified copy-first copies. It used a plain delete that stopped at the first read-only file -- every copy of a git repository has them -- after deleting everything that came before it, so a copy was left partly gone and the batch stayed listed. Removal now clears read-only flags as it goes, and renames the batch out of the list before deleting it: if removal still fails, what is left is named `_removing__<batch>` and is no longer offered by `list` or `recover`; if the batch is in use and cannot even be renamed, nothing in it is deleted.
- **`recover --contains NAME` recovered every item of each matching batch, and ignored the batch named before it.** It now recovers only the items whose name matches, and only from the named batch (or from every batch when none is named). The batch is kept for the items not selected, and that is reported as expected rather than as a failure. `--path` follows the same rules.
- **`list` showed a folder's size as its directory entry (4-8 KB).** It now shows the size of what the folder held.

### Added
- **A recovered item is recorded in its batch's manifest** (`recovered_at`, `recovered_to`) when the batch is kept, so `list` marks it `[recovered ...]` and a later `recover` of the batch skips it instead of reporting it missing.

### Tests
- `tests/test_core_safedel_real_repo_round_trip.py`: a folder shaped like a git repository (many files, a nested `.git` with read-only objects) staged with copy-first and recovered, the spent batch removed with nothing left over; a removal that fails; a batch in use; `--contains` within a named batch beside another batch holding the same name; the folder size in `list`.

## [0.10.49-alpha] - 2026-11-19

### Changed
- **The command guard, run as a hook, now only polices lines with a `dz safedel` step on them.** That is the pattern it exists for: a `dz safedel` whose result is not checked, chained or piped with more destructive steps, or run without `--yes`. It also still refuses `git worktree remove` and `git clean` on their own, the forms behind the 2026-11-17 loss, and a line it cannot read that mentions safedel. Everything else -- a plain `rm -rf`, `git checkout --`, a forced push -- passes untouched. Over 150 recent sessions' commands that is 331 refusals instead of 1,057.
- **The whole table is still there, behind a switch:** `DZ_GUARD_SCOPE=full` makes the hook judge every line again. An unknown value falls back to the safedel scope, never to "off". Called directly, `judge()` keeps judging every line, as before.

## [0.10.48-alpha] - 2026-11-19

### Changed
- **The command guard's open rule choices are settled** (they will be revisited after it has been used for a while). It refuses a `dz safedel` without `--yes`, any one-line interpreter program that deletes, and a delete whose output is thrown away (`> /dev/null`, `2>/dev/null`) or that runs in the background (`&`). It has no exemption for scratch or temp folders yet: a single delete there is allowed, several chained together are not. `git checkout -- <paths>`, `git restore` and `Remove-Item` are refused inside a chain.
- **`git push --force-with-lease` is only trusted together with `--force-if-includes`.** Measured on git 2.52 with local repositories: `--force-with-lease` alone, after a fetch, overwrote another clone's commit; with `--force-if-includes` it refused. So `git commit --amend && git push --force-with-lease --force-if-includes` passes, while the same line without `--force-if-includes` is refused, and the guard's suggestion now includes it.

### Tests
- One test per rule choice; a test that the guard imports only the standard library (it runs as `python -I` in a hook); a test that its exit codes match safedel's.

## [0.10.47-alpha] - 2026-11-19

### Added
- **`core.safedel._guard`, the command guard, not yet wired to anything.** A standard-library-only judge that reads one shell line (bash or PowerShell) and answers allow, allow-and-check-afterwards, ask, or deny, from a table of destructive command forms per tool and a few rules about chains (several deletions in one line, a destructive step piped or chained after something whose failure it would hide, and so on). It is meant to run as a Claude Code `PreToolUse` hook; nothing installs it yet, and importing `core.safedel` does not import it. Its rules are the ones the prototype was built with; the open choices in them are applied in the next version.

### Tests
- `tests/test_core_safedel_guard.py` (265, 1 skipped): every table row's own examples, the chain rules, the hook's input and output, and the refusal messages. The judge is pure text in, verdict out; the tests make every route to a process or a deletion raise.

## [0.10.46-alpha] - 2026-11-19

### Changed
- **safedel's NTFS alternate-stream detection calls dazzle-filekit's** (`platform.windows.detect_alternate_streams`) instead of carrying its own copy. The two were the same code line for line, with the same two ignored stream names. It is imported only on Windows; a failure still gives an empty list.

### Unchanged, on purpose
- safedel keeps its own SHA-256 helper for copy-first verification. filekit's `calculate_file_hash` returns an empty result for a file it cannot read, so two unreadable files would compare equal; verification must fail instead.

### Tests
- `tests/test_core_safedel_streams.py`: a named stream is reported, the download marker is not, and a failure gives an empty list.

## [0.10.45-alpha] - 2026-11-19

### Changed
- **safedel detects links with dazzle-filekit's link primitives** (`detect_link_type`, `read_link_target`) through a small module of its own, `core.safedel._linkinfo`, instead of importing `dazzlecmd_lib.core.links`. What a delete records does not change: the new detection gives the same answer as the old for a plain file and folder, file and directory symlinks, a broken symlink, a junction, a junction whose target is gone, a hardlinked file, and `.lnk` / `.url` / `.dazzlelink` descriptor files.
- The target written inside a descriptor file and the other name of a hardlinked file, both used only in a warning line, are still taken from `core.links` when it can be imported. Without it the warning says less and nothing else changes.

### Tests
- `tests/test_core_safedel_linkinfo.py`: the old and new detection compared for every kind of link, the behaviour without `core.links`, and a check that no safedel module imports `core.links` at load.

## [0.10.44-alpha] - 2026-11-19

### Changed
- **A safedel manifest records the version that wrote it.** `safedel_version` carried the constant `"0.1.0"` in every manifest; it now carries the package's base version (for example `"0.10.44-alpha"`). In an existing manifest, `"0.1.0"` therefore means "written by 0.10.43 or earlier". If the version cannot be read the field says `"unknown"` and the delete goes on. Nothing reads the field yet.

## [0.10.43-alpha] - 2026-11-19

### Changed
- **safedel computes a path's other-runtime name with dazzle-filekit's portable path key** instead of a private regular expression. This is the `original_path_alt` a manifest records so a batch written on Windows can be recovered from WSL, and the reverse. Stored values do not change for the absolute, normalised paths safedel passes; the two methods were compared over every entry in one machine's trash stores and agreed on all of them. They differ only for input that is not normalised (`.` and `..` segments, doubled or trailing separators, a bare drive root).

### Tests
- `tests/test_core_safedel_alt_path.py`: both directions, the paths that have no other-runtime name, and the value a written manifest carries. The function had no test before.

## [0.10.42-alpha] - 2026-11-18

safedel can recover a link whose target is gone.

### Fixed
- **A deleted broken symlink could not be recovered.** A symlink whose target did not exist was deleted and recorded correctly, but `recover` had no case for it and reported "No content available to recover". It is now recreated from its recorded target, as a directory link when the record says it was one.
- **A junction whose target folder was gone was not recognised as a junction.** `core.links.detect_link` asked whether the path was a directory before reading its reparse tag; that question follows the junction, so the answer was no once the target was missing, and safedel classified the junction as an unknown file type. Detection now reads the link's own reparse tag only. This also affects every other user of `detect_link`.
- **A junction to a missing target could not be recreated on recovery.** PowerShell's `New-Item` refuses a missing target. Recovery now uses `dazzle_filekit.links.create_junction_raw` in that case, which writes the reparse point directly, and prints a note that the target does not exist.

### Tests
- `tests/test_core_safedel_broken_links.py`: a broken file symlink and a junction with a missing target are each deleted and recovered, and the recovered link points where it did.

## [0.10.41-alpha] - 2026-11-18

### Removed
- **The worktree teardown engine** (`core.safedel.plan_teardown`, `execute_teardown`, `find_links`, `TeardownPlan`, `TeardownResult`, `WorktreeLink`; added in 0.10.38, never released). It removed a git worktree's links before moving the folder, because a folder holding a junction was only proven safe to stage when the trash was on the same drive. `TrashStore.trash()` now stages any folder that holds links safely on one drive and across drives (0.10.39 with dazzle-filekit 0.5.1; pinned by `tests/test_core_safedel_cross_drive_links.py`), so nothing git-specific is needed in safedel: delete the worktree folder with `trash()`, then run `git worktree prune`. `git worktree remove` is still never the way; it deletes through a junction inside the worktree.

### Unchanged
- The link registry (`register_link`, `unregister_link`, `read_registry`, `default_registry_path`) and the refusal to trash a real folder that a known link points at. Their tests moved to `tests/test_core_safedel_registry.py`.

## [0.10.40-alpha] - 2026-11-18

safedel recovery moves things back when it can, and says whether the timestamps match.

### Changed
- **Recovery renames first; it copies only across drives.** Until now, recovering a folder copied it out of the trash and deleted the stored copy, so every file and subfolder inside came back as a new file with a new creation time (the folder itself, and single files, were restored). Now recovery does what staging does: a rename when the trash and the target are on one drive, so a folder returns with its contents exactly as stored. Only when they are on different drives is the content copied, and the report says so. A rename that fails for any other reason copies nothing: the item is reported as an error and stays in the trash.
- **Recorded metadata is re-applied only after a copy.** After a rename the item already has its timestamps, attributes and permissions; writing the recorded values over them lost sub-millisecond precision of the creation time.

### Added
- **A line after each recovered item saying whether its times match the record:** `times verified` (for a folder: `moved back whole, so everything inside it is as it was`, or `copied back from another drive, so files and folders inside it have new creation times`), or `WARNING: times differ from the record: ...` naming what differs.
- **A note when the original parent folder had to be created**, since that folder's own timestamps are new.
- **A metadata failure is reported.** Recorded metadata that cannot be applied after a cross-drive recovery printed nothing before (`except Exception: pass`); it is now a warning naming the item and the reason. The content is recovered either way.

### Tests
- `tests/test_core_safedel_recovery_fidelity.py` (9): identity is proven by file id, not by time -- a renamed file keeps its id, a copied one gets a new one. Audited by reverting 8 behaviours on a scratch copy; each turns a test red. The suite passes on Windows.

## [0.10.39-alpha] - 2026-11-18

safedel gives every item its own place in the trash, so deleting two things with the same name in one call works instead of being refused. Recovery puts each one back where it came from.

### Changed (callers of `TrashStore.trash()` should read this)
- **Same-named items in one batch are staged, not refused.** Each item is stored under `content/` at its path relative to the batch's common parent folder: `a/x.json` and `b/x.json` become `content/a/x.json` and `content/b/x.json`. A batch of one item is still stored under its bare name. A batch that spans drives gets one base per drive and a numbered prefix (`content/0/...`, `content/1/...`), with a warning that items not on the store's drive are copied there, not moved. 0.10.37 refused such a batch whole; 0.10.36 staged the first item and left the rest; earlier versions overwrote.
- **`PlannedItem.staged_name` is now a `/`-joined relative path**, not a bare name, and `TrashPlan.bases` lists the base folder per drive or root. The preview shows the same places the run uses.
- **A path given twice is staged once, and an item inside another item of the batch is carried by it** -- each with a warning. Before, both were refused as a name clash.
- **Refused before anything moves:** a drive or filesystem root as an item; an item inside a link that is also in the batch (the link would be removed as a link, and the item is in what it points at); two items that would still land on one place.
- **Requires `dazzle-filekit>=0.5.1`** (the layout planner, a tree copy that keeps junctions, and a fix to how an extended-length network path is read). With an older filekit every delete is refused with a message that says so; nothing is moved.

### Added
- **Manifest fields** (no `version` change; all three are absent from older batches, which read as before): `content_layout: "common-base-v1"`; `bases` -- `[{"native": <folder>, "key": <portable key>}]`; per-entry `staged_size` -- the size of a staged file as it sat in the trash. `content_path` is always written with `/`; either separator is read.
- **Recovery to another folder keeps each item's place**: `recover --to <dir>` puts an item of a common-base batch at `<dir>/<its relative path>`, so same-named items do not collide there either. Items of an older flat batch still land at `<dir>/<name>`. A dry run with `--to` no longer creates the folder.
- **A size check on recovery.** A stored file whose size differs from what the manifest recorded is not recovered, and stays in the trash; `force_identity=True` (`--force-identity` in the CLI) recovers it anyway, with a warning. Older batches are checked against the original's recorded size. A modification time that differs by more than two seconds is reported as a note and does not stop recovery.
- **Old batches whose entries share one stored item.** Before 0.10.36, same-named items overwrote each other in the trash while the manifest kept an entry for each. Recovering such a batch used to put the surviving bytes at the FIRST entry's path -- the wrong file under the wrong name. Now the stored item goes only to the entry it belongs to (the last one staged whose type matches what is on disk), and each of the others reports "content lost to a name collision (batch written before the fix)".
- **`_stage_item(source, dest_path, classification)`** (private): staging to an exact destination. `stage_to_trash` keeps its signature and calls it.

### Tests
- `tests/test_core_safedel_layout.py` (25). The suite passes on Windows (790 passed, 2 skipped) and natively under WSL (788 passed, 3 skipped). Audited by reverting 22 behaviours on a scratch copy; each turns a test red. The old-batch rule was also run on a copy of a real batch written by 0.10.35 (12 entries, three of them sharing one stored file): the entry that owns the file recovered, the other two were refused with the collision message, and the original batch was not touched.
- The tests' "nothing may move" stubs now cover `_stage_item` as well as `stage_to_trash`: once the engine staged through the new function, a refusal test that blocked only the old one would have been safe only while the code under test was correct.

## [0.10.38-alpha] - 2026-11-18

A safe way to tear down a git worktree, and a registry of links.

### Added
- **Worktree teardown** (`core.safedel.plan_teardown`, `execute_teardown`). `git worktree remove` deletes through a junction or symlink inside the worktree and empties what it points at (measured on git 2.52.0.windows.1: with `--force`, and without it when the linked folder is gitignored). The teardown here never runs that command. It finds every link inside the worktree without entering any, removes the links only (to the trash, each target recorded), checks each target still has the entries it had, moves the worktree folder to the trash, checks again, and runs `git worktree prune`, which only drops the record of a worktree whose folder is gone. It stops at the first step whose check fails. `plan_teardown` changes nothing and refuses a repository's main checkout, a folder that is not a worktree, and a path that is itself a link.
- **A registry of links** (`register_link`, `unregister_link`, `read_registry`, `default_registry_path`): tools that create a junction or symlink can record it in `~/.safedel/junctions.json`, so the folder it points at is protected from deletion even when the link is not inside a git worktree. A record counts only while its link still exists and still points there. The teardown removes the records of the links it removed.

### Tests
- `tests/test_core_safedel_worktree.py` (17), on real git repositories in temporary folders; one test fails if any git command other than `worktree prune` is issued. Audited by reverting 10 behaviours on a scratch copy; each turns a test red. The suite passes on Windows and on Linux (WSL).

## [0.10.37-alpha] - 2026-11-18

safedel tells the truth about what it did, pauses when nobody can answer, and can no longer delete trash content it did not restore. On 2026-11-17 `dz safedel` was run by an agent without `--yes`: it prompted, read end-of-file, printed "Aborted." and exited 0, and the command line that called it went on to delete through two junctions. This release changes each link of that chain in the engine. The collision-free trash layout is still to come (#7).

### Changed (callers of `TrashStore.trash()` should read this)
- **A batch is planned before anything moves, and some batches are now refused whole.** `TrashStore.plan()` decides everything and changes nothing; `TrashStore.execute()` performs exactly that plan; `trash()` is the two together. A refused plan returns `success=False` with the new `refused=True`, the reasons in `errors`, and no batch folder. Refused: two items that would take the same name (compared without regard to case or Unicode form), where 0.10.36 staged the first and left the rest; a folder that a known junction or directory symlink points at; a `delete-through` scope that does not match the links given; a copy-first batch over its size limit; a trash store path that is not absolute.
- **`core.safedel` API version 3.** New: `TrashPlan`, `PlannedItem`, `TrashResult.refused` / `staged_count` / `not_staged_count` / `postcondition_failures`, `stdin_is_interactive`, `split_yes` / `parse_scopes` / `SCOPES` / `ScopeError`, the `EXIT_*` codes, `verdict_line`, `result_verdict`, `copy_first_settings`, `links_pointing_at`.
- **`dz mode switch --force` no longer overrides a refusal.** `--force` used to answer any failed backup by removing the tool folder outright. It still does that for a backup that failed; when safedel refuses the delete itself, the swap stops with nothing deleted.

### Added
- **Graded exit codes and a verdict line** (`_verdict`): 0 staged, 1 error, 2 usage, 3 refused with nothing moved, 4 partial, 5 blocked by the command guard, 6 a check after the move failed. `result_verdict()` maps a result to its code; a result that carries any error is never reported as staged.
- **Console detection that asks the real question** (`stdin_is_interactive`): on Windows, `isatty()` is true for the `NUL` device, which is what an agent harness attaches to stdin. A console handle (`GetConsoleMode`) or a Git Bash / mintty pseudo-terminal counts as a person at the keyboard; `NUL`, a pipe and a file do not. `clean`'s zone checks use it too.
- **Scoped `--yes`** (`split_yes`): `--yes` alone means "do not prompt"; it can carry `noninteractive`, `delete-through-junction`, `delete-through-symlink`, `copy-first`, `no-copy-first`, `dangerous`. The word after `--yes` is read as scopes only when every part is a scope name, so `--yes` never swallows a path; a list with an unknown name is an error, not consent.
- **Delete-through, by explicit scope.** A junction or symlink loses only the link, as before. With the matching scope, what the link points at is staged as well.
- **The folder a link points at is protected.** Staging a real folder is refused when a junction or directory symlink in a worktree of any enclosing git repository (read from `.git/worktrees/*/gitdir`, no git process), or one recorded in `~/.safedel/junctions.json`, points at exactly that folder. Nothing is resolved; the comparison is lexical.
- **Copy-first.** Optionally, each item is copied into the batch (`copy-first/`) and the copy verified by SHA-256 before the original is moved. The copy never enters a link inside a folder (it records it). Default limit 10 MB per batch; settings in `~/.safedel/config.json` (`copy_first.mode`: `auto` / `always` / `off`, `copy_first.max_bytes`) or `SAFEDEL_COPY_FIRST` / `SAFEDEL_COPY_FIRST_MAX`.
- **A check after the move.** `execute()` confirms that every item it reports as staged is gone from where it was and present in the trash, and that a removed link's target still has the entries it had. A failure is reported in `postcondition_failures` (exit code 6).
- **The manifest is written before anything moves** (`state: staging`), rewritten after each item, and marked `complete` at the end, so an interrupted run leaves a record of what it had already moved.

### Fixed
- **`recover` could permanently delete trash content.** A batch whose manifest was missing or unreadable -- what a crash or an interrupted run leaves, because the manifest was written last -- loaded as "no entries"; recovery then reported "Recovered 0 item(s)", exited 0 and removed the whole folder, content included. An unreadable manifest is now an error, the folder is kept, and a batch folder is removed after recovery only when its manifest was readable, it listed entries, and nothing is left under `content/`. `recover last` now means the most recent *complete* batch; an unfinished or unreadable one is recovered by naming it.
- **Removing a batch could remove a different batch with the same name.** Batch folders are named to the second, and each trash store (the central one, one per volume) names its own, so two stores can hold the same name; removal searched every store by name and took the first. Recovery and `clean` now remove the exact folder they acted on.
- **Batch folder names are claimed, not just looked up.** Two runs in the same second could share one folder, the second manifest replacing the first.
- **Stray folders named `C:` holding `.safedel-trash-<uid>`.** On Linux, a Windows-style mount point (`C:/`) is a relative name, and per-volume store resolution created it under the current directory. Store roots must now be absolute on the running platform.
- **`list` and `status` name the stores that hold the batches**, not the central default, and `list` no longer shows the wrong folder when two stores share a name.
- **A previewed delete creates nothing.** Choosing the store no longer creates store folders or writes the volume registry; that happens only when a batch is actually executed.
- **Re-creating a junction on recovery** no longer builds a PowerShell command from unquoted paths (a `'` in a path broke it).
- **`--metadata-only` recovery no longer deletes the trash copy.** After a metadata-only recovery with no errors, the trash folder was removed -- but metadata-only never moves the content out, so the only trash copy of the file was destroyed. The folder is now kept. (Affects `cmd_recover` and `recover_folder`.)
- **`recover` and `list` accept a batch folder name exactly as `list` prints it.** `dz safedel recover 2026-11-17__17-24-12` printed "No matching entries to recover.", because any date-led argument got `__*` appended. Folder names (with or without a `_NNN` suffix) and globs over them are now used as-is, and a single quoted `"2026-11-17 17:24*"` is read as date plus time. Existing forms (`2026-11-17`, `2026-11-17 17:24` as two arguments, `today 17:24:12`, `last`) are unchanged.
- **Items refused at delete time are reported as skipped, not as errors.** Recovering a batch where 0.10.36 refused a same-named item printed `ERROR: No content available to recover for: <name>` and counted it as a failure, so the command failed and kept the folder. It now prints `Skipped: <path> -- never staged; the original is still in place` (or says the original is gone, if it was removed by hand since), does not count it as an error, and a dry run says "Would skip".

### Known limits
- Copying a folder across volumes (staging to a store on another drive, and recovering a folder) still uses a tree copy that enters junctions inside the folder and copies what they point at. Nothing is deleted by this, but a recovered folder gets a real folder where a junction was. Measured on Windows 11 with Python 3.12 and dazzle-filekit 0.4.3; fixed with the recovery rework.
- Recovering a folder copies it back, so files inside it get new creation times.
- Same-named items are refused, not yet staged side by side (#7).

### Tests
- `tests/test_core_safedel_truth.py` (92): every test that asserts a refusal first replaces the functions that move, delete or copy with ones that raise, so a refusal that fails cannot touch anything. Audited by reverting 61 behaviours one at a time on a scratch copy of the source (`tests/one-offs/redgreen_p1_safedel_truth.py`); each reversion turns at least one test red.
- `tests/test_core_safedel_recover_fixes.py` (15): red-green audited, 9 anchors and 6 fences that pin the existing argument forms.
- The suite now fails if any test leaves a new file or folder beside the source (`tests/conftest.py`).
- Full suite: Windows 748 passed, 2 skipped; Linux (WSL) 746 passed, 3 skipped.

## [0.10.36-alpha] - 2026-11-10

An interim release that stops two safedel data-safety bugs now, ahead of the full fix. The collision-free trash layout is not finished; see "Not yet done" below (#7).

### Fixed
- **safedel no longer overwrites one item with another of the same name.** Every item in a delete batch was staged at `content/<name>`, so two items sharing a name (for example `session-states\<id>.json` and `context-window\<id>.json`) landed on one path. On Windows a rename onto the taken name failed and the fallback then copied over the earlier item; on POSIX `os.rename` replaced it silently. The batch still reported success and recovery restored the wrong bytes. Staging now refuses a destination that is already taken: the second item is left in place with the error "an item named '...' is already staged in this batch; left in place so it is not overwritten", and the batch reports failure. The rename-to-copy fallback now runs only for a cross-device move (`EXDEV`); any other rename failure leaves the item in place instead of copying it. A copy that fails partway is removed from the trash instead of left behind. (#7)
- **safedel takes paths literally.** `classify()` passed its argument through filekit's user-input normalizer, which expands `~` and environment variables, so `classify("~")`, `"%USERPROFILE%"` and `"$HOME"` resolved to the home folder -- a folder literally named `~` could not be targeted safely. A path that expansion would change (or that has leading/trailing whitespace) is now made absolute lexically instead; other paths keep filekit's normalization. (#7)
- **The wheel now ships templates that live under dot-named folders.** setuptools' `**` glob does not descend into dot-directories, so the `ci` scaffold component (`templates/__with__/ci/.github/workflows/`) was left out of every published wheel and `dz new aggregator <name> --with ci` reported "template dir missing". `tests/test_package_data.py` now checks that every file under `templates/` is matched by the package-data patterns.

### Tests
- `tests/test_core_safedel_hotfix.py` (21 tests) and a two-round mutation sweep in `tests/mutation/` (22 of 24 mutants killed, 2 recorded as equivalent in `equivalents.md`).
- Tests that pretended to be on another OS used to rewrite the global `os.name`, which makes `pathlib` build `WindowsPath` on Linux (or `PosixPath` on Windows) and crashed pytest's failure reporting there. They now give only the module under test a stand-in `os` (`tests/_platform_stub.py`). `self_setup` run tests also no longer depend on whether pytest itself runs inside a virtual environment.
- `tests/one-offs/run_suite_under_wsl.sh` runs the suite natively under Linux from a Windows box, using the local source trees of the Dazzle stack. The full suite passes on both Windows (642) and Linux (640).

### Not yet done (the safedel fix is in two releases)
- Same-named items in one batch are refused rather than staged side by side. Staging them under distinct paths -- a common-base layout recorded in the manifest -- needs dazzle-filekit's portable path key and batch planner (DazzleLib/dazzle-filekit#19).
- A manifest written before staging, `recover last` skipping a batch that is still staging, refusal to recover content whose size does not match, recovery of the true owner in old batches where names collided, and `status` / `list` naming the store that actually holds each batch (#7).

## [0.10.35-alpha] - 2026-10-31

### Added
- **`colors.BLUE`** (`\033[34m`), for informational lines. A downstream tool that vendors `colors.py` (ck3-save-updater) needed a colour for info distinct from cyan paths; adding it here keeps the vendored copy and the library from drifting apart. Still the 8-colour palette; nothing else changes.

## [0.10.34-alpha] - 2026-10-27

An interim release, cut partway through the FQCN and property-surface unification so that a downstream project can depend on a published build. The unification is not finished; see "Not yet done" below.

### Fixed
- **Windows executable lookup returns the file Windows will actually run.** `paths.which_with_pathext`, `which_in_dir` and `which_all_on_path` now walk PATH x PATHEXT the way `CreateProcess` and cmd.exe resolve a name: folders in PATH order, extensions in PATHEXT order restricted to `.com`/`.exe`/`.bat`/`.cmd`, never the bare name (unless it already carries a runnable extension), never the current directory; PATH entries are unquoted, `%VAR%`-expanded and deduplicated. Before this, on Python 3.12.0 (CPython gh-109590) `shutil.which` could return a POSIX script sitting beside a `.cmd` shim, which then failed with WinError 193. POSIX lookup is unchanged.

### Changed
- On Windows, a name that resolved only from the current directory, or only as an extensionless file on PATH, no longer resolves. `CreateProcess` would not have run it either.

### Added
- `paths.RUNNABLE_EXTS` and `paths.windows_candidates(name, path_value, pathext=None, *, first_per_folder=False, env=None)`: every file `CreateProcess` could run for a name, in cmd.exe's order. Pure: it never reads PATH itself and never the current directory.
- `tests/test_which.py`, the conformance table for these rules, and `tests/mutation/`, a two-round mutation sweep showing the tests catch deliberately broken versions of the lookup code.

### Not yet done (the unification is still in progress)
- The anonymous-rank address grammar (`level:(-3.1)`) and countable names for newly inserted rungs.
- Folding the visibility axis into the verb axes.
- The node-ID registry and the full-dump read.
- Generated help and command surfaces backed by a single alias registry, and the reserved and well-known property registry (DazzleTools/dazzlecmd#101).
- Placing the remaining 33 addressable names into the FQCN tree.
- `core.links` still duplicates dazzle-filekit's junction detection (#5).

## [0.10.33-alpha] - 2026-07-19

### Changed
- **The clipboard is never touched without consent.** `shell_fix.emit_current_shell_fix` defaults to `clipboard=False`; the new `--clip` flag on the setup verb is the opt-in (v0.10.32 auto-loaded the emitted line, silently overwriting whatever the user had copied -- user-owned state, corrected within hours of release). Pinned by test: default emission records zero clipboard calls.
- POSIX symmetry: the broken-install path now emits the session-only heal (`source .../<brand>-path.sh`) alongside the rc-file advice -- the same either/or Windows gets.

## [0.10.32-alpha] - 2026-07-19

### Added

- `self_setup` module -- the aggregator's own PATH bootstrap (dazzlecmd#103). `setup` at aggregator level means "make ME reachable": after a user-scheme `pip install` on Windows, console-script shims land in the per-version `%APPDATA%\Python\Python3XY\Scripts` directory that Windows never adds to PATH, so the aggregator command is not found in any shell. `diagnose()` reports install scheme, scripts dir, shim presence, effective + persisted PATH membership, and shadowing copies; `fix_windows()` appends the verified scripts dir to the persisted user PATH via `winreg` preserving the registry value kind (never `setx`, which truncates at 1024 chars), writes a timestamped backup under `~/.dazzlecmd/`, and broadcasts `WM_SETTINGCHANGE`; `advise_posix()` prints the exact rc-file line without editing dotfiles; `first_run_hint()` gives `__main__` a one-line pointer when (and only when) the bootstrap would help; `run_self_setup()` is the shared diagnose-explain-prompt flow (`--yes` / `--dry-run` semantics, TTY-aware). Registry access sits behind monkeypatchable seams so the whole flow is testable on any platform. A venv-local install gets activation guidance and is NEVER offered a persistent PATH append (a venv's Scripts dir on the user PATH would rot when the venv dies); a tool shadowing the aggregator's own name is surfaced with a pointer to its FQCN spelling; an orphaned `--` tail (no target) warns instead of silently dropping. The PATH-value comparators delegate to `dazzle_filekit.pathenv` (new floor: dazzle-filekit>=0.3.3), keeping the original windows-bool adapters for callers.
- `shell_fix` module -- heal the CURRENT shell without opening a new one. A child process cannot edit its parent shell's environment, but a script the shell interprets in-process can (conda-activate architecture): self-setup now writes idempotent per-shell fix scripts (`<brand>-path.cmd` / `.ps1` / `.sh`) to the temp dir and prints the one invocation line for the DETECTED invoking shell (parent-process walk via Toolhelp32, MSYS/`$SHELL` fingerprints; unknown -> all dialects, labeled), clipboard-loading it when possible. The per-shell nuance is enforced and tested: cmd runs the batch in-process, PowerShell/POSIX forms MUST be dot-sourced/sourced (plain-running mutates a child scope only -- pinned by a negative test). `setup <self> --emit-shell-fix` is the machine channel: stdout is exactly the invocation line, diagnostics on stderr. Live-verified in real cmd and PowerShell sessions.
- `paths.which_in_dir` / `paths.which_all_on_path` -- the single-directory and all-hits siblings of `which_with_pathext` (PATHEXT-aware on Windows, executable-bit-aware on POSIX). Homed in `paths.py` as the executable-lookup surface; `self_setup` delegates to them for shim verification and shadow-copy detection.

- `verb_contracts` module -- the argument-contract continuum a verb subscribes to (dazzlecmd#104). Bare dispatch passes everything through; verb-mediated (`<verb> <target> <verb-params> -- <level-params>`) gives the verb the space before `--` and the target everything after. `setup` subscribes to verb-mediated; the engine's meta path now splits the first `--` BEFORE argparse (closing the documented-since-v0.7.46-but-never-wired forwarding gap: trailing args were rejected as "unrecognized arguments"), and the default setup handler forwards the level-args into the tool's invocation with host-correct shell quoting (`join_for_shell`). The subscription registry is the source of truth for the future `:.meta:verb:<verb>.contract` derived property.

### Changed

- Executable lookup goes through one door: `conditions._command_available` and `registry`'s runtime-availability checks (interpreter / npx / npm) now call `paths.which_with_pathext` instead of raw `shutil.which` -- behavior-identical, but the lib's own wrapper policy is now consistent (stack-survey B7).
- The default `setup` verb gained `--yes` / `--dry-run` as verb-level params (preview-and-consent for every setup target) and the aggregator self-target routing (see `self_setup` above).

## [0.10.31-alpha] - 2026-07-19

### Fixed
- Kit-frame projections restored: the graft now resolves its anchor through the alias table, so re-homing an axis can never silently orphan the projections again (they had been absent since the level machinery moved inside `:.meta`).

### Added
- The plane-confusion hint: a `:.`-spelled read that names a real entity (`dz :.dazzletools:claude`) now explains the operator rule and points at the real node -- including "IN FACT dz:dazzletools:claude exists (a projection)" when the deep path is real.

## [0.10.30-alpha] - 2026-07-18

### Added
- The presentation continuum mounts as an engine default at `:.meta:presentation`: five self-describing depth rungs (`value < row < card < full < dump`, card at the invariant seat 0). Reads compose a scope (self/children/subtree) with a depth: `info` = self@card, `list` = children@row, `tree` = subtree@row.

## [0.10.29-alpha] - 2026-07-18

### Fixed
- The config ring's write refusal is now an engine default and STRUCTURAL: the whole `:.meta:config` family rejects property writes whether or not the key exists in the file (previously, absent keys could take phantom values). Every consumer aggregator is protected without any app-side wiring.
- `READONLY_FAMILIES`: a registry for family-wide write refusal, boundary-aware across both separators.

## [0.10.28-alpha] - 2026-07-18

### Added
- THE CONSUMER LIFT: the instance plane becomes an engine default. Every aggregator built on the library now gets the derived tree's full machinery automatically -- instances under containment paths with levels and instance-of handles, virtual-kit projections, the config ring, the alias registry, derived/counterpart reads, and node hints. Consumer CLIs (e.g. `rdp :.`) list their kits and tools with zero extra wiring.

## [0.10.27-alpha] - 2026-07-18

### Added
- Supra composition: bare `:+` / `:++` are legal (ascent is deterministic -- previously a parse error), and `:+<rank|name>` performs the co-level move (`remove:+1` selects `add`). Descent, ring entry, and ascent compose freely: `level:.0:+` dereferences to the seat and walks back up.
- THE ZERO LAW: plain `X:0` is X itself; `X:.0` enters the ring and selects the rank-0 seat -- the operator carries the distinction.

### Changed
- A leading `.` on a numeric segment is the ring operator's marker, never a decimal point (`:.5` means rank 5, not one-half).
- Grammar pins: `:.` parses as operator + bare name (no name ever contains a dot); dot-runs rejected everywhere; a plain `:` step cannot forge a dot-led name.

## [0.10.26-alpha] - 2026-07-18

### Added
- Rank addresses dereference end-to-end: the grammar admits `-N` and `N/M` segments, and tree resolution selects children by rank (`dz info :.meta:level:-2` renders the tool rung; `:-3/2` reaches the fractional rung). Anonymous rungs answer to their self-naming rank spellings.

## [0.10.25-alpha] - 2026-07-08

### Added
- Counterpart reads (`engine.fallthrough_reads`): a property unset at one of a ring identity's addresses answers from its counterpart, with the true source echoed (`x  (from dz:core:...)`).

## [0.10.24-alpha] - 2026-07-08

### Added
- Node hints (`engine.node_hints`): reading a real node that has no value answers with its identity and how to inspect it (card and listing commands), instead of a bare "is not set".

## [0.10.23-alpha] - 2026-07-08

### Added
- `build_engine_tree` honors `engine.tree_mounts` and `engine.tree_aliases`: an aggregator may supply its own mount table and alias map (defaults unchanged when absent).

### Docs
- README catches up with the FQCN arc: the address grammar, the property surface, the derived tree and its seams, verb axes, and the interrogation cards.

## [0.10.22-alpha] - 2026-07-06

### Added
- Derived property reads (`engine.derived_reads`): hooks answer reads before the store (echoed `(derived)`), and a claimed key is read-only on writes -- the authority model for values that come from an item's own data.

## [0.10.21-alpha] - 2026-07-06

The surface-matrix sweep's cross-surface fixes: `build_engine_tree` applies engine-registered tree extensions so EVERY surface (info card and plane listings alike) sees the same tree -- app verbs now appear in `dz :.meta:verb:.` listings, not just cards; structure columns pad dynamically (a >=14-char name like `materialization` no longer fuses into its kind).

## [0.10.20-alpha] - 2026-07-06

Plane listings mark the current and default rungs exactly as the info card does (`kit ... <- current`, `tool ... (default)`) -- one fact, rendered consistently on every surface.

## [0.10.19-alpha] - 2026-07-06

"namespace" is retired as a kind -- it was never one of our kinds. Every tree node now carries a LADDER TYPE (`Unified` | `Groupable` | `Continuum` | `ContinuumSpace`) with role (`namespace`, `rung`, `verb`, ...) as a separate facet: an undeclared mount node is a degenerate `Unified` (the kind ladder's floor), rung nodes are `Unified (rung)`, and a mount that receives a graft sheds the namespace role (it IS the object now) while structural roles like `rung` survive grafting. Listings and cards render `Type (role)`. A pinned invariant enforces the rule: no node without a ladder type.

## [0.10.18-alpha] - 2026-07-06

Plane listings show the STRUCTURE: `dz :.level:.` now renders the node's derived children (rank-ordered, with kinds) above any stored properties -- so a real container with nothing set reads `-- structure: ... (no properties set)` while a plain property leaf keeps the old `no properties set under ...` line, making the two states visually distinct (the earlier sweep's confusability finding, closed). Structure display is best-effort and never breaks the store listing.

## [0.10.17-alpha] - 2026-07-05

The kit rung's fiber is now complete: every kit-applicable lifecycle axis (loading, membership, projection -- alongside the presence space's activation and visibility) mounts under `<root>:.level:kit`, DERIVED from the verb registry's `applies_at` rather than hand-listed -- so `dz info kit`'s "contains" matches the machinery `dz kit -h` documents, and a future kit-applicable axis joins the card automatically.

## [0.10.16-alpha] - 2026-07-05

The tester's two HOLD bugs on the value-alias surface, fixed. (1) `dz :.level:.` family listings no longer get re-routed by the node-value alias -- a listing is about the node's CHILDREN (the fiber family under `dz:.level`), never the node's value; rung-family entries list correctly again. (2) `register_key_default` arrives (the layered read's system-default layer, first customer): a key registered with a default answers `<default> (default)` with exit 0 when unset -- so `dz level` and `dz :.level` agree before, during, AND after a delete instead of one showing the gentle default while the other errored.

## [0.10.10-alpha] - 2026-07-04

Forgiving `=` spacing: `dz level = kit`, `dz level= kit`, and `dz level =kit` all normalize to `dz level=kit` (the shell splits them into different token shapes; the intercept now reassembles up to three tokens into one assignment). Works for operator-led paths too (`dz .note = hi`). A trailing bare `=` sets the empty string, consistent with `lhs=`. Unregistered bare words still fall through untouched (`dz find = x` is not an assignment). One edge changed: `dz .note =` now sets empty rather than storing a literal `"="` -- to store a literal equals sign, use `dz .note="="`.

## [0.10.9-alpha] - 2026-07-03

Field-test fix: when a JSON-shaped value (leading `[` or `{`) fails to parse and is stored as a plain string, the write now prints a stderr note explaining why and how to escape -- cmd.exe's C-runtime argv rules strip unescaped double quotes, so `dz .x=["a","b"]` arrives as `[a,b]` (the correct cmd spelling is `dz .x=[\"a\",\"b\"]`; single quotes are literal characters on cmd). No behavior change to the stored value; the degradation is just no longer silent.

## [0.10.8-alpha] - 2026-07-03

The `=` assignment marker (3h"). `dz level=kit`, `dz .note="some words"`, `dz :.kit.channels.verbosity=-3`, `dz .note=` -- ONE shell token, split at the first `=`, RHS opaque. Dissolves three value-grammar cases at once: multi-word values quote inside the token, negatives need no `--`, and an empty RHS sets the empty string (previously untypable on PowerShell 5.1, retiring the reserved `--empty` spelling). A bare-word LHS is assignable iff it is a registered validated property (`level`); anything else falls through untouched (`dz find name=x` unaffected). Same canonicalization, validation, and added/updated echo as every write. The space form stays for operator-led paths; `dz level kit` remains a transitional set until rung nodes ship.

## [0.10.7-alpha] - 2026-07-02

`LEVEL_CONTINUUM` extends to the full containment ladder (3f", SD-6/SD-7): `fiber (-5) < lib (-4) < internaltool (-3) < tool (-2) < kit (-1) < aggregator (0) < supra (+1)`. The MVP rungs keep their ranks, so existing comparisons and the resolve-target tie-break (which only ever sees tool/kit/aggregator candidates -- extended rungs are stored-but-inert there by design) are unchanged. Because `dz level` validates against these ranks at call time, the CLI widens automatically: `dz level supra` / `dz level fiber` now persist.

## [0.10.6-alpha] - 2026-07-02

The path-form intercept (3d") -- the CLI's new FIRST routing rule, single-sited in `engine.run()` above the registry/escape-hatch fork so both run paths share one implementation. An operator-led first non-flag token is classified by the locked mnemonic -- **dot anywhere = look, all-colons = run**: `.`/`:.`-led paths route to the property surface (bare = get, one value token = upsert with the added/updated echo; trailing `:.` = the boundary-aware plane listing; property forms return BEFORE tool discovery -- they don't need it); a pure-`:` entity path strips its leading colon and rejoins normal dispatch (`dz :core:safedel` invokes it -- root elision for the entity plane); `:+`-led is a reserved one-liner (supra lands with SD-7). Value rules: a bare negative number is a value by argparse's own matcher (`dz :.kit.channels.verbosity -3` just works); other `-`-led values need `--`; multi-word values must be quoted; a literal `--` is not settable. A leading bare `--` disables the intercept (POSIX). Pre-path global flags are collected and handed to the aggregator's `sugar_flags_hook` (so `dz -v .note` honors `-v`); `--show`'s separated value is skipped correctly. prop_commands now renders empty-value errors uniformly (exit 2) instead of raising.

## [0.10.5-alpha] - 2026-07-02

`prop` and `level` join `DEFAULT_RESERVED_COMMANDS` (3c"). Reserved so the top-level shortname aliases (`dz prop ...` == `dz meta prop ...`; `dz level` arriving with the level-as-property work) can never be shadowed by a tool. **Minor breaking change for downstream aggregators:** a tool named `prop` or `level` becomes uncreatable at the next lib upgrade (verified: no wtf-windows or amdead tool carries either name). Canonical verb-tree nodes: `<root>:.meta:prop` / `<root>:.meta:level`; the top-level names are their aliases (matching the existing `use` precedent).

## [0.10.4-alpha] - 2026-07-02

The `prop` verb family core (3b"). New `prop_commands` module -- ONE implementation serving both surfaces: the explicit verbs (`prop get/set/add/delete/list`) and the CLI sugar (upsert). Write strictness: `add` requires the key NOT exist, `set` requires it to exist, the sugar upserts but echoes "added X (new)" vs "updated X" so a typo'd path self-diagnoses; `delete` is the only deletion spelling. Paths canonicalize against the RUNNING aggregator's root (SELF-rooted: a `wtf` engine writes `wtf.note`) with the forgiven-spelling echo (`:.note.author` -> `dz.note.author (canonical)`). `VALIDATED_KEYS` lets a feature register a validator consulted on EVERY write path, so sugar and verb reject identically (level registers in a later slice). Sub-key writes warn on casefold collisions (`.env-vars:DEBUG` vs `:debug` -- Windows environment exports collapse these). `AggregatorEngine` gains a lazily-constructed single `property_store` (one read-cache per process; lives beside the engine's config with the same isolation).

## [0.10.3-alpha] - 2026-07-02

Path semantics + value helpers (3a2"). `fqcn_grammar.canonicalize()` implements the first-segment FIBER_ROOTS forgiveness rule: a `:.`-led path whose first segment is not fiber-plane vocabulary (the exported `FIBER_ROOTS` frozenset -- `level` deliberately excluded: it is the root property) rewrites its leading `:.` to `.` at the TEXT level and re-parses -- so `:.note.author` canonicalizes whole to `.note.author` (sub-keys and case preserved: `:.env-vars:DEBUG` -> `.env-vars:DEBUG`), while `:.kit.channels.verbosity` passes verbatim and interior `:.`/`:+` after a forgiven segment error rather than guess. New `property_values` module: `is_negative_number_token()` pinned to argparse's own matcher (verified against the live parser in tests, so CPython drift fails loudly -- `-3`, `-0.5`, and `-.5` are values; `-1e5`/`-inf` need `--`) and `parse_property_value()` (counted `vvvv`/`qqq`, ints/floats, caller-supplied named ranks, JSON literals; an empty token errors with a `prop delete` hint since PowerShell 5.1 drops empty arguments). `PropertyStore.list_prefix` is now BOUNDARY-AWARE via the new `key_in_family()` -- `dz:.kit` no longer over-matches `dz:.kitchen.note` (shared-stem siblings); the empty prefix still lists everything.

## [0.10.2-alpha] - 2026-07-02

The grammar core amendments from the CLI v2 contract review (3a1"). `parse()` gains `implicit_root=` -- the CLI's root-elision sugar, always the RUNNING aggregator's root (SELF-rooted, engine-derived; `wtf .note` means `wtf.note`, never a hardcoded `dz`). The parser gains plane-aware mode switching: once a path enters the property plane (the first `.` step), a `:` step becomes a CASE-PRESERVING sub-key into the property's value (`dz.env-vars:DEBUG` now parses, and `DEBUG` != `debug` -- the user's data keeps its case while tree segments stay lowercase), and `:.`/`:+` become explicit errors there (a property has no fiber/supra plane). New `parse_cli()` splits a trailing bare `:.` (the plane-listing form, `dz :.` / `dz :.kit:.`) before parsing, reserving other trailing operators with a hint; new `is_operator_led()` and `segment_planes()` helpers classify tokens/segments for the coming dispatch intercept -- all registry-independent (the mode comes from the string itself). Additive: the existing parse vectors are unchanged (round-trip preserved); 22 new vectors.

## [0.10.1-alpha] - 2026-06-30

The bang-path grammar parser (`fqcn_grammar`). `parse()` tokenizes a canonical FQCN bang-path -- e.g. `dz:.kit.channels.verbosity` -- into an ordered `(operator, segment)` sequence over the four operators: `:` (path / lateral), `.` (property / inward), `:.` (fiber-path / inward mechanism plane), `:+` (supra / outward). Tokenizing is compound-first (`:.` and `:+` are matched before a bare `:`); segment names are `[a-z0-9][a-z0-9_-]*`. `unparse()` round-trips a parse back to its canonical string; `is_bangpath()` is the boolean predicate. Pure string<->structure -- no node resolution yet (that wires into the resolver in a later slice). Standalone and additive: nothing imports it yet.

## [0.10.0-alpha] - 2026-06-30

Opens the FQCN unification arc (#100 / #77 / #89). New `PropertyStore` -- per-FQCN property values addressed by canonical bang-path (e.g. `dz:.kit.channels.verbosity`), stored in a separate, discoverable `properties.json`. It is a thin wrapper over `ConfigManager`, which gains a `filename=` parameter so a single machinery (atomic write, read cache, per-aggregator isolation, `DAZZLECMD_CONFIG` test isolation) backs multiple managed files -- `config.json` and `properties.json` are now instances of one reusable "managed JSON file" primitive. `ConfigManager` also gains `replace()` (wholesale rewrite, used for key deletion; `write()` still merges). The atomic write now delegates to `dazzle_filekit.atomic_write_json` (already a dependency; the canonical home of that idiom) instead of re-implementing the temp-file + `os.replace` dance -- one home for file machinery. Additive: existing `ConfigManager(config_dir=...)` callers are unchanged, and nothing reads `properties.json` yet -- the store is the foundation for channel-as-derived-property. The public `get` / `set` / `delete` / `list_prefix` API is the stable contract, so the JSON backend can later be swapped for an overlay tree without touching callers.

## [0.9.18] - 2026-06-27

`mode` joins the one MUTATE space. `MODE_SPACE` (lifted into a new pure `mode_space` module so the verb registry can compose it without `mode.py`'s git/subprocess weight) is now a NESTED member of `VERB_SPACE` alongside `activation`, `loading`, `membership`, and `projection` -- the structural unification of `dz mode` and `dz kit management`. Mode joins as a sub-space (not a flat binary `VerbAxis`), because its materialization rungs aren't one verb pair. `MODE_APPLIES_AT = {tool, kit, aggregator}` records that mode is meaningful at every real level, not just the historical tool silo. `dazzlecmd_lib.mode` re-exports every relocated name, so existing imports are unchanged. Additive.

## [0.9.17] - 2026-06-27

`MODE_SPACE` -- mode modelled as a `ContinuumSpace`. The four tracking modes (`symlink`, `submodule`, `embedded`, `local-only`) are now the named points of a two-axis space: `materialization` (a graded presence axis -- a real directory is more present than a symlink, which is more present than an absent pointer) crossed with `upstream` (a binary provenance axis -- whether a git submodule governs updates/push/pull). `axes_for_mode` / `mode_for_axes` bridge a flat mode name and its `(materialization, upstream)` coordinate, so a mode can be reasoned about by its component properties -- and combined with other axes -- while a human still picks a single name. The 2x2 grid the names form is the derived `MODE_SPACE.quadrants("materialization", "upstream")` view. Additive: the existing `STATE_*` constants and `classify_*` functions are unchanged.

## [0.9.13] - 2026-06-26

SD-E slices 2-6 (the render-fold decomposition, complete). Moves every `render_*` function -- `render_list` + `build_list_entries`, `render_info` + the runtime-dispatch helpers, the `render_kit_list` cluster, `render_tree`/`render_version`/`render_setup_listing` -- **verbatim** from `default_meta_commands.py` into `rendering.py` (the presentation layer), with `default_meta_commands` re-exporting every public name. `default_meta_commands.py` shrinks from ~2360 to **445** lines (now just parser-factories + handlers + registry); `rendering.py` is the ~1935-line presentation layer; `interrogation.py` stays the facet core. Import direction one-way: `interrogation <- rendering <- default_meta_commands`. A pure relocation -- behaviour byte-identical (the goldens are unchanged, NOT re-blessed). +4 re-export pin tests (`test_dmc_reexports`); library suite 255.

## [0.9.12] - 2026-06-26

SD-E slice 1 (the render-fold decomposition, scaffold). Introduces `rendering.py` -- the read-surface PRESENTATION layer -- and moves the shared display utils + layout constants (`_term_width`, `_wrap_description`, `_print_legend_entry`, `_constitutional_entry`, `MIN_DESC_WIDTH`/`TERM_SIZE_FALLBACK`/`KIT_NAME_COL`/`SUMMARY_INDENT`) there **verbatim** from `default_meta_commands.py`, which re-exports every name so importers resolve unchanged. A pure relocation -- behaviour byte-identical (the goldens are unchanged, NOT re-blessed). Import direction stays one-way: `interrogation <- rendering <- default_meta_commands`. The `render_*` functions move in the following slices.

## [0.9.11] - 2026-06-26

B4-mutate (loading axis). Reserves `attach` and `detach` in `DEFAULT_RESERVED_COMMANDS` -- the loading axis's warm/cold poles, hoisted to the bare `dz attach <kit>` / `dz detach <kit>` form (the loading analog of 0.9.10's `enable`/`disable`). Same generic verb x level dispatch path, same reserve-globally / opt-in-via-`enabled_meta_commands` rule.

## [0.9.10] - 2026-06-26

B4-mutate (the bare-verb mutating dispatch, library side). Reserves `enable` and `disable` in `DEFAULT_RESERVED_COMMANDS` -- the activation axis's warm/cold poles, hoisted to the bare `dz enable <kit>` / `dz disable <kit>` form. An aggregator that lists them in its `enabled_meta_commands` gets the bare cross-level toggles (the generic verb x level dispatcher resolves the target's level and fails loud at the wrong one -- `resolve_target(mutating=True)`); the names are reserved globally so no tool can squat them. dazzlecmd activates them; other aggregators reserve-but-don't-expose until they opt in.

## [0.9.9] - 2026-06-26

SD-A slice 3 (list/tree referent). Adds the `membership` and `structure` facets to `interrogate` -- the data behind `list` and `tree`, on the **invariant-full referent** (referent DWP): an aggregator's members are its WHOLE subtree (every kit AND every tool), a kit's members are its tools, a tool is a leaf; the no-target overview reads the aggregator, so the set does not shrink with the foreground level -- the level only moves the camera. Both are **opt-in** facets (`facets={"membership"}` / `{"structure"}`): a full `info` read stays the node's own identity + state, not its child enumeration. `render_interrogation` gains `list` and `tree` section rendering (+ `--json` `members` / `structure`). Additive -- nothing routes through these yet; the byte-parity fold of `render_list` / `render_kit_list` / `render_tree` into these facets is the SD-E decomposition. +9 tests; library suite 251.

## [0.9.8] - 2026-06-26

SD-A slice 3 (info side). `dz info <tool>` (the `render_info` card) now appends a `Current state:` section showing the tool's mode, sourced from the same `classify_tool_state` projection the `interrogate` `state` facet uses. A tool's state now renders identically to the kit and aggregator cards -- `info` is the full read (identity + state) at every level. Additive: the existing identity / runtime / setup rows are unchanged. Every aggregator built on the library (amdead, wtf, ...) inherits the state section. The full `render_info` -> `interrogate` data fold (the runtime/setup rows as facet data) is deferred to the SD-E decomposition.

## [0.9.7] - 2026-06-26

SD-A slice 2 (the read collapse, library side). Extends the one `interrogate()` read surface to the **tool** level: a tool now interrogates into an identity card plus a `state` facet that projects its mode -- the read-side of `dazzlecmd_lib.mode`, via the new `classify_tool_state(project, project_root, *, tools_dir)`, the tool-level analogue of the kit's verb-axis `axis_state`. **Removed** (breaking for downstream inheritors): the library default `kit status` meta-command -- `render_kit_status`, `kit_status_handler`, the `kit status` subparser, and the `kit_status` registration are gone; their content is superseded by `kit info` / `mode info` at reduced read-depth in the following slices. dazzlecmd itself is unaffected (it dispatches its own `kit status`); aggregators that relied on the inherited default lose it. +5 tests (`test_interrogation`, tool level); library suite 242.

## [0.9.6] - 2026-06-26

De-collides the entity grouping CAPABILITY from dazzle_lib's bedrock VALUE: the `entity.py` mixin `Groupable` is renamed to `GroupingCapable` (and `DazzleEntity(GroupingCapable, BaseModel)`), so the name `Groupable` now means exactly the bedrock `{minus, plus, meaning}` dual everywhere -- the value and the capability are distinct roles that used to share a name. No consumer referenced the entity mixin by name (the rename is internal); a guard test asserts the de-collision (`Groupable` gone from `entity`, `GroupingCapable` present, the bedrock value distinct). Also adheres the verb-context contracts to dazzle_lib's new `VerbContext` capability protocol: `RebindContext` re-homes onto it and the concrete contexts (Alias/Visibility/Containment/Projection/KitMembership) are asserted to satisfy it. +tests (`test_verb_context_adherence` + the entity guard); requires dazzle-lib >= 0.8.0.

## [0.9.5] - 2026-06-26

Adds `dazzlecmd_lib.interrogation` -- the single read surface for entity cards (design SD-A, dazzlecmd's 0.11.x arc). `interrogate(entity, engine, *, level, facets=None)` returns an ordered list of facet sections (identity, state, ...) and `render_interrogation(...)` prints them as an aligned card or `--json`; one function powers every level's read, and a reduction (a single facet) is the `facets=` argument rather than a second code path. The `state` facet is the read-projection of the verb-axis registry: `axis_state(kit, engine)` reads the rung the kit currently sits on for each `VERB_AXES` axis, so a new `VerbAxis` surfaces in every read for free. This slice covers the kit and aggregator levels -- the dazzlecmd consumer's kit/aggregator cards now route through this surface with output unchanged; the tool level and the consolidation of the separate `status` verb follow in the next slices. Additive -- new module, nothing removed. +15 tests (`test_interrogation`, including the `facets=` reduction path); library suite at 234.

## [0.9.4] - 2026-06-25

Refines the `resolve_target` aggregator tier (SD-1, found wiring the dazzlecmd consumer): the aggregator now answers to BOTH its name (`self.name`, e.g. `dazzlecmd`) AND its command (`self.command`, e.g. `dz`) -- users address the aggregator by the thing they invoke, so `dz info dz` resolves to the aggregator, not "not found". +1 assertion in `test_target_resolution` (still 12 tests).

## [0.9.3] - 2026-06-25

Adds `AggregatorEngine.resolve_target` -- the cross-level name resolver for the verb x level homogenization (design SD-1, dazzlecmd's 0.11.x arc). `resolve_target(name, *, applies_at, as_level, mutating)` resolves a bare name to a `(entity, level)` across the three real levels (`tool`/`kit`/`aggregator`): the tool tier DELEGATES to the existing `resolve_command`/`FQCNIndex.resolve` (favorites + kit precedence reused, no parallel resolver), the kit tier matches `engine.kits` by name, and the aggregator tier matches the engine's own name. The collision policy ("P-2", mutation-class split, in the new `target_resolution` module): an explicit `--as <level>` or a name favorite always pins the level; a bare name matching one level resolves; a bare name matching several resolves by `tool > kit > aggregator` precedence WITH a notification for a READ verb, but raises `AmbiguousLevelError` (candidates + the `--as` hint, nothing changed) for a MUTATING verb -- so a wrong-level mutation is impossible by construction. `applies_at` prunes non-applicable levels, so a kit-only verb never acts on a same-named tool. Additive: `resolve_target` is new, `resolve_command`/`find_project` are unchanged. +12 tests (`test_target_resolution`); library suite at 219. No consumer yet -- the dazzlecmd dispatcher wiring is a later 0.11.x slice.

## [0.9.2] - 2026-06-25

Adds the `(VERB x LEVEL)` ContinuumSpace (SD-0 build-step 4), completing the B1 registry foundation. `VERB_SPACE` is the product of the verb axes (one binary/graded continuum each); `VERB_LEVEL_SPACE` composes it with `LEVEL_CONTINUUM` (the `tool < kit < aggregator` containment ladder). It mirrors `KIT_PRESENCE_SPACE` -- a PRODUCT (scale-safe, presence=None), so there is no cross-axis or cross-level "warmer/colder" navigation (activation is not warmer than membership; a tool is not warmer than an aggregator), and the aligned-only operations refuse on the product. The space is for help-grouping (the axis names are the headers, via `verb_axis_names()`) and structural validation, not cascade (that stays the opt-in SD-9 mechanism). +5 tests (45 in `test_verb_axis`; library suite at 207).

## [0.9.1] - 2026-06-25

Adds the canonical `(axis, pole)` identity + the dispatch bridge for the verb x level homogenization (SD-0 build-step 3). `canonical_identity(axis, pole)` returns the level-agnostic `verb:<axis>:<pole>` tag the three addressing forms (`on`/`off`, the special name, the hoisted special) collapse to. `meta_tag_for(axis, pole, level)` returns the legacy per-level `_meta` dispatch tag (`<level>_<special>`, e.g. `kit_attach`) GENERATED from the registry, so the canonical identity and the running CLI's dispatch tag can never drift; it raises if the axis does not apply at the level (no silent wrong-level dispatch). The bridge keeps the layer boundary -- the lib names verbs and produces the dispatch tag, while the consumer's `MetaCommandRegistry` maps that tag to a handler. +6 tests (40 in `test_verb_axis`; library suite at 202). Additive, no consumer yet.

## [0.9.0] - 2026-06-25

Opens the 0.9.x line -- the library half of the verb x level CLI homogenization (dazzlecmd's 0.11.x arc); a MINOR bump so the whole feature line is a clean cross-repo revert boundary. Adds `verb_axis.VerbAxis` -- the cross-level verb-registry primitive (design SD-0). A `VerbAxis` is one `{warm, cold}` Groupable on a named axis (e.g. `loading` = `{attach, detach}`), addressable three ways that collapse to one pole: the universal `dz <axis> on|off`, the grouped special `dz <axis> <special>`, and the hoisted `dz <special>` -- so `attach == loading-on` (`on` -> warm, `off` -> cold). It projects to the dazzle-lib bedrock primitives (`groupable()` -> `Groupable`, `continuum()` -> `Continuum`; binary by default, graded via `rungs`) and carries `applies_at` (the levels where the axis is meaningful) plus a `coupling` token the cascade layer reads later. The shipped `VERB_AXES` registry reproduces today's four kit verbs (activation/loading/membership/projection) as level-agnostic axes scoped `applies_at={kit}` -- additive, with no behaviour change and no consumer yet (dazzlecmd's `kit_verbs.py` is unchanged; widening `applies_at` and wiring the dispatcher are later 0.11.x slices). 34 new tests; library suite at 196.

## [0.8.55] - 2026-06-24

Extracted into this standalone repository under the DazzleLib org. Also fixes submodule mode-detection (`parse_gitmodules` / `detect_tool_state`) for aggregators that live in a repository subdirectory: `.gitmodules` is now located at the git repo root and submodule paths are re-based to aggregator-relative, so `dz mode` reports submodule-backed tools as `PUBLISH (submodule)` instead of mislabeling them `EMBEDDED`. Development-tree behavior only -- an installed package has no `.gitmodules`. Prior 0.8.54 changes are recorded in the dazzlecmd monorepo git log.

## [0.8.53] - 2026-06-19

Ships with dazzlecmd v0.9.55 -- kit-lifecycle slice 4 step 2 (the `detach` substrate). `KitMembershipContext` gains the LOADING-axis pointer operations: `set_pointer(kit, materialized=)` writes a `pointer:{materialized}` block WITHIN the registry file (the file stays -- still a member -- but discovery skips loading its tools); `clear_pointer(kit)` removes it; `pointer_of(kit)` reads it. Where `group`/`ungroup` add/remove the registry FILE (membership), these toggle the loading state inside it. The registry is rewritten in the same `indent=4` shape `dz kit add` writes, so set-then-clear round-trips. This is what `dz kit detach` composes with the activation `disable` (the implicit `loading -> activation` cascade); `dz kit attach` (next) calls `clear_pointer` + `enable`.

## [0.8.52] - 2026-06-19

Ships with dazzlecmd v0.9.54 -- kit-lifecycle slice 4 step 1 (the LOADING-axis pole). A kit with a `pointer` block on its registry is LISTED but its tools are not loaded: `engine._discover_aggregator` skips a `pointer`-bearing kit from the load set (keeps it in `self.kits`), and `loader.discover_kits` carries the `pointer` block across the in-repo-manifest merge. Default off -- no kit is a pointer unless detached -- so discovery is byte-identical. The seam for `detach`/`attach` (#86) + #80 pointer-fetch.

## [0.8.51] - 2026-06-19

Ships with dazzlecmd v0.9.53 -- fixes a path-depth bug in `mode`: `cmd_status` and `_find_undiscovered_tool` flat-scanned `projects/<ns>/<name>` and bucketed each `<name>` as a tool, so a nested aggregator-as-kit (`projects/<agg>/` with its own `kits/`) surfaced its structure dirs (`src`, `kits`, `tests`, ...) as phantom `<agg>:<subdir>` tools and could mis-resolve a `mode switch` target. Both scans now skip a directory that is itself an aggregator (`os.path.isdir(ns_dir/"kits")`).

## [0.8.50] - 2026-06-19

Ships with dazzlecmd v0.9.50 -- kit-lifecycle slice 2 (the gold-standard build). Adds the `membership` state axis (`states` -- REVERSIBLE `group`/`ungroup`, conserved `kit_registration`, distinct from the tool-in-kit `containment` axis) and **`KitMembershipContext`** (`contexts`): the persisting SIBLING of `ContainmentContext` (NOT a subclass -- substrate is the `kits/*.kit.json` registry files, persists to disk; `group` registers, `ungroup` deregisters with byte-identical round-trip; C3 refuses `always_active`). The seam `remove` (slice 3) and `detach` (slice 4) compose onto.

## [0.8.49] - 2026-06-19

Ships with dazzlecmd v0.9.49 -- the activation verbs join the transition machinery. Adds `ActivationContext` (`contexts`), the activation analog of `VisibilityContext`: it runs `dz kit enable`/`disable` on the generic `TransitionContext` over the `active_kits`/`disabled_kits` substrate, so `reversible`/`conserved`/`kind` come from the declared edges (returns an `ActivationReceipt` with `Transition.kind == "lateral"`). `build_default_registry()` now declares the `enable`/`disable` activation transitions (REVERSIBLE -- the B4 activation-as-Groupable seam; no longer "absent"). Byte-transparent for `dz kit enable`/`disable` (same config writes + output).

## [0.8.48] - 2026-06-19

Ships with dazzlecmd v0.9.48 -- the multi-axis kit-presence integration (the first production consumer of the SH-redesign's multi-axis `ContinuumSpace`). Adds `ACTIVATION_CONTINUUM` (`states`) -- kit activation as a signed `Continuum` (active=0 neutral, inactive=-1), with `ACTIVATION_VALUES` now derived from it. `contexts` splits the former single-axis `KIT_PRESENCE_SPACE` into the aligned **`VISIBILITY_PRESENCE_SPACE`** (the visibility ladder, whose merged spectrum drives the navigator + `coordinates_in`) and recomposes **`KIT_PRESENCE_SPACE`** as the PRODUCT `compose(visibility=VISIBILITY_PRESENCE_SPACE, activation=ACTIVATION_CONTINUUM)`. Byte-transparent for consumers that read the aligned visibility sub-space (`KIT_PRESENCE_SPACE.axes["visibility"]`); the product refuses cross-axis navigation by design (scale-safety). (Entries for 0.8.30-0.8.47 were folded into the dazzlecmd CHANGELOG; this resumes the lib log for a notable API addition.)

## [0.8.29] - 2026-06-11

Ships with dazzlecmd v0.9.29 -- `templates/repokit_fallback/` (minimal LICENSE/CONTRIBUTING stubs used by `--with template` when git-repokit-template is unreachable, per OQ-G2).

## [0.8.28] - 2026-06-11

Ships with dazzlecmd v0.9.28 -- the `templates/__with__/` component trees (docker-test, docker-deploy, ci) consumed by `dz new ... --with` (4d-5). The `__*__` directory convention keeps them out of per-language scaffold copies.

## [0.8.27] - 2026-06-11

Ships with dazzlecmd v0.9.27.

### Fixed

- `ConfigManager` read paths use `utf-8-sig`: a UTF-8 BOM in the config file (e.g. PowerShell `Out-File -Encoding utf8`) no longer triggers a read warning; values are honored. Write path unchanged (never emits a BOM).

## [0.8.26] - 2026-06-11

Ships with dazzlecmd v0.9.26 -- the kit-list renderer unification (the kit-list DWP, 2026-06-11).

### Added

- `render_kit_list(args, kits, projects, engine=None)`: with `engine` (passed by `kit_list_handler` now) renders the FULL view -- config-aware status, data-computed drill-in columns (#48), virtual-kit alias drill-in (`_render_virtual_kit_aliases`, ported from dazzlecmd). `engine=None` renders the historical output unchanged (`_render_kit_list_legacy`). Consumers using the lib default handler are upgraded automatically.

## [0.8.25] - 2026-06-11

Ships with dazzlecmd v0.9.24.

### Fixed

- Embedded aggregators (kits with `kits/` but no `.kit.json`, e.g. wtf) now surface their `aggregator.json` description in kit listings (loader hint fallback; identity fields remain excluded).

### Changed

- `render_kit_list` legacy drill-in rows: width-aware truncation budgeted per row (was hardcoded 55); columns use `KIT_NAME_COL`. Named constants for the `find_project_root` walk limit and mode/links subprocess timeouts (`GIT_CLONE_TIMEOUT`/`GIT_UPDATE_TIMEOUT`/`GIT_QUERY_TIMEOUT`, `_PS_LINK_TIMEOUT`/`_RMDIR_TIMEOUT`).

## [0.8.24] - 2026-06-11

Ships with dazzlecmd v0.9.23 -- display-layout constants. `TERM_SIZE_FALLBACK` (80, 24), `MIN_DESC_WIDTH` (20), `KIT_NAME_COL` (16), `SUMMARY_INDENT` (4) + `_term_width()` replace the scattered magic numbers across the renderers (data-computed column widths stay the preferred pattern). Pure refactor: byte-gate-identical.

## [0.8.23] - 2026-06-11

Ships with dazzlecmd v0.9.21 -- terminal-width-aware kit-status description wrapping (`render_kit_status`) + width-aware truncation in `render_tree` and the flat-list fallback (was hardcoded 57/60 chars).

## [0.8.22] - 2026-06-11

Ships with dazzlecmd v0.9.20 -- the `aggregator/` template tree (4d-2).

### Added

- `templates/aggregator/`: a complete standalone-aggregator scaffold (aggregator.json, pyproject.toml with console entry point, `src/{name_underscore}/cli.py` as the canonical thin consumer -- `AggregatorEngine.from_project` + `engine.run()`, commented `nest_all_under` stub for #47 -- plus _version.py, README, .gitignore, smoke test). Consumed by `dz new aggregator`; ships in the lib wheel via package_data like the per-language tool templates.

## [0.8.21] - 2026-06-11

Ships with dazzlecmd v0.9.19 -- the links fork fixed + the constitutional tool boundary contract, enforced.

### Fixed

- `core/links/_detect.py` was a byte-identical copy of the links TOOL (v0.9.4 relocated the whole file, CLI included). The CLI tail (`shorten_path`, `display_table`, `display_json`, `build_parser`, `main`) is removed -- the lib keeps the ENGINE only (detection/classification/`scan_directory`, all returning data). `_matches_filter` is now public `matches_filter` (the CLI's single-file branch needs it).

### Added

- The **constitutional tool boundary contract**, stated in `core/__init__.py`: (1) engine in the lib, (2) CLI in the tool, (3) no second engine, (4) the `[lib]`/overlay/absolute-FQCN markers are derived checked claims; admission to `core` requires that LIB code itself needs the primitive (the bloat guard).
- `tests/test_constitutional_contract.py` -- enforces 1-3 for every `_CONSTITUTIONAL_NAMES` member (parametrized; a new name without a compliant tool fails). Verified to catch a revert of the links rewire.
- `core.links` exports widened: `scan_directory`, `matches_filter`, `canonicalize_target`, `ALL_LINK_TYPES`.

## [0.8.20] - 2026-06-11

Ships with dazzlecmd v0.9.18 -- overlay/virtual-kit alias creation routed through the Groupable verbs (PROJECTION-axis group/ungroup). No behavior change.

### Added

- `groupable.ProjectionContext` + `groupable.ProjectionReceipt`: the runtime mechanism the PROJECTION-axis `group` (overlay) / `ungroup` (virtual kit) verbs delegate to. `apply(entity, alias_name, *, verb)` inserts a projection alias onto the canonical target; `undo(receipt)` drops it. One mechanism, two directions, both REVERSIBLE, conserving `canonical_fqcn` -- the crisp contrast with the CONTAINMENT axis (graduation = GENERATIVE/one-way).
- `FQCNIndex.remove_alias(alias_fqcn)`: the inverse of `insert_alias` (cleans `alias_index`, `_alias_sources`, and `short_index` bookkeeping the way `repoint_alias` does). The runtime `undo` of a projection.

### Changed

- `engine._apply_constitutional_overlay` and `engine._apply_virtual_kits` no longer call `fqcn_index.insert_alias` directly -- they dispatch through `entity.group()` / `entity.ungroup()` with a `ProjectionContext`. The aliases registered, their `source` tags, and all `dz list` surfaces are byte-identical; the win is a single invariant-pinning mechanism (verified: full suite + byte-gate green). Measured overhead ~0.5 µs/alias (~0.05% of a `discover()`).

## [0.8.19] - 2026-06-11

Ships with dazzlecmd v0.9.17 -- `dz safedel list` most-recent-N default.

### Added

- `core.safedel.cmd_list(..., count=None)`: caps the listing to the N most recent matching folders, with a truncation note. Library default is `None` (show all -- backward-compatible for non-CLI consumers); the `dz safedel list` CLI passes `count=10` by default. `count <= 0`/`None` = no limit.

## [0.8.18] - 2026-06-11

Ships with dazzlecmd v0.9.16 -- `dz list` footer legend wrapping + marker colorization.

### Fixed

- `default_meta_commands._print_legend_entry`: the footer marker legend (`[*]`/`[+]`/`[lib]`) now word-wraps to terminal width with a hanging indent (continuation aligned under the text start) instead of being emitted as one long line that the terminal hard-wrapped mid-word. Mirrors the tool-description wrapping discipline.

### Changed

- The footer legend markers are colorized to match the in-list row markers (`[*]` bold+red, `[+]` cyan, `[lib]` green) via the new `color=` kwarg. Width/indent math uses the PLAIN marker length so ANSI escapes never disturb alignment; color applies only when `should_use_color()` (off for pipes/byte-gate, so baselines stay plain).

## [0.8.17] - 2026-06-10

Ships with dazzlecmd v0.9.15 -- #37 Tier-1 closeout: PowerShell link creation + aggregator-name audit.

### Changed

- `core.links._create_link_windows`: creates Windows directory links via PowerShell `New-Item -ItemType SymbolicLink` (→ `Junction` fallback) instead of `cmd /c mklink`. mklink fails silently when run as a subprocess from bash/WSL (CLAUDE.md rule #4); PowerShell gives reliable exit codes and proper path quoting. Confirms the link materialized (`is_linked_project`) before reporting success. Note: `New-Item` auto-creates a missing parent dir (benign; mode switch's namespace dir always exists) and still refuses an occupied target.
- `mode.ModeRebindContext.undo()`: the out-of-orbit error message uses `self.command` (the aggregator's CLI name) instead of a hardcoded `dz` -- so consumers like wtf-windows/amdead see their own command. Found by a `mode.py` audit for aggregator-name hardcoding (a #37 Tier-1 criterion); no other code-level hardcoding remained.

### Added

- `tests/test_core_links.py` pinning the constitutional `create_link` primitive (round-trip, spaced-path quoting, occupied-target refusal).

## [0.8.16] - 2026-06-10

Ships with dazzlecmd v0.9.14 -- DRY refactor of the trash-recovery loops. No behavior change.

### Changed

- `core.safedel._recover`: extracted `_recover_folder_entries(store, folder, *, to_path, metadata_only, dry_run) -> (recovered, errors)` -- the per-entry recovery loop shared by `cmd_recover` (fuzzy multi-folder) and `recover_folder` (exact single-folder). Both now delegate to it; each retains its own folder resolution, remove-on-success policy, and summary. `recover_folder` gains `metadata_only` for parity. Verified behavior-identical by the safedel tool's roundtrip/junction/ctime suites + the mode-restore round-trip.

## [0.8.15] - 2026-06-10

Ships with dazzlecmd v0.9.13 -- #37 mode-swap reversibility, the functional restore path. Builds on the 0.8.14 origins foundation.

### Added

- `mode.cmd_restore(tool_name, projects, project_root, dry_run, *, tools_dir, command, schema)` -- re-materializes a tool's prior on-disk form from its recorded origin (EMBEDDED -> recover from the safedel trash; SUBMODULE -> re-clone). Removes the dev symlink only after a pre-check; on a recovery failure re-creates the symlink (best-effort rollback) so the tool is never left STATE_MISSING.
- `dazzlecmd_lib.core.safedel.recover_folder(store, folder_name, ...)` -- exact-name programmatic recovery of one trash folder (vs `cmd_recover`'s fuzzy time-pattern globbing). Safedel public API bumped to **v2**.

### Changed

- `states.build_default_registry`: the EMBEDDED->SYMLINK MODE edge is now `REVERSIBLE` (conserved `embedded_content`) -- the inverse mechanism (origins + `cmd_restore`) exists. LOCAL_ONLY->SYMLINK stays `ONE_WAY` (no backed-up content, no registered submodule). The registry's REVERSIBLE classification ("an inverse mechanism exists") deliberately diverges from `ModeRebindContext`'s receipt `reversible` flag ("this context's `undo()` can auto-invert") -- `undo()` on an out-of-orbit entry now points the user at `dz mode restore`.

## [0.8.14] - 2026-06-10

Ships with dazzlecmd v0.9.12 -- #37 mode-swap reversibility, the origins-tracking foundation (no restore command yet). Additive + schema-migrating.

### Added

- `mode_local.json` schema **v2**: a new `origins` dict records each tool's pre-switch on-disk form so a future `dz mode restore` can re-materialize it. Old configs migrate transparently (`_load_full_config` setdefaults an empty dict).
- `mode._record_origin(qualified, prior_state, project_root, trash_folder, original_path)` -- writes the origin (prior state, safedel backup pointer, original path, timestamp) after `_switch_to_dev` lands the symlink (never for an aborted swap). `mode._clear_origin(qualified, project_root)` -- drops a stale record (called on intentional publish; will also be called after a successful restore).

### Changed

- `mode._remove_tool_dir(...)` now returns `(rc, trash_folder)` instead of `rc` -- the trash folder name is the recovery pointer recorded for an EMBEDDED origin. Both internal call sites (`_switch_to_dev`, `_switch_to_publish`) unpack the tuple.

## [0.8.13] - 2026-06-10

Ships with dazzlecmd v0.9.11 -- the overlay body: the constitutional home is a real FQCN-index entry (FQCN-identity DWP Phase 2, slice 2). The 0.8.12 grouping transition now materializes as a real index artifact; the `_absolute_to_local` lib special-case is deleted.

### Added

- `AggregatorEngine._apply_constitutional_overlay()` -- after canonical insertion, registers each constitutional tool's HOME canonical (`dazzlecmd_lib:core:<name>`, Scheme O / bones) as a `source="overlay"` alias in the FQCN index, pointing at the surfaced projection (`core:<name>`, Scheme P / skin). This is the runtime artifact of the PROJECTION-axis `group` transition (overlay = the inverse of the virtual-kit `ungroup`). The home FQCN now dispatches through the real index (`dz dazzlecmd_lib:core:safedel`), and `dz info <home>` reports overlay provenance.

### Changed

- `AggregatorEngine._absolute_to_local(name)` -- the constitutional lib-prefix branch is **removed**. It now strips only this aggregator's own redundant self-prefix (`dazzlecmd:core:f-cp` -> `core:f-cp`); cross-home constitutional absolutes resolve through the real overlay alias instead of a string rewrite (`[lib]` is no longer a dispatch special-case). Overlay aliases are dispatch-only -- like the auto-realpath aliases (#65), they are excluded from the `dz list` `[+]`/alias-row surfaces (the overlay is shown via `[lib]` + epilogue), so display output is byte-identical.

### Added

- `states`: a PROJECTION axis carrying the {group, ungroup} naming primitive -- `ungroup` = virtual kit (one canonical -> many alias names), `group` = OVERLAY (many home canonicals grouped onto one consumer surface; the inverse of a virtual kit). Both REVERSIBLE, both conserve the canonical FQCN. Declared as DATA (the graduation precedent); the FQCN-index body (home canonical + projection alias, replacing the v0.9.9 `_absolute_to_local` shim) is the next slice.

## [0.8.11] - 2026-06-10

Ships with dazzlecmd v0.9.9 -- absolute FQCNs are now always RESOLVABLE (dispatch + info), not just derivable (FQCN-identity, the "always honored" follow-up). Additive.

### Added

- `AggregatorEngine._absolute_to_local(name)` -- normalizes an absolute FQCN to its dispatchable local form (inverse of `absolute_fqcn`): `dazzlecmd:core:f-cp` -> `core:f-cp`, `dazzlecmd_lib:core:safedel` -> `core:safedel`. Called at the top of `resolve_command`, so BOTH dispatch (`dz <absolute>`) and `dz info <absolute>` honor a real path -- it resolves like the prefixless name. Chained prefixes (`dazzlecmd:wtf:core:restarted`) reduce to the surfaced form.
- `dz list` epilogue legend for `[lib]`: explains the constitutional engine home + that names show prefixless while the absolute prepends the aggregator (both resolve).

### Fixed

- `dz info dazzlecmd_lib:core:safedel` (and `dz dazzlecmd:core:f-cp`) previously failed ("not found" / "invalid choice"); a real absolute path now always resolves.

## [0.8.10] - 2026-06-10

Ships with dazzlecmd v0.9.8 -- absolute FQCN as a real derivable core concept; walk back the v0.9.7 fake `Canonical:` field (FQCN-identity DWP Phase 0-1). Additive.

### Added

- `AggregatorEngine.absolute_fqcn(project)` -- the true, globally-unique absolute FQCN, ALWAYS derivable (derived, not stored): `<aggregator>:<namespace>:<name>` for native tools (`dazzlecmd:core:f-cp`), or the lib home `dazzlecmd_lib:core:<name>` for constitutional tools (overlaid here). The prefixless `project.fqcn` is a projection of this.

### Changed

- `dz info` shows `Absolute:` (the derived absolute FQCN) for EVERY tool, replacing the v0.9.7 `Canonical:` line -- which was constitutional-only AND not dispatchable (`dz dazzlecmd_lib:core:safedel` -> invalid choice; a fake rival FQCN). Constitutional tools are annotated `(constitutional; overlaid from dazzlecmd_lib)`. Fixes the asymmetry.

## [0.8.9] - 2026-06-10

Ships with dazzlecmd v0.9.7 -- constitutional core identity surfaced in `dz list` / `dz info` (#179 follow-up). Additive.

### Added

- `dazzlecmd_lib.core.is_constitutional(name)` / `constitutional_names()` / `canonical_fqcn(name)` -- the constitutional-identity API. A tool whose engine lives in `dazzlecmd_lib.core` (safedel, links) has canonical FQCN `dazzlecmd_lib:core:<name>` (Scheme O / "bones"); `core:<name>` is the consumer projection (Scheme P / "skin").
- `dz list` marks constitutional core tools `[lib]`; `dz info` shows their canonical FQCN (`Canonical: dazzlecmd_lib:core:safedel (constitutional)`). Surfaces the real home of the relocated primitives.

### Changed

- `core/__init__.py` docstring updated: safedel + links are now CURRENT inhabitants (were "future"), reflecting the v0.9.4-v0.9.6 relocation.

## [0.8.8] - 2026-06-10

Ships with dazzlecmd v0.9.6 -- the safedel tool imports the engine from the lib; the duplicate tool-side engine is removed (slice 3 of 3; #38 reframe / #179). One engine, in the lib.

### Changed

- The `projects/core/safedel/` TOOL now imports the engine from `dazzlecmd_lib.core.safedel` (its CLI + 12 test files + `api.py` shim rewired to lib imports); the tool's duplicate engine modules are removed (preserved in `private/revisions/`). The tool keeps only the CLI, the `api` shim, and its `log_lib` usage.
- New **Windows-only** runtime dependency: `unctools>=0.1.0; sys_platform=='win32'` -- the trash engine's per-volume routing (`_volumes`) needs Windows drive-type detection (network/removable/fixed); POSIX uses the in-module stubs. (Editable-installed in dev; flagged for review -- could be replaced with stdlib `GetDriveType` later.)

### Fixed

- `core.safedel._recover`: a function-level `from _timepattern import ...` (a bare import the slice-1 relocation's line-start sed missed) is now relative. It was latent -- masked by the tool's duplicate copy on `sys.path` until that copy was removed.

## [0.8.7] - 2026-06-10

Ships with dazzlecmd v0.9.5 -- the mode swap removes via the lib `core.safedel` primitive; the safedel-absent FALLBACK is deleted (slice 2 of 3; #38 reframe / #179). CLI byte-identical.

### Removed

- `mode._load_safedel_api` + `_SAFEDEL_API_CACHE_KEY` (the v0.8.4 tool-loading shim) and the "safedel absent -> `shutil.rmtree`" FALLBACK branch. The recoverable-delete capability is now internal to the lib (`dazzlecmd_lib.core.safedel`), so it is always available to every aggregator -- there is no absent case to fall back from, and no dead-code fallback path.

### Changed

- `mode._remove_tool_dir_recoverable` -> `mode._remove_tool_dir`: removes a tool directory via `dazzlecmd_lib.core.safedel.TrashStore().trash()` by default (recoverable). A backup FAILURE aborts the swap unless `--force`.

### Added

- `immediate` parameter on the swap path (`cmd_switch` / `_switch_to_dev` / `_switch_to_publish`) -- a deliberate CHOICE to delete the old tool directory immediately with no recovery backup. NOT a fallback: the recoverable path is the default and always works.

## [0.8.6] - 2026-06-10

Ships with dazzlecmd v0.9.4 -- the recoverable-delete engine becomes a constitutional lib primitive (slice 1 of 3; #38 reframe / #37 Bucket D). Additive; CLI byte-identical.

### Added

- `dazzlecmd_lib.core.safedel` -- the recoverable-delete engine (`TrashStore`, `stage_to_trash`, `safe_delete`, `classify`, the `cmd_recover`/`cmd_list`/`cmd_clean`/`cmd_status` recovery surface) relocated from the `projects/core/safedel/` tool into the constitutional `dazzlecmd_lib.core` namespace. Every aggregator built on the lib now gets recoverable deletion **automatically** -- it is no longer an opt-in tool that may be absent. This is the foundation for removing the mode-swap "safedel absent -> rmtree" fallback (the capability is internal to the lib, so there is no absent case to fall back from). Metadata preservation comes from `dazzle_filekit.metadata`; link detection from `dazzlecmd_lib.core.links`.
- `dazzlecmd_lib.core.links` now also re-exports the link DETECTION surface (`detect_link`, `LinkInfo`, `canonicalize_path`, the `LINK_*` varieties), relocated from the `links` tool so lib code imports it as a normal package instead of via a sibling-tool `sys.path` hack.

### Changed

- New runtime dependency: `dazzle-filekit>=0.2.2` -- the canonical home of the cross-platform metadata-preservation code (ACLs/ADS/timestamps/xattrs) the trash engine uses.

This slice is purely additive (the lib gains the engine). mode.py's adoption (removing the fallback + the `--immediate` choice) and the tool's rewire to import from the lib follow in the next two slices.

## [0.8.5] - 2026-06-10

Ships with dazzlecmd v0.9.3 -- EMBEDDED-swap enablement + config schema stamp (#37 Phase-3.5 Bucket D, items 3.5-1 / 3.5-12). Additive; CLI byte-identical.

### Added

- `mode.MODE_LOCAL_SCHEMA_VERSION` (= 1) -- `mode_local.json` is now stamped with a `_schema_version` on every save (`_save_full_config`), so a future on-disk format change can detect and migrate old configs (item 3.5-12).

### Changed

- `mode._determine_target` returns `"dev"` for `STATE_EMBEDDED` (was `None`) -- a bare `dz mode switch <embedded-tool>` now toggles an embedded checkout to a dev symlink instead of refusing with "no mode toggle available" (item 3.5-1). This was gated on data safety: it is enabled now that the swap removes the embedded directory RECOVERABLY via safedel (the v0.8.4 adoption), so the only-local embedded content is staged to the trash store before removal.

## [0.8.4] - 2026-06-10

Ships with dazzlecmd v0.9.2 -- safedel adoption in the mode swap (#38 / Phase-3.5 item 3.5-10). Additive; CLI byte-identical.

### Added

- `mode._load_safedel_api(project_root, tools_dir)` -- loads safedel's public API (`<tools_dir>/core/safedel/api.py`) if present, anchored on the aggregator's `project_root` so it resolves identically in a dev checkout and a pip install. Returns `None` (graceful) when safedel isn't on disk.
- `mode._remove_tool_dir_recoverable(...)` -- the mode swap now stages a tool directory to safedel's recoverable trash store before removing it (recover via `<command> safedel recover last`), instead of an unrecoverable `shutil.rmtree`. Applied at both delete sites (`_switch_to_dev`, `_switch_to_publish`).

### Changed

- When safedel is present (dazzlecmd always ships it), a backup FAILURE aborts the swap before any deletion unless `--force`. When safedel is absent (e.g. wtf-windows / amdead, which don't ship it), the swap falls back to `shutil.rmtree` with a note -- the dirty-tree gate (T1-E) remains the safety boundary, preserving the "a clean tree switches freely" contract.

**Implementation note (two empirical revisions to the #38 DWP):** (1) safedel's modules use BARE imports (`from _store import ...`) and run as a plain-script CLI, so `api.py` matches that convention and the loader puts the safedel dir on `sys.path` -- it is NOT turned into a dotted `projects.core.*` package (which would break safedel's CLI), and no `__init__.py` is added. (2) The DWP recommended REFUSE-by-default when safedel is unavailable; implementation used the backward-compatible fallback above instead, because the only aggregator shipping safedel is dazzlecmd (which always gets the recoverable path) and an existing test encodes the clean-tree-switches-freely contract a hard refusal would break. The policy is a single clearly-marked branch, trivially flippable to strict-refuse.

## [0.8.3] - 2026-06-10

Ships with dazzlecmd v0.8.34 -- #84 certification cleanup. Additive.

### Removed

- Orphaned `_CAP_DEFERRED` ClassVar in `entity.py` (defined, zero references -- no `NotImplementedError` stub remained), so "the stubs are gone" is literally true at the Gate-I freeze.

## [0.8.2] - 2026-06-10

Ships with dazzlecmd v0.8.32 -- the post-shim untyped-access review (the DWP the 0.8.0 quick-decision deserved). Additive; byte-identical.

### Fixed

- `to_manifest()` no longer strips `_vars` (or `_schema_version`) from the manifest projection. Pre-fix every `_`-prefixed key was dropped -- including `_vars` (user template variables, #41) -- so `mode.cache_manifest` silently lost a tool's template variables on mode switch. A `_MANIFEST_UNDERSCORE_KEYS` whitelist now separates `_`-prefixed MANIFEST data (preserved) from computed annotations (`_fqcn`, still stripped). This was a real data-loss bug.

### Changed

- `tools_dir` / `manifest` promoted to typed fields (kit-manifest schema keys for nested-aggregator child layout; the Stage-5 sweep had missed them). Absent values stay out of the `to_manifest` projection.
- `_override_tools_dir` / `_override_manifest` -> computed fields `override_tools_dir` / `override_manifest`; `loader` normalizes the registry's raw keys at the single pre-`build_entity` chokepoint.
- `extra_get` now documents its three-category contract (also in the README): (1) polymorphic blocks (`source`), (2) `_`-prefixed manifest data (`_vars` / `_schema_version`, a Pydantic field-naming constraint), (3) novel/unmodeled keys.

## [0.8.1] - 2026-06-10

Ships with dazzlecmd v0.8.31 -- Gate I. Additive (README + `__all__`).

### Added

- `entity.__all__` + `groupable.__all__` (`states` already had one) -- explicit, star-import-checkable public surfaces.
- A "Public API -- frozen until 1.0 (Gate I)" section in the README documenting the settled surface + the access model (typed attributes + `extra_get`/`extra_set`).

**Gate I:** with the dict shim gone (0.8.0), all five Groupable verbs live, and the state system in place, the DazzleEntity object model + the Groupable verb/state contracts are declared FROZEN until 1.0.

## [0.8.0] - 2026-06-10

Ships with dazzlecmd v0.8.30. **BREAKING** (pre-1.0 MINOR) -- the close of the DazzleEntity migration.

### Removed -- BREAKING

- The DazzleEntity dict shim: `__getitem__` / `__setitem__` / `get` / `__contains__` / `keys` / `values` / `items`, plus `_LEGACY_KEY_MAP` and the `_warn_on_shim` ratchet. Consumers that treated entities as dicts must migrate: `entity["x"]` -> `entity.x` (typed) or `entity.extra_get("x")` (untyped); `entity["x"] = v` -> `entity.x = v` or `entity.extra_set("x", v)`; `entity["_fqcn"]` -> `entity.fqcn`. (Known consumers reconciled to this break: amdead, wtf-windows.)

### Added

- `DazzleEntity.extra_get` / `extra_set` / `has_extra` -- the typed-entity accessor for the untyped remainder (the polymorphic `source` block, `_vars`, `_schema_version`, nested `manifest`).

### Changed

- ~293 call sites migrated from dict-access to attribute / `extra_get` across prod (loader / engine / default_meta_commands / registry / cli_helpers / setup_resolve) and tests; behavior preserved (dazzlecmd's CLI byte-identical). The break is for LIBRARY CONSUMERS using dict-access -- dazzlecmd itself is unaffected at the CLI.

## [0.7.24] - 2026-06-10

Ships with dazzlecmd v0.8.29 -- state system Step 5; all five Groupable verbs now live. Additive; byte-identical.

### Added

- `states.CompositeTransition` -- a multi-axis move as ordered composition of single-axis legs; composite-criticality is computed from leg INTERACTION (a leg's `creates` feeding a later leg's conserved invariant => generative), NOT the union of leg classes. Plus `TransitionRegistry.register_composite` / `composites` / `composite`.
- `build_default_registry`: the CONTAINMENT axis + reversible `group`/`ungroup` edges (conserved = `local_incorporability`) + the GENERATIVE graduation composite (creates `own_repo`/`remote_url`, loses `in_tree_coupling`, `fqcn_fate=reborn`).
- `groupable.ContainmentInvariant` / `ContainmentReceipt` / `ContainmentContext` (in-tree membership move; apply/undo; C3 refusal on ungrouping a constitutional item; graduation refused until #73).
- `Groupable.group(target, *, context)` / `ungroup(target=None, *, context)` live delegates.

## [0.7.23] - 2026-06-10

Ships with dazzlecmd v0.8.27 -- state system Step 4a, the hide/expose verbs. Additive; byte-identical.

### Added

- `groupable`: `VISIBILITY_CHANNELS` + `VISIBILITY_LADDER` (monotone presets: Visible -> Silenced -> Hidden -> Shadowed) + `level_for_channels`; `Frame` (consumer/projection context; reserved unwired `channel_overrides`); `VisibilityInvariant` (C2 = `canonical_dispatch`), `VisibilityReceipt`, `VisibilityContext` (global path; writes the existing per-channel config keys; undo; frame-relative writes refused until #79).
- `entity.Groupable.hide(to=, *, context)` / `expose(to=, *, context)` -- live ladder-walk delegates; first real C3 enforcement (shadowing a constitutional `always_active` item raises `CriticalityBoundaryError`). `visibility_in(frame=None, *, context=None)` real for the global path.
- The VISIBILITY hide/expose transitions in `build_default_registry` (REVERSIBLE, conserved = `canonical_dispatch`).

## [0.7.22] - 2026-06-10

Ships with dazzlecmd v0.8.26 -- state system Step 3, the Hidden visibility level. Render-only; no-op when `hidden_tools` is empty (byte-identical).

### Added

- `engine.AggregatorEngine.filter_hidden(projects, *, reveal=False)` -- the render-only chokepoint shared by list/tree/epilog. A hidden tool is omitted from display but stays fully dispatchable (short name still claimed, FQCN still resolves); discovery, the FQCN index, dispatch, and collision/precedence never consult `hidden_tools`.
- `hidden_tools` config key (documented alongside `silenced_hints` / `shadowed_tools`).

## [0.7.21] - 2026-06-10

Ships with dazzlecmd v0.8.25 -- state system Step 2, context-level undo. Additive (undo is on no dispatch path); byte-identical.

### Added

- `groupable.RebindContext.undo(receipt)` (protocol) + impls: `AliasRebindContext.undo` (entity-free; the context looks up the current owner and repoints back to `receipt.previous_state`; always reversible) and `mode.ModeRebindContext.undo` (re-drives the inverse switch iff `receipt.reversible`; a one-way orbit entry refuses with `CriticalityBoundaryError`). The `assert_round_trip` harness's `invert` is now just `ctx.undo`.

## [0.7.20] - 2026-06-09

Ships with dazzlecmd v0.8.24 -- state system slice 0, the foundation the Groupable verbs build on. Additive (`states` is imported nowhere on the dispatch hot path); byte-identical.

### Added

- `dazzlecmd_lib.states` (NEW, generic -- imports nothing from engine/mode/groupable): `StateAxis` / `EntityState` (frozen, OBSERVED not stored) / `Transition` / `TransitionRegistry`; the `Reversibility` taxonomy (REVERSIBLE / ONE_WAY / REFUSED_AT_BOUNDARY / GENERATIVE) with contract enforcement; `assert_round_trip(read, apply, invert)` (substrate-agnostic L2-semantic identity harness); `observe(...)` (the platform->model bridge -- an unmodelable real reading raises rather than being stored); `build_default_registry()` (KIND/MODE/VISIBILITY/ACTIVATION + ROUTING axes; retro-declares the live rebind transitions; reserves `CompositeTransition`).

## [0.7.19] - 2026-06-09

Ships with dazzlecmd v0.8.23.

### Changed

- `requires-python` raised to `>=3.9`. The DazzleEntity model imports `typing.Annotated` (a 3.9+ runtime feature for the discriminated union), so the lib has effectively required 3.9+ since the 0.8.x rearchitecture; Python 3.8 is EOL and was dropped rather than shimmed.

## [0.7.18] - 2026-06-09

Ships with dazzlecmd v0.8.22 -- CI hotfix.

### Fixed

- Declare `pydantic>=2.0` as a runtime dependency. The DazzleEntity model imports Pydantic v2 unconditionally (a hard runtime dep since the 0.8.x rearchitecture), but the lib declared no core dependencies -- so a clean `pip install` (CI) died with `ModuleNotFoundError: No module named 'pydantic'` on `dz --version`. (`colorama` / `distro` stay optional -- both imported best-effort.)

## [0.7.17] - 2026-06-09

Ships with dazzlecmd v0.8.21 -- behavioral phase (#84) `rebind` Phase 2 (mode-switch) + a latent-bug fix it surfaced.

### Added

- `mode.ModeRebindContext` -- the dev↔publish `RebindContext`. Invariant = the remote URL; reverses within the `SUBMODULE↔SYMLINK` orbit; criticality = invariant-derivability (no remote URL → `CriticalityBoundaryError`); entering the orbit is one-way (`reversible=False`). Delegates to `_switch_to_dev`/`_switch_to_publish`; non-zero exit → `groupable.RebindError` (new).

### Fixed

- `mode._resolve_remote_url` couldn't read `source.url` / `lifecycle.graduated_to` from a `DazzleEntity` (`_dotted_lookup`'s `isinstance(dict)` guard returned `None`) -- a latent Phase-1 migration regression that broke `dz mode switch --publish` without `--url`. Now resolves against `to_manifest()`. Works for entity and dict callers.

### Refs

Ships with dazzlecmd v0.8.21. Refs dazzlecmd #84, #77, #73, #37.

## [0.7.16] - 2026-06-09

Ships with dazzlecmd v0.8.20 -- behavioral phase (#84) `rebind` PoC Phase 1 (alias). Additive; no breaking change.

### Added

- `groupable` (NEW module): `RebindReceipt`, `RebindInvariant` (C2 descriptor), `CriticalityBoundaryError`, `RebindContext` protocol, `AliasRebindContext`.
- `engine.FQCNIndex.repoint_alias(alias_fqcn, new_canonical_fqcn)` -- the alias-rebind primitive (single-hop/existence guards + `short_index` re-bookkeeping; `insert_alias` refuses different-target remaps by design).

### Changed

- `entity.Groupable.rebind` implemented (was `NotImplementedError`): `rebind(target, *, context)` delegates to a `RebindContext`, preserving C1. Other four verbs remain deferred; `Frame` reserved.

### Refs

Ships with dazzlecmd v0.8.20. Refs dazzlecmd #84, #77, #73.

## [0.7.15] - 2026-06-08

Ships with dazzlecmd v0.8.18 -- Phase 1 Stage 3 (ratchet enforcement). Byte-identical.

### Changed

- `registry.RunnerRegistry.resolve` -- `project.get("runtime", {})` -> `project.runtime` (the last typed-field shim straggler on the dispatch path). With this, no in-scope production code reaches an entity's typed fields via the dict shim; a test-time ratchet gate (`tests/test_ratchet_enforcement.py` in the dazzlecmd repo) enforces it going forward.

### Refs

Ships with dazzlecmd v0.8.18. Refs dazzlecmd #37, #73, #77.

## [0.7.14] - 2026-06-07

Ships with dazzlecmd v0.8.17 -- fixes two pre-existing bugs.

### Fixed

- `default_meta_commands.render_kit_status` filtered by the manifest `always_active` flag only, so it ignored `active_kits` / `disabled_kits`. `kit_status_handler` now passes `engine.active_kits` (the config-resolved active set) and `render_kit_status` is a pure renderer of the set it's given — matching `kit list`.
- `mode.cmd_switch` matched `p.name == tool_name` only, so a fully-qualified name (e.g. `core:find`) wasn't accepted. It now also matches an exact `p.fqcn` (exact match only — never the fuzzy resolver, since `mode switch` rewrites a submodule) and normalizes the argument to the resolved short name. Also fixes a leftover `p["name"]` dict-shim access.

### Refs

Ships with dazzlecmd v0.8.17. Refs dazzlecmd #37.

## [0.7.13] - 2026-06-07

Ships with dazzlecmd v0.8.16 -- Phase 1 Stage 2 cleanups. Byte-identical; no API change beyond a tightened internal contract (the functions below now require DazzleEntity inputs, which all loader/engine-produced values already are).

### Changed

- `engine._rewrite_virtual_kit` + `registry.resolve_runtime` — dropped the dead `else dict(...)` clone-guard branches; clone+write is now `x.model_copy()` + attribute writes (`.name`/`.tools`/`.name_rewrite`/`.runtime`/...).
- `mode.cache_manifest` — dropped the dict fallback; `clean = manifest.to_manifest()` (entity-only).
- `mode.cmd_status` — undiscovered-tool entries are built as `Tool` entities via `build_entity`; status reads use attribute access.

### Refs

Ships with dazzlecmd v0.8.16. Refs dazzlecmd #37, #73, #77.

## [0.7.12] - 2026-06-07

Ships with dazzlecmd v0.8.15 -- completes the `engine.py` sweep (the FQCN-index core). Byte-identical; no API change. All six production files are now entity-native.

### Changed

- `FQCNIndex.insert_canonical` + `_build_fqcn_index` migrated to attribute access (set-once `project.fqcn`, `(p.fqcn or "")` realpath-dedup reads, `project.fqcn is None` first-pass check, `alias_project.auto_realpath_alias`/`.canonical_fqcn` writes). Their direct-call test fixtures moved to `dazzlecmd_lib.testing.make_tool` entities first (fixtures-first).

### Refs

Ships with dazzlecmd v0.8.15. Refs dazzlecmd #37, #73, #77.

## [0.7.11] - 2026-06-07

Ships with dazzlecmd v0.8.14 -- `engine.py` attribute sweep (the last production file). Byte-identical; no API change.

### Changed

- `engine` -- discovery-pipeline entity reads/writes migrated to attribute access across `discover()`, `_discover_aggregator`, `_recurse_into_nested`, `_rewrite_virtual_kit`, `_apply_virtual_kits`, `_annotate_project_fqcn`, the reroot-hint scan, and dispatch. `project.fqcn = ...` goes through the set-once C1 property. Clone-guard `rewritten[...]` writes and extra keys (`tools_dir`/`manifest`/`_override_*`) stay dict access.
- `FQCNIndex.insert_canonical` + `_build_fqcn_index` deferred to the next commit (their direct-call tests use raw dict fixtures; fixtures-first).

### Refs

Ships with dazzlecmd v0.8.14. Refs dazzlecmd #37, #73, #77.

## [0.7.10] - 2026-06-07

Ships with dazzlecmd v0.8.13 -- `mode.py` attribute sweep + the `_find_undiscovered_tool` dict-or-entity unification. Byte-identical; no API change.

### Changed

- `mode._find_undiscovered_tool` returns a real `Tool` entity (via `build_entity`) from all paths, so `cmd_switch`'s project is always an entity.
- `mode` -- entity reads in the switch paths migrated to attribute access. `cache_manifest` guard kept; config/gitmodules dicts stay dict access.

### Refs

Ships with dazzlecmd v0.8.13. Refs dazzlecmd #37, #73, #77.

## [0.7.9] - 2026-06-07

Ships with dazzlecmd v0.8.11 -- `registry` attribute sweep (runtime resolution + runner factories). Byte-identical; dispatch verified; no API change.

### Changed

- `registry` -- entity field reads in `resolve_runtime` + runner factories migrated to attribute access. Nested-block manipulation, clone-site guards, the post-clone `["runtime"]=` write (entity-or-dict duality), and `_vars` (.get) stay as-is.

### Refs

Ships with dazzlecmd v0.8.11. Refs dazzlecmd #37, #73, #77.

## [0.7.8] - 2026-06-07

Ships with dazzlecmd v0.8.10 -- `loader` attribute sweep. Byte-identical; no API change.

### Changed

- `loader` -- entity-read sites (`get_active_kits`, `discover_projects`, `_scan_tool_dirs`) migrated to attribute access. Raw-construction dict access (pre-`build_entity`) stays dict access; extra keys stay `.get()`.

### Refs

Ships with dazzlecmd v0.8.10. Refs dazzlecmd #37, #73, #77.

## [0.7.7] - 2026-06-07

Ships with dazzlecmd v0.8.9 -- completes the `default_meta_commands` attribute sweep (`render_tree` + virtual-kit paths, deferred in 0.7.6). Byte-identical; no API change.

### Changed

- `default_meta_commands` -- `render_tree` (ASCII + JSON), the `build_list_entries` virtual-kit iteration, and the `render_list` empty-virtual-kit injection migrated to attribute access. `default_meta_commands.py` is now fully migrated off the dict shim for entity access.

### Refs

Ships with dazzlecmd v0.8.9. Refs dazzlecmd #37, #73, #77.

## [0.7.6] - 2026-06-07

Ships with dazzlecmd v0.8.8 -- Phase 1 Stage 6b (first prod file): the `default_meta_commands` attribute sweep. Byte-identical; no API change.

### Changed

- `default_meta_commands` -- dict-style entity access migrated to typed attribute access across the list/info/kit/setup render paths (~50 sites). Nested-block values + extra keys stay dict access; `.get(key, default)` on Optional fields became `entity.field or default`. `render_tree` deferred until its dict-fixture tests migrate.

### Refs

Ships with dazzlecmd v0.8.8. Refs dazzlecmd #37, #73, #77.

## [0.7.5] - 2026-06-07

Ships with dazzlecmd v0.8.7 -- Phase 1 Stage 6a: the entity test factory. Test-support addition; no runtime API change.

### Added

- `dazzlecmd_lib.testing` -- public test factory (`make_tool` / `make_kit` / `make_aggregator`) wrapping `build_entity` for concise typed-entity construction in tests. Normalizes legacy `_`-prefixed keys and applies the set-once `fqcn`. Permanent (not a transitional shim); usable by any consumer's test suite.

### Refs

Ships with dazzlecmd v0.8.7. Refs dazzlecmd #37, #73, #77.

## [0.7.4] - 2026-06-07

Ships with dazzlecmd v0.8.6 -- Phase 1 Stage 5: type the full manifest schema. Additive + byte-identical; the shim still works, attribute access now also works for every modeled field.

### Changed

- `DazzleEntity` now declares the known manifest fields as typed fields (`language`, `platform`, `runtime`, `pass_through`, `taxonomy`, `lifecycle`, `platforms` [list], `dependencies`, `setup`, `long_description`, `always_active`, `virtual`, `tools`, `name_rewrite`) with defaults matching their dominant `.get(key, default)` call sites. `extra="allow"` retained for novel keys (read via `model_extra`); `source` left in extra (polymorphic str-vs-dict across kit/tool); `_`-prefixed manifest keys stay in extra.

### Refs

Ships with dazzlecmd v0.8.6. Refs dazzlecmd #37, #73, #77.

## [0.7.3] - 2026-06-07

Ships with dazzlecmd v0.8.5 -- Phase 1 Stage 4: the test-time migration ratchet foundation. No production behavior change (ratchet off by default).

### Changed

- The shim deprecation ratchet (`_warn_on_shim`) now warns **only for typed-field/property access**, not for extra/nested-block dict access (which has no safe attribute form). `get()` no longer double-warns (routes through `_raw_get`). Ratchet stays off by default, so consumers and production are unaffected.

### Refs

Ships with dazzlecmd v0.8.5. Refs dazzlecmd #37, #73, #77.

## [0.7.2] - 2026-06-07

Ships with dazzlecmd v0.8.4 -- Phase 1 Stage 3: promote computed runtime values to typed fields. Public API unchanged; the migration is internal and a legacy-key alias map keeps dict access working, so consumers (dazzlecmd, amdead, wtf-windows) need no change.

### Changed

- `DazzleEntity` — 11 computed runtime values promoted from `_`-prefixed extra keys to typed fields: `short_name`, `kit_import_name`, `directory`, `manifest_path`, `cached`, `kit_source`, `kit_name`, `kit_active`, `auto_realpath_alias`, `canonical_fqcn`, `original_name`. `fqcn` stays a set-once property. `_LEGACY_KEY_MAP` routes legacy `["_dir"]`/`["_fqcn"]` access (read + write) to the promoted field/property; `_COMPUTED_FIELDS` drives `to_manifest()` stripping so computed values never serialize as manifest data.
- `loader` — writes promoted field names into the manifest dict before `build_entity` so validation populates the fields.
- `mode.cache_manifest` — uses `to_manifest()` for entities so computed fields aren't cached.

### Notes

- Internal behavior change: `"<promoted_key>" in entity` is now always true (the field exists) — check the value, not membership. `_fqcn` stays a property, so its membership semantics are unchanged.

### Refs

Ships with dazzlecmd v0.8.4. Refs dazzlecmd #37, #73, #77.

## [0.7.1] - 2026-06-07

Ships with dazzlecmd v0.8.2 -- Phase 1 Stage 1. The `DazzleEntity` backward-compat shim becomes a faithful read-Mapping.

### Fixed

- A `DazzleEntity` passed where a dict was expected no longer crashes on `.items()` / `.keys()` / `.values()`. The shim previously implemented only `__getitem__` / `__setitem__` / `get` / `__contains__`; code iterating an entity as a mapping (e.g. a downstream `cache_manifest`-style `{k: v for k, v in manifest.items()}`) raised `AttributeError`.

### Added

- `DazzleEntity.keys()` / `values()` / `items()` — a faithful read-Mapping view (declared fields + extra, including computed `_`-prefixed keys, consistent with `__contains__`). Each routes through the deprecation ratchet (`_warn_on_shim`). A no-warn `_raw_get` backs them so they warn once per call. `__iter__` / `__len__` are intentionally NOT overridden, preserving pydantic's `dict(model)` contract.

### Refs

Ships with dazzlecmd v0.8.2. Refs dazzlecmd #37, #73, #77 (the DazzleEntity Phase 1 migration arc).

## [0.7.0] - 2026-06-07

Ships with dazzlecmd v0.8.1 -- the DazzleEntity foundational redesign. The library gains a typed object model; the aggregator-facing public API is unchanged (the migration is internal, and a backward-compat shim keeps existing dict access working), so consumers (dazzlecmd, amdead, wtf-windows) need no code change to adopt 0.7.0.

### Added

- `dazzlecmd_lib.entity` -- the object model. `Groupable` (the universal grouping/ungrouping capability mixin: 5 verbs + the C1/C2/C3 canonical-identity contract); `DazzleEntity(Groupable, BaseModel)` (base for on-tree co-level occupants; `extra="allow"` + a backward-compat dict shim, set-once canonical FQCN, `to_manifest`); the `Tool`/`Kit`/`Aggregator` discriminated union (open for future `Property`/`Environment`) with `detect_type` / `build_entity` and `AmbiguousEntityTypeError`.
- `dazzlecmd_lib.core` -- the constitutional namespace, with `core.links` as its first inhabitant: the four public link primitives (`is_linked_project`, `get_link_target`, `create_link`, `remove_link`) relocated verbatim from `paths`. `paths` re-exports them with import identity preserved, so existing `from dazzlecmd_lib.paths import is_linked_project` keeps working.
- `AggregatorConfig.presentation` -- reserved `Optional[dict]` slot for future per-aggregator presentation / projection config. Parsed + validated-as-object when present; not yet consumed.

### Changed

- `aggregator_config` -- `AggregatorConfig` / `AggregatorSchema` / `AggregatorDiscovery` converted from frozen dataclasses to frozen Pydantic models. Field names, defaults, validation, and error messages unchanged; `config.schema.*` / `config.discovery.*` access is identical.
- `loader` -- `discover_kits` / `_load_manifest` / `_load_cached_manifest` construct typed `DazzleEntity` instances (via `build_entity`) instead of bare dicts. The loader is the sole entity author (one canonical instance per canonical FQCN).
- `engine` -- `FQCNIndex` carries entities; `_annotate_project_fqcn` calls `reserve_field_axis(...)`, the single point that rejects `.` in name / namespace segments, reserving `.` for the future field-access axis. Entity-clone sites use `model_copy()` instead of `dict()`.

### Refs

Ships with dazzlecmd v0.8.1. Refs dazzlecmd #37, #73, #77 (the co-level / DazzleEntity design arc).

## [0.6.15] - 2026-06-07

Ships with dazzlecmd v0.7.54. Cosmetic Windows-codepage fix; no API change.

### Changed

- `mode._print_no_toggle()` -- replaced a Unicode em dash with `--` in the embedded-tool "no mode toggle" stderr message (codepage safety on Windows cmd / PowerShell).

### Refs

Ships with dazzlecmd v0.7.54. Refs dazzlecmd #37.

## [0.6.14] - 2026-05-26

Ships with dazzlecmd v0.7.52. Removes the cwd-first footgun from `find_aggregator_root()` that let an entry point impersonate a sibling aggregator based on the invocation directory.

### Changed

- `find_aggregator_root(start_path=None)` no longer falls back to the library's own `__file__` when cwd misses. v0.6.13's two-stage default (cwd, then lib `__file__`) caused two bugs: (1) cwd-first made `dz` load a sibling aggregator's `aggregator.json` when run from inside its tree; (2) the lib-`__file__` fallback made every aggregator that called this bare resolve to dazzlecmd (the library is co-located with dazzlecmd in dev mode). Now `start_path=None` walks `os.getcwd()` only -- a deliberate "find from here" for tests/ad-hoc. **Production entry points must pass an explicit anchor** (their package's `__file__` directory); the docstring documents this contract and the impersonation hazard of calling it bare.

### Refs

Ships with dazzlecmd v0.7.52. Refs dazzlecmd #37 (Phase 3.5 EPIC). Fixes the impersonation regression surfaced by the wtf-windows T1-M2 migration.

## [0.6.13] - 2026-05-24

Ships with dazzlecmd v0.7.51 (Phase 3.5 T1-M1 + issue #74). Two additive helpers + two engine.py injection blocks. Together they form the runtime+static duo that makes downstream aggregator adoption a "write `aggregator.json` + 5-line main()" exercise instead of a "fork dazzlecmd's main() and edit kwargs" exercise.

### Added

- `find_aggregator_root(start_path=None, max_depth=12)` -- walks up looking for `aggregator.json`. The canonical project-root discovery helper for any dazzlecmd-lib-based aggregator. Two-stage fallback when `start_path` is None: first `os.getcwd()`, then `os.path.dirname(__file__)` of this module itself (covers the dev-mode case where the lib lives co-located with the project tree and the user invokes the CLI from outside that tree).
- `DZ_APP_NAME` and `DZ_COMMAND` env-var injection in `engine.AggregatorEngine._run_tool()` and `_run_escape_hatch()`. Reflects engine identity (not per-invocation context); always injected before tool dispatch; restored to prior values in `finally`. Subprocess tool scripts read these to render branding strings without each aggregator hand-rolling its own `AGGREGATOR_APP_NAME` bridge.

### Changed

- `engine.AggregatorEngine._run_tool()` and `_run_escape_hatch()` -- the `env_backup` dict now accumulates branding vars (always set) plus FQCN vars (context-gated). The restore block in `finally:` is no longer gated on `context is not None` since the dict is the source of truth and may have branding entries even without a context.

### Refs

Ships with dazzlecmd v0.7.51. Refs dazzlecmd #37 (Phase 3.5 EPIC). Closes dazzlecmd #74 (env-var injection for child-process branding).

## [0.6.12] - 2026-05-19

Ships with dazzlecmd v0.7.50 (Phase 3.5 Tier 1 commit 3 -- T1-E safety primitive). Adds a dirty-tree refuse-or-force gate at the destructive `shutil.rmtree(tool_dir)` call sites in `mode.py`, closing the CRITICAL hazard flagged by the senior-engineer audit of v0.7.48. The gate refuses by default; callers opt into the destructive behavior via the new `force` keyword parameter on `cmd_switch`.

### Added

- `_check_dirty_tree(tool_dir)` -- returns `git status --porcelain` output for `tool_dir` if it is its own git worktree root, else empty string. The worktree-root check (via `git rev-parse --show-toplevel` + realpath comparison) prevents the function from reporting an ancestor repo's dirty state when `tool_dir` happens to live inside one (e.g., a tool path under `$HOME` would otherwise pick up `~/.git`'s state).
- `_print_dirty_refusal(tool_name, tool_dir, dirty_output, command)` -- prints the standard refusal message. Truncates the displayed dirty list at 10 lines and substitutes the aggregator's `command` into the recovery hint.

### Changed

- `cmd_switch(tool_name, projects, project_root, dev_path=None, force_mode=None, dry_run=False, url=None, *, tools_dir, command, schema=None)` -> `cmd_switch(..., url=None, force=False, *, tools_dir, command, schema=None)`. New positional-with-default `force` parameter. Default value `False` preserves the safe behavior (refuse destructive switch on dirty tree); callers opt into the destructive behavior explicitly.
- `_switch_to_dev(project, project_root, gitmodules, explicit_path, dry_run, *, tools_dir, command)` -> `_switch_to_dev(..., dry_run, force, *, tools_dir, command)`. New required positional `force` parameter; gates the `shutil.rmtree(tool_dir)` call site.
- `_switch_to_publish(project, project_root, gitmodules, dry_run, url=None, *, tools_dir, command, schema=None)` -> `_switch_to_publish(..., dry_run, force, url=None, *, tools_dir, command, schema=None)`. New required positional `force` parameter; gates the `shutil.rmtree(tool_dir)` call site.

### Refs

Ships with dazzlecmd v0.7.50. Refs dazzlecmd #37 (Phase 3.5 EPIC).

## [0.6.11] - 2026-05-19

Ships with dazzlecmd v0.7.49 (Phase 3.5 Tier 1 commit 2.5). Senior-engineer audit cleanup of v0.6.10's parameterization. Two surgical fixes inside `mode.py`: thread `tools_dir` through `_print_no_toggle` so the STATE_LOCAL_ONLY hint substitutes the aggregator's tool-root directory name instead of printing a literal placeholder; restore `_resolve_remote_url`'s default probe order to match the v0.7.47 verbatim baseline byte-for-byte (drop the unintentional `lifecycle.remote` probe drift).

### Changed

- `_print_no_toggle(tool_name, state, *, command)` -> `_print_no_toggle(tool_name, state, *, command, tools_dir)`. Required `tools_dir` keyword-only parameter. The STATE_LOCAL_ONLY error hint substitutes `tools_dir` into the suggested `git submodule add` command line (was a literal `<tools-dir>` placeholder). The single in-library call site in `cmd_switch` already had `tools_dir` in scope.
- `_resolve_remote_url(project, explicit_url=None, *, schema=None)` default probe list. When `schema=None`, the function now probes only `("source.url",)` followed by the always-tried `lifecycle.graduated_to` fallback -- matches the v0.7.47 baseline. The previous `("source.url", "lifecycle.remote")` default added an undocumented probe of a new key that didn't exist in the baseline; aggregators that legitimately want a custom probe order should declare it in their `AggregatorSchema.remote_url_paths`.

### Tests

`tests/test_mode_parameterization.py::test_fallback_chain` updated to assert the schema-supplied path list ordering rather than the now-removed default `lifecycle.remote` probe. 1203 passed, 14 skipped (was 1204 in v0.6.10; -1 deleted shim test in the dazzlecmd test suite).

### Refs

Ships with dazzlecmd v0.7.49. Refs dazzlecmd #37 (Phase 3.5 EPIC).

## [0.6.10] - 2026-05-18

Ships with dazzlecmd v0.7.48 (Phase 3.5 Tier 1 commit 2). Parameterizes the verbatim-moved `mode` module so every function takes the aggregator's `tools_dir` / `command` / manifest `schema` as required keyword-only parameters instead of baking dazzlecmd-specific values into the implementation. Resolves the senior-engineer audit's BLOCKERs F2/F3/F4/F5/F7/F8 + F1 (the latter via the `add_from_local` import-side fix in dazzlecmd's importer.py). 25 new tests in `tests/test_mode_parameterization.py` prove the library works for any tools_dir layout (parametric over `projects/`, `tools/`, and `src/tools/`) and any manifest schema.

### Changed

- `parse_gitmodules(project_root)` -> `parse_gitmodules(project_root, *, tools_dir)`. The hardcoded `"projects/"` prefix check becomes `tools_dir.rstrip("/") + "/"`; the 3-part path assumption becomes a 2-part check on the suffix after the prefix.
- `_tool_dir_to_submodule_path(tool_dir)` -> `_tool_dir_to_submodule_path(tool_dir, project_root, *, tools_dir)`. The substring search for `"projects/"` becomes `os.path.relpath(tool_dir, project_root)` followed by a prefix check on `tools_dir`. Prevents the F8 regression where a parent path containing `"projects"` (e.g., `C:\code\my-projects\dz`) would substring-match incorrectly.
- `detect_tool_state(tool_dir, gitmodules)` -> `detect_tool_state(tool_dir, gitmodules, project_root, *, tools_dir)`. Threads project_root + tools_dir to `_tool_dir_to_submodule_path`.
- `resolve_dev_path(qualified_name, project_root, explicit_path=None)` -> `resolve_dev_path(qualified_name, project_root, explicit_path=None, *, tools_dir)`.
- `cmd_status(projects, project_root, tool_filter=None, kit_filter=None)` -> `cmd_status(projects, project_root, tool_filter=None, kit_filter=None, *, tools_dir, command)`. The undiscovered-tool scan uses `os.path.join(project_root, tools_dir)` instead of the hardcoded `"projects"`; user-facing error strings substitute `command` instead of hardcoded `"dz"`.
- `cmd_switch(tool_name, projects, project_root, ...)` -> `cmd_switch(tool_name, projects, project_root, ..., *, tools_dir, command, schema=None)`. Threads tools_dir + command + schema to `_find_undiscovered_tool`, `parse_gitmodules`, `detect_tool_state`, `_print_no_toggle`, `_switch_to_dev`, `_switch_to_publish`.
- `_find_undiscovered_tool(tool_name, project_root)` -> `_find_undiscovered_tool(tool_name, project_root, *, tools_dir)`.
- `_print_no_toggle(tool_name, state)` -> `_print_no_toggle(tool_name, state, *, command)`. Substitutes the aggregator's CLI name into the "register a submodule first" hint.
- `_switch_to_dev(project, project_root, gitmodules, explicit_path, dry_run)` -> `_switch_to_dev(project, project_root, gitmodules, explicit_path, dry_run, *, tools_dir, command)`.
- `_switch_to_publish(project, project_root, gitmodules, dry_run, url=None)` -> `_switch_to_publish(project, project_root, gitmodules, dry_run, url=None, *, tools_dir, command, schema=None)`. Default-submodule-path construction uses `tools_dir` instead of hardcoded `"projects"`.
- `_resolve_remote_url(project, explicit_url=None)` -> `_resolve_remote_url(project, explicit_url=None, *, schema=None)`. The new `schema` parameter is an `AggregatorSchema` (or dict-like) with ordered `remote_url_paths`; the function probes each path in order via dotted-key lookup. When `schema=None`, defaults to `("source.url", "lifecycle.remote")` matching dazzlecmd's historical behavior. `lifecycle.graduated_to` is always tried as a final fallback because it represents tool-graduation semantics, not aggregator-specific manifest layout.

### Added

- `_dotted_lookup(obj, dotted_path)` -- internal helper for walking dotted paths into a nested dict (e.g., `"source.url"`). Returns the value or `None`. Used by `_resolve_remote_url` to implement schema-driven remote URL resolution.

### Refs

Ships with dazzlecmd v0.7.48. Refs dazzlecmd #37 (Phase 3.5 EPIC).

## [0.6.9] - 2026-05-18

Ships with dazzlecmd v0.7.47 (Phase 3.5 Tier 1 commit 1 of N). Aggregator-decoupling scaffolding: `aggregator.json` declarative configuration, the `reserved` module (namespace contract + user-vs-dev meta-command sets), `AggregatorEngine.from_project()` canonical constructor, and a verbatim-moved `dazzlecmd_lib.mode` module that any aggregator can consume. Link helpers (`create_link`/`remove_link`) join `is_linked_project` and `get_link_target` in `dazzlecmd_lib.paths`. Parameterization of the moved mode code for BLOCKERs F1-F8 lands in v0.6.10 (Tier 1 commit 2); the verbatim move and the parameterization are separate passes per the X-28 copy-don't-rewrite discipline.

### Added

- `aggregator_config` module -- declarative aggregator schema. `AggregatorConfig` dataclass (frozen) + nested `AggregatorSchema` / `AggregatorDiscovery` blocks + `load_aggregator_config(project_root)` + `AggregatorConfigError`. 11 top-level fields cover identity (name, command, description), layout (tools_dir, kits_dir, manifest_name), command policy (enabled_meta_commands, extra_reserved_commands), manifest schema decoupling, and discovery patterns. `${tools_dir}` interpolation in `discovery.tool_patterns` lets pattern values stay declarative without duplicating the literal directory name. Required at every aggregator project root for `AggregatorEngine.from_project()`.
- `reserved` module -- the namespace contract. `DEFAULT_RESERVED_COMMANDS` (9 names) is the cross-aggregator name-block list; `DEFAULT_META_COMMANDS_USER` (6 names) is the minimal user-facing registration set; `DEFAULT_META_COMMANDS_DEV_EXTRAS` (add/mode/new) is the opt-in dev-mode addition. The distinction between reserved (blocked from tool naming) and registered (exposed as CLI subcommand) is documented in the module docstring -- reserving a name does not register it.
- `AggregatorEngine.from_project(project_root, **overrides)` classmethod -- canonical engine constructor reading `aggregator.json`. Maps schema fields onto `__init__` kwargs. Caller-supplied `overrides` win (intended for tests + ad-hoc construction).
- `mode` module -- verbatim copy of dazzlecmd's `src/dazzlecmd/mode.py` (730 LOC) with the single import line swapped from `dazzlecmd.importer` to `dazzlecmd_lib.paths`. No behavior changes in this commit; Tier 1 commit 2 parameterizes the hardcoded `"projects/"` / `"dz"` / `.dazzlecmd.json`-schema usages to support wtf-windows / amdead / future aggregators.
- `paths` link helpers -- `create_link()` (tries symlink first, falls back to junction on Windows), `_create_link_windows()`, `_create_link_unix()`, `remove_link()`. Moved verbatim from `dazzlecmd.importer` so library code can create/remove links without depending on the dazzlecmd package layout.

### Refs

- Ships with dazzlecmd v0.7.47. Refs dazzlecmd #37 (Phase 3.5 EPIC).

## [0.6.8] - 2026-05-17

Ships with dazzlecmd v0.7.46 (Tier 2C -- setup API formalization). Four additions to the library's setup/runtime/platform surface: `setup.script` as a file-pointer alternative to inline `setup.command`; `runtime.venv` shorthand that synthesizes a python interpreter from a venv directory + platform conventions; a new `SetupRequiredError` exception type that translates missing-interpreter dispatch failures into actionable `dz setup <fqcn>` hints; and a new `PlatformInfo.id_like` field that exposes the Linux ID_LIKE chain so tool setup scripts can write distro-family decisions without enumeration. Bundled templates updated so newly-scaffolded tools ship with working setup blocks out of the box, the Python `--full` overlay adds an installer-detection setup script with `--dry-run` support, and the library's first real-world consumer (`dz find`'s `dz_setup.py`) demonstrates the full API on every supported platform.

### Added

- `platform_detect.PlatformInfo.id_like` -- new tuple field exposing the Linux `/etc/os-release` `ID_LIKE` chain (e.g. `("ubuntu", "debian")` for Ubuntu, `("centos", "rhel", "fedora")` for CentOS Stream). Always includes the subtype itself first so `"debian" in pi.id_like` works whether the host IS debian or just debian-derived (Ubuntu/Mint/Kali/Pop/Raspbian/etc.). Empty tuple on non-Linux or when `ID_LIKE` isn't declared. Detection via the optional `distro` package (uses `distro.like()`) OR the stdlib `/etc/os-release` parser fallback.
- `setup_resolve.InvalidSetupBlockError` -- raised when a setup block declares both `command` and `script` at the same level (top-level or within a single platform branch). XOR validation runs both at the top of the resolved block and for each per-platform branch after normalization.
- `setup_resolve.SETUP_SCRIPT_INTERPRETERS` -- public dict mapping `.py` / `.sh` / `.cmd` / `.bat` / `.ps1` extensions to their argv prefixes (e.g. `[".ps1"] = ["powershell", "-File"]`). Engines that consume `setup.script` use this for dispatch.
- `setup_resolve.infer_setup_script_interpreter(path)` -- helper that returns the argv prefix list for a given script path (case-insensitive on the extension) or `None` for unrecognized extensions.
- `registry.SetupRequiredError` -- raised by `_make_python_interpreter_runner` when the resolved interpreter is a separator-bearing path that doesn't exist, or when `subprocess.run` raises `FileNotFoundError` on a bare-name interpreter. Carries the tool's `fqcn` and a `has_setup` flag so consumers can pick between "Run: dz setup <fqcn>" and "Ask the tool's creator" hints.
- `registry._setup_required_message(project, missing_what)` -- shared message builder used by both pre-flight existence checks and post-subprocess `FileNotFoundError` catches.
- `runtime.venv` shorthand in `make_python_runner`. When `runtime.venv` is declared and `runtime.interpreter` is not, the runner synthesizes the interpreter as `<venv>/Scripts/python.exe` on Windows or `<venv>/bin/python` on POSIX. Explicit `runtime.interpreter` wins on collision. Path-resolution shorthand only -- the runner does not create the venv.
- Setup blocks in bundled `templates/rust/`, `templates/node/`, `templates/c_cpp/`, and `templates/docker/` `.dazzlecmd.json.tmpl` (`cargo build`, `npm install`, `make`, `docker build -t {name}:latest .`).
- Bundled `templates/python/__full__/.dazzlecmd.json.tmpl` (override of base manifest using `runtime.venv` + `setup.script`), `templates/python/__full__/dz_setup.py.tmpl` (installer-detection script targeting uv, poetry, pdm, pipenv, conda, pip+pyproject, pip+requirements, or empty-venv fallback; now ships with a `--dry-run` flag per the v0.7.46 convention), and `templates/python/__full__/requirements.txt.tmpl` (starter).

### Changed

- `platform_detect._detect_linux_subtype` -- now returns a 4-tuple `(subtype, version, id_like, raw)` instead of a 3-tuple to expose ID_LIKE parsing. Internal helper; external consumers should use `get_platform_info()`.
- `setup_resolve.resolve_setup_block` -- XOR validation now runs both at the top-level block and (post-normalization) inside each per-platform branch. The docstring documents `setup.script` as a sibling of `setup.command` and explains the file-pointer dispatch model.
- `registry._make_python_interpreter_runner` -- adds pre-flight existence check for separator-bearing interpreter paths (skipped for env-var-prefixed paths like `%USERPROFILE%\...` because the shell expands them at dispatch). `FileNotFoundError` from subprocess in both module-mode and script-mode paths is now translated to `SetupRequiredError`.
- `templates/rust/.dazzlecmd.json.tmpl` and `templates/c_cpp/.dazzlecmd.json.tmpl` -- migrated from `runtime.binary_path` (which the binary runner never consumed) to `runtime.script_path` (the canonical field) plus a `runtime.dev_command` (`cargo run --` / `make run`) for the "binary not built yet" case. The old `build_hint` advisory text was removed; the same information now lives in `setup.note`.

### Refs

- Ships with dazzlecmd v0.7.46. Refs dazzlecmd #33, #35.

## [0.6.7] - 2026-05-16

Ships with dazzlecmd v0.7.45. Adds three more language templates to the bundled scaffolding set: `bash` (POSIX shell scripts), `cmd` (Windows batch files), and `binary` (pre-built executable registration). Pure template addition; no library API change. The seven-language set bundled in v0.6.6 (python, rust, node, powershell, c_cpp, docker, generic) is now ten.

### Added

- `templates/bash/.dazzlecmd.json.tmpl` + `templates/bash/{name}.sh.tmpl` -- bash scaffold with `#!/usr/bin/env bash`, `set -euo pipefail`, `$*` passthrough; `runtime.shell: "bash"`, `platforms: ["linux", "macos"]`.
- `templates/cmd/.dazzlecmd.json.tmpl` + `templates/cmd/{name}.cmd.tmpl` -- cmd scaffold with `@echo off`, `setlocal`/`endlocal`, `%*` passthrough, `exit /b 0`; `runtime.shell: "cmd"`, `platforms: ["windows"]`.
- `templates/binary/.dazzlecmd.json.tmpl` + `templates/binary/README.md.tmpl` -- binary scaffold for pre-built executables. Manifest has `runtime.type: "binary"`, `binary_path: "{name}"` (drop-in default), cross-platform metadata. README explains drop-in vs PATH-lookup vs absolute-path patterns and clarifies when to pick `binary` over `generic`.

### Refs

Ships with dazzlecmd v0.7.45.
Refs dazzlecmd #35.

## [0.6.5] - 2026-05-16

Ships with dazzlecmd v0.7.43 (closes dazzlecmd #67). Engine + cli_helpers updates so shadowed tools win short-name dispatch: `_dispatch_registry_path` attempts tool lookup before the meta-command path, and the build-time conflict warning is reworded to reflect the new precedence. See dazzlecmd CHANGELOG `[0.7.43]` for full details. CHANGELOG entry retroactively added in 0.6.6 commit.

### Changed

- `engine._dispatch_registry_path` -- tool lookup precedes meta-command lookup. Non-shadowed reserved names route to the meta-command path as before (resolve_command returns None for names without a registered tool).
- `cli_helpers.build_tool_subparsers` -- shadowed-tool warning reworded ("tool wins short-name dispatch" instead of "skipping").

### Refs

- Closes dazzlecmd #67. Ships with dazzlecmd v0.7.43.

## [0.6.6] - 2026-05-16

Ships with dazzlecmd v0.7.44 (Tier 2A.2). Bundles per-language scaffolding templates under `dazzlecmd_lib/templates/`: seven directories (`python`, `rust`, `node`, `powershell`, `c_cpp`, `docker`, `generic`) with manifest + entry-point source templates for each. Python additionally ships a `__full__/` overlay (README + pytest stub) for `dz new tool --full --language python`. No library API change; the lib continues to expose its existing `AggregatorEngine`, `FQCNIndex`, `default_meta_commands`, etc. The new content is the templates themselves.

### Added

- **Seven per-language template directories** under `src/dazzlecmd_lib/templates/`:
  - `python/` -- `.dazzlecmd.json.tmpl`, `{name_underscore}.py.tmpl`, and `__full__/README.md.tmpl` + `__full__/tests/test_{name_underscore}.py.tmpl`
  - `rust/` -- `.dazzlecmd.json.tmpl`, `Cargo.toml.tmpl`, `src/main.rs.tmpl`
  - `node/` -- `.dazzlecmd.json.tmpl`, `package.json.tmpl`, `index.js.tmpl`
  - `powershell/` -- `.dazzlecmd.json.tmpl`, `{name}.ps1.tmpl`
  - `c_cpp/` -- `.dazzlecmd.json.tmpl`, `Makefile.tmpl`, `main.c.tmpl`
  - `docker/` -- `.dazzlecmd.json.tmpl`, `Dockerfile.tmpl`
  - `generic/` -- `.dazzlecmd.json.tmpl`, `README.md.tmpl` (for tools that already exist as a binary or script)
- **Recursive package-data globs** in `pyproject.toml` so subdirectory template files ship in the wheel.

### Changed

- Templates dir layout migrated from flat (`dazzlecmd.json.tmpl` + `python_tool.py.tmpl` at the root) to per-language subdirs. Consumers calling into the new `dz new tool --language X` flow get scaffolds appropriate to X; the consumer-facing API surface (the engine, default_meta_commands, render functions) is unchanged.

### Tests

Coverage in dazzlecmd's `tests/test_cmd_new_tool_languages.py` (20 new tests). Lib-package-internal test surface remains the responsibility of the consumer (see X-1 / X-8 in the closeout plan for the dedicated lib test suite).

### Refs

Ships with dazzlecmd v0.7.44.
Companion to Tier 2A.2 work; refs #35 (`dz new` redesign).

## [0.6.4] - 2026-05-14

Ships with dazzlecmd v0.7.41 (closes dazzlecmd #65). Adds realpath-based auto-aliasing at discovery time so the same on-disk script reached via two FQCNs (junction loop, symlink, cross-embedded aggregators with shared physical files) collapses to one canonical + one auto-realpath alias. Display surfaces inherit the `[+]` marker semantics for free; dispatch via any FQCN still works.

### Added

- **`AggregatorEngine._realpath_index`** -- per-engine `{realpath: canonical_fqcn}` map populated during `_build_fqcn_index`.
- **`FQCNIndex._alias_sources`** -- side-table `{alias_fqcn: source}` where `source` is `"auto-realpath"` for realpath dedup or the virtual-kit manifest path for declared aliases. Consumed by `render_info` for accurate provenance banners.
- **`render_info` auto-realpath provenance banner** -- distinct DIM banner shown when the user dispatches via an auto-realpath alias FQCN, distinguishing it from virtual-kit alias resolutions.

### Changed

- **`_build_fqcn_index`** -- groups projects by `realpath(_dir)`; per group, shortest FQCN wins canonical (segment count then alphabetical); rest register as auto-realpath aliases. Marks demoted projects with `_auto_realpath_alias=True` and `_canonical_fqcn=<winner>`.
- **`engine.projects` filter** -- auto-realpath aliases excluded from the active dispatch list after `_build_fqcn_index`. Custom list handlers (consumer-side `_wtf_list_handler` etc.) see one project per physical script automatically without each handler needing dedup logic.
- **`_apply_virtual_kits`** -- when the virtual-kit's declared target was demoted to an auto-realpath alias, the new alias points directly at the actual canonical instead of raising KeyError. Single-hop alias invariant preserved.
- **`build_list_entries`** -- omits projects marked `_auto_realpath_alias` from canonical iteration; omits auto-realpath alias entries from alias iteration (they would otherwise render under bogus "(virtual kit '<path>')" section headers). The `[+]` marker on the canonical signals their existence.
- **`render_list` footer** -- `[+]` marker explanation updated to acknowledge both virtual-kit overlays and auto-realpath dedup.

### Fixed

- **Duplicate rows in `dz list`-class commands** when the same physical script is reachable via two FQCNs.
- **"missing canonical" warnings from virtual-kit application** when the virtual kit targets an FQCN that was demoted to an auto-realpath alias.

### Tests

Coverage in dazzlecmd's `tests/test_engine_recursive.py::TestRealpathDedup` (9 new tests). All 1068 dazzlecmd tests pass; lib-package-internal test surface remains the responsibility of the consumer (see X-1 / X-8 in the closeout plan for the dedicated lib test suite).

### Refs

Closes dazzlecmd #65.
Companion to dazzlecmd v0.7.41.

## [0.6.3] - 2026-05-13

Ships with dazzlecmd v0.7.40 (Tier 2A.1 -- closes dazzlecmd #61). Adds the rendering-side of the `long_description` mini-manpage feature -- the schema field landed in dazzlecmd v0.7.40 (scaffolding side); this surface is the rendering complement so the feature is end-to-end usable in one release.

### Added

- **`render_info` renders `long_description`** -- when the manifest's optional `long_description` field is non-empty, render a `Details:` section below the standard field rows. BOLD section header (when color enabled); body indented two spaces and wrapped to terminal width using the existing `_wrap_description` helper. Multi-line `long_description` content preserves paragraph breaks (blank lines in input render as blank lines in output).

### Tests

- +6 new in `tests/test_default_meta_commands.py::TestRenderInfoLongDescription` covering: present-renders-with-header, absent-no-block, missing-field-backward-compat, whitespace-only-no-block, wraps-to-terminal-width, multi-line-preserved.
- 1053 passed, 13 skipped (up from 1047 in dazzlecmd v0.7.39 / lib v0.6.2).

### Notes

This commit closes the rendering gap that the v0.7.40 scaffolding side would have left open. Per the cross-phase-dependencies-park-partials feedback, we ship the smallest self-sufficient slice: scaffold the field + render the field in the same release.

## [0.6.2] - 2026-05-12

Ships with dazzlecmd v0.7.39 (bug-fix patch -- closes dazzlecmd #64). Fixes a regression in `render_kit_list` that v0.6.1's honest `kit["tools"]` populate exposed, plus four hardcoded `'dz'` strings in user-facing hint and warning text that gave non-dazzlecmd consumers bad advice.

### Fixed

- **`render_kit_list` FQCN matching** (`default_meta_commands.py:1178-1207`) -- the kit-tool-to-project lookup used `ref.split(":", 1)` which only handles 2-segment refs. For multi-segment FQCNs (e.g. `dz:core:find`, `wtf:core:locked`) produced by the v0.6.1 post-recursion populate, the splitter yielded the wrong `name_part` and every tool rendered as `(not found)`. Now matches by `_fqcn` first; falls back to legacy `ns:name` parsing for backward compat. Display column shows the project's leaf name, not the full FQCN.

- **Hardcoded `'dz'` in `FQCNIndex` precedence-note** (`engine.py:412/414`) -- non-dazzlecmd consumers now see `"Use 'wtf core:locked' to be explicit"` instead of `"Use 'dz core:locked' to be explicit"`.

- **Hardcoded `'dz'` in deeply-nested-tool hint** (`engine.py:1244-1248`) -- now `"{cmd} kit silence ..."`.

- **Hardcoded `'dz'` in stale-favorite warning** (`engine.py:742-749`) -- now `"{cmd} kit favorite list"` / `"{cmd} kit favorite --remove ..."`.

- **Hardcoded `'dz'` in short-name-collision hint in `render_list`** (`default_meta_commands.py:445-447`) -- uses `getattr(engine, "command", None) or "dz"`.

### Changed

- **`FQCNIndex.__init__` signature** -- adds `command="dz"` kwarg. Backward-compatible default; engine passes `self.command` so consumer-specific messages render correctly. Legacy callers that instantiate `FQCNIndex()` directly without an engine context continue to work.

### Known deferred

- **DockerRunner image-not-found hint** (`registry.py:1200`) still emits `Try: dz setup <fqcn>`. The runner factory doesn't have `engine.command` plumbed in; fixing requires either threading the engine through or stashing command on the project at discovery. Low priority (only fires when Docker pre-flight fails).

### Tests

- +4 new (1025 total in main repo, up from 1021): 3 in `TestRenderKitList` covering FQCN-match path, leaf-name display, and legacy `ns:name` fallback; 1 in `TestRerootHint::test_hint_uses_engine_command` regression guard.

## [0.6.1] - 2026-05-12

Ships with dazzlecmd v0.7.38 (bug-fix patch -- closes dazzlecmd #63). Fixes a structural bug in `discover_kits` / `_load_in_repo_kit_manifest` that made the "aggregator-as-kit" embedding path produce wrong identity fields and a misconstructed `tools_dir`. The forward direction (dazzlecmd embeds wtf-windows) happened to work because the inner kits' declared structural fields aligned by coincidence; the inverse direction (wtf-windows embeds dazzlecmd) broke because dazzlecmd's per-kit pointers are minimal. Empirically surfaced during a recursion-proof experiment.

### Fixed

- **`_load_in_repo_kit_manifest` Pattern 2 (aggregator-as-kit)** -- `loader.py:88`. The old code picked the first inner kit file (alphabetically) and merged ALL its fields into the outer pointer, including identity fields like `name`, `tools`, `description`, `version`. The new code:
  - Detects single-kit-using-kits-subdir-convention case (exactly one inner kit, named after the outer pointer) and merges fully (legacy compatibility).
  - Detects aggregator-as-kit case (multiple inner kits OR no name-matching kit) and extracts ONLY structural hints (`tools_dir`, `manifest`) from the first non-virtual inner kit that declares them. Never identity fields.
  - Keeps `tools_dir` RELATIVE, so the engine's `_recurse_into_nested` joins it with `nested_root` correctly.
  - Returns `None` if no inner kits declare hints -- engine falls back to defaults (`tools_dir="projects"`, `manifest=".dazzlecmd.json"`).

- **`discover_kits` always sets `kit["name"]` from the registry pointer** -- `loader.py:73-83`. Identity now always comes from the registry-derived `kit_name`. Previously the kit dict's `name` field could come from an inner kit's manifest or the registry pointer depending on which Pattern-2 branch was taken. The merge accidentally hid the intended semantic.

- **`_discover_aggregator` populates aggregator-as-kit's `tools` list post-recursion** -- `engine.py:864-872`. After the nested aggregator's projects are discovered, the parent kit's `tools` field is populated with the FQCNs of contributed projects. Makes `dz kit list` show the correct tool count for embedded aggregators. Pre-v0.6.1 the count came from the buggy merge.

### Recursion proof

The "any aggregator can attach to any other" architectural claim is now **empirically validated in both directions**:

- Forward (dazzlecmd embeds wtf-windows): unchanged from v0.6.0 (no regression).
- Inverse (wtf-windows embeds dazzlecmd): `wtf list` shows all 19 dazzlecmd tools + 2 wtf own. `wtf kit list` shows `dz 22 tool(s) (always active)`. Three-tier recursion `dz:wtf:core:locked` works (wtf embeds dazzlecmd embeds wtf, with the deeply-nested-tool hint firing).

### Tests

- +5 new tests in `tests/test_library.py::TestAggregatorAsKitDiscovery` covering: pointer-name preservation in aggregator case, structural-hint extraction from inner kits, no-hints fallback to engine defaults, Pattern 1 single-kit unchanged regression guard, end-to-end engine recursion populating `kit.tools` with discovered FQCNs. Full suite 1021 passed, 13 skipped.

## [0.6.0] - 2026-05-12

Ships with dazzlecmd v0.7.37 (Tier 1 commit 9, final -- closes #49). New top-level module `dazzlecmd_lib.colors` lands a slim ANSI color taxonomy that all the default meta-command renderers consume. Consumers (dazzlecmd, amdead, wtf-windows, sysdiagnose, future personal aggregators) inherit color output on every render surface automatically -- no per-consumer wiring required.

Slim by design: 8-color ANSI palette (RESET / BOLD / DIM / RED / GREEN / YELLOW / CYAN / BRIGHT_RED), broadly supported across PuTTY, cmd.exe, PowerShell, Windows Terminal, conhost.exe with VT processing, bash, zsh, WSL. No 256-color or truecolor (RGB) codes because those break older terminals. colorama is an optional Windows-only extra; modern Windows 1511+ handles ANSI natively via `ENABLE_VIRTUAL_TERMINAL_PROCESSING` so colorama isn't required for most users. Disable color via `NO_COLOR=1` (community standard) or `DZ_COLOR=never` (project-specific). Force color through a pipe via `DZ_COLOR=always` or `FORCE_COLOR=1`.

### Added

- **`dazzlecmd_lib.colors`** -- new module. Public API: `RESET`, `BOLD`, `DIM`, `RED`, `GREEN`, `YELLOW`, `CYAN`, `BRIGHT_RED` (ANSI escape strings), `should_use_color(stream=None) -> bool` (env-aware TTY probe; precedence `NO_COLOR > DZ_COLOR=always|FORCE_COLOR > DZ_COLOR=never > stream.isatty()`), `colorize(text, *codes) -> str` (wrap text in ANSI codes terminated with RESET), `colorize_for(stream, text, *codes) -> str` (convenience wrapper combining `should_use_color(stream)` + `colorize` for explicit-stream/explicit-codes call sites), `warn(text, stream=None) -> str` (YELLOW; defaults stream to `sys.stderr`), `error(text, stream=None) -> str` (BRIGHT_RED; defaults stream to `sys.stderr`). The semantic `warn` / `error` wrappers are the recommended pattern for stderr advisories and errors; `colorize_for` and `colorize` remain available for non-standard styling. On Windows the module lazily initializes colorama; forced-color paths (`DZ_COLOR=always` / `FORCE_COLOR`) call `colorama.init(strip=False)` so ANSI bytes survive into redirected pipes (colorama's default strips them).

- **`[color]` optional extra** -- `colorama>=0.4.0` declared as a Windows-only optional dependency. Install via `pip install dazzlecmd-lib[color]` for legacy cmd.exe (codepage 437/1252) terminals. Most modern Windows installations don't need it because Win10 1511+ supports ANSI natively.

### Changed

- **`render_list`** -- section headers BOLD; virtual-kit annotation `(virtual: <vk_name>)` DIM; shadow `[*]` marker BOLD+RED; dual-presence `[+]` marker CYAN; flat-fallback header row BOLD. Column-width math handles ANSI codes correctly via a plain/styled label split.

- **`render_info`** -- alias provenance line (both qualified and standard variants) DIM; "Shadow status:" banner BOLD+YELLOW. Tool field labels stay plain (BOLD on every label would be noisy).

- **`render_tree`** -- root header BOLD; kit names BOLD; markers `[always_active]` / `[aggregator]` / `[disabled]` / `[virtual]` DIM; shadow `[shadowed]` marker BOLD+RED (consistency with `render_list`); virtual-kit alias arrows (`->`) DIM.

- **`render_kit_list`** -- kit names BOLD; `(always active)` annotation DIM; `cross-platform` platform value DIM (OS-specific values like `windows` / `linux` stay plain to stand out); `(not found)` marker DIM.

- **`render_kit_status`** -- kit names BOLD.

- **stderr warning paths in `default_meta_commands.py` and `cli_helpers.py`** -- user-facing meta-command stderr writes now use `colorize_for(sys.stderr, ...)` with YELLOW for advisories (tool-not-found, no-setup, conflicts-with-reserved) or BRIGHT_RED for errors (tree-requires-engine, kit-not-found, override-file-parse-failure, override-file-read-failure, generic setup-resolve failure). engine/loader/registry subprocess-orchestration stderr paths are intentionally untouched in this commit; sweep deferred to a follow-up so the higher-risk plumbing paths get their own attention.

### Notes

- `colors.py` is documented with detection-priority commentary in the module docstring, plus per-function docstrings showing the recommended usage patterns. The `_init_windows_ansi(force=False)` helper is module-private but documented for maintainers; `force=True` is the escape hatch for forced-color piped output on Windows.

- Test fixtures (`reset_ansi_init`, `clear_color_env`, `_TTYStream`, `_NonTTYStream`) in `tests/test_colors.py` are the recommended pattern for any future test that exercises color-detection paths.

## [0.5.0] - 2026-05-07

Ships with dazzlecmd v0.7.34 (Tier 1 commit 6 -- the X-22-narrow CLI collapse). The library reaches full byte-equivalence parity with dazzlecmd's pre-collapse `_cmd_list` / `_cmd_info` / `_cmd_tree` so dazzlecmd can collapse those commands to thin wrappers without losing any user-visible surface.

### Added

- **`tree_parser_factory --show-disabled`** -- the `dz tree` parser now accepts `--show-disabled`, matching dazzlecmd's pre-collapse CLI parser. Library consumers (amdead, wtf-windows, sysdiagnose, future personal aggregators) inherit the flag automatically.

- **`render_tree` engine-aware tree behaviors** -- when `args.show_disabled` is set, the function uses `engine.all_projects` in place of the supplied `projects`. Kit headers render `[always_active]` / `[aggregator]` / `[disabled]` markers, computed from `engine.kits` (always_active flag, presence of a nested `kits/` subdir) and from `engine._get_user_config()` (`active_kits` / `disabled_kits`). Virtual-kit headers also render `[disabled]` when the kit's state computes as disabled. JSON output gains `always_active`, `is_aggregator`, and `state` keys per kit.

### Changed

- **`render_info` "tool not found" message** -- now `f"Tool '{tool_name}' not found. Use '{engine.command} list' to see available tools."` printed to stdout. Previously the message was `f"Tool {tool_name!r} not found. Run 'list' to see available tools."` printed to stderr. The new wording uses the consumer's command name (so amdead users see `Use 'amdead list' to see available tools.` rather than a bare `list` hint), and prints to stdout to match dazzlecmd's pre-collapse CLI behavior. Behavior change for any consumer that was relying on the message going to stderr or the exact prior wording. Justified for v0.5.0 because both consumers (amdead, wtf) get a more useful message and the pre-1.0 lib version policy permits the minor wording change.

### Notes

- `render_tree` and `render_info` were ported from dazzlecmd's `cli.py` (lines 2098-2312 and 1119-1220 respectively) per copy-don't-rewrite discipline. The dazzlecmd CLI's `_cmd_tree` then collapsed to a thin wrapper calling `render_tree`. Same pattern as the v0.4.0 (info-parity port) and v0.4.1 (link-helpers port) commits.

- The library's `_wrap_description` is now also imported by dazzlecmd's `cli.py` as a back-compat shim (the remaining consumer is `_cmd_kit_list`'s virtual-kit listing path; Category C, deferred to a future X-22-full collapse).

## [0.4.1] - 2026-05-07

Ships with dazzlecmd v0.7.33 (Tier 1 commit 5 of the master closeout plan).

### Added

- **`dazzlecmd_lib.paths.is_linked_project(tool_dir)`** -- cross-platform symlink/junction detection. On Windows, uses `ctypes.windll.kernel32.GetFileAttributesW` to detect the `FILE_ATTRIBUTE_REPARSE_POINT` flag (catches both symlinks AND junctions); falls back to `os.path.islink` if the ctypes call fails. On POSIX, uses `os.path.islink` directly. Public API.

- **`dazzlecmd_lib.paths.get_link_target(tool_dir)`** -- returns the resolved target of a symlink/junction, or `None` for non-links. Uses `os.readlink`. Public API.

- **`render_info` "Linked to:" display line** -- when a project's `_dir` is a symlink/junction, surfaces the link target. Library consumers (amdead, wtf-windows, sysdiagnose, future personal aggregators) get this surface for free.

### Notes

- Helpers were ported verbatim from `dazzlecmd.importer:141-168` per copy-don't-rewrite discipline. dazzlecmd's `importer` keeps the import surface stable via a back-compat re-export.

## [0.4.0] - 2026-05-07

Ships with dazzlecmd v0.7.32 (info-parity port).

### Added

- **`render_info` parity with dazzlecmd's `_cmd_info`** -- library consumers now get the full info display surface. The library `render_info` is the canonical implementation; dazzlecmd's CLI continues to use its own copy until the v0.7.34 X-22-narrow collapse.
- **`--raw` flag in `info_parser_factory`** -- shows raw manifest fields without runtime resolution.
- **`--platform` flag in `info_parser_factory`** -- previews platform-conditional dispatch resolution (`runtime.platforms` + `prefer`).
- **Runtime-dispatch helpers** -- `_RUNTIME_DISPATCH_FIELDS` constant + `_print_runtime_dispatch_fields`, `_print_runtime_resolved`, `_print_runtime_raw`, `_print_runtime_platform_preview` (private but stable).
- **Qualified-alias provenance variant** -- `render_info` shows the provenance line in two forms: standard FQCN-only and qualified-alias (`dazzletools:claude:foo` style).
- **Pass-through marker** -- `render_info` flags pass-through tools (`pass_through: true`).
- **Python deps display** -- `render_info` lists `runtime.deps` for Python tools.
- **Setup hint with `engine.command`** -- the "run setup" hint uses the consumer's command name (e.g., `amdead setup foo`, not a hardcoded `dz setup foo`).

## [0.3.0] - 2026-05-07

Ships with dazzlecmd v0.7.31 (render_list parity port).

### Added

- **`render_list` parity with dazzlecmd's `_cmd_list`** -- library consumers get the full list display: `--show {default,canonical,alias,all}` modes, sectioned virtual-kit layout with `[+]` markers (dual-presence indicator), engine-aware FQCN/alias resolution.
- **Public `build_list_entries(projects, engine, show_mode, kit_filter)`** -- data-layer API for non-dazzlecmd consumers that want to compose their own renderers without inheriting the library's display.
- **`render_tree` virtual-kit branches** -- library tree command displays virtual kits as branches alongside canonical kits.
- **`_wrap_description` helper** -- terminal-aware description wrapping for list/tree displays.

## [0.2.0] - 2026-05-06

Ships with dazzlecmd v0.7.30 (closes dazzlecmd #56 -- shadow-aware warning + discoverability).

### Added

- **Shadow-aware behavior in `render_info`** -- when a tool is shadowed by a higher-precedence registration, the info display surfaces the shadow chain so users can see what's hiding what.
- **Shadow-aware behavior in `render_tree`** -- shadowed tools are flagged in the tree display.
- **Shadow detection helpers** -- ported from dazzlecmd's CLI to give all library consumers the same shadow visibility.

## [0.1.0] - 2026-04-15

Initial extraction (dazzlecmd v0.7.13 -- Phase 4b step 1+2).

### Added

- **`AggregatorEngine`** -- configurable CLI tool aggregator with recursive kit discovery.
- **`FQCNIndex`** -- dual-index lookup (exact FQCN + short-name precedence resolution).
- **`RunnerRegistry`** -- extensible runtime dispatch (python, shell, binary, docker, etc.).
- **`ConfigManager`** -- user config read/write with atomic writes and merge semantics.
- **Kit discovery** -- manifest-driven tool/kit loading with namespace remapping.
- **Default meta-command implementations** -- `render_list`, `render_info`, `render_tree`, `render_kit_list`, `render_kit_status`, `render_version`, `render_setup` (initial versions; parity with dazzlecmd CLI grew in subsequent MINORs).
