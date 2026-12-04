"""Settle: copy-first copies released once the moved item is proven identical (#8).

Every test builds its own store under tmp_path (rule 1b: nothing here can reach
a real trash store). Time is passed in, never waited for.
"""
import datetime
import json
import os
import sys

import pytest

import dazzlecmd_lib.core.safedel as sd
from dazzlecmd_lib.core.safedel import _settle

WINDOWS = sys.platform == "win32"
UTC = datetime.timezone.utc


def _store(tmp_path):
    return sd.TrashStore(store_path=str(tmp_path / "trash"), registry_path=str(tmp_path / "r.json"))


def _write(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _dir_link(target, link):
    if WINDOWS:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(str(target), str(link), target_is_directory=True)


def _stage(store, path):
    r = store.trash([str(path)], copy_first=True)
    assert r.success, r.errors
    return r


def _later(hours=25):
    return datetime.datetime.now(UTC) + datetime.timedelta(hours=hours)


def _manifest(r):
    return json.load(open(os.path.join(r.folder_path, "manifest.json"), encoding="utf-8"))


def _cf(r):
    return os.path.isdir(os.path.join(r.folder_path, "copy-first"))


def _stored(r):
    e = [e for e in _manifest(r)["entries"] if e.get("copy_first")][0]
    return os.path.join(r.folder_path, e["content_path"])


def _rec(r):
    return [e["copy_first"] for e in _manifest(r)["entries"] if e.get("copy_first")][0]


def test_a_copy_is_kept_before_the_window(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    rep = _settle.settle(store, now=datetime.datetime.now(UTC))
    assert _cf(r) and [o.state for o in rep.outcomes] == ["not-due"]


def test_after_the_window_a_matching_copy_is_released_and_recorded(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "d" / "a.txt", b"A"))
    stored = _stored(r)
    before = open(stored, "rb").read()
    rep = _settle.settle(store, now=_later())
    assert [o.state for o in rep.outcomes] == ["released"]
    assert not _cf(r)
    assert _rec(r).get("released_at") and _rec(r).get("verified") is True
    assert open(stored, "rb").read() == before                 # the stored item is untouched


def test_a_changed_file_keeps_the_copy_and_flags_the_batch(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "d" / "a.txt", b"A"))
    open(_stored(r), "wb").write(b"CHANGED")
    rep = _settle.settle(store, now=_later())
    assert rep.outcomes[0].state == "flagged" and "differ" in rep.outcomes[0].reason
    assert _cf(r) and "differ" in _rec(r)["settle_flag"]["reason"]
    # a flagged batch is not re-verified on the next run
    assert _settle.settle(store, now=_later()).outcomes[0].reason.startswith("already flagged")


