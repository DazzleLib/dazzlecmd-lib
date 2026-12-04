"""The three defects found by the 2026-12-02 refactor-advisor review.

Every test works under tmp_path only (rule 1b). Fix 1: tree removals clear
read-only flags (two sites had a bare shutil.rmtree).
"""
import errno
import os
import stat

import dazzlecmd_lib.core.safedel as sd
from dazzlecmd_lib.core.safedel import _platform, _recover


def _store(tmp_path):
    return sd.TrashStore(store_path=str(tmp_path / "trash"), registry_path=str(tmp_path / "r.json"))


def _readonly_tree(root):
    os.makedirs(os.path.join(root, "objects"))
    p = os.path.join(root, "objects", "pack.idx")
    open(p, "wb").write(b"git object")
    os.chmod(p, stat.S_IREAD)                       # git object files are read-only
    open(os.path.join(root, "README"), "wb").write(b"r")


def test_a_cross_drive_recovery_of_a_folder_with_read_only_files_completes(tmp_path, monkeypatch):
    src = tmp_path / "src" / "repo"
    _readonly_tree(str(src))
    store = _store(tmp_path)
    r = store.trash([str(src)], copy_first=False)
    assert r.success and not src.exists()

    real = os.rename
    trash = os.path.normcase(str(tmp_path / "trash")) + os.sep

    def cross_drive(a, b, *k, **kw):              # only moves out of the trash "cross drives"
        if os.path.normcase(str(a)).startswith(trash) and not os.path.normcase(str(b)).startswith(trash):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real(a, b, *k, **kw)
    monkeypatch.setattr(_recover.os, "rename", cross_drive)

    rc = sd.recover_folder(store, r.folder_name)
    assert rc == 0
    assert (src / "objects" / "pack.idx").read_bytes() == b"git object"
    assert not os.path.isdir(os.path.join(r.folder_path, "content", "repo"))   # stored copy fully removed


def test_a_partial_copy_with_read_only_files_is_cleaned_up(tmp_path):
    partial = tmp_path / "trash" / "batch" / "content" / "repo"
    _readonly_tree(str(partial))
    assert _platform._discard_partial_copy(str(partial)) is None
    assert not partial.exists()


# -- Fix 2: folder walks ask the link catalogue ----------------------------------

def test_an_online_only_file_inside_a_folder_is_never_read(tmp_path, monkeypatch):
    """copy-first's and settle's folder walks consult the catalogue: a file whose
    contents are not local is not copied or hashed, is recorded as not copied,
    moves with its folder, and settle still releases the batch."""
    import datetime
    from types import SimpleNamespace
    from dazzlecmd_lib.core.safedel import _copyfirst, _linkkinds, _settle

    src = tmp_path / "src" / "proj"
    os.makedirs(src)
    open(src / "local.txt", "wb").write(b"L")
    open(src / "cloud.bin", "wb").write(b"c" * 7777)       # the "online-only" one, by size

    real = _linkkinds.classify_stat

    def fake(st):
        if getattr(st, "st_size", 0) == 7777 and stat.S_ISREG(st.st_mode):
            return real(SimpleNamespace(st_mode=st.st_mode, st_size=st.st_size,
                                        st_file_attributes=_linkkinds.FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
                                        st_reparse_tag=0))
        return real(st)
    monkeypatch.setattr(_linkkinds, "classify_stat", fake)

    read = []
    real_copy2, real_sha = _copyfirst.shutil.copy2, _settle._sha
    monkeypatch.setattr(_copyfirst.shutil, "copy2", lambda a, b, *k, **kw: (read.append(os.path.basename(a)), real_copy2(a, b, *k, **kw))[1])
    monkeypatch.setattr(_settle, "_sha", lambda p: (read.append(os.path.basename(p)), real_sha(p))[1])

    store = _store(tmp_path)
    r = store.trash([str(src)], copy_first=True)
    assert r.success, r.errors
    rec = r.entries[0].copy_first
    assert [p["path"] for p in rec.get("not_copied", [])] == ["cloud.bin"]
    assert "cloud.bin" not in rec["file_index"]

    later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=25)
    rep = _settle.settle(store, now=later)
    assert [o.state for o in rep.outcomes] == ["released"], rep.outcomes
    assert "cloud.bin" not in read                          # never copied, never hashed
    assert os.path.isfile(os.path.join(r.folder_path, "content", "proj", "cloud.bin"))  # moved with its folder


