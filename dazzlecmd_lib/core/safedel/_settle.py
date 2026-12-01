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


def _tree(root: str) -> Tuple[Dict[str, Tuple[int, str]], Dict[str, Optional[str]]]:
    """{relpath: (size, sha)} for files, {relpath: target} for links; never follows links."""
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
                    files[rel] = (e.stat(follow_symlinks=False).st_size, _sha(e.path))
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
    copy = os.path.join(batch_path, rec.get("path") or "")
    if not rec.get("path") or not os.path.lexists(copy):
        return False, "%s: the copy is missing" % name
    try:
        s_files, s_links = _tree(stored)
        c_files, _ = _tree(copy)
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

def release_time(folder, manifest: Dict[str, Any], window_hours: float) -> datetime.datetime:
    """When this batch's copies may be released. (The ramp and a stored
    per-batch release time come with the window unit.)"""
    deleted = folder.deleted_at
    if deleted.tzinfo is None:
        deleted = deleted.astimezone()          # naive local time, read as local
    return deleted + datetime.timedelta(hours=window_hours)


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
    if any(r.get("settle_flag") for r in recs):
        return "flagged"
    return "unsettled"


def settle(store, *, now: Optional[datetime.datetime] = None,
           window_hours: float = DEFAULT_WINDOW_HOURS,
           lazy: bool = False, dry_run: bool = False,
           cap_seconds: Optional[float] = None, max_bytes: Optional[int] = None,
           clock=time.monotonic, lock_timeout: Optional[float] = None) -> SettleReport:
    """Settle every due copy-first batch in ``store`` (all its trash stores).

    ``lazy`` is the automatic pass from an ordinary command: it never waits
    for the lock, applies the time cap and the size ceiling by default.
    """
    from dazzle_filekit.locking import LockTimeoutError, exclusive_lock
    now = now or datetime.datetime.now(datetime.timezone.utc)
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
        except (LockTimeoutError, OSError):
            for f in group:
                report.outcomes.append(SettleOutcome(f.folder_name, "busy", "the store is being settled elsewhere"))
            continue
        try:
            for f in group:
                manifest, size = f.manifest, _copy_bytes(f.manifest)
                st = _status(manifest)
                if st in ("released", "none"):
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
                if now < release_time(f, manifest, window_hours):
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
