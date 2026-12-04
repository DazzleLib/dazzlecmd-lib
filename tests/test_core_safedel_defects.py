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