# -- Fix 3: every manifest write under the store's lock ---------------------------

def test_a_recovery_mark_written_after_settle_listed_the_batch_survives(tmp_path, monkeypatch):
    """settle lists batches before it takes the lock; a recovery that writes
    recovered_at in between must not be erased, and settle must see it."""
    import datetime
    import json
    import shutil
    from dazzlecmd_lib.core.safedel import _settle

    src = tmp_path / "src" / "a.txt"
    os.makedirs(src.parent)
    open(src, "wb").write(b"A")
    store = _store(tmp_path)
    r = store.trash([str(src)], copy_first=True)
    mpath = os.path.join(r.folder_path, "manifest.json")

    real_list = store.list_entries

    def list_then_recover(*a, **k):
        folders = real_list(*a, **k)                 # the stale copies settle will hold
        m = json.load(open(mpath, encoding="utf-8"))  # ...then a recovery lands
        for e in m["entries"]:
            e["recovered_at"] = "2026-12-04T00:00:00"
            e["recovered_to"] = str(src)
            os.remove(os.path.join(r.folder_path, e["content_path"]))
        open(mpath, "wb").write(json.dumps(m).encode("utf-8"))
        return folders
    monkeypatch.setattr(store, "list_entries", list_then_recover)

    later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=25)
    rep = _settle.settle(store, now=later)
    assert [o.state for o in rep.outcomes] == ["released"], rep.outcomes
    after = json.load(open(mpath, encoding="utf-8"))
    assert after["entries"][0].get("recovered_at") == "2026-12-04T00:00:00"   # not erased


def test_a_lock_that_cannot_be_taken_is_an_error_not_busy(tmp_path, monkeypatch):
    import datetime
    import dazzle_filekit.locking as locking
    from dazzlecmd_lib.core.safedel import _settle

    src = tmp_path / "src" / "a.txt"
    os.makedirs(src.parent)
    open(src, "wb").write(b"A")
    store = _store(tmp_path)
    store.trash([str(src)], copy_first=True)

    def no_lock(*a, **k):
        raise PermissionError("read-only store root")
    monkeypatch.setattr(locking, "exclusive_lock", no_lock)
    later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=25)
    rep = _settle.settle(store, now=later)
    assert [o.state for o in rep.outcomes] == ["error"] and "cannot lock" in rep.outcomes[0].reason


# -- 0.10.62: two removal primitives (the 2026-12-04 duplication review) ----------

def test_a_folder_delete_that_leaves_a_file_reports_failure_naming_it(tmp_path, monkeypatch):
    """safe_delete's folder path swallowed a file it could not remove and
    reported success (review rank 1, seen with a file held open). The file is
    simulated as undeletable by patching os.unlink for that one name only;
    nothing outside tmp_path is touched."""
    from dazzlecmd_lib.core.safedel._classifier import classify
    from dazzlecmd_lib.core.safedel._platform import safe_delete

    d = tmp_path / "proj"
    os.makedirs(d)
    open(d / "held.txt", "wb").write(b"h")
    open(d / "free.txt", "wb").write(b"f")
    c = classify(str(d))
    assert c.delete_method.name == "RMTREE"

    real_unlink = os.unlink

    def unlink(p, *a, **k):
        if os.path.basename(str(p)) == "held.txt":
            raise PermissionError(13, "in use by another process", str(p))
        return real_unlink(p, *a, **k)
    monkeypatch.setattr(os, "unlink", unlink)

    dr = safe_delete(str(d), c)
    assert dr.success is False
    assert "held.txt" in (dr.error or "")
    assert not (d / "free.txt").exists()          # the rest was removed


