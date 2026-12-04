"""Settle: release copy-first copies once the moved item is proven identical.

Copy-first makes a SHA-256-verified copy beside an agent's delete, inside the
batch (``<batch>/copy-first/``). It protects content where a move is not
atomic (a cross-drive move is a copy-and-delete). Settle makes that copy
short-lived: once a batch's window has passed, each stored item is compared
with its copy and, when they match, the copy is released.

Design: 2026-11-28__00-05-42__dev-workflow-process__safedel-settle-copies-and-scheduled-cleanup.md,
revised by 2026-11-29__02-26-49__DISCUSS_Rnd2_FINAL_ASSESSMENT_settle-weak-spots.md; issue #8.

Rules (each pinned by tests/test_core_safedel_settle.py):

- Settle releases COPIES only. A stored item is never modified or removed.
- Only finished batches (``state: complete``) are considered.
- One lock file per store root (dazzle-filekit ``exclusive_lock``). The lazy
  path (``lazy=True``, run from ordinary commands) never waits: a busy lock
  means "skip this store this run".
- Every attempt ends in one state: ``released``, ``flagged`` (kept, with a
  reason, never re-verified until acknowledged), ``not-due``,
  ``deferred-too-big`` (the lazy path's size ceiling), ``deferred-cap`` (the
  time cap ran out) or ``busy``.
- Smallest batches first; the cap is checked between batches and at least one
  due batch is handled per run, so no batch waits forever.
- A copy is released only when every copy-first entry in its batch verifies:
  same relative files, sizes and SHA-256; every recorded link still a link
  with the same target; the stored top-level mtime equal to the record. A
  missing stored item releases its copy only when the entry is marked
  recovered (``recovered_at``); otherwise the copy may be the only one left,
  and the batch is flagged.
- The release writes ``release_intent`` to the manifest first, then removes
  ``copy-first/`` (refusing a link there, or one anywhere inside it, or a
  folder that resolves outside the batch; never entering a link; clearing
  read-only flags), then records ``released_at``. A run that finds an intent
  without ``released_at`` finishes the removal.
"""
import datetime
import hashlib
import os
import shutil
import stat
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_WINDOW_HOURS = 24.0
LAZY_CAP_SECONDS = 2.0
LAZY_MAX_BYTES = 50 * 1024 * 1024
LOCK_NAME = ".settle.lock"
COPY_DIR = "copy-first"


@dataclass
class SettleOutcome:
    folder: str
    state: str          # released | flagged | not-due | deferred-too-big | deferred-cap | busy
    reason: str = ""
    bytes: int = 0


@dataclass
class SettleReport:
    outcomes: List[SettleOutcome] = field(default_factory=list)
    dry_run: bool = False

    def of(self, state: str) -> List[SettleOutcome]:
        return [o for o in self.outcomes if o.state == state]


# -- comparison (the method of tests/one-offs/measure_settle_cost.py) --------

def _is_link(path: str) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def _target(path: str) -> Optional[str]:
    try:
        return os.readlink(path)
    except (OSError, ValueError, NotImplementedError):
        return None


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree(root: str, skipped: Optional[set] = None
          ) -> Tuple[Dict[str, Tuple[int, str]], Dict[str, Optional[str]]]:
    """{relpath: (size, sha)} for files, {relpath: target} for links; never
    follows links. A file the link catalogue says is not safe to read (an
    online-only file, an app alias) is not hashed: its relpath goes into
    ``skipped`` (0.10.61), matching what copy-first left out."""
    from . import _linkkinds
    files: Dict[str, Tuple[int, str]] = {}
    links: Dict[str, Optional[str]] = {}
    if _is_link(root):
        return files, {"": _target(root)}
    if os.path.isfile(root):
        return {"": (os.path.getsize(root), _sha(root))}, links
    stack = [root]
    while stack:
        d = stack.pop()
        with os.scandir(d) as it:
            for e in it:
                rel = os.path.relpath(e.path, root).replace("\\", "/")
                if _is_link(e.path):
                    links[rel] = _target(e.path)
                elif e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                else:
                    st = e.stat(follow_symlinks=False)
                    if not _linkkinds.classify_stat(st).contents_safe:
                        if skipped is not None:
                            skipped.add(rel)
                        continue
                    files[rel] = (st.st_size, _sha(e.path))
    return files, links


