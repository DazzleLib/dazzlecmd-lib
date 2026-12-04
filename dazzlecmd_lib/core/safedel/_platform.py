"""
Platform-specific operations for safedel.

Handles the low-level filesystem operations that differ across platforms:
- Delete dispatch (unlink, rmdir, rmtree with safety checks)
- Staging files to trash (rename vs copy+delete)
- WSL detection
- Same-device detection
- Readonly file handling
"""

import errno
import os
import platform
import shutil
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from ._classifier import Classification, DeleteMethod, FileType


@dataclass
class PlatformInfo:
    """Information about the current platform."""
    system: str        # "Windows", "Linux", "Darwin"
    platform: str      # sys.platform: "win32", "linux", "darwin"
    is_wsl: bool = False
    wsl_distro: Optional[str] = None
    python_version: str = ""
    hostname: str = ""

    @property
    def is_windows(self) -> bool:
        return self.platform == "win32"

    @property
    def is_linux(self) -> bool:
        return self.platform == "linux"

    @property
    def is_macos(self) -> bool:
        return self.platform == "darwin"


@dataclass
class DeleteResult:
    """Result of a delete operation."""
    success: bool
    path: str
    method_used: str = ""
    error: Optional[str] = None
    warnings: List[str] = field(default_factory=list)


@dataclass
class StagingResult:
    """Result of staging a file/dir to the trash store."""
    success: bool
    source_path: str
    dest_path: str
    method: str = ""   # "rename" or "copy"
    error: Optional[str] = None
    warnings: List[str] = field(default_factory=list)


def detect_platform() -> PlatformInfo:
    """Detect the current platform, including WSL."""
    info = PlatformInfo(
        system=platform.system(),
        platform=sys.platform,
        python_version=platform.python_version(),
        hostname=platform.node(),
    )

    # WSL detection
    if sys.platform == "linux":
        wsl_distro = os.environ.get("WSL_DISTRO_NAME")
        if wsl_distro:
            info.is_wsl = True
            info.wsl_distro = wsl_distro
        else:
            # Fallback: check /proc/version
            try:
                with open("/proc/version", "r") as f:
                    version_str = f.read().lower()
                if "microsoft" in version_str or "wsl" in version_str:
                    info.is_wsl = True
            except OSError:
                pass

    return info


def is_same_device(path1: str, path2: str) -> bool:
    """Check if two paths are on the same filesystem device.

    This determines whether os.rename() can be used (atomic, zero-copy)
    or if a copy+delete is required.
    """
    try:
        dev1 = os.stat(path1).st_dev
        dev2 = os.stat(path2).st_dev
        return dev1 == dev2
    except OSError:
        return False


def stage_to_trash(
    source_path: str,
    dest_dir: str,
    classification: Classification,
) -> StagingResult:
    """Stage a file or directory to the trash store.

    Strategy:
    1. Try os.rename() first (same-volume, atomic, preserves ALL metadata)
    2. Fall back to copy+delete on cross-device error (EXDEV)
    3. For links: we stage the link info, not the target content

    Args:
        source_path: the path being deleted
        dest_dir: the content/ directory inside the timestamped trash folder
        classification: the classification result from _classifier

    Returns:
        StagingResult
    """
    source_name = os.path.basename(source_path)
    return _stage_item(source_path, os.path.join(dest_dir, source_name),
                       classification)


def _stage_item(
    source_path: str,
    dest_path: str,
    classification: Classification,
) -> StagingResult:
    """Stage one item at an exact destination path inside a trash batch.

    ``stage_to_trash`` places an item at ``<dest_dir>/<its name>``. A batch
    that keeps items under their relative paths (so that two items with the
    same name can share a batch) needs to say where each one goes; this is
    the same staging, given the full destination. Parent folders of
    ``dest_path`` are created.
    """
    # Ensure the destination's folder exists
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)

    # For link types (symlink, junction): we don't copy target content.
    # We just need to record the link metadata in the manifest.
    # Stage the link entry itself if possible.
    if classification.file_type in (
        FileType.SYMLINK_FILE, FileType.SYMLINK_DIR,
        FileType.JUNCTION, FileType.BROKEN_LINK,
    ):
        return _stage_link(source_path, dest_path, classification)

    # For regular files, hardlinks, and descriptor files (.lnk, .url):
    # Try rename first, fall back to copy
    return _stage_regular(source_path, dest_path, classification)


