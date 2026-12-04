"""Survey an item, and make a hash-verified copy of it before it is moved.

Two jobs that walk the same tree the same careful way -- never following a
link:

``survey(path)`` counts what an item holds (files, folders, links, hidden and
system entries, hard-linked files, bytes). The preview prints it so a person
sees what kind of thing they are about to move, and the copy-first size limit
is checked against its byte count.

``copy_first(path, dest)`` is safedel's "training wheels": while the tool's
own correctness is still being proven, an item is COPIED into the batch
(``<batch>/copy-first/<name>``) and the copy's content verified against the
source by SHA-256 before the original is renamed into ``content/``. The
renamed original remains the faithful item -- a rename keeps every
timestamp, ACL and stream -- and the copy is a second net if something
downstream goes wrong. A hash proves CONTENT is identical and nothing more:
the copy's creation time is new, and on a cross-device copy some metadata is
not carried.

Links are never copied through: a link inside a directory is copied as a
link and compared by its recorded target. A link given as the item itself
gets no copy at all (the caller does not ask for one).
"""

import hashlib
import os
import shutil
import stat
import sys
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_MAX_BYTES = 10 * 1024 * 1024   # the maintainer's first figure: 10 MB

_HIDDEN = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2)
_SYSTEM = getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0x4)
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _attrs(st) -> int:
    return getattr(st, "st_file_attributes", 0) or 0


def _is_link(st) -> bool:
    """A symlink, or (Windows) any reparse point such as a junction."""
    return stat.S_ISLNK(st.st_mode) or bool(_attrs(st) & _REPARSE)


def _is_hidden(name: str, st) -> bool:
    if sys.platform == "win32":
        return bool(_attrs(st) & _HIDDEN)
    return name.startswith(".")


def survey(path: str) -> Dict[str, Any]:
    """Count what ``path`` holds, without following any link.

    Returns ``files``, ``dirs``, ``links``, ``hidden``, ``system``,
    ``hardlinked`` (files with more than one name), ``bytes`` (regular files
    only) and ``unreadable`` (folders that could not be listed). For a single
    file the counts describe that file. The item itself is included in the
    hidden/system counts and, when it is a link, counted as one link and not
    entered.
    """
    out = {"files": 0, "dirs": 0, "links": 0, "hidden": 0, "system": 0,
           "hardlinked": 0, "bytes": 0, "unreadable": 0}

    def note(name, st):
        if _is_hidden(name, st):
            out["hidden"] += 1
        if _attrs(st) & _SYSTEM:
            out["system"] += 1

    try:
        top = os.lstat(path)
    except OSError:
        return out
    note(os.path.basename(path.rstrip("\\/")), top)

    if _is_link(top):
        out["links"] += 1
        return out
    if not stat.S_ISDIR(top.st_mode):
        out["files"] += 1
        out["bytes"] += top.st_size
        if top.st_nlink > 1:
            out["hardlinked"] += 1
        return out

    stack = [path]
    while stack:
        folder = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            out["unreadable"] += 1
            continue
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                out["unreadable"] += 1
                continue
            note(entry.name, st)
            if _is_link(st):
                out["links"] += 1            # counted, never entered
            elif stat.S_ISDIR(st.st_mode):
                out["dirs"] += 1
                stack.append(entry.path)
            else:
                out["files"] += 1
                out["bytes"] += st.st_size
                if st.st_nlink > 1:
                    out["hardlinked"] += 1
    return out


def format_survey(s: Dict[str, Any], is_dir: bool) -> str:
    """One line for the preview: what kind of content an item holds."""
    parts: List[str] = []
    if is_dir:
        parts.append("%d file(s), %d folder(s)" % (s["files"], s["dirs"]))
    if s["links"]:
        parts.append("%d link(s) (moved as links, never followed)" % s["links"])
    if s["hidden"]:
        parts.append("%d hidden" % s["hidden"])
    if s["system"]:
        parts.append("%d system" % s["system"])
    if s["hardlinked"]:
        parts.append("%d hard-linked" % s["hardlinked"])
    if s["unreadable"]:
        parts.append("%d unreadable" % s["unreadable"])
    parts.append(format_bytes(s["bytes"]))
    return ", ".join(parts)


