"""Known-answer run of release_verified_copies.py on a scratch store (rule 1b: tmp only).

Three batches: a clean folder (must be released), a folder whose stored file is
altered after staging (must be kept), and a batch whose stored item is removed
(must be kept). Then checks the stored items are untouched by --apply.
"""
import os
import shutil
import subprocess
import sys
import tempfile

from dazzlecmd_lib.core.safedel import TrashStore

HERE = os.path.dirname(os.path.abspath(__file__))
root = tempfile.mkdtemp(prefix="release-check-")
store = TrashStore(store_path=os.path.join(root, "trash"), registry_path=os.path.join(root, "r.json"))
work = os.path.join(root, "work")


def make(name, files):
    d = os.path.join(work, name)
    for rel, data in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(data)
    return d


r_clean = store.trash([make("clean", {"a.txt": b"A", "sub/b.txt": b"B"})], copy_first=True)
r_bad = store.trash([make("altered", {"a.txt": b"A"})], copy_first=True)
r_gone = store.trash([make("gone", {"a.txt": b"A"})], copy_first=True)
assert r_clean.success and r_bad.success and r_gone.success

r_link = store.trash([make("linked", {"a.txt": b"A"})], copy_first=True)
assert r_link.success
precious = os.path.join(root, "precious")
os.makedirs(precious)
open(os.path.join(precious, "keep.txt"), "wb").write(b"KEEP")
planted = os.path.join(r_link.folder_path, "copy-first", "linked", "planted")
if os.name == "nt":
    import _winapi
    _winapi.CreateJunction(precious, planted)
else:
    os.symlink(precious, planted)
# The stored item must match the copy for the batch to reach release at all:
# plant the same junction there, so only the link scan can stop it.
stored_planted = os.path.join(r_link.folder_path, "content", "linked", "planted")
if os.name == "nt":
    _winapi.CreateJunction(precious, stored_planted)
else:
    os.symlink(precious, stored_planted)

open(os.path.join(r_bad.folder_path, "content", "altered", "a.txt"), "wb").write(b"CHANGED")
shutil.rmtree(os.path.join(r_gone.folder_path, "content", "gone"))

script = os.path.join(HERE, "release_verified_copies.py")
dry = subprocess.run([sys.executable, script, "--store", os.path.join(root, "trash")],
                     capture_output=True, text=True).stdout
print(dry)
app = subprocess.run([sys.executable, script, "--store", os.path.join(root, "trash"), "--apply"],
                     capture_output=True, text=True).stdout
print(app)

cf = lambda r: os.path.isdir(os.path.join(r.folder_path, "copy-first"))
results = {
    "clean released": not cf(r_clean),
    "clean stored item intact": open(os.path.join(r_clean.folder_path, "content", "clean", "sub", "b.txt"), "rb").read() == b"B",
    "altered kept": cf(r_bad),
    "gone kept": cf(r_gone),
    "linked copy refused": cf(r_link) and "REFUSED" in app,
    "precious untouched": open(os.path.join(precious, "keep.txt"), "rb").read() == b"KEEP",
    "dry run released nothing": "would release" in dry and "released" not in dry.replace("would be released", "").replace("would release", ""),
}
for k, v in results.items():
    print("%-28s %s" % (k, "OK" if v else "FAIL"))
sys.exit(0 if all(results.values()) else 1)