def _stage_link(
    source_path: str, dest_path: str, classification: Classification
) -> StagingResult:
    """Stage a symlink or junction.

    We recreate the link in the trash rather than copying the target.
    If we can't recreate it, we just record it in the manifest (content_preserved=False).
    """
    warnings = []
    link_target = classification.link_target

    if classification.file_type == FileType.JUNCTION:
        # Junctions: we can't easily recreate them portably.
        # Just record the metadata. The manifest has the target path.
        warnings.append(
            "Junction staged as metadata only (target path recorded in manifest)."
        )
        return StagingResult(
            success=True,
            source_path=source_path,
            dest_path=dest_path,
            method="metadata_only",
            warnings=warnings,
        )

    # Symlinks: try to recreate in trash
    if link_target:
        try:
            os.symlink(link_target, dest_path,
                        target_is_directory=classification.is_dir)
            return StagingResult(
                success=True,
                source_path=source_path,
                dest_path=dest_path,
                method="symlink_recreate",
            )
        except OSError as e:
            warnings.append(
                f"Could not recreate symlink in trash: {e}. "
                f"Link target recorded in manifest."
            )

    return StagingResult(
        success=True,
        source_path=source_path,
        dest_path=dest_path,
        method="metadata_only",
        warnings=warnings,
    )


def _stage_regular(
    source_path: str, dest_path: str, classification: Classification
) -> StagingResult:
    """Stage a regular file or directory via rename or copy.

    Never overwrites. If the destination name is already taken in this batch
    (two items with the same name), the item is refused and left in place:
    on Windows a rename onto a taken name fails and the old copy fallback then
    replaced the earlier item; on POSIX os.rename replaces it silently.
    Falls back to copying only when the rename failed because source and
    trash are on different devices (EXDEV); any other rename failure leaves
    the item in place rather than copying it.
    """
    if os.path.lexists(dest_path):
        return StagingResult(
            success=False,
            source_path=source_path,
            dest_path=dest_path,
            method="refused",
            error=(
                f"an item named '{os.path.basename(dest_path)}' is already "
                f"staged in this batch; left in place so it is not overwritten"
            ),
        )

    # Try atomic rename first
    try:
        os.rename(source_path, dest_path)
        return StagingResult(
            success=True,
            source_path=source_path,
            dest_path=dest_path,
            method="rename",
        )
    except OSError as e:
        if e.errno != errno.EXDEV:
            return StagingResult(
                success=False,
                source_path=source_path,
                dest_path=dest_path,
                method="rename",
                error=f"rename into trash failed ({e}); left in place",
            )

    # Cross-device: must copy then delete
    warnings = []
    try:
        if classification.is_dir:
            from dazzle_filekit.operations import copy_tree_preserving_links
            # filekit's copy_tree_preserving_links enforces symlinks=True and
            # rejects reparse-point roots for defense-in-depth. safedel's
            # classifier has already verified this is a REGULAR directory
            # (symlinks and junctions go through _stage_link), so passing
            # here should succeed.
            copy_tree_preserving_links(source_path, dest_path)
        else:
            shutil.copy2(source_path, dest_path)

        warnings.append(
            "Cross-device staging: file was copied (some metadata like "
            "creation time may not be preserved). Original metadata "
            "is recorded in manifest."
        )
        return StagingResult(
            success=True,
            source_path=source_path,
            dest_path=dest_path,
            method="copy",
            warnings=warnings,
        )
    except OSError as e:
        # The original is untouched (deletion only follows a successful copy).
        # Remove whatever part of the copy landed, so the trash never holds a
        # partial tree that recovery could mistake for the item.
        leftover = _discard_partial_copy(dest_path)
        if leftover:
            warnings.append(leftover)
        return StagingResult(
            success=False,
            source_path=source_path,
            dest_path=dest_path,
            method="copy",
            error=f"Failed to stage: {e}; left in place",
            warnings=warnings,
        )