def _times_match(stored: str, entry: Dict[str, Any]) -> Tuple[bool, str]:
    rec = ((entry.get("metadata") or {}).get("timestamps") or {})
    want = rec.get("modified")
    if want is None:
        return True, ""
    try:
        have = os.lstat(stored).st_mtime
    except OSError as exc:
        return False, "cannot stat the stored item: %s" % exc
    try:
        w = float(want) if isinstance(want, (int, float)) else \
            datetime.datetime.fromisoformat(str(want)).timestamp()
    except ValueError:
        return True, ""
    if abs(have - w) >= 1.0:
        return False, "its modified time changed"
    return True, ""


def verify_entry(batch_path: str, entry: Dict[str, Any]) -> Tuple[bool, str]:
    """(ok, reason) for one copy-first entry: may its copy be released?"""
    rec = entry.get("copy_first") or {}
    name = entry.get("original_name") or "?"
    stored = os.path.join(batch_path, entry.get("content_path") or "")
    if not entry.get("content_path") or not os.path.lexists(stored):
        if entry.get("recovered_at"):
            return True, ""
        return False, "%s: the stored item is missing and not marked recovered" % name
    index = rec.get("file_index")
    if index is not None:
        # 0.10.58: the record holds each file's hash, size and time as copied;
        # verify the stored item against it, so a damaged copy cannot block
        # (or fake) the check.
        skipped: set = set()
        try:
            s_files, s_links = _tree(stored, skipped)
        except OSError as exc:
            return False, "%s: unreadable (%s)" % (name, exc)
        if skipped != {p.get("path") for p in (rec.get("not_copied") or [])}:
            return False, "%s: the files left uncopied (online-only, aliases) changed" % name
        if s_files != {k: (v.get("size"), v.get("sha256")) for k, v in index.items()}:
            return False, "%s: the stored files differ from the record" % name
        for rel, v in index.items():
            path = stored if rel == "" else os.path.join(stored, rel)
            try:
                if v.get("mtime_ns") is not None and abs(os.lstat(path).st_mtime_ns - v["mtime_ns"]) >= 1_000_000_000:
                    return False, "%s: %s's modified time changed" % (name, rel or "the file")
            except OSError as exc:
                return False, "%s: unreadable (%s)" % (name, exc)
    else:
        copy = os.path.join(batch_path, rec.get("path") or "")
        if not rec.get("path") or not os.path.lexists(copy):
            return False, "%s: the copy is missing" % name
        try:
            skipped = set()
            s_files, s_links = _tree(stored, skipped)
            c_files, _ = _tree(copy)
            for rel in skipped:
                c_files.pop(rel, None)
        except OSError as exc:
            return False, "%s: unreadable (%s)" % (name, exc)
        if s_files != c_files:
            return False, "%s: the stored files differ from the copy" % name
    for link in rec.get("links_not_copied") or []:
        path = link.get("path")
        if path not in s_links:
            return False, "%s: the link %s is gone" % (name, path)
        want, have = link.get("target"), s_links[path]
        if want and have and os.path.normcase(want) != os.path.normcase(have):
            return False, "%s: the link %s now points elsewhere" % (name, path)
    ok, why = _times_match(stored, entry)
    if not ok:
        return False, "%s: %s" % (name, why)
    return True, ""


# -- release ------------------------------------------------------------------

def _links_inside(root: str) -> List[str]:
    found, stack = [], [root]
    while stack:
        d = stack.pop()
        with os.scandir(d) as it:
            for e in it:
                if _is_link(e.path):
                    found.append(e.path)
                elif e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
    return found


def _writable_and_retry(func, target, _exc):
    os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    func(target)


def _remove_copy_dir(batch_path: str) -> None:
    cf = os.path.join(batch_path, COPY_DIR)
    if not os.path.lexists(cf):
        return
    if _is_link(cf) or not os.path.isdir(cf):
        raise OSError("refusing: %s is not a real folder" % cf)
    real_cf = os.path.normcase(os.path.realpath(cf))
    real_batch = os.path.normcase(os.path.realpath(batch_path))
    if not real_cf.startswith(real_batch + os.sep):
        raise OSError("refusing: %s resolves outside its batch" % cf)
    inside = _links_inside(cf)
    if inside:
        raise OSError("refusing: %s holds a link (%s)" % (cf, inside[0]))
    if sys.version_info >= (3, 12):
        shutil.rmtree(cf, onexc=_writable_and_retry)
    else:
        shutil.rmtree(cf, onerror=_writable_and_retry)


