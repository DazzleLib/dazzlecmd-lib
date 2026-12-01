"""Release copy-first copies whose stored item is verified identical (one-off, 2026-12-01).

The maintainer asked to clear copy-first's extra copies before other work: a
copy is redundant once the moved item it duplicates is verified. This is the
hand-run form of the settle design's verify-and-release step
(2026-11-28__00-05-42__dev-workflow-process__safedel-settle-copies-and-scheduled-cleanup.md).

Default is a dry run: it lists, per batch, PASS (would release), KEEP (and why),
and the bytes. --apply releases PASS copies only:
  - the copy is compared with the stored item: same relative files, sizes and
    SHA-256; every recorded link still a link with the same target; the stored
    top-level item's mtime equal to the manifest's record;
  - a batch whose stored item is missing is KEPT (it may be the only copy),
    even if marked recovered -- those are for a person to decide;
  - copy-first/ must be a real folder (never a link); removal never enters a
    link and clears read-only flags; the manifest records released_at, and is
    written back as raw JSON so no other field is lost.

    python tests/one-offs/release_verified_copies.py [--store PATH ...] [--apply]

With no --store, both real stores are examined.
"""
import argparse
import datetime
import json
import os
import shutil
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure_settle_cost import compare, is_link  # noqa: E402  (same comparison as the probe)

REAL_STORES = [r"C:\Users\Extreme\.safedel-trash", r"R:\.safedel-trash"]


def _top_mtime_matches(stored, entry):
    rec = ((entry.get("metadata") or {}).get("timestamps") or {})
    want = rec.get("modified")
    if want is None:
        return True, "no recorded mtime"
    try:
        have = os.lstat(stored).st_mtime
    except OSError as exc:
        return False, "cannot stat stored item: %s" % exc
    # The record may be a float or an ISO string; compare to the second.
    if isinstance(want, (int, float)):
        return abs(have - float(want)) < 1.0, "mtime %s vs %s" % (have, want)
    try:
        w = datetime.datetime.fromisoformat(str(want)).timestamp()
        return abs(have - w) < 1.0, "mtime %s vs %s" % (have, want)
    except ValueError:
        return True, "unparsed recorded mtime"


def judge_batch(batch):
    cf = os.path.join(batch, "copy-first")
    mpath = os.path.join(batch, "manifest.json")
    if is_link(cf):
        return "KEEP", "copy-first is a link", 0
    try:
        manifest = json.load(open(mpath, encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return "KEEP", "manifest unreadable: %s" % exc, 0
    size = 0
    for e in manifest.get("entries", []):
        rec = e.get("copy_first")
        if not rec or not rec.get("path"):
            continue
        size += rec.get("bytes", 0)
        stored = os.path.join(batch, e.get("content_path") or "")
        copy = os.path.join(batch, rec["path"])
        if not e.get("content_path") or not os.path.lexists(stored):
            return "KEEP", "stored item missing for %s (a person decides)" % e.get("original_name"), size
        if not os.path.lexists(copy):
            return "KEEP", "copy missing for %s" % e.get("original_name"), size
        try:
            verdict = compare(stored, copy, rec.get("links_not_copied"))
        except OSError as exc:
            return "KEEP", "unreadable: %s" % exc, size
        if verdict != "pass":
            return "KEEP", "%s: %s" % (e.get("original_name"), verdict), size
        ok, why = _top_mtime_matches(stored, e)
        if not ok:
            return "KEEP", "%s: top-level time changed (%s)" % (e.get("original_name"), why), size
    return "PASS", "", size


def _writable_and_retry(func, target, _exc):
    os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    func(target)


def links_inside(cf):
    """Every link or reparse point at any depth under cf (never entered)."""
    found = []
    stack = [cf]
    while stack:
        d = stack.pop()
        with os.scandir(d) as it:
            for e in it:
                if is_link(e.path):
                    found.append(e.path)
                elif e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
    return found


def release(batch):
    cf = os.path.join(batch, "copy-first")
    if is_link(cf) or not os.path.isdir(cf):
        raise OSError("refusing: copy-first is not a real folder: %s" % cf)
    # The maintainer's condition: nothing removed may be reached through a
    # link. copy-first must physically sit inside its batch, and hold no link
    # or reparse point at any depth (copy-first records links, never copies them).
    real_cf = os.path.normcase(os.path.realpath(cf))
    real_batch = os.path.normcase(os.path.realpath(batch))
    if not real_cf.startswith(real_batch + os.sep):
        raise OSError("refusing: copy-first resolves outside its batch: %s" % real_cf)
    inside = links_inside(cf)
    if inside:
        raise OSError("refusing: copy-first holds %d link(s), first %s" % (len(inside), inside[0]))
    if sys.version_info >= (3, 12):
        shutil.rmtree(cf, onexc=_writable_and_retry)
    else:
        shutil.rmtree(cf, onerror=_writable_and_retry)
    mpath = os.path.join(batch, "manifest.json")
    manifest = json.load(open(mpath, encoding="utf-8"))
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for e in manifest.get("entries", []):
        if e.get("copy_first"):
            e["copy_first"]["released_at"] = now
            e["copy_first"]["released_by"] = "release_verified_copies.py (one-off)"
    tmp = mpath + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    os.replace(tmp, mpath)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", action="append")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--batch", help="act on this one batch only")
    args = ap.parse_args(argv)
    total_pass = total_keep = 0
    for store in args.store or REAL_STORES:
        if not os.path.isdir(store):
            print("%s: no store" % store)
            continue
        print("== %s" % store)
        for name in sorted(os.listdir(store)):
            batch = os.path.join(store, name)
            if not os.path.isdir(os.path.join(batch, "copy-first")):
                continue
            if args.batch and name != args.batch:
                continue
            verdict, why, size = judge_batch(batch)
            if verdict == "PASS":
                total_pass += size
                action = "released" if args.apply else "would release"
                if not args.apply:
                    try:                         # the link scan, in the dry run too
                        if links_inside(os.path.join(batch, "copy-first")):
                            action = "would REFUSE: a link inside copy-first"
                    except OSError as exc:
                        action = "would REFUSE: %s" % exc
                if args.apply:
                    try:
                        release(batch)
                    except OSError as exc:
                        total_pass -= size
                        total_keep += size
                        print("  REFUSED %-21s %8.1f MB  %s" % (name, size / 1048576, exc))
                        continue
                print("  PASS %-24s %8.1f MB  %s" % (name, size / 1048576, action))
            else:
                total_keep += size
                print("  KEEP %-24s %8.1f MB  %s" % (name, size / 1048576, why))
    print("total: %.1f MB %s, %.1f MB kept" % (total_pass / 1048576,
          "released" if args.apply else "would be released", total_keep / 1048576))
    return 0


if __name__ == "__main__":
    sys.exit(main())
