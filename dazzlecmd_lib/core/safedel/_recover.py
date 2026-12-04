"""
Recovery, cleanup, listing, and status subcommands for safedel.

Implements:
    safedel list [time-pattern] [--json] [--age ">Nd"]
    safedel recover [time-pattern] [--to PATH] [--metadata-only] [--dry-run]
    safedel clean [time-pattern] [--force] [--yes] [--age ">Nd"] [-q] [-qq]
    safedel status
"""

import datetime
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ._store import TrashFolder, TrashStore, TrashEntry
from ._timepattern import resolve_time_args, parse_folder_datetime
from ._zones import (
    Zone,
    check_clean_permission,
    determine_zone,
    format_age,
    get_zone_warnings,
    load_config,
)

# Metadata preservation comes from filekit (the canonical home; preservelib was
# a re-export shim).
from dazzle_filekit.metadata import apply_file_metadata


# -- List --


def _resolve_folders(
    store: TrashStore,
    positional_args: List[str],
    contains: Optional[str] = None,
    path_pattern: Optional[str] = None,
    age_filter: Optional[str] = None,
) -> List[TrashFolder]:
    """Resolve user arguments to matching TrashFolder objects across all stores."""
    from ._timepattern import time_pattern_to_glob, get_most_recent_folder

    # --contains / --path: the batches holding a matching entry. With a batch
    # named as well (`recover 2026-11-19__23-20-30 --contains x`), only within
    # that batch -- until 0.10.50 the name was ignored here and every store
    # was searched. Which ENTRIES are then acted on is the caller's business
    # (cmd_recover recovers only the matching ones; see _entry_matches).
    if contains or path_pattern:
        if positional_args:
            candidates = _resolve_folders(store, positional_args, age_filter=age_filter)
        else:
            candidates = store.list_entries()
        return [f for f in candidates
                if any(_entry_matches(e, contains, path_pattern) for e in f.entries)]

    # Time-pattern based matching
    glob_pattern = time_pattern_to_glob(positional_args)

    if glob_pattern is None:
        # "last" -- the most recent COMPLETE batch across all stores. A batch
        # that never finished (a run that crashed or was stopped) or whose
        # manifest cannot be read is not what "the last deletion" means, and
        # with two sessions it may be someone else's run in progress. Such a
        # batch is recovered by naming it exactly.
        all_folders = store.list_entries()
        skipped = []
        for folder in reversed(all_folders):
            if folder.state == "complete":
                for s in skipped:
                    print(f"  [skipping {s.folder_name}: {_state_note(s)}; "
                          f"name it exactly to recover it]", file=sys.stderr)
                return [folder]
            skipped.append(folder)
        for s in skipped:
            print(f"  [skipping {s.folder_name}: {_state_note(s)}; "
                  f"name it exactly to recover it]", file=sys.stderr)
        return []

    return store.list_entries(pattern=glob_pattern, age_filter=age_filter)


def _entry_matches(entry: TrashEntry, contains: Optional[str],
                   path_pattern: Optional[str]) -> bool:
    """True when an entry matches ``--contains`` (its original name) or
    ``--path`` (its original path, either separator)."""
    if contains and _fnmatch(entry.original_name, contains):
        return True
    if path_pattern:
        orig = entry.original_path.replace("\\", "/")
        if _fnmatch(orig, path_pattern) or _fnmatch(entry.original_path, path_pattern):
            return True
    return False


def _entry_display_size(folder: TrashFolder, entry: TrashEntry) -> Optional[int]:
    """What ``list`` shows as an entry's size: for a folder, its contents
    (until 0.10.50 the directory entry's own 4-8 KB was shown, which made a
    4.3 MB folder look empty). Uses the copy-first record when there is one,
    else walks the stored copy without following links; a file uses its stat."""
    if entry.is_dir and entry.file_type not in _LINK_ENTRY_TYPES:
        cf = entry.copy_first or {}
        if isinstance(cf.get("bytes"), int):
            return cf["bytes"]
        stored = _content_file(folder, entry)
        if not stored or not os.path.isdir(stored) or os.path.islink(stored):
            return None
        total, stack = 0, [stored]
        while stack:
            try:
                with os.scandir(stack.pop()) as it:
                    for de in it:
                        try:
                            st = de.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if de.is_dir(follow_symlinks=False) and not (
                                getattr(st, "st_file_attributes", 0) & 0x400):
                            stack.append(de.path)
                        elif de.is_file(follow_symlinks=False):
                            total += st.st_size
            except OSError:
                continue
        return total
    if entry.stat and entry.stat.get("st_size"):
        return entry.stat["st_size"]
    return None