def _copy_entries(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [e for e in manifest.get("entries", []) if e.get("copy_first")]


def _iso(now: datetime.datetime) -> str:
    return now.astimezone(datetime.timezone.utc).isoformat()


def _release(store, folder, manifest: Dict[str, Any], now: datetime.datetime) -> None:
    mpath = os.path.join(folder.folder_path, "manifest.json")
    for e in _copy_entries(manifest):
        e["copy_first"]["release_intent"] = _iso(now)
    store._save_manifest(manifest, mpath)
    _remove_copy_dir(folder.folder_path)
    for e in _copy_entries(manifest):
        rec = e["copy_first"]
        rec.pop("release_intent", None)
        rec["released_at"] = _iso(now)
        rec["verified"] = True
    store._save_manifest(manifest, mpath)


def _flag(store, folder, manifest: Dict[str, Any], reason: str, now: datetime.datetime) -> None:
    for e in _copy_entries(manifest):
        e["copy_first"]["settle_flag"] = {"at": _iso(now), "reason": reason}
    store._save_manifest(manifest, os.path.join(folder.folder_path, "manifest.json"))


# -- the run ------------------------------------------------------------------

# -- the window (0.10.57) -------------------------------------------------------
#
# The maintainer, 2026-11-28: "For myself I want it to be every 24 hours to
# start and then as we use our tool more we can basically decrease it each day
# perhaps down an hour? And when we get to 24 days we can have settle resolve
# at 2 hours?" -- chosen at the gate 2026-11-29: "1 hour a day".
#
# window(day) = max(floor, start - step * day), day = whole days since the
# store's ramp began; start 0 means "settle at once". Each copy-first record
# gets release_after (UTC) when it is staged. Settle uses the LATER of that
# and what the current setting gives, so a change can lengthen a pending
# batch but never shorten it; a release_after implausibly far ahead (beyond
# deleted_at + start) is clamped to deleted_at + start.

RAMP_DEFAULTS = {"start_hours": 24.0, "floor_hours": 2.0, "step_hours_per_day": 1.0}
RAMP_FILE = ".settle-ramp-start"


def ramp_settings(config: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    """start_hours, floor_hours, step_hours_per_day from config
    ``copy_first.release_after`` (defaults 24, 2, 1)."""
    if config is None:
        from ._zones import load_config
        config = load_config()
    section = ((config.get("copy_first") or {}).get("release_after") or {})
    out = dict(RAMP_DEFAULTS)
    for k in out:
        try:
            if section.get(k) is not None:
                out[k] = max(0.0, float(section[k]))
        except (TypeError, ValueError):
            pass
    out["floor_hours"] = min(out["floor_hours"], out["start_hours"])
    return out


def window_hours_for(day: float, settings: Dict[str, float]) -> float:
    if settings["start_hours"] <= 0:
        return 0.0
    return max(settings["floor_hours"], settings["start_hours"] - settings["step_hours_per_day"] * max(0, int(day)))


def ramp_start(store_root: str, now: datetime.datetime, create: bool = True) -> datetime.datetime:
    """The day this store's ramp began, recorded once in the store root."""
    path = os.path.join(store_root, RAMP_FILE)
    try:
        return datetime.datetime.fromisoformat(open(path, encoding="utf-8").read().strip())
    except (OSError, ValueError):
        if create and os.path.isdir(store_root):
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(_iso(now))
            except OSError:
                pass
        return now


def current_window(store_root: str, now: datetime.datetime,
                   settings: Optional[Dict[str, float]] = None) -> float:
    settings = settings or ramp_settings()
    days = (now - ramp_start(store_root, now)).total_seconds() / 86400.0
    return window_hours_for(days, settings)


def stamp_release_after(record: Dict[str, Any], store_root: str,
                        now: Optional[datetime.datetime] = None,
                        settings: Optional[Dict[str, float]] = None) -> None:
    """Fix a copy-first record's release time at staging (UTC)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    hours = current_window(store_root, now, settings)
    record["release_after"] = _iso(now + datetime.timedelta(hours=hours))
    record["window_hours"] = hours


def release_time(folder, manifest: Dict[str, Any], window_hours: Optional[float] = None,
                 settings: Optional[Dict[str, float]] = None,
                 now: Optional[datetime.datetime] = None) -> datetime.datetime:
    """When this batch's copies may be released (see the window notes above)."""
    settings = settings or ramp_settings()
    start = settings["start_hours"] if window_hours is None else window_hours
    deleted = folder.deleted_at
    if deleted.tzinfo is None:
        deleted = deleted.astimezone()          # naive local time, read as local
    longest = deleted + datetime.timedelta(hours=start)
    recorded = []
    for e in _copy_entries(manifest):
        raw = e["copy_first"].get("release_after")
        try:
            t = datetime.datetime.fromisoformat(raw) if raw else None
        except ValueError:
            t = None
        if t is not None:
            # clamp an implausible future time -- bounded by the window the
            # batch was staged under (plus an hour), never by today's setting,
            # which would shorten it through the back door
            staged_window = e["copy_first"].get("window_hours")
            bound = deleted + datetime.timedelta(
                hours=max(start, float(staged_window) if staged_window is not None else start) + 1)
            recorded.append(min(t, bound))
    if not recorded:
        return longest                          # older batches: the longest window
    store_root = os.path.dirname(folder.folder_path)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    current = deleted + datetime.timedelta(
        hours=current_window(store_root, now, settings) if window_hours is None else window_hours)
    return max(max(recorded), current)      # lengthen, never shorten


def _copy_bytes(manifest: Dict[str, Any]) -> int:
    return sum((e["copy_first"].get("bytes") or 0) for e in _copy_entries(manifest))


def _status(manifest: Dict[str, Any]) -> str:
    """unsettled | released | intent | flagged, from the copy-first records."""
    recs = [e["copy_first"] for e in _copy_entries(manifest)]
    if not recs:
        return "none"
    if all(r.get("released_at") for r in recs):
        return "released"
    if any(r.get("release_intent") and not r.get("released_at") for r in recs):
        return "intent"
    if any(r.get("settle_acknowledged_at") for r in recs):
        return "acknowledged"          # a person looked; the copy is kept
    if any(r.get("settle_flag") for r in recs):
        return "flagged"
    return "unsettled"


def settle(store, *, now: Optional[datetime.datetime] = None,
           window_hours: Optional[float] = None,
           settings: Optional[Dict[str, float]] = None,
           lazy: bool = False, dry_run: bool = False,
           cap_seconds: Optional[float] = None, max_bytes: Optional[int] = None,
           clock=time.monotonic, lock_timeout: Optional[float] = None) -> SettleReport:
    """Settle every due copy-first batch in ``store`` (all its trash stores).

    ``lazy`` is the automatic pass from an ordinary command: it never waits
    for the lock, applies the time cap and the size ceiling by default.
    """
    from dazzle_filekit.locking import LockTimeoutError, exclusive_lock
    now = now or datetime.datetime.now(datetime.timezone.utc)
    settings = settings or ramp_settings()
    if lazy:
        cap_seconds = LAZY_CAP_SECONDS if cap_seconds is None else cap_seconds
        max_bytes = LAZY_MAX_BYTES if max_bytes is None else max_bytes
    timeout = (0.0 if lazy else 5.0) if lock_timeout is None else lock_timeout
    report = SettleReport(dry_run=dry_run)
    start = clock()
    handled = 0

    folders = [f for f in store.list_entries()
               if f.manifest and os.path.isdir(os.path.join(f.folder_path, COPY_DIR))
               or (f.manifest and _status(f.manifest) == "intent")]
    by_store: Dict[str, list] = {}
    for f in folders:
        by_store.setdefault(os.path.dirname(f.folder_path), []).append(f)

    for store_root, group in by_store.items():
        group.sort(key=lambda f: _copy_bytes(f.manifest))
        try:
            lock = exclusive_lock(os.path.join(store_root, LOCK_NAME), timeout=timeout)
            lock.__enter__()
        except LockTimeoutError:
            for f in group:
                report.outcomes.append(SettleOutcome(f.folder_name, "busy", "the store is being settled elsewhere"))
            continue
        except OSError as exc:              # 0.10.61: not "busy" -- the lock could not be taken at all
            for f in group:
                report.outcomes.append(SettleOutcome(f.folder_name, "error", "cannot lock the store: %s" % exc))
            continue
        try:
            for f in group:
                # 0.10.61: re-read under the lock -- recovery or acknowledge may
                # have written since the batch was listed, and saving the stale
                # copy would erase what they recorded.
                fresh = _read_manifest(f.folder_path)
                if fresh is not None:
                    f.manifest = fresh
                manifest, size = f.manifest, _copy_bytes(f.manifest)
                st = _status(manifest)
                if st in ("released", "none", "acknowledged"):
                    continue
                if st == "flagged":
                    report.outcomes.append(SettleOutcome(f.folder_name, "flagged", "already flagged; waiting for a person", size))
                    continue
                if f.state != "complete":
                    continue
                if st == "intent":                          # an interrupted release
                    if not dry_run:
                        _release(store, f, manifest, now)
                    report.outcomes.append(SettleOutcome(f.folder_name, "released", "finished an interrupted release", size))
                    continue
                if now < release_time(f, manifest, window_hours, settings, now):
                    report.outcomes.append(SettleOutcome(f.folder_name, "not-due", "", size))
                    continue
                if handled and cap_seconds is not None and clock() - start > cap_seconds:
                    report.outcomes.append(SettleOutcome(f.folder_name, "deferred-cap", "the time cap ran out", size))
                    continue
                if max_bytes is not None and size > max_bytes:
                    report.outcomes.append(SettleOutcome(f.folder_name, "deferred-too-big",
                                                         "larger than the automatic pass takes; run dz safedel settle", size))
                    continue
                handled += 1
                reasons = [why for ok, why in (verify_entry(f.folder_path, e) for e in _copy_entries(manifest)) if not ok]
                if reasons:
                    if not dry_run:
                        _flag(store, f, manifest, "; ".join(reasons), now)
                    report.outcomes.append(SettleOutcome(f.folder_name, "flagged", "; ".join(reasons), size))
                    continue
                if dry_run:
                    report.outcomes.append(SettleOutcome(f.folder_name, "released", "would release", size))
                    continue
                try:
                    _release(store, f, manifest, now)
                except OSError as exc:
                    _flag(store, f, manifest, str(exc), now)
                    report.outcomes.append(SettleOutcome(f.folder_name, "flagged", str(exc), size))
                    continue
                report.outcomes.append(SettleOutcome(f.folder_name, "released", "", size))
        finally:
            lock.__exit__(None, None, None)
    return report


# -- the person's controls (0.10.60) -------------------------------------------

def settle_enabled(config: Optional[Dict[str, Any]] = None) -> bool:
    """False when ``copy_first.settle`` is ``off`` in the config (the
    automatic pass is then skipped; ``dz safedel settle`` still runs)."""
    if config is None:
        from ._zones import load_config
        config = load_config()
    value = (config.get("copy_first") or {}).get("settle", "auto")
    return str(value).lower() not in ("off", "false", "no", "0")


def acknowledge(store, folder_name: str, now: Optional[datetime.datetime] = None) -> bool:
    """Clear a batch's settle flag after a person looked. The copy is kept for
    good (settle no longer re-checks it); only clean removes it. Returns
    False when the batch is unknown or not flagged."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    folder = store.get_folder(folder_name)
    if not folder or not folder.manifest:
        return False
    with manifest_lock(os.path.dirname(folder.folder_path)):     # 0.10.61
        manifest = _read_manifest(folder.folder_path) or folder.manifest
        recs = [e["copy_first"] for e in _copy_entries(manifest)]
        if not any(r.get("settle_flag") for r in recs):
            return False
        for r in recs:
            flag = r.pop("settle_flag", None)
            if flag:
                r["settle_acknowledged_at"] = _iso(now)
                r["settle_acknowledged_flag"] = flag
        store._save_manifest(manifest, os.path.join(folder.folder_path, "manifest.json"))
    return True


def _read_manifest(batch_path: str) -> Optional[Dict[str, Any]]:
    import json
    try:
        with open(os.path.join(batch_path, "manifest.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def manifest_lock(store_root: str, timeout: float = 10.0):
    """The store's settle lock, for any read-modify-write of a manifest
    (recovery marks, acknowledge). 0.10.61: settle held it, the others did
    not, so a recovery during settle could lose its recovered_at."""
    from dazzle_filekit.locking import exclusive_lock
    return exclusive_lock(os.path.join(store_root, LOCK_NAME), timeout=timeout)


def flag_reason(manifest: Optional[Dict[str, Any]]) -> Optional[str]:
    """The settle flag's reason for a batch, if it is flagged."""
    for e in _copy_entries(manifest or {}):
        flag = e["copy_first"].get("settle_flag")
        if flag:
            return flag.get("reason") or "flagged"
    return None
