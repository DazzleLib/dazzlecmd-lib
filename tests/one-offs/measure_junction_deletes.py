"""Measure: do common deleting tools delete THROUGH a junction inside a tree?

Goal slice U12 (2026-12-01 goal, safedel settle/tidy/measurement). Sizes the
command guard's planned link check: only tools that follow a junction need it.

Everything happens inside one fresh temp folder. For each tool: build
tree/ (a file, plus a junction tree/link -> target/), target/ holding keep.txt,
then run the tool on tree/ and record whether target/keep.txt survived.

Control arm, designed to fail: a deletion that follows links on purpose
(os.walk(followlinks=True) removing files). It MUST empty the target; if it
does not, the method is broken and no other row is trusted.

    python tests/one-offs/measure_junction_deletes.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = tempfile.mkdtemp(prefix="junction-deletes-")


def make(case):
    base = os.path.join(ROOT, case)
    tree, target = os.path.join(base, "tree"), os.path.join(base, "target")
    os.makedirs(tree)
    os.makedirs(target)
    open(os.path.join(tree, "own.txt"), "w").write("own")
    open(os.path.join(target, "keep.txt"), "w").write("KEEP")
    import _winapi
    _winapi.CreateJunction(target, os.path.join(tree, "link"))
    return base, tree, target


def follow_links_delete(tree):              # the control: follows links on purpose
    for root, dirs, files in os.walk(tree, followlinks=True):
        for f in files:
            os.remove(os.path.join(root, f))


def run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode
    except FileNotFoundError:
        return "absent"


def tools():
    bash = shutil.which("bash")
    yield "control: os.walk(followlinks=True)", lambda t, b: follow_links_delete(t)
    yield "shutil.rmtree (Python %d.%d)" % sys.version_info[:2], lambda t, b: shutil.rmtree(t)
    if bash:
        yield "rm -rf (Git Bash)", lambda t, b: run([bash, "-c", 'rm -rf "%s"' % t.replace("\\", "/")])
    yield "Remove-Item -Recurse -Force (pwsh 7)", lambda t, b: run(
        ["pwsh", "-NoProfile", "-Command", "Remove-Item -Recurse -Force -LiteralPath '%s'" % t])
    yield "Remove-Item -Recurse -Force (Windows PowerShell 5.1)", lambda t, b: run(
        ["powershell", "-NoProfile", "-Command", "Remove-Item -Recurse -Force -LiteralPath '%s'" % t])
    yield "cmd rd /s /q", lambda t, b: run(["cmd", "/c", "rd", "/s", "/q", t])
    yield "robocopy <empty> tree /MIR", lambda t, b: run(
        ["robocopy", os.path.join(b, "empty"), t, "/MIR", "/NJH", "/NJS", "/NFL", "/NDL"])


def main():
    if os.name != "nt":
        print("Windows only (junctions)")
        return 1
    rows = []
    for i, (name, fn) in enumerate(tools()):
        base, tree, target = make("case%02d" % i)
        os.makedirs(os.path.join(base, "empty"))
        try:
            rc = fn(tree, base)
        except Exception as exc:                    # record, never hide
            rc = "raised %s" % type(exc).__name__
        kept = os.path.isfile(os.path.join(target, "keep.txt"))
        tree_gone = not os.path.lexists(tree) or not os.listdir(tree)
        rows.append((name, kept, tree_gone, rc))
    control = rows[0]
    print("root: %s" % ROOT)
    print("%-55s %-14s %-10s %s" % ("tool", "target kept?", "tree gone?", "exit"))
    for name, kept, gone, rc in rows:
        print("%-55s %-14s %-10s %s" % (name, "KEPT" if kept else "DELETED", gone, rc))
    if control[1]:
        print("METHOD BROKEN: the control did not delete through the junction")
        return 1
    print("control deleted through the junction, as designed: the method can see it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