def _mark_recovered(folder: TrashFolder, entries_and_targets) -> None:
    """Record in the batch's manifest which entries were recovered, and where
    to, so ``list`` and a later ``recover`` know (0.10.50). Written atomically;
    a failure to write is reported and changes nothing else."""
    import datetime as _dt
    if not entries_and_targets:
        return
    path = os.path.join(folder.folder_path, "manifest.json")
    try:
        import json as _json
        from ._settle import manifest_lock
        # 0.10.61: under the store's settle lock, so a settle running at the
        # same time cannot overwrite this mark with a stale manifest.
        with manifest_lock(os.path.dirname(folder.folder_path)):
            with open(path, "r", encoding="utf-8") as fh:
                manifest = _json.load(fh)
            now = _dt.datetime.now().isoformat(timespec="seconds")
            done = {e.original_path: t for e, t in entries_and_targets}
            for e_dict in manifest.get("entries", []):
                if e_dict.get("original_path") in done:
                    e_dict["recovered_at"] = now
                    e_dict["recovered_to"] = done[e_dict["original_path"]]
            from dazzle_filekit.operations import atomic_write_json
            atomic_write_json(path, manifest, indent=2, default=str)
        for e, _t in entries_and_targets:
            e.recovered_at = now
    except Exception as exc:  # noqa: BLE001 -- a bookkeeping write never fails a recovery
        print(f"  NOTE: could not record the recovery in {path}: {exc}", file=sys.stderr)


def _state_note(folder: TrashFolder) -> str:
    """Why a batch is not an ordinary complete one, in a few words."""
    if folder.manifest_error:
        return f"its manifest is {folder.manifest_error}"
    if folder.state == "staging":
        return "the run that made it did not finish"
    return f"state {folder.state}"


def _remove_recovered_folder(store: TrashStore, folder: TrashFolder
                             ) -> Optional[str]:
    """Remove a batch folder after recovery -- only when it is provably
    spent. Returns None when removed, or the reason it was kept.

    A folder is removed only if its manifest was readable, it listed at
    least one entry, and nothing is left under ``content/``. Anything else
    means the folder may still hold the only copy of something, so it stays.
    The folder is removed by its exact path, never by a name search across
    stores.
    """
    if folder.manifest_error:
        return f"its manifest is {folder.manifest_error}"
    if not folder.entries:
        return "its manifest lists no entries"
    left = TrashStore.leftover_content(folder)
    if left:
        return (f"{len(left)} item(s) are still in it "
                f"(first: {left[0]})")
    if not store.remove_folder(folder.folder_name, folder.folder_path):
        leftover = getattr(store, "last_remove_leftover", None)
        if leftover:
            return (f"it could not be fully removed; what is left was renamed "
                    f"to {leftover} so it is no longer listed as a batch")
        return "it could not be removed (it may be in use); nothing in it was deleted"
    return None


def _fnmatch(name: str, pattern: str) -> bool:
    """Filename match helper."""
    import fnmatch
    return fnmatch.fnmatch(name, pattern)


def _path_parent_accessible(path: str) -> bool:
    """Check if a path's parent directory exists and is accessible.

    Used for WSL dual-path fallback: a path is "usable" if its parent
    dir exists so we can recover into it. The path itself may not exist
    yet (we're recovering into it).
    """
    if not path:
        return False
    try:
        parent = os.path.dirname(path) or "."
        return os.path.isdir(parent)
    except (OSError, ValueError):
        return False


def cmd_list(
    store: TrashStore,
    positional_args: List[str],
    contains: Optional[str] = None,
    path_pattern: Optional[str] = None,
    age_filter: Optional[str] = None,
    json_output: bool = False,
    count: Optional[int] = None,
) -> int:
    """List trash contents matching the given pattern.

    ``count`` caps the output to the N MOST RECENT matching folders. The library
    default is ``None`` -- show all (backward-compatible for non-CLI callers).
    The ``dz safedel list`` CLI passes ``count=10`` by default so a large trash
    store doesn't flood the terminal; ``--count 0`` / ``--all`` restores "show
    all". ``count <= 0`` or ``None`` means no limit.
    """
    folders = _resolve_folders(
        store, positional_args,
        contains=contains, path_pattern=path_pattern,
        age_filter=age_filter,
    )
    # `_resolve_folders` returns folders oldest-first; the N most recent are the
    # tail. Keep that order so the newest still renders last (closest to the
    # prompt), like `tail`.
    total = len(folders)
    truncated = count is not None and count > 0 and total > count
    if truncated:
        folders = folders[-count:]
    folder_names = [f.folder_name for f in folders]

    if not folder_names:
        if not json_output:
            print("  No matching entries in trash.")
        else:
            print("[]")
        return 0

    config = load_config()
    now = datetime.datetime.now()

    # The folders are used as found. Looking each one up again BY NAME would
    # return the first store's folder when two stores hold the same name.
    if json_output:
        items = [_folder_to_json(folder, config, now) for folder in folders]
        print(json.dumps(items, indent=2, default=str))
        return 0

    # Table output. Name the store(s) that actually hold what is listed --
    # usually a per-volume store, not the central default.
    stores = sorted({os.path.dirname(f.folder_path) for f in folders})
    if len(stores) == 1:
        print(f"\n  Trash store: {stores[0]}")
    else:
        print(f"\n  Trash stores ({len(stores)}):")
        for s in stores:
            print(f"    {s}")
    if truncated:
        print(f"  {len(folder_names)} most recent of {total} folder(s) "
              f"(--count 0 or --all to show all):\n")
    else:
        print(f"  {len(folder_names)} matching folder(s):\n")

    for folder in folders:
        name = folder.folder_name

        age = now - folder.deleted_at
        zone = determine_zone(folder.deleted_at, config, now)
        age_str = format_age(age)

        print(f"  [{zone.label}] {name} ({age_str} ago)")
        # 0.10.60: a copy-first copy settle kept because something differed.
        from ._settle import flag_reason
        flagged = flag_reason(folder.manifest)
        if flagged:
            print(f"    COPY KEPT, settle flagged it: {flagged}  "
                  f"(dz safedel settle --acknowledge {name} after looking)")
        for entry in folder.entries:
            type_str = entry.file_type
            target_str = ""
            if entry.link_target:
                target_str = f" -> {entry.link_target}"
            size_str = ""
            size = _entry_display_size(folder, entry)
            if size:
                size_str = f"  ({_format_size(size)})"
            state_str = ""
            if entry.recovered_at:
                state_str = f"  [recovered {entry.recovered_at[:16].replace('T', ' ')}]"
            print(f"    {entry.original_name}  {type_str}{target_str}{size_str}{state_str}")
            print(f"    from: {entry.original_path}")
        print()

    return 0