def remove_tree_clearing_readonly(path: str) -> None:
    """Remove the folder ``path`` and everything in it, clearing read-only
    flags as it goes (git object files are read-only). Refuses a link at the
    root, and never enters a link inside (shutil.rmtree does not follow
    symlinks or, on Windows, junctions). Removes everything it can, then
    raises OSError naming what is left (0.10.62: it stopped at the first
    failure, so what was removed depended on the order of the files).

    0.10.61: the one helper for safedel's tree removals. Two sites used a
    bare shutil.rmtree and stopped at the first read-only file -- a
    cross-drive recovery of a git folder errored with the stored copy
    half-removed (found by the 2026-12-02 refactor-advisor review; the same
    defect class was fixed elsewhere in 0.10.50 and 0.10.51).
    """
    if os.path.islink(path) or (
            getattr(os.lstat(path), "st_file_attributes", 0) & 0x400):
        raise OSError("refusing to remove a link as a tree: %s" % path)
    failed: List[str] = []

    def retry_writable(func, target, exc):
        err = exc if isinstance(exc, BaseException) else exc[1]
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            func(target)
        except OSError as again:
            if os.path.lexists(target):
                failed.append("%s (%s)" % (target, getattr(err, "strerror", None) or again))

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry_writable)
    else:
        shutil.rmtree(path, onerror=retry_writable)
    if os.path.lexists(path):
        files = [f for f in failed if not f.startswith(path + " (")]
        raise OSError("could not remove %d item(s) under %s; first: %s"
                      % (len(files) or 1, path, (files or failed or [path])[0]))


def remove_file_clearing_readonly(path: str) -> None:
    """Remove one file (or a file symlink), clearing its read-only flag if
    that is what stops it. Raises the original error when clearing the flag
    does not help.

    0.10.62: the one helper for safedel's single-file removals, the partner
    of remove_tree_clearing_readonly. These two are the only places in
    safedel that call shutil.rmtree or os.chmod (2026-12-04 duplication
    review). A cross-drive recovery of a lone read-only file used a bare
    os.unlink and failed after the file was already restored.
    """
    try:
        os.unlink(path)
    except PermissionError as exc:
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            raise exc
        os.unlink(path)


def _discard_partial_copy(dest_path: str) -> Optional[str]:
    """Remove a partially copied item from the trash batch.

    dest_path is always inside the batch's own content/ folder, created by
    this run. Returns a warning string if something could not be removed.
    """
    if not os.path.lexists(dest_path):
        return None
    try:
        reparse = bool(getattr(os.lstat(dest_path), "st_file_attributes", 0) & 0x400)
        if os.path.islink(dest_path) or (reparse and os.path.isdir(dest_path)):
            # a link (or junction) the copy recreated: remove the link only
            os.rmdir(dest_path) if (reparse and not os.path.islink(dest_path)) else os.unlink(dest_path)
        elif os.path.isdir(dest_path):
            remove_tree_clearing_readonly(dest_path)
        else:
            remove_file_clearing_readonly(dest_path)
    except OSError as e:
        return f"Partial copy left in trash at {dest_path}: {e}"
    return None


def safe_delete(path: str, classification: Classification) -> DeleteResult:
    """Execute the delete operation using the correct method for the platform.

    This is called AFTER the file has been staged to trash. It removes
    the original file/link from its location.

    Args:
        path: the path to delete
        classification: the classification with the determined delete method

    Returns:
        DeleteResult
    """
    method = classification.delete_method
    warnings = []

    try:
        if method == DeleteMethod.UNLINK:
            remove_file_clearing_readonly(path)
            return DeleteResult(
                success=True, path=path, method_used="os.unlink"
            )

        elif method == DeleteMethod.RMDIR:
            os.rmdir(path)
            return DeleteResult(
                success=True, path=path, method_used="os.rmdir"
            )

        elif method == DeleteMethod.RMTREE:
            # Extra safety: verify this is NOT a junction or symlink
            # (defense in depth -- classifier should never assign RMTREE to these)
            if os.path.islink(path):
                warnings.append(
                    "SAFETY OVERRIDE: rmtree was requested on a symlink. "
                    "Using unlink instead to prevent target traversal."
                )
                remove_file_clearing_readonly(path)
                return DeleteResult(
                    success=True, path=path,
                    method_used="os.unlink (safety override)",
                    warnings=warnings,
                )

            if sys.platform == "win32":
                # Check for junction (defense in depth)
                try:
                    st = os.lstat(path)
                    if st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        warnings.append(
                            "SAFETY OVERRIDE: rmtree on reparse point. "
                            "Using rmdir instead."
                        )
                        os.rmdir(path)
                        return DeleteResult(
                            success=True, path=path,
                            method_used="os.rmdir (safety override)",
                            warnings=warnings,
                        )
                except (AttributeError, OSError):
                    pass

            # 0.10.62: this used a handler that swallowed a file it could not
            # remove and reported success; now the failure names the file.
            remove_tree_clearing_readonly(path)
            return DeleteResult(
                success=True, path=path, method_used="shutil.rmtree"
            )

        else:
            return DeleteResult(
                success=False, path=path,
                error=f"Unknown delete method: {method}",
            )

    except OSError as e:
        return DeleteResult(
            success=False, path=path,
            method_used=method.value,
            error=str(e),
            warnings=warnings,
        )