def test_a_cross_drive_recovery_of_one_read_only_file_completes(tmp_path, monkeypatch):
    """The single-file sibling of the 0.10.61 folder fix (review rank 2): the
    copy-back worked, then removing the read-only stored copy failed."""
    src = tmp_path / "src" / "pack.idx"
    os.makedirs(src.parent)
    open(src, "wb").write(b"git object")
    os.chmod(src, stat.S_IREAD)
    store = _store(tmp_path)
    r = store.trash([str(src)], copy_first=False)
    assert r.success and not src.exists()

    real = os.rename
    trash = os.path.normcase(str(tmp_path / "trash")) + os.sep

    def cross_drive(a, b, *k, **kw):
        if os.path.normcase(str(a)).startswith(trash) and not os.path.normcase(str(b)).startswith(trash):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real(a, b, *k, **kw)
    monkeypatch.setattr(_recover.os, "rename", cross_drive)

    rc = sd.recover_folder(store, r.folder_name)
    assert rc == 0
    assert src.read_bytes() == b"git object"
    left = [f for _d, _s, fs in os.walk(tmp_path / "trash") for f in fs if f == "pack.idx"]
    assert left == []                                               # stored copy removed


# -- 0.10.62: small defects ---------------------------------------------------------

import pytest


@pytest.mark.parametrize("file_type", ["symlink_file", "symlink_dir", "junction", "broken_link"])
def test_clean_warns_about_a_link_target_for_every_link_kind(file_type):
    """The warning tested "symlink", a value no manifest holds (review rank 6)."""
    from dazzlecmd_lib.core.safedel._zones import Zone, get_zone_warnings
    w = get_zone_warnings(Zone.C, {"file_type": file_type, "link_target": r"C:\target"})
    assert any(line.startswith("File type was: %s" % file_type) for line in w), w


def test_copy_first_is_not_skipped_when_free_space_cannot_be_checked(tmp_path, monkeypatch):
    """filekit answers "Cannot check disk space" with has_space False; that
    turned copy-first off as if the drive were full (earlier review row 6)."""
    import dazzle_filekit.utils.disk as disk

    def cannot(path, required, safety_margin=0.1, **k):
        return False, required, 0, "Cannot check disk space: [WinError 3] path not found"
    monkeypatch.setattr(disk, "check_disk_space", cannot)

    src = tmp_path / "src" / "a.txt"
    os.makedirs(src.parent)
    open(src, "wb").write(b"A")
    r = _store(tmp_path).trash([str(src)], copy_first=True)
    assert r.success
    assert r.entries[0].copy_first, "copy-first was skipped"
    assert not any("short of space" in w for w in r.warnings), r.warnings
    assert any("could not check" in w for w in r.warnings), r.warnings


def test_the_ramp_start_file_is_written_whole_and_closed(tmp_path, monkeypatch):
    """The ramp file was written with a plain open() (a crash mid-write leaves
    it empty) and read without closing it (earlier review row 8)."""
    import datetime
    from dazzlecmd_lib.core.safedel import _settle
    import dazzle_filekit.operations as ops

    used = []
    real = ops.atomic_write_text
    monkeypatch.setattr(ops, "atomic_write_text", lambda p, t, *a, **k: (used.append(p), real(p, t, *a, **k))[1])
    now = datetime.datetime(2026, 12, 4, tzinfo=datetime.timezone.utc)
    assert _settle.ramp_start(str(tmp_path), now) == now
    assert used and used[0].endswith(_settle.RAMP_FILE)
    assert _settle.ramp_start(str(tmp_path), now + datetime.timedelta(days=3)) == now


# -- 0.10.62: small dedups ------------------------------------------------------------

def test_copy_first_reads_each_file_twice_not_three_times(tmp_path, monkeypatch):
    """The original once and the copy once; the per-file index reuses the
    copy's digest (the copy was hashed a second time for the index)."""
    from dazzlecmd_lib.core.safedel import _copyfirst
    src = tmp_path / "src" / "proj"
    os.makedirs(src)
    for n in ("a", "b", "c"):
        open(src / n, "wb").write(n.encode())
    calls = []
    real = _copyfirst._sha256
    monkeypatch.setattr(_copyfirst, "_sha256", lambda p: (calls.append(p), real(p))[1])
    r = _store(tmp_path).trash([str(src)], copy_first=True)
    assert r.success
    assert len(calls) == 6, calls
    idx = r.entries[0].copy_first["file_index"]
    assert idx["a"]["sha256"] == real(os.path.join(r.folder_path, "content", "proj", "a"))