# -- Recover --


def _recover_folder_entries(
    store: TrashStore,
    folder: TrashFolder,
    *,
    to_path: Optional[str] = None,
    metadata_only: bool = False,
    dry_run: bool = False,
    force_identity: bool = False,
    select=None,
) -> Tuple[int, int]:
    """Recover every entry in ``folder`` via ``_recover_entry``, or only the
    entries for which ``select(entry)`` is true. Returns
    ``(recovered, errors)``.

    The shared inner work of ``cmd_recover`` (which resolves MANY folders by
    fuzzy time-pattern and accounts errors cumulatively) and ``recover_folder``
    (one exact folder). Deliberately does NOT print a summary or remove the
    folder -- those policies differ between the two callers, so each owns them.
    """
    recovered = 0
    errors = 0
    if folder.manifest_error:
        # No manifest means no record of where anything came from. That is
        # an error to report, never "0 items, all done" -- the folder's
        # content/ may hold the only copy of something.
        print(
            f"  ERROR: {folder.folder_name}: the manifest is "
            f"{folder.manifest_error}, so there is no record of where its "
            f"contents came from. Nothing was recovered and the folder was "
            f"kept: {folder.folder_path}",
            file=sys.stderr,
        )
        return 0, 1
    if folder.state == "staging":
        print(f"  NOTE: {folder.folder_name} is from a run that did not "
              f"finish; recovering what it had already moved.")
    lost = _entries_that_lost_their_content(folder)
    done = []
    for entry in folder.entries:
        if select is not None and not select(entry):
            continue
        if entry.recovered_at:
            print(f"  Skipped: {entry.original_path} -- already recovered "
                  f"({entry.recovered_at[:16].replace('T', ' ')}"
                  f"{', to ' + entry.recovered_to if entry.recovered_to else ''})")
            continue
        if id(entry) in lost:
            # A batch written before same-named items got their own places:
            # several entries point at ONE stored item, and it can only be
            # one of them. Recovering it under another entry's path would
            # put the wrong bytes there.
            verb = "Would refuse" if dry_run else "ERROR"
            print(
                f"  {verb}: {entry.original_path}: content lost to a name "
                f"collision (batch written before the fix). What is stored "
                f"at {entry.content_path} belongs to "
                f"{lost[id(entry)].original_path}.",
                file=sys.stderr,
            )
            errors += 1
            continue
        outcome = _recover_entry(
            store, folder, entry,
            to_path=to_path, metadata_only=metadata_only, dry_run=dry_run,
            force_identity=force_identity,
        )
        if outcome is SKIPPED:
            continue        # never staged: neither recovered nor a failure
        if outcome:
            recovered += 1
            if not dry_run and not metadata_only:
                done.append((entry, to_path or entry.original_path))
        else:
            errors += 1
    _mark_recovered(folder, done)
    return recovered, errors


_LINK_ENTRY_TYPES = ("symlink_file", "symlink_dir", "junction", "broken_link")


def _content_parts(entry: TrashEntry) -> List[str]:
    """An entry's ``content_path`` as its parts. Manifests hold it with
    ``/`` (0.10.39 on) or the writer's native separator (before); both are
    accepted."""
    return [p for p in (entry.content_path or "").replace("\\", "/").split("/")
            if p]


def _content_file(folder: TrashFolder, entry: TrashEntry) -> Optional[str]:
    """Where an entry's content sits on disk, or None if it has none."""
    parts = _content_parts(entry)
    return os.path.join(folder.folder_path, *parts) if parts else None


def _batch_relpath(folder: TrashFolder, entry: TrashEntry) -> Optional[List[str]]:
    """The entry's place under ``content/`` in a common-base batch (its path
    relative to the batch's base), as parts. None for a flat batch (written
    before 0.10.39) or an entry with nothing under ``content/``."""
    layout = (folder.manifest or {}).get("content_layout")
    parts = _content_parts(entry)
    if layout != "common-base-v1" or len(parts) < 2 or parts[0] != "content":
        return None
    return parts[1:]


