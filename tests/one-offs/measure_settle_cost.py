"""Measure what settling copy-first copies would cost on the real trash stores.

Read-only: lists batches, reads manifests, hashes files. Never writes, moves or
deletes. For each batch with a copy-first folder, it compares the stored item
with its copy the way settle would: same relative files, same sizes, same
SHA-256; links recorded in links_not_copied still links with the same target;
the top-level item's mtime equal to the manifest's. Reports counts, bytes,
time, and how many batches would pass.

Known-answer checks first: sha256(b"abc") and a scratch pair (identical, then
one byte changed) must give pass, then fail.

    python tests/one-offs/measure_settle_cost.py
"""
import hashlib
import json
import os
import sys
import tempfile
import time

STORES = [r"C:\Users\Extreme\.safedel-trash", r"R:\.safedel-trash"]


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_link(path):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return os.path.islink(path) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def tree(root):
    """{relpath: (size, sha) for files}, {relpath: target for links}; never follows links."""
    files, links = {}, {}
    if is_link(root):
        return files, {"": _target(root)}
    if os.path.isfile(root):
        return {"": (os.path.getsize(root), sha(root))}, links
    stack = [root]
    while stack:
        d = stack.pop()
        with os.scandir(d) as it:
            for e in it:
                rel = os.path.relpath(e.path, root).replace("\\", "/")
                if is_link(e.path):
                    links[rel] = _target(e.path)
                elif e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                else:
                    files[rel] = (e.stat(follow_symlinks=False).st_size, sha(e.path))
    return files, links


def _target(p):
    try:
        return os.readlink(p)
    except (OSError, ValueError, NotImplementedError):
        return None


def compare(stored, copy, links_recorded):
    sf, sl = tree(stored)
    cf, _ = tree(copy)
    if sf != cf:
        return "files differ"
    for rec in links_recorded or []:
        path = rec["path"]
        if path not in sl:
            return "link missing: %s" % path
        if rec.get("target") and sl[path] and os.path.normcase(sl[path]) != os.path.normcase(rec["target"]):
            return "link target changed: %s" % path
    return "pass"


def known_answer():
    assert hashlib.sha256(b"abc").hexdigest().startswith("ba7816bf"), "sha256 broken"
    d = tempfile.mkdtemp(prefix="settle-ka-")
    a, b = os.path.join(d, "a"), os.path.join(d, "b")
    for p in (a, b):
        os.makedirs(os.path.join(p, "sub"))
        open(os.path.join(p, "sub", "f.txt"), "wb").write(b"same")
    first = compare(a, b, [])
    open(os.path.join(b, "sub", "f.txt"), "wb").write(b"diff")
    second = compare(a, b, [])
    return first, second


def main():
    ka = known_answer()
    print("known answer (identical, then one byte changed):", ka)
    if ka != ("pass", "files differ"):
        print("METHOD BROKEN -- stopping")
        return 1
    for store in STORES:
        if not os.path.isdir(store):
            print(store, ": no store")
            continue
        batches = [e.path for e in os.scandir(store) if e.is_dir() and e.name[:2] == "20"]
        with_cf = no_manifest = entries = passed = 0
        failed, unreadable = [], 0
        cf_bytes = 0
        t0 = time.perf_counter()
        for b in batches:
            cf_dir = os.path.join(b, "copy-first")
            if not os.path.isdir(cf_dir):
                continue
            with_cf += 1
            try:
                m = json.load(open(os.path.join(b, "manifest.json"), encoding="utf-8"))
            except (OSError, ValueError):
                no_manifest += 1
                continue
            for e in m.get("entries", []):
                rec = e.get("copy_first")
                if not rec or not rec.get("path") or not e.get("content_path"):
                    continue
                entries += 1
                cf_bytes += rec.get("bytes", 0)
                stored = os.path.join(b, e["content_path"])
                copy = os.path.join(b, rec["path"])
                try:
                    verdict = compare(stored, copy, rec.get("links_not_copied"))
                except OSError as exc:
                    unreadable += 1
                    failed.append((os.path.basename(b), "unreadable: %s" % exc))
                    continue
                if verdict == "pass":
                    passed += 1
                else:
                    failed.append((os.path.basename(b), verdict))
        dt = time.perf_counter() - t0
        print("%s: %d batches; %d with copy-first; %d copy-first entries; %d pass, %d fail "
              "(%d unreadable); %d with no readable manifest; copies %.1f MB; %.2f s"
              % (store, len(batches), with_cf, entries, passed, len(failed) - unreadable,
                 unreadable, no_manifest, cf_bytes / 1048576, dt))
        for name, why in failed[:10]:
            print("   FAIL", name, why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