def test_settle_and_copy_first_share_one_hash_function(tmp_path, monkeypatch):
    from dazzlecmd_lib.core.safedel import _copyfirst, _settle
    seen = []
    monkeypatch.setattr(_copyfirst, "_sha256", lambda p: seen.append(p) or "x")
    p = tmp_path / "f"
    p.write_bytes(b"1")
    assert _settle._sha(str(p)) == "x" and seen == [str(p)]


def _copy_first_batch(tmp_path, name="a.txt"):
    src = tmp_path / "src" / name
    os.makedirs(src.parent, exist_ok=True)
    open(src, "wb").write(b"A")
    store = _store(tmp_path)
    r = store.trash([str(src)], copy_first=True)
    assert r.success
    return store, r


# -- 0.10.62: the manifest module -------------------------------------------------------

def test_a_batch_cleaned_after_settle_listed_it_is_not_recreated(tmp_path, monkeypatch):
    """settle lists before it locks. A batch removed in between came back as a
    folder holding only a manifest: the re-read found nothing, settle kept its
    stale copy, verification failed, and the flag write created the folder."""
    import datetime
    import shutil
    from dazzlecmd_lib.core.safedel import _settle
    import dazzle_filekit.locking as locking
    store, r = _copy_first_batch(tmp_path)
    real_lock = locking.exclusive_lock

    def clean_then_lock(*a, **k):             # a clean that ran just before settle locked
        if os.path.isdir(r.folder_path):
            shutil.rmtree(r.folder_path)      # (tmp_path only)
        return real_lock(*a, **k)
    monkeypatch.setattr(locking, "exclusive_lock", clean_then_lock)
    later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=25)
    rep = _settle.settle(store, now=later)
    assert not os.path.exists(r.folder_path), "the cleaned batch was recreated"
    assert [o.state for o in rep.outcomes] == ["gone"], rep.outcomes


def test_one_batch_failing_does_not_stop_settle(tmp_path, monkeypatch):
    import datetime
    from dazzlecmd_lib.core.safedel import _settle
    store, r1 = _copy_first_batch(tmp_path, "a.txt")
    import time
    time.sleep(1.1)                            # batch names have one-second resolution
    _s, r2 = _copy_first_batch(tmp_path, "b.txt")
    real_verify = _settle.verify_entry

    def verify(batch_path, entry):
        if batch_path == r1.folder_path:
            raise RuntimeError("unexpected")
        return real_verify(batch_path, entry)
    monkeypatch.setattr(_settle, "verify_entry", verify)
    later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=25)
    rep = _settle.settle(store, now=later)
    states = {o.folder: o.state for o in rep.outcomes}
    assert states == {r1.folder_name: "error", r2.folder_name: "released"}, rep.outcomes


def test_clean_waits_for_settle_and_reports_it_rather_than_racing(tmp_path):
    """remove_folder took no lock, so a clean could remove a batch settle was
    working on. Now it takes the store's lock for the step that unlists the
    batch; while settle holds it, nothing is removed and the reason is given."""
    from dazzlecmd_lib.core.safedel import _manifest
    store, r = _copy_first_batch(tmp_path)
    store.lock_timeout = 0.3
    with _manifest.store_lock(os.path.dirname(r.folder_path), timeout=1):
        assert store.remove_folder(r.folder_name, r.folder_path) is False
        assert "settled" in (store.last_remove_error or "")
    assert os.path.isdir(r.folder_path)
    assert store.remove_folder(r.folder_name, r.folder_path) is True


