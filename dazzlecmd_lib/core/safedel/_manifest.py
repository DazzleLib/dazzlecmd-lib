"""One home for a trash batch's manifest: where it is, reading it, writing it,
and changing it under the store's lock.

0.10.62 (the 2026-12-04 duplication review): the manifest's path was rebuilt
at nine sites, it was read four ways and written two ways, the store's lock
was taken two ways, and settle reached into a private store method to save.

Two rules live here so no caller can forget them:

- ``write`` never creates a batch folder. A manifest written for a batch that
  was removed meanwhile used to recreate it as a folder holding only a
  manifest (filekit's ``atomic_write_json`` creates missing parents).
- ``update`` re-reads under the lock, so a change made by another command
  since the caller last looked is never overwritten with an older copy.
"""

import json
import os
from typing import Any, Callable, Dict, Optional

MANIFEST_NAME = "manifest.json"
CONTENT_DIR = "content"          # the deleted items, as they sat
COPY_DIR = "copy-first"          # the verified extra copies, until settle releases them
LOCK_NAME = ".settle.lock"       # one per store root
DEFAULT_LOCK_TIMEOUT = 10.0


def manifest_path(batch_path: str) -> str:
    return os.path.join(batch_path, MANIFEST_NAME)


def read(batch_path: str) -> Dict[str, Any]:
    """The manifest as a dict. Raises OSError when it cannot be read and
    ValueError when it is not a JSON object (json.JSONDecodeError is one)."""
    with open(manifest_path(batch_path), "r", encoding="utf-8") as fh:
        loaded = json.load(fh)
    if not isinstance(loaded, dict):
        raise ValueError("manifest is not a JSON object")
    return loaded


def read_or_none(batch_path: str) -> Optional[Dict[str, Any]]:
    """The manifest, or None when it is missing or unreadable."""
    try:
        return read(batch_path)
    except (OSError, ValueError):
        return None


def write(batch_path: str, manifest: Dict[str, Any]) -> None:
    """Write the manifest atomically. Refuses (FileNotFoundError) when the
    batch folder does not exist: it is never recreated by a write."""
    if not os.path.isdir(batch_path):
        raise FileNotFoundError("the batch folder is gone: %s" % batch_path)
    from dazzle_filekit.operations import atomic_write_json
    atomic_write_json(manifest_path(batch_path), manifest, indent=2, default=str)


def store_lock(store_root: str, timeout: float = DEFAULT_LOCK_TIMEOUT):
    """The store's lock, a context manager (dazzle-filekit ``exclusive_lock``).
    Raises filekit's LockTimeoutError when another holder keeps it past
    ``timeout``, and OSError when the lock file cannot be made at all. Not
    re-entrant: never take it while already holding it."""
    from dazzle_filekit.locking import exclusive_lock
    return exclusive_lock(os.path.join(store_root, LOCK_NAME), timeout=timeout)


def update(batch_path: str, change: Callable[[Dict[str, Any]], Any],
           timeout: float = DEFAULT_LOCK_TIMEOUT) -> Any:
    """Read the manifest under the store's lock, apply ``change`` to it, and
    write it back. ``change`` may return False to skip the write; its return
    value is returned."""
    with store_lock(os.path.dirname(batch_path), timeout=timeout):
        manifest = read(batch_path)
        result = change(manifest)
        if result is not False:
            write(batch_path, manifest)
        return result