def _entries_that_lost_their_content(folder: TrashFolder) -> dict:
    """For a batch whose entries SHARE a stored item: ``{id(loser): owner}``.

    Before 0.10.36 two same-named items in one batch were staged onto one
    place, the later overwriting the earlier, while the manifest kept an
    entry for each. Such a manifest lists several entries with one
    ``content_path``. What is stored there is the LAST item staged whose type
    matches what is on disk (a file cannot be the survivor if a folder is
    there); every other entry of the group has lost its content. Links are
    left out: a link's entry carries its target in the manifest, not in
    ``content/``.
    """
    groups: dict = {}
    for entry in folder.entries:
        if not entry.content_path or entry.file_type in _LINK_ENTRY_TYPES:
            continue
        key = "/".join(_content_parts(entry)).casefold()
        groups.setdefault(key, []).append(entry)
    lost: dict = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        where = _content_file(folder, members[0])
        on_disk_is_dir = bool(where) and os.path.isdir(where) \
            and not os.path.islink(where)
        matching = [e for e in members if bool(e.is_dir) == on_disk_is_dir]
        owner = (matching or members)[-1]
        for entry in members:
            if entry is not owner:
                lost[id(entry)] = owner
    return lost


def _size_mismatch(entry: TrashEntry, content_path: str) -> Optional[str]:
    """Why a stored FILE is not the size the manifest recorded, or None.

    The recorded size is ``staged_size`` (0.10.39 on: measured in the trash
    when staged) or, for older batches, the original's ``st_size`` at delete
    time. Folders and links are not compared. A missing record is not a
    mismatch.
    """
    if entry.is_dir or entry.file_type in _LINK_ENTRY_TYPES:
        return None
    expected = entry.staged_size
    if expected is None and isinstance(entry.stat, dict):
        expected = entry.stat.get("st_size")
    if expected is None:
        return None
    try:
        actual = os.lstat(content_path).st_size
    except OSError:
        return None
    if int(expected) == actual:
        return None
    return (f"the manifest recorded {int(expected)} bytes and the stored "
            f"file has {actual}")


def _move_back(content_path: str, target: str) -> str:
    """Put stored content back at ``target``. Returns ``"rename"`` or ``"copy"``.

    A rename first, symmetric with staging: on one drive it is a single
    directory-entry change, so a folder comes back with every file and
    subfolder inside it exactly as it was stored -- creation times included.
    Only when the trash and the target are on different drives (``EXDEV``)
    is the content copied and the stored copy removed afterwards; a folder
    copied that way gets new creation times for what is inside it, which the
    caller reports. Any other rename failure is raised: nothing is copied,
    and the content stays in the trash.
    """
    import errno
    try:
        os.rename(content_path, target)
        return "rename"
    except OSError as exc:
        cross_device = (exc.errno == errno.EXDEV
                        or getattr(exc, "winerror", None) == 17)
        if not cross_device:
            raise
    if os.path.isdir(content_path) and not os.path.islink(content_path):
        from dazzle_filekit.operations import copy_tree_preserving_links
        copy_tree_preserving_links(content_path, target)
        # 0.10.61: clears read-only flags (a git folder's objects); a bare
        # rmtree stopped at the first one and left the stored copy half-removed.
        from ._platform import remove_tree_clearing_readonly
        remove_tree_clearing_readonly(content_path)
    else:
        shutil.copy2(content_path, target)
        os.unlink(content_path)
    return "copy"


def _times_report(entry: TrashEntry, target: str, how: str) -> str:
    """One line saying whether the recovered item's timestamps match the
    ones recorded when it was deleted. Compares the item itself (its
    modification time, and its creation time where the record has one);
    what holds for a folder's contents follows from HOW it came back."""
    recorded = entry.stat if isinstance(entry.stat, dict) else {}
    try:
        now = os.lstat(target)
    except OSError as exc:
        return f"times NOT verified: {target} could not be read ({exc})"
    off = []
    if recorded.get("st_mtime") is not None and \
            abs(float(recorded["st_mtime"]) - now.st_mtime) > 2.0:
        off.append("modification time")
    created_then = recorded.get("st_birthtime")
    created_now = getattr(now, "st_birthtime", None)
    if created_then is None and sys.platform == "win32":
        created_then, created_now = recorded.get("st_ctime"), now.st_ctime
    if created_then is not None and created_now is not None and \
            abs(float(created_then) - created_now) > 2.0:
        off.append("creation time")
    if not recorded:
        return "times not verified: the manifest holds no timestamps for it"
    if off:
        return ("WARNING: times differ from the record: "
                + " and ".join(off))
    inside = ""
    if entry.is_dir:
        inside = ("; moved back whole, so everything inside it is as it was"
                  if how == "rename" else
                  "; copied back from another drive, so files and folders "
                  "inside it have new creation times")
    return f"times verified{inside}"


def _mtime_note(entry: TrashEntry, content_path: str) -> Optional[str]:
    """A note when a stored FILE's modification time differs from the one
    recorded at delete time, or None. Only a note: a copy across drives or
    filesystems can shift a timestamp by its resolution, and the size check
    is what decides identity. More than two seconds apart counts."""
    if entry.is_dir or entry.file_type in _LINK_ENTRY_TYPES:
        return None
    recorded = entry.stat.get("st_mtime") if isinstance(entry.stat, dict) else None
    if recorded is None:
        return None
    try:
        actual = os.lstat(content_path).st_mtime
    except OSError:
        return None
    if abs(float(recorded) - actual) <= 2.0:
        return None
    return ("the stored file's modification time differs from the one "
            "recorded when it was deleted")