def get_trash_dir() -> str:
    """Get the default trash store directory for the current platform.

    Location:
        Windows:  %LOCALAPPDATA%\\safedel\\trash\\
        Linux:    ~/.safedel/trash/
        macOS:    ~/.safedel/trash/
        WSL:      ~/.safedel/trash/

    Override: SAFEDEL_STORE environment variable
    """
    override = os.environ.get("SAFEDEL_STORE")
    if override:
        return override

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return os.path.join(local_app_data, "safedel", "trash")

    # Linux, macOS, WSL
    return os.path.join(os.path.expanduser("~"), ".safedel", "trash")


def check_disk_space(trash_dir: str, required_bytes: int) -> Optional[str]:
    """Check if there's enough disk space for staging.

    Returns:
        None if OK, or a warning string if space is low.
    """
    return disk_space_state(trash_dir, required_bytes)[1]


def disk_space_state(trash_dir: str, required_bytes: int):
    """``("ok", None)``, ``("short", message)`` or ``("unknown", message)``.

    0.10.62: filekit's check_disk_space answers has_space=False both when
    the drive is short and when it could not look (its OSError branch, whose
    message begins "Cannot check disk space"). Treating the second as the
    first turned copy-first off whenever the check failed.
    """
    from dazzle_filekit.utils import disk as fk_disk
    has_space, _, _, message = fk_disk.check_disk_space(
        trash_dir, required_bytes, safety_margin=0.1
    )
    if has_space:
        return "ok", None
    if str(message).startswith("Cannot check disk space"):
        return "unknown", message
    return "short", message


def calculate_size(paths: List[str]) -> int:
    """Calculate total size of files/directories for staging estimation.

    Args:
        paths: list of filesystem paths

    Returns:
        Total size in bytes.
    """
    from dazzle_filekit.utils.disk import calculate_total_size
    return calculate_total_size(paths, follow_symlinks=False)


# -- NTFS Alternate Data Stream Detection --
#
# ADS are Windows-specific metadata streams attached to files. The default
# data stream is ::$DATA (the file's main content). Extra streams contain
# metadata like :Zone.Identifier (download marker) or custom application
# data. ADS are lost on cross-device copy or when moving to non-NTFS
# filesystems. safedel warns about non-default streams during classification
# so the user knows what's at risk.

# Streams to ignore when warning about ADS (pre-filter to reduce alert fatigue).
# Kept for reference and for any caller that imported it; the filtering itself
# is filekit's since 0.10.46, whose list is the same two names.
_ADS_IGNORE_STREAMS = {
    "::$DATA",              # Default data stream (not really ADS)
    ":Zone.Identifier:$DATA",  # Browser download marker (nearly universal)
}


def detect_alternate_streams(path: str) -> List[str]:
    """Enumerate NTFS alternate data streams on a file.

    Returns a list of non-default stream names found on the file.
    Filters out ::$DATA (the main data stream) and :Zone.Identifier
    (the browser download marker, which is nearly universal and would
    cause alert fatigue).

    Returns an empty list on non-Windows platforms, on errors, or when
    only the default stream exists.

    Since 0.10.46 this delegates to dazzle-filekit's
    ``platform.windows.detect_alternate_streams``. The two were the same code
    line for line, with the same ignore list (compared 2026-11-19); this copy
    was the older of the two. filekit's module refuses to import off Windows,
    so it is imported here, lazily, only on Windows, and any failure to import
    or call it gives an empty list, as before.
    """
    if sys.platform != "win32":
        return []
    try:
        from dazzle_filekit.platform.windows import (
            detect_alternate_streams as filekit_streams,
        )
        return list(filekit_streams(path))
    except Exception:
        return []


def has_significant_ads(path: str) -> bool:
    """Return True if a file has non-default, non-Zone.Identifier streams.

    Useful for staging warnings: if the file has significant ADS and we're
    about to do a cross-device copy, the ADS will be lost.
    """
    return len(detect_alternate_streams(path)) > 0