def test_a_manifest_is_never_written_into_a_missing_batch(tmp_path):
    from dazzlecmd_lib.core.safedel import _manifest
    import pytest as _pt
    with _pt.raises(FileNotFoundError):
        _manifest.write(str(tmp_path / "gone"), {"entries": []})
    assert not (tmp_path / "gone").exists()


def test_every_entry_field_survives_a_save_and_load(tmp_path):
    """The field list was written out twice by hand (save and load); 0.10.55
    lost the recovery marks that way."""
    import dataclasses
    from dazzlecmd_lib.core.safedel._store import TrashEntry
    e = TrashEntry(original_path="p", original_name="n", file_type="regular_file")
    values = {}
    for f in dataclasses.fields(TrashEntry):
        cur = getattr(e, f.name)
        values[f.name] = (["w"] if isinstance(cur, list) else
                          (not cur) if isinstance(cur, bool) else
                          7 if isinstance(cur, int) else
                          {"k": 1} if f.name in ("stat", "metadata", "copy_first") else
                          "v-" + f.name)
    full = TrashEntry(**values)
    assert TrashEntry.from_dict(full.to_dict()) == full
    old = TrashEntry.from_dict({"original_path": "p", "original_name": "n"})
    assert (old.file_type, old.link_count, old.content_preserved, old.warnings) == ("unknown", 1, True, [])


def test_a_volume_registry_entry_survives_a_save_and_load(tmp_path):
    from dazzlecmd_lib.core.safedel._volumes import VolumeTrashInfo, load_registry, save_registry
    info = VolumeTrashInfo(volume_serial="ABCD-1234", volume_name="Data", mount_point="D:\\",
                           trash_path="D:\.safedel-trash", last_seen="2026-12-04T06:00:00",
                           entry_count=3, is_reachable=False)
    path = str(tmp_path / "volumes.json")
    save_registry({"ABCD-1234": info}, path)
    assert load_registry(path) == {"ABCD-1234": info}
    assert VolumeTrashInfo.from_dict("X", {}).entry_count == 0


# -- 0.10.62: a run that moved nothing leaves no batch ----------------------------

def test_a_run_that_moves_nothing_leaves_no_empty_batch(tmp_path, monkeypatch):
    """Every item failed copy-first, so nothing moved, yet the claimed batch
    folder stayed (seen 2026-11-22 as batch 2026-11-22__23-02-29)."""
    from dazzlecmd_lib.core.safedel import _copyfirst
    src = tmp_path / "src" / "doc.txt"
    os.makedirs(src.parent)
    open(src, "wb").write(b"payload")
    digests = iter(["aaa", "bbb"])                    # the copy does not verify
    monkeypatch.setattr(_copyfirst, "_sha256", lambda p: next(digests))
    r = _store(tmp_path).trash([str(src)], copy_first=True)
    assert not r.success and r.staged_count == 0 and src.read_bytes() == b"payload"
    trash = tmp_path / "trash"
    batches = [d for d in os.listdir(trash) if d[:2] == "20"] if trash.exists() else []
    assert batches == [], batches
    assert r.folder_name == "" and r.folder_path == ""


def test_a_batch_with_one_item_moved_is_kept_even_when_another_failed(tmp_path, monkeypatch):
    from dazzlecmd_lib.core.safedel import _copyfirst
    os.makedirs(tmp_path / "src")
    a, b = tmp_path / "src" / "a.txt", tmp_path / "src" / "b.txt"
    a.write_bytes(b"A")
    b.write_bytes(b"B")
    real = _copyfirst._sha256
    monkeypatch.setattr(_copyfirst, "_sha256",
                        lambda p: "x" + p if os.path.basename(p) == "b.txt" and "trash" in p else real(p))
    r = _store(tmp_path).trash([str(a), str(b)], copy_first=True)
    assert r.staged_count == 1 and os.path.isdir(r.folder_path)


def test_recovery_and_copy_first_format_sizes_the_same_way():
    from dazzlecmd_lib.core.safedel import _copyfirst, _recover
    for n in (0, 1023, 1024, 5 * 1024 * 1024, 3 * 1024 ** 3):
        assert _recover._format_size(n) == _copyfirst.format_bytes(n)