def format_bytes(n: int) -> str:
    if n < 1024:
        return "%d bytes" % n
    if n < 1024 * 1024:
        return "%.1f KB" % (n / 1024.0)
    if n < 1024 * 1024 * 1024:
        return "%.1f MB" % (n / (1024.0 * 1024))
    return "%.1f GB" % (n / (1024.0 * 1024 * 1024))


def parse_size(text: str) -> int:
    """'10MB', '512k', '1g', '4096' -> bytes. Raises ValueError otherwise."""
    t = str(text).strip().lower().replace(" ", "")
    units = (("gb", 1024 ** 3), ("mb", 1024 ** 2), ("kb", 1024),
             ("g", 1024 ** 3), ("m", 1024 ** 2), ("k", 1024), ("b", 1))
    for suffix, factor in units:
        if t.endswith(suffix):
            number = t[: -len(suffix)]
            return int(float(number) * factor)
    return int(t)


def _sha256(path: str) -> str:
    # Deliberately not dazzle_filekit.verification.calculate_file_hash
    # (considered 2026-11-19): that returns {} for a missing file and logs
    # and swallows a read error, so a caller comparing two results would see
    # two unreadable files as "equal". Verification here must FAIL when a file
    # cannot be read, so this raises. Adopt filekit's only if it gains a
    # raising mode.
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _copy_tree(src: str, dst: str, index: Optional[Dict[str, Dict[str, Any]]] = None,
               skipped: Optional[List[Dict[str, str]]] = None
               ) -> Tuple[int, int, List[Dict[str, str]]]:
    """Copy the tree at ``src`` to ``dst`` and verify each file as it lands.

    Its own walk, on purpose: it never enters a link. (``shutil.copytree``
    treats a Windows junction as a folder and copies what it points at, so a
    folder holding a junction would pull the junction's whole target into
    the copy.) A link inside the tree is not copied; it is recorded -- the
    renamed original still carries the link itself.

    Returns (files verified, bytes verified, links recorded). Raises OSError
    naming the first failure.
    """
    files = 0
    total = 0
    links: List[Dict[str, str]] = []
    os.mkdir(dst)
    stack = [(src, dst, "")]
    while stack:
        s_dir, d_dir, rel = stack.pop()
        for entry in os.scandir(s_dir):
            try:
                st = _copy_one_entry(entry, d_dir, rel, stack, links, index, skipped)
            except _ItemFailed:
                raise
            except Exception as exc:
                # Name the item inside the folder that failed (0.10.52): the
                # error used to name only the folder.
                raise _ItemFailed("%s: %s" % (entry.path, exc))
            if st is not None:
                files += 1
                total += st.st_size
        try:
            shutil.copystat(s_dir, d_dir)
        except OSError:
            pass   # folder times on the copy are best effort
    return files, total, links


class _ItemFailed(OSError):
    """copy-first failed on one named item inside a folder."""


def _copy_one_entry(entry, d_dir, rel, stack, links, index=None, skipped=None):
    """Copy (or record) one directory entry; returns its stat when a file was
    copied and verified, else None."""
    s_path = entry.path
    d_path = os.path.join(d_dir, entry.name)
    r_path = (rel + "/" + entry.name) if rel else entry.name
    st = entry.stat(follow_symlinks=False)
    if _is_link(st):
        record = {"path": r_path}
        try:
            record["target"] = os.readlink(s_path)
        except (OSError, NotImplementedError, ValueError):
            # ValueError is what Python raises for a reparse point that is not
            # a symlink or junction -- a WSL symlink (tag 0xA000001D), for one.
            # Until 0.10.52 it escaped and aborted the whole copy, so no folder
            # holding one could be deleted with copy-first on (found 2026-11-22
            # on a test folder). It is recorded and not copied, like every
            # other link; the item itself moves with its folder, untouched.
            record["target"] = ""
            tag = getattr(st, "st_reparse_tag", 0)
            if tag:
                record["reparse_tag"] = "0x%08X" % tag
        links.append(record)
        return None
    if stat.S_ISDIR(st.st_mode):
        os.mkdir(d_path)
        stack.append((s_path, d_path, r_path))
        return None
    # 0.10.61: a file inside a folder is checked against the link catalogue
    # too -- an online-only file would download when read, an app alias cannot
    # be opened. It is not copied; it is recorded, and moves with its folder.
    from . import _linkkinds
    kind = _linkkinds.classify_stat(st)
    if not kind.contents_safe:
        if skipped is not None:
            skipped.append({"path": r_path, "why": kind.why_not_read})
        return None
    shutil.copy2(s_path, d_path)
    if _sha256(s_path) != _sha256(d_path):
        raise OSError("copy differs from the original")
    if index is not None:
        index[r_path] = _index_entry(d_path, st)
    return st