def test_a_changed_top_level_time_keeps_the_copy(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt", b"A"))
    stored = os.path.join(r.folder_path, "content", "a.txt")
    os.utime(stored, (1_000_000_000, 1_000_000_000))
    rep = _settle.settle(store, now=_later())
    assert rep.outcomes[0].state == "flagged" and "modified time" in rep.outcomes[0].reason
    assert _cf(r)


def test_a_link_with_a_changed_target_keeps_the_copy(tmp_path):
    store = _store(tmp_path)
    t1, t2 = tmp_path / "t1", tmp_path / "t2"
    t1.mkdir(); t2.mkdir()
    src = tmp_path / "src" / "d"
    _write(src / "f.txt")
    _dir_link(t1, src / "link")
    r = _stage(store, src)
    stored_link = os.path.join(r.folder_path, "content", "d", "link")
    os.rmdir(stored_link) if WINDOWS else os.unlink(stored_link)   # removes the link only
    _dir_link(t2, stored_link)
    rep = _settle.settle(store, now=_later())
    assert rep.outcomes[0].state == "flagged" and "points elsewhere" in rep.outcomes[0].reason
    assert _cf(r) and os.path.isdir(t1) and os.path.isdir(t2)


def test_a_missing_stored_item_releases_only_when_marked_recovered(tmp_path):
    store = _store(tmp_path)
    r1 = _stage(store, _write(tmp_path / "src" / "one.txt"))
    os.remove(os.path.join(r1.folder_path, "content", "one.txt"))
    assert _settle.settle(store, now=_later()).outcomes[0].state == "flagged"
    assert _cf(r1)

    r2 = _stage(store, _write(tmp_path / "src2" / "two.txt"))
    os.remove(os.path.join(r2.folder_path, "content", "two.txt"))
    m = _manifest(r2)
    m["entries"][0]["recovered_at"] = "2026-12-01T00:00:00+00:00"
    json.dump(m, open(os.path.join(r2.folder_path, "manifest.json"), "w", encoding="utf-8"))
    rep = _settle.settle(store, now=_later())
    assert {o.folder: o.state for o in rep.outcomes}[r2.folder_name] == "released"
    assert not _cf(r2)


def test_a_link_planted_inside_the_copy_is_refused_and_its_target_untouched(tmp_path):
    store = _store(tmp_path)
    precious = tmp_path / "precious"
    _write(precious / "keep.txt", b"KEEP")
    src = tmp_path / "src" / "d"
    _write(src / "f.txt")
    r = _stage(store, src)
    # the same link in the stored item and the copy, so only the link scan can stop it
    _dir_link(precious, os.path.join(r.folder_path, "content", "d", "planted"))
    _dir_link(precious, os.path.join(r.folder_path, "copy-first", "d", "planted"))
    rep = _settle.settle(store, now=_later())
    assert rep.outcomes[0].state == "flagged" and "holds a link" in rep.outcomes[0].reason
    assert (precious / "keep.txt").read_bytes() == b"KEEP" and _cf(r)


def test_a_busy_lock_makes_the_lazy_pass_skip(tmp_path):
    from dazzle_filekit.locking import exclusive_lock
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    with exclusive_lock(str(tmp_path / "trash" / _settle.LOCK_NAME), timeout=1):
        rep = _settle.settle(store, now=_later(), lazy=True)
    assert [o.state for o in rep.outcomes] == ["busy"] and _cf(r)
    assert _settle.settle(store, now=_later(), lazy=True).outcomes[0].state == "released"


def test_the_time_cap_defers_the_rest_and_nothing_waits_forever(tmp_path):
    store = _store(tmp_path)
    rs = [_stage(store, _write(tmp_path / ("s%d" % i) / "a.txt", b"x" * (i + 1))) for i in range(3)]
    tick = iter(range(1000))
    clock = lambda: next(tick) * 10.0                       # each call 10 s later
    for run in range(3):
        rep = _settle.settle(store, now=_later(), cap_seconds=1, clock=clock)
        assert len(rep.of("released")) == 1                 # at least one per run
    assert not any(_cf(r) for r in rs)


def test_the_lazy_pass_leaves_a_large_copy_for_the_settle_verb(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "big.bin", b"z" * 2048))
    rep = _settle.settle(store, now=_later(), lazy=True, max_bytes=1024)
    assert rep.outcomes[0].state == "deferred-too-big" and _cf(r)
    assert _settle.settle(store, now=_later()).outcomes[0].state == "released"