# _recover_entry's third outcome: the entry was never staged (refused because
# another item of the same name was already in the batch), so there is
# nothing to recover and nothing went wrong.
SKIPPED = "skipped"


def _never_staged(entry: TrashEntry) -> bool:
    """True for an entry whose content was expected but never moved in."""
    return (
        entry.content_path is None
        and entry.content_preserved
        and entry.file_type not in ("symlink_file", "symlink_dir", "junction",
                                    "broken_link")
    )


def _skip_message(entry: TrashEntry, dry_run: bool) -> str:
    verb = "Would skip" if dry_run else "Skipped"
    if os.path.lexists(entry.original_path):
        where = "the original is still in place"
    else:
        where = "it was left in place at delete time and is no longer there"
    return f"  {verb}: {entry.original_path} -- never staged; {where}"


def cmd_recover(
    store: TrashStore,
    positional_args: List[str],
    contains: Optional[str] = None,
    path_pattern: Optional[str] = None,
    to_path: Optional[str] = None,
    metadata_only: bool = False,
    dry_run: bool = False,
    force_identity: bool = False,
) -> int:
    """Recover files from trash.

    ``force_identity`` recovers a stored file even when its size differs from
    what the manifest recorded (by default such an item is refused)."""
    folders = _resolve_folders(
        store, positional_args,
        contains=contains, path_pattern=path_pattern,
    )

    if not folders:
        print("  No matching entries to recover.", file=sys.stderr)
        return 1

    total_recovered = 0
    total_errors = 0
    kept_folders = 0
    select = None
    if contains or path_pattern:
        # Only the matching items are recovered (until 0.10.50 every item of
        # each matching batch was).
        def select(entry):
            return _entry_matches(entry, contains, path_pattern)

    for folder in folders:
        if not folder:
            continue

        rec, err = _recover_folder_entries(
            store, folder,
            to_path=to_path, metadata_only=metadata_only, dry_run=dry_run,
            force_identity=force_identity, select=select,
        )
        total_recovered += rec
        total_errors += err

        if select is not None and not all(select(e) for e in folder.entries):
            # Other items were deliberately left in this batch; keeping it is
            # the expected outcome, not a failure.
            if not dry_run:
                others = sum(1 for e in folder.entries if not select(e))
                print(f"  Kept trash folder {folder.folder_name}: {others} other "
                      f"item(s) not selected are still in it")
            continue

        # If everything so far recovered cleanly and not dry-run, remove the
        # trash folder. (Cumulative `total_errors` is intentional/pre-existing:
        # a failure in an earlier folder suppresses later removals.)
        # --metadata-only never moves content out, so the folder still holds
        # the only trash copy: removing it would destroy that copy.
        if not dry_run and not metadata_only and total_errors == 0:
            kept = _remove_recovered_folder(store, folder)
            if kept:
                print(f"  Kept trash folder {folder.folder_name}: {kept}")
                kept_folders += 1

    if dry_run:
        print(f"\n  DRY RUN: Would recover {total_recovered} item(s).")
    else:
        print(f"\n  Recovered {total_recovered} item(s).")
        if total_errors:
            print(f"  {total_errors} error(s) occurred.", file=sys.stderr)

    return 1 if (total_errors > 0 or kept_folders > 0) else 0


def recover_folder(
    store: TrashStore,
    folder_name: str,
    to_path: Optional[str] = None,
    metadata_only: bool = False,
    dry_run: bool = False,
    force_identity: bool = False,
) -> int:
    """Recover one SPECIFIC trash folder by its exact name. Returns 0/1.

    Programmatic counterpart to ``cmd_recover``: where ``cmd_recover`` resolves
    user-typed positional args through fuzzy time-pattern globbing (``last``,
    ``today``, ``2026-04-0*``), this takes the exact ``folder_name`` a caller
    already holds (e.g. the ``TrashResult.folder_name`` a mode swap recorded as
    a restore origin, #37) and recovers it directly -- no glob ambiguity.

    Recovers every entry to its ``original_path`` (or under ``to_path``) via the
    shared ``_recover_folder_entries``, then removes the now-empty trash folder
    on full success. Returns 0 if all entries recovered, 1 if the folder is
    missing or any entry failed.
    """
    folder = store.get_folder(folder_name)
    if folder is None:
        print(f"  Trash folder '{folder_name}' not found.", file=sys.stderr)
        return 1

    recovered, errors = _recover_folder_entries(
        store, folder,
        to_path=to_path, metadata_only=metadata_only, dry_run=dry_run,
        force_identity=force_identity,
    )

    # --metadata-only leaves the content in the trash; keep the folder.
    kept = None
    if not dry_run and not metadata_only and errors == 0:
        kept = _remove_recovered_folder(store, folder)
        if kept:
            print(f"  Kept trash folder {folder.folder_name}: {kept}")

    if dry_run:
        print(f"\n  DRY RUN: Would recover {recovered} item(s) from "
              f"'{folder_name}'.")
    else:
        print(f"\n  Recovered {recovered} item(s) from '{folder_name}'.")
        if errors:
            print(f"  {errors} error(s) occurred.", file=sys.stderr)

    return 1 if (errors > 0 or kept) else 0