def copy_first(path: str, dest: str, is_dir: bool) -> Dict[str, Any]:
    """Copy ``path`` to ``dest`` and verify the copy's content.

    ``dest`` must not exist. On any failure the partial copy is removed and
    OSError is raised: the caller then leaves the original where it is.

    Returns the record stored in the manifest entry: the algorithm, how many
    files and bytes were verified, and any links inside the item that were
    recorded and not copied.
    """
    if os.path.lexists(dest):
        raise OSError("copy-first destination already exists: %s" % dest)
    if not is_dir:
        # 0.10.53: never read what must not be read. An online-only (cloud)
        # file would download, an app execution alias cannot be opened, and an
        # unknown reparse point is not ours to read. The item still moves into
        # the trash by rename, untouched; only the extra copy is skipped.
        from ._linkkinds import describe
        kind = describe(path)
        if kind is not None and not kind.contents_safe and not kind.node_is_dir:
            return {"skipped": kind.note(), "kind": kind.kind}
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    links: List[Dict[str, str]] = []
    index: Dict[str, Dict[str, Any]] = {}
    not_copied: List[Dict[str, str]] = []
    try:
        if is_dir:
            files, total, links = _copy_tree(path, dest, index, not_copied)
        else:
            shutil.copy2(path, dest)
            if _sha256(path) != _sha256(dest):
                raise OSError("copy differs from the original: %s" % path)
            files, total = 1, os.lstat(path).st_size
            index[""] = _index_entry(dest, os.lstat(path))
    except Exception as exc:
        leftover = _discard(dest)
        note = ("" if leftover is None else
                "; the partial copy could not be removed and is still at %s" % leftover)
        if isinstance(exc, OSError) and not note:
            raise
        # The caller adds "copy-first failed for <path>"; adding it here too
        # printed it twice (fixed 0.10.52).
        raise OSError("%s%s" % (exc, note))
    record = {"algorithm": "SHA256", "files": files, "bytes": total,
              "verified": True}
    if links:
        record["links_not_copied"] = links
    # 0.10.58: each copied file's hash, size and times as copied, so settle
    # can verify the stored item against the record (not only the copy).
    record["file_index"] = index
    if not_copied:
        record["not_copied"] = not_copied
    return record


def _index_entry(path: str, st) -> Dict[str, Any]:
    """One file's record: its SHA-256 (of the verified copy, equal to the
    original), size, and the original's modified time in nanoseconds."""
    return {"sha256": _sha256(path), "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _make_writable_and_retry(func, target, exc):
    """rmtree error handler: clear the read-only flag and try once more. A
    copy keeps the read-only flag (shutil.copy2), and a copy of a git
    repository has read-only object files."""
    try:
        os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        raise exc if isinstance(exc, BaseException) else exc[1]
    func(target)


def _discard(dest: str) -> Optional[str]:
    """Remove a partial copy. ``dest`` is always inside the batch folder this
    run created, under ``copy-first/``. Returns None when it is gone, or the
    path that is left.

    Until 0.10.51 this was a plain rmtree whose errors were swallowed, so a
    read-only file in the partial copy stopped the cleanup silently and the
    partial copy stayed in the trash (found by the 2026-11-20 tester sweep).
    """
    try:
        st = os.lstat(dest)
    except OSError:
        return None
    try:
        if stat.S_ISDIR(st.st_mode) and not _is_link(st):
            if sys.version_info >= (3, 12):
                shutil.rmtree(dest, onexc=_make_writable_and_retry)
            else:
                shutil.rmtree(dest, onerror=_make_writable_and_retry)
        else:
            try:
                os.unlink(dest)
            except PermissionError:
                os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
                os.unlink(dest)
    except OSError:
        return dest if os.path.lexists(dest) else None
    return None