def test_an_interrupted_release_is_finished_on_the_next_run(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    m = _manifest(r)
    for e in m["entries"]:
        if e.get("copy_first"):
            e["copy_first"]["release_intent"] = "2026-12-01T00:00:00+00:00"
    json.dump(m, open(os.path.join(r.folder_path, "manifest.json"), "w", encoding="utf-8"))
    import shutil
    shutil.rmtree(os.path.join(r.folder_path, "copy-first"))     # the crash happened after removal
    rep = _settle.settle(store, now=datetime.datetime.now(UTC))   # even before the window
    assert rep.outcomes[0].state == "released" and _rec(r).get("released_at")
    assert "release_intent" not in _rec(r)


def test_a_dry_run_changes_nothing(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    before = open(os.path.join(r.folder_path, "manifest.json"), "rb").read()
    rep = _settle.settle(store, now=_later(), dry_run=True)
    assert rep.outcomes[0].reason == "would release" and _cf(r)
    assert open(os.path.join(r.folder_path, "manifest.json"), "rb").read() == before


# -- the window (U5) ------------------------------------------------------------

RAMP = {"start_hours": 24.0, "floor_hours": 2.0, "step_hours_per_day": 1.0}


@pytest.mark.parametrize("day, hours", [(0, 24), (10, 14), (22, 2), (30, 2)])
def test_the_window_steps_down_an_hour_a_day_to_two(day, hours):
    assert _settle.window_hours_for(day, RAMP) == hours


def test_a_zero_start_settles_at_once():
    assert _settle.window_hours_for(0, dict(RAMP, start_hours=0)) == 0


def test_staging_records_a_utc_release_time(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    t = datetime.datetime.fromisoformat(_rec(r)["release_after"])
    assert t.utcoffset() == datetime.timedelta(0)
    assert os.path.isfile(tmp_path / "trash" / _settle.RAMP_FILE)


def _set_release_after(r, when):
    m = _manifest(r)
    for e in m["entries"]:
        if e.get("copy_first"):
            e["copy_first"]["release_after"] = when.isoformat()
    json.dump(m, open(os.path.join(r.folder_path, "manifest.json"), "w", encoding="utf-8"))


def test_a_shorter_setting_never_shortens_a_pending_batch(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    _set_release_after(r, datetime.datetime.now(UTC) + datetime.timedelta(hours=20))
    rep = _settle.settle(store, now=_later(5), settings=dict(RAMP, start_hours=1, floor_hours=1))
    assert rep.outcomes[0].state == "not-due" and _cf(r)       # the recorded 20 h beats today's 1 h setting


def test_a_longer_setting_lengthens_a_pending_batch(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    _set_release_after(r, datetime.datetime.now(UTC) + datetime.timedelta(hours=1))
    rep = _settle.settle(store, now=_later(5), settings=dict(RAMP, start_hours=48, floor_hours=48))
    assert rep.outcomes[0].state == "not-due"                  # the current 48 h window wins


def test_an_implausible_future_release_time_is_clamped(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    _set_release_after(r, datetime.datetime(2099, 1, 1, tzinfo=UTC))
    rep = _settle.settle(store, now=_later(25), settings=RAMP)
    assert rep.outcomes[0].state == "released"


def test_an_older_batch_without_a_release_time_gets_the_longest_window(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "a.txt"))
    m = _manifest(r)
    for e in m["entries"]:
        (e.get("copy_first") or {}).pop("release_after", None)
    json.dump(m, open(os.path.join(r.folder_path, "manifest.json"), "w", encoding="utf-8"))
    assert _settle.settle(store, now=_later(23), settings=RAMP).outcomes[0].state == "not-due"
    assert _settle.settle(store, now=_later(25), settings=RAMP).outcomes[0].state == "released"


# -- per-file record (U6) -------------------------------------------------------

def test_a_new_copy_record_carries_each_files_hash_size_and_time(tmp_path):
    store = _store(tmp_path)
    src = tmp_path / "src" / "d"
    _write(src / "a.txt", b"A")
    _write(src / "sub" / "b.txt", b"BB")
    r = _stage(store, src)
    idx = _rec(r)["file_index"]
    assert set(idx) == {"a.txt", "sub/b.txt"}
    assert idx["sub/b.txt"]["size"] == 2 and len(idx["sub/b.txt"]["sha256"]) == 64
    assert isinstance(idx["a.txt"]["mtime_ns"], int)


def test_a_damaged_copy_still_verifies_against_the_record(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "d" / "a.txt", b"A"))
    copy_file = [os.path.join(dp, f) for dp, _, fs in os.walk(os.path.join(r.folder_path, "copy-first")) for f in fs][0]
    open(copy_file, "wb").write(b"DAMAGED")
    assert _settle.settle(store, now=_later()).outcomes[0].state == "released"


def test_a_changed_inner_file_time_keeps_the_copy(tmp_path):
    store = _store(tmp_path)
    src = tmp_path / "src" / "d"
    _write(src / "a.txt", b"A")
    _write(src / "sub" / "b.txt", b"B")
    r = _stage(store, src)
    os.utime(os.path.join(_stored(r), "sub", "b.txt"), (1_000_000_000, 1_000_000_000))
    rep = _settle.settle(store, now=_later())
    assert rep.outcomes[0].state == "flagged" and "sub/b.txt" in rep.outcomes[0].reason


def test_an_older_record_without_an_index_falls_back_to_the_copy(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "d" / "a.txt", b"A"))
    m = _manifest(r)
    for e in m["entries"]:
        (e.get("copy_first") or {}).pop("file_index", None)
    json.dump(m, open(os.path.join(r.folder_path, "manifest.json"), "w", encoding="utf-8"))
    open(_stored(r), "wb").write(b"CHANGED")
    rep = _settle.settle(store, now=_later())
    assert rep.outcomes[0].state == "flagged" and "differ from the copy" in rep.outcomes[0].reason


# -- space-aware copies (U7) ----------------------------------------------------

def test_low_free_space_skips_the_copies_and_names_the_drive(tmp_path, monkeypatch):
    from dazzlecmd_lib.core.safedel import _store
    monkeypatch.setattr(_store, "disk_space_state",
                        lambda probe, need: ("short", "low") if need > 0 else ("ok", None))
    store = _store_mod = _store.TrashStore(store_path=str(tmp_path / "trash"), registry_path=str(tmp_path / "r.json"))
    f = _write(tmp_path / "src" / "a.txt", b"A")
    r = store.trash([str(f)], copy_first=True)
    assert r.success and not f.exists()                       # still moved
    assert r.entries[0].copy_first is None and not _cf(r)
    drive = os.path.splitdrive(str(tmp_path))[0] or str(tmp_path / "trash")
    assert any("copy-first skipped" in w and drive in w for w in r.warnings), r.warnings


def test_a_same_drive_delete_no_longer_warns_on_space(tmp_path, monkeypatch):
    from dazzlecmd_lib.core.safedel import _store
    calls = []
    monkeypatch.setattr(_store, "check_disk_space", lambda probe, need: calls.append(need) or "low")
    store = _store.TrashStore(store_path=str(tmp_path / "trash"), registry_path=str(tmp_path / "r.json"))
    f = _write(tmp_path / "src" / "a.txt", b"A")
    r = store.trash([str(f)], copy_first=False)
    assert r.success and not any("low" == w for w in r.warnings)
    assert calls == []                                       # a rename needs no space check


# -- the person's controls (U8) -------------------------------------------------

def _flagged_batch(tmp_path):
    store = _store(tmp_path)
    r = _stage(store, _write(tmp_path / "src" / "d" / "a.txt", b"A"))
    open(_stored(r), "wb").write(b"CHANGED")
    assert _settle.settle(store, now=_later()).outcomes[0].state == "flagged"
    return store, r


def test_acknowledging_a_flag_keeps_the_copy_and_stops_rechecking(tmp_path):
    store, r = _flagged_batch(tmp_path)
    assert _settle.acknowledge(store, r.folder_name) is True
    assert "settle_flag" not in _rec(r) and _rec(r).get("settle_acknowledged_at")
    assert _settle.settle(store, now=_later()).outcomes == [] and _cf(r)
    assert _settle.acknowledge(store, r.folder_name) is False      # nothing left to acknowledge


def test_the_off_switch_is_read_from_the_config():
    assert _settle.settle_enabled({}) is True
    assert _settle.settle_enabled({"copy_first": {"settle": "off"}}) is False


def test_list_and_status_show_a_flagged_batch(tmp_path, capsys):
    from dazzlecmd_lib.core.safedel import cmd_list, cmd_status
    store, r = _flagged_batch(tmp_path)
    capsys.readouterr()
    cmd_list(store, positional_args=[])
    out = capsys.readouterr().out
    assert "COPY KEPT, settle flagged it" in out and r.folder_name in out
    cmd_status(store)
    assert "Copies kept by settle (flagged): 1" in capsys.readouterr().out