def _recover_entry(
    store: TrashStore,
    folder: TrashFolder,
    entry: TrashEntry,
    to_path: Optional[str] = None,
    metadata_only: bool = False,
    dry_run: bool = False,
    force_identity: bool = False,
) -> bool:
    """Recover a single entry from trash.

    Returns True on success, False on error.
    """
    # Determine recovery target
    if to_path:
        # --to always acts as a parent directory: recover into it. An item
        # of a common-base batch keeps its place relative to the batch's
        # base, so two same-named items do not collide under --to either;
        # an item of a flat batch (before 0.10.39) lands at <to>/<name>.
        if not dry_run:
            os.makedirs(to_path, exist_ok=True)
        relpath = _batch_relpath(folder, entry)
        if relpath:
            target = os.path.join(to_path, *relpath)
        else:
            target = os.path.join(to_path, entry.original_name)
    else:
        target = entry.original_path
        # WSL dual-path fallback: if the native original_path can't be used
        # (e.g., manifest written by WSL Python with /mnt/c/ paths, now
        # recovering from Windows Python), try the alternate form.
        if target and not _path_parent_accessible(target) and entry.original_path_alt:
            alt = entry.original_path_alt
            if _path_parent_accessible(alt):
                target = alt
                print(f"  [using alternate path form: {alt}]")

    # Metadata-only recovery
    if metadata_only:
        if dry_run:
            print(f"  Would apply metadata to: {target}")
            if entry.metadata:
                _print_metadata_summary(entry)
            return True

        if not os.path.exists(target):
            print(
                f"  ERROR: Target does not exist for metadata recovery: {target}",
                file=sys.stderr,
            )
            return False

        if entry.metadata:
            try:
                apply_file_metadata(target, entry.metadata)
                print(f"  Applied metadata to: {target}")
                return True
            except Exception as e:
                print(f"  ERROR applying metadata to {target}: {e}", file=sys.stderr)
                return False
        else:
            print(f"  No metadata stored for: {entry.original_name}", file=sys.stderr)
            return False

    # Full recovery
    content_path = _content_file(folder, entry)

    if _never_staged(entry):
        print(_skip_message(entry, dry_run))
        return SKIPPED

    # Is the stored file the one the manifest describes? A size that differs
    # means the content was changed, truncated, or belongs to another item.
    if content_path and os.path.lexists(content_path):
        mismatch = _size_mismatch(entry, content_path)
        if mismatch and not force_identity:
            verb = "Would refuse" if dry_run else "ERROR"
            print(
                f"  {verb}: {entry.original_path}: {mismatch}. Not recovered; "
                f"the stored file is still at {content_path}. To recover it "
                f"anyway pass --force-identity.",
                file=sys.stderr,
            )
            return False
        if mismatch:
            print(f"  WARNING: {entry.original_path}: {mismatch}; recovering "
                  f"anyway (--force-identity).", file=sys.stderr)
        note = _mtime_note(entry, content_path)
        if note:
            print(f"  NOTE: {entry.original_path}: {note}.", file=sys.stderr)

    if dry_run:
        print(f"  Would recover: {entry.original_name}")
        print(f"    Type: {entry.file_type}")
        print(f"    To: {target}")
        if entry.link_target:
            print(f"    Link target: {entry.link_target}")
        if content_path and os.path.exists(content_path):
            print(f"    Content: available")
        elif entry.file_type in ("symlink_file", "symlink_dir", "junction", "broken_link"):
            print(f"    Content: link metadata (target={entry.link_target})")
        else:
            print(f"    Content: NOT available")
        return True

    # Check for conflicts at target
    if os.path.exists(target) or os.path.islink(target):
        print(
            f"  ERROR: Target already exists: {target}\n"
            f"  Use --to to recover to a different location.",
            file=sys.stderr,
        )
        return False

    # Ensure parent directory exists
    parent = os.path.dirname(target)
    parent_created = None
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
        parent_created = parent

    # Recover based on type
    try:
        if entry.file_type in ("symlink_file", "symlink_dir", "broken_link"):
            # Recreate symlink. A link whose target was already missing when
            # it was deleted ("broken_link") is still a link the person may
            # want back: it is recreated from the recorded target, as a
            # directory link if the record says it was one. Until 0.10.42
            # there was no branch for it and recovery reported "No content
            # available", so a deleted broken symlink could not be recovered.
            if entry.link_target:
                is_dir = (entry.file_type == "symlink_dir"
                          or (entry.file_type == "broken_link" and bool(entry.is_dir)))
                os.symlink(entry.link_target, target, target_is_directory=is_dir)
                print(f"  Recovered symlink: {target} -> {entry.link_target}")
                # The copy of the link kept under content/ is spent now.
                # (lexists + rmdir/unlink act on the link itself.)
                if content_path and os.path.lexists(content_path):
                    try:
                        if is_dir and sys.platform == "win32":
                            os.rmdir(content_path)
                        else:
                            os.unlink(content_path)
                    except OSError:
                        pass
            else:
                print(f"  ERROR: No link target recorded for symlink", file=sys.stderr)
                return False

        elif entry.file_type == "junction":
            # Recreate junction (Windows only)
            if sys.platform == "win32" and entry.link_target:
                _create_junction(target, entry.link_target)
                print(f"  Recovered junction: {target} -> {entry.link_target}")
            elif entry.link_target:
                print(
                    f"  WARNING: Cannot recreate junction on {sys.platform}. "
                    f"Target was: {entry.link_target}",
                    file=sys.stderr,
                )
                return False
            else:
                print(f"  ERROR: No link target recorded for junction", file=sys.stderr)
                return False

        elif content_path and os.path.exists(content_path):
            if parent_created:
                print(f"  NOTE: {parent_created} no longer existed and was "
                      f"created; its own timestamps are new.")
            # Move content back: a rename when the trash and the target are
            # on one drive (everything inside keeps its timestamps), a copy
            # only when they are not.
            how = _move_back(content_path, target)

            # Apply preserved metadata -- only after a COPY. A rename brings
            # the item back with its timestamps, attributes and permissions
            # intact; writing the recorded values over them can only lose
            # precision (measured 2026-11-18: a creation time came back
            # rounded to the millisecond).
            if entry.metadata and how == "copy":
                try:
                    apply_file_metadata(target, entry.metadata)
                except Exception as exc:  # noqa: BLE001 - reported, not hidden
                    print(f"  WARNING: {target}: its recorded metadata could "
                          f"not be applied ({exc}).", file=sys.stderr)

            print(f"  Recovered: {target}")
            print(f"    {_times_report(entry, target, how)}")

        else:
            print(
                f"  ERROR: No content available to recover for: {entry.original_name}",
                file=sys.stderr,
            )
            return False

        return True

    except OSError as e:
        print(f"  ERROR recovering {entry.original_name}: {e}", file=sys.stderr)
        return False


# -- Clean --


def cmd_clean(
    store: TrashStore,
    positional_args: List[str],
    age_filter: Optional[str] = None,
    force: bool = False,
    yes: bool = False,
    verbosity: int = 0,
) -> int:
    """Permanently delete trash entries with zone-based protection."""
    folders = _resolve_folders(
        store, positional_args,
        age_filter=age_filter,
    )

    if not folders:
        print("  No matching entries to clean.")
        return 0

    config = load_config()
    now = datetime.datetime.now()
    from ._console import stdin_is_interactive
    is_tty = stdin_is_interactive()

    cleaned = 0
    skipped = 0
    failed = 0

    for folder in folders:
        name = folder.folder_name

        zone = determine_zone(folder.deleted_at, config, now)

        # Check permission
        allowed, reason = check_clean_permission(
            zone, force=force, yes=yes, is_tty=is_tty
        )
        if not allowed:
            print(f"\n  {name}: {reason}")
            skipped += 1
            continue

        # Build entry metadata for warnings
        entry_meta = {}
        if folder.entries:
            e = folder.entries[0]
            entry_meta = {
                "original_path": e.original_path,
                "file_type": e.file_type,
                "link_target": e.link_target,
                "link_count": e.link_count,
                "stat": e.stat or {},
                "age_description": format_age(now - folder.deleted_at) + " ago",
            }

        # Show warnings
        zone_warnings = get_zone_warnings(zone, entry_meta, verbosity)
        if zone_warnings:
            print()
            for w in zone_warnings:
                print(f"  {w}")

        # Show what will be deleted
        print(f"\n  Permanently delete: {name}")
        for entry in folder.entries:
            print(f"    {entry.original_name} ({entry.file_type})")
            print(f"    was at: {entry.original_path}")

        # Interactive confirmation (zones B, C, D without --yes)
        if zone.requires_interactive:
            if zone.allows_yes_override and yes:
                pass  # Zone D with --yes: skip prompt
            else:
                try:
                    answer = input("\n  Permanently delete? [y/N]: ").strip().lower()
                    if answer != "y":
                        print("  Skipped.")
                        skipped += 1
                        continue
                except (EOFError, KeyboardInterrupt):
                    print("\n  Aborted.")
                    skipped += 1
                    continue

        # Do the permanent delete -- this exact folder, not a name search
        if store.remove_folder(name, folder.folder_path):
            print(f"  Deleted: {name}")
            cleaned += 1
        else:
            print(f"  ERROR: Failed to delete {name}", file=sys.stderr)
            failed += 1

    print(f"\n  Cleaned: {cleaned}, Skipped: {skipped}"
          + (f", Failed: {failed}" if failed else ""))
    return _clean_exit_code(cleaned, skipped, failed)


def _clean_exit_code(cleaned: int, skipped: int, failed: int) -> int:
    """Graded exit code for ``clean`` (same table as the delete action).

    0 everything asked for was cleaned; 1 a delete failed and nothing else
    explains it; 3 nothing was cleaned because every entry was refused or
    declined; 4 some cleaned and some not.
    """
    from ._verdict import EXIT_OK, EXIT_ERROR, EXIT_REFUSED, EXIT_PARTIAL
    if not skipped and not failed:
        return EXIT_OK
    if cleaned:
        return EXIT_PARTIAL
    if failed:
        return EXIT_ERROR
    return EXIT_REFUSED


# -- Status --


def cmd_status(store: TrashStore) -> int:
    """Show trash store statistics."""
    stats = store.get_stats()

    # The totals cover every store; name each one that holds something, not
    # only the central default (which is often the emptiest).
    all_folders_for_label = store.list_entries()
    per_store: Dict[str, int] = {}
    for f in all_folders_for_label:
        key = os.path.dirname(f.folder_path)
        per_store[key] = per_store.get(key, 0) + 1
    if len(per_store) <= 1:
        only = next(iter(per_store), stats.store_path)
        print(f"\n  Trash store: {only}")
    else:
        print(f"\n  Trash stores ({len(per_store)}):")
        for path in sorted(per_store):
            print(f"    {path}  ({per_store[path]} folder(s))")
    print(f"  Folders: {stats.total_folders}")
    print(f"  Entries: {stats.total_entries}")
    print(f"  Total size: {_format_size(stats.total_size_bytes)}")
    # 0.10.60: batches whose copy-first copy settle kept and flagged.
    from ._settle import flag_reason
    flagged = [f.folder_name for f in store.list_entries() if flag_reason(f.manifest)]
    if flagged:
        print(f"  Copies kept by settle (flagged): {len(flagged)} -- "
              f"{', '.join(flagged[:5])}{' ...' if len(flagged) > 5 else ''}")

    if stats.oldest:
        oldest_dt = parse_folder_datetime(stats.oldest)
        if oldest_dt:
            age = format_age(datetime.datetime.now() - oldest_dt)
            print(f"  Oldest: {stats.oldest} ({age} ago)")

    if stats.newest:
        newest_dt = parse_folder_datetime(stats.newest)
        if newest_dt:
            age = format_age(datetime.datetime.now() - newest_dt)
            print(f"  Newest: {stats.newest} ({age} ago)")

    # Zone breakdown
    if stats.total_folders > 0:
        config = load_config()
        now = datetime.datetime.now()
        zone_counts = {z: 0 for z in Zone}

        all_folders = store.list_entries()
        for folder in all_folders:
            zone = determine_zone(folder.deleted_at, config, now)
            zone_counts[zone] += 1

        print(f"\n  Zone breakdown:")
        for zone in Zone:
            count = zone_counts[zone]
            if count > 0:
                print(f"    {zone.label}: {count}")

    print()
    return 0


# -- Helpers --


def _format_size(size_bytes: int) -> str:
    """Format bytes to human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} bytes"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def _folder_to_json(
    folder: TrashFolder, config: dict, now: datetime.datetime
) -> Dict[str, Any]:
    """Convert a TrashFolder to a JSON-serializable dict."""
    zone = determine_zone(folder.deleted_at, config, now)
    return {
        "folder_name": folder.folder_name,
        "deleted_at": folder.deleted_at.isoformat(),
        "age": format_age(now - folder.deleted_at),
        "zone": zone.name,
        "entries": [
            {
                "original_path": e.original_path,
                "original_name": e.original_name,
                "file_type": e.file_type,
                "link_target": e.link_target,
                "size": e.stat.get("st_size") if e.stat else None,
            }
            for e in folder.entries
        ],
    }


def _print_metadata_summary(entry: TrashEntry) -> None:
    """Print a summary of preserved metadata."""
    meta = entry.metadata or {}
    if "timestamps" in meta:
        ts = meta["timestamps"]
        print(f"    Timestamps:")
        print(f"      Modified: {ts.get('modified_iso', 'N/A')}")
        print(f"      Accessed: {ts.get('accessed_iso', 'N/A')}")
        print(f"      Created:  {ts.get('created_iso', 'N/A')}")
    if "mode" in meta:
        print(f"    Permissions: {oct(meta['mode'])}")


def _create_junction(link_path: str, target_path: str) -> None:
    """Re-create a Windows junction.

    Uses filekit's ``create_junction``, which quotes the paths for
    PowerShell (a ``'`` in a path used to break the command, or run part of
    the path as code) and runs with ``-NoProfile -NonInteractive`` and
    ``ErrorActionPreference=Stop``.
    """
    from dazzle_filekit.links import create_junction, create_junction_raw
    if not os.path.lexists(target_path):
        # The junction's target is gone (it may already have been gone when
        # the junction was deleted). PowerShell's New-Item refuses a missing
        # target, so the junction could not be recovered at all until
        # 0.10.42; filekit's raw creator writes the reparse point directly
        # and does not need the target to exist.
        if not create_junction_raw(target_path, link_path):
            raise OSError(
                f"Failed to create junction {link_path} -> {target_path} "
                f"(the target does not exist)"
            )
        print(f"  NOTE: the junction's target does not exist: {target_path}")
        return
    if not create_junction(target_path, link_path):
        raise OSError(
            f"Failed to create junction {link_path} -> {target_path}"
        )
