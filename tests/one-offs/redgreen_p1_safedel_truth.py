"""Red-green audit for P1 (safedel tells the truth), run on a COPY.

A test written after the code was born green and has never shown it can fail.
This script reverts one behaviour at a time and records which of the new
tests go red. A behaviour whose reversion turns nothing red is not pinned.

Safety:
- The real source is never modified. The engine (dazzlecmd_lib/), the CLI
  (safedel.py + its _lib/) and the new tests are copied into a fresh temp
  folder; every mutation is applied to the copy, and pytest runs against the
  copy only (PYTHONPATH and cwd point at it). An interrupted run leaves the
  real tree exactly as it was.
- The tests themselves are rule-1b safe under mutation: stores live under
  tmp_path with an explicit registry, and every test asserting a refusal
  replaces the functions that move, delete, copy or create with ones that
  raise. That is what makes it safe to switch guards off here.
- Nothing is deleted by this script; the temp folder is left in place and
  its path printed.

Usage:  python tests/one-offs/redgreen_p1_safedel_truth.py [name-substring]
Writes the report to stdout; exit 1 if any behaviour is unpinned (apart from
those marked as covered by a second layer, which are audited by a paired
mutation).
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
TOOL_DIR = os.environ.get(
    "SAFEDEL_TOOL_DIR",
    r"C:\code\dazzlecmd\github\src\dazzlecmd\projects\core\safedel")

SD = "lib/dazzlecmd_lib/core/safedel/"
CLI = "tool/safedel.py"
WT = "wt/worktree_teardown.py"
WT_DIR = os.environ.get(
    "WORKTREE_TEARDOWN_DIR",
    r"C:\code\dazzlecmd\github\src\dazzlecmd\projects\dazzletools\worktree-teardown")

# (name, [(file, old, new), ...], note)
MUTATIONS = [
    ("console: trust isatty on Windows again (the 2026-11-17 bug)",
     [(SD + "_console.py", 'if platform != "win32":', "if True:")], ""),
    ("console: MSYS pty pipe not recognised",
     [(SD + "_console.py", "return is_msys_pty_name(pipe_name(handle))", "return False")], ""),
    ("scopes: any word after --yes is read as scopes (swallows a path)",
     [(SD + "_scopes.py", "    if all(known):\n        return \"all\"", "    if True:\n        return \"all\"")], ""),
    ("scopes: a mistyped scope list is treated as a path",
     [(SD + "_scopes.py", '        return "some"', '        return "none"')], ""),
    ("verdict: a refusal is not reported first",
     [(SD + "_verdict.py", 'if getattr(result, "refused", False):', "if False:")], ""),
    ("verdict: a failed post-condition is ignored",
     [(SD + "_verdict.py", "    if post:\n", "    if False:\n")], ""),
    ("verdict: errors with clean counts read as STAGED",
     [(SD + "_verdict.py", "if staged and not not_staged and not errors:", "if staged and not not_staged:")], ""),
    ("verdict: the line is not flattened to one line",
     [(SD + "_verdict.py", 'detail = " ".join(str(detail).split())', "detail = str(detail)")], ""),
    ("plan: same-name batch is not refused",
     [(SD + "_store.py", "        if clashes:\n", "        if False:\n")], ""),
    ("plan: names compared case-sensitively",
     [(SD + "_store.py", 'return unicodedata.normalize("NFC", name).casefold()', 'return unicodedata.normalize("NFC", name)')], ""),
    ("plan: a known link's destination is not refused (the incident)",
     [(SD + "_store.py", "hits = links_pointing_at(item.path, self.junction_registry_path)", "hits = []")], ""),
    ("junctions: only the nearest enclosing repo is read",
     [(SD + "_junctions.py", "            repos.append(current)\n", "            return [current]\n")], ""),
    ("junctions: a relative gitdir is dropped",
     [(SD + "_junctions.py", "        if not os.path.isabs(gitdir):\n", "        if False:\n")], ""),
    ("plan: wrong delete-through scope for the link type is accepted",
     [(SD + "_store.py", "            if is_j and want_s and not want_j:\n", "            if False:\n"),
      (SD + "_store.py", "            if is_s and want_j and not want_s:\n", "            if False:\n")], ""),
    ("plan: a delete-through scope that matches nothing is accepted",
     [(SD + "_store.py", "        if want_j and not used_j and not plan.refusals:\n", "        if False:\n")], ""),
    ("plan: delete-through scope does not stage the target",
     [(SD + "_store.py", "            if (is_j and want_j) or (is_s and want_s):\n", "            if False:\n")], ""),
    ("plan: all paths missing is not a refusal",
     [(SD + "_store.py", "        if not existing:\n            plan.refusals.append(", "        if False:\n            plan.refusals.append(")], ""),
    ("plan: a store path that is not absolute is accepted",
     [(SD + "_store.py", "        if not is_usable_store_root(plan.store_path):\n            plan.refusals.append(", "        if False:\n            plan.refusals.append(")], ""),
    ("copy-first: an item exactly at the limit gets no copy",
     [(SD + "_store.py", "plan.copy_first_bytes + size <= plan.copy_first_max", "plan.copy_first_bytes + size < plan.copy_first_max")], ""),
    ("copy-first: a file copy is not verified",
     [(SD + "_copyfirst.py", "            if _sha256(path) != digest:\n", "            if False:\n")], ""),
    ("dedups: the per-file index hashes the copy a second time again",
     [(SD + "_copyfirst.py", "        index[r_path] = _index_entry(digest, st)\n", "        index[r_path] = _index_entry(_sha256(d_path), st)\n")], ""),
    ("copy-first: the tree copy enters links",
     [(SD + "_copyfirst.py", "    if _is_link(st):\n        record = {\"path\": r_path}", "    if False:\n        record = {\"path\": r_path}")], ""),
    ("copy-first: no copy is made at all",
     [(SD + "_store.py", "            if item.copy_first and item.staged_name:\n", "            if False:\n")], ""),
    ("survey: links are entered when counting",
     [(SD + "_copyfirst.py", '            if _is_link(st):\n                out["links"] += 1', '            if False:\n                out["links"] += 1')], ""),
    ("execute: missing paths are not counted as not staged",
     [(SD + "_store.py", '            errors.append(f"Skipping non-existent path: {path}")\n            not_staged += 1', '            errors.append(f"Skipping non-existent path: {path}")')], ""),
    ("execute: the manifest never says a run is unfinished",
     [(SD + "_store.py", '            manifest["state"] = state\n', '            manifest["state"] = "complete"\n')], ""),
    ("post-condition: an original that still exists is not noticed",
     [(SD + "_store.py", "            if os.path.lexists(item.path):\n                failures.append(", "            if False:\n                failures.append(")], ""),
    ("post-condition: a staged item missing from the trash is not noticed",
     [(SD + "_store.py", "                if not os.path.lexists(where):\n", "                if False:\n")], ""),
    ("post-condition: a changed link target is not noticed",
     [(SD + "_store.py", "                if now != item.link_target_entries:\n", "                if False:\n")], ""),
    ("timepattern: the batch folder is looked up, not claimed",
     [(SD + "_timepattern.py", "            os.mkdir(os.path.join(trash_dir, candidate))\n            return candidate", "            os.makedirs(os.path.join(trash_dir, candidate), exist_ok=True)\n            return candidate")], ""),
    ("volumes (Windows): a store is built on a name without a drive",
     [(SD + "_volumes.py", "    if not os.path.splitdrive(drive)[0]:\n", "    if False:\n")], "windows"),
    ("volumes (POSIX): a store is built on a drive-letter name",
     [(SD + "_volumes.py", "    if not is_usable_store_root(volume.mount_point):\n        return None\n    uid = os.getuid()", "    uid = os.getuid()")], "posix"),
    ("volumes: a relative store root counts as usable",
     [(SD + "_volumes.py", "    if not path or not os.path.isabs(path):\n        return False", "    if not path:\n        return False")], ""),
    ("recover: 'last' picks an unfinished or unreadable batch",
     [(SD + "_recover.py", '            if folder.state == "complete":\n', "            if True:\n")], ""),
    ("recover: an unreadable manifest is 'zero entries, all done' (layer 1)",
     [(SD + "_recover.py", "    if folder.manifest_error:\n        # No manifest means", "    if False:\n        # No manifest means")], ""),
    ("recover: an unreadable manifest does not block removal (layer 2 alone)",
     [(SD + "_recover.py", '    if folder.manifest_error:\n        return f"its manifest is {folder.manifest_error}"\n    if not folder.entries:', '    if False:\n        return f"its manifest is {folder.manifest_error}"\n    if not folder.entries:')],
     "second-layer"),
    ("recover: both manifest layers off (the data-loss path)",
     [(SD + "_recover.py", "    if folder.manifest_error:\n        # No manifest means", "    if False:\n        # No manifest means"),
      (SD + "_recover.py", '    if folder.manifest_error:\n        return f"its manifest is {folder.manifest_error}"\n    if not folder.entries:\n        return "its manifest lists no entries"', '    if False:\n        return f"its manifest is {folder.manifest_error}"\n    if False:\n        return "its manifest lists no entries"')], ""),
    ("recover: a folder that still holds content is removed",
     [(SD + "_recover.py", "    if left:\n        return (f", "    if False:\n        return (f")], ""),
    ("recover: the folder is removed by name, not by path",
     [(SD + "_recover.py", "store.remove_folder(folder.folder_name, folder.folder_path)", "store.remove_folder(folder.folder_name)")], ""),
    ("store: remove_folder accepts a path that is not that folder",
     [(SD + "_store.py", '            if os.path.basename(folder_path.rstrip("\\\\/")) != folder_name:\n', "            if False:\n")], ""),
    ("store: an unreadable manifest loads as an empty batch",
     [(SD + "_store.py", '                manifest_error = f"unreadable ({exc})"', "                manifest_error = None")], ""),
    ("store: a missing manifest is not reported",
     [(SD + "_store.py", '            manifest_error = "missing"', "            manifest_error = None")], ""),
    ("list: only the central store is named",
     [(SD + "_recover.py", "    stores = sorted({os.path.dirname(f.folder_path) for f in folders})", "    stores = [store.store_path]")], ""),
    ("status: only the central store is named",
     [(SD + "_recover.py", "        key = os.path.dirname(f.folder_path)\n", "        key = stats.store_path\n")], ""),
    # -- P3: worktree teardown and the junction registry --
    ("worktree: a main checkout is not told apart",
     [(SD + "_worktree.py", "    if stat.S_ISDIR(st.st_mode) and not _is_reparse(st):\n        return None, None, (\"its .git is a folder", "    if False:\n        return None, None, (\"its .git is a folder")], ""),
    ("worktree: the links are not removed before the folder moves (layer 1)",
     [(SD + "_worktree.py", "    for link in plan.links:\n        r = store.trash([link.path], scopes=scopes)", "    for link in []:\n        r = store.trash([link.path], scopes=scopes)")], ""),
    ("worktree: links left inside do not stop the move (layer 2 alone)",
     [(SD + "_worktree.py", "    if left:\n        result.errors.append(\n            \"links are still inside", "    if False:\n        result.errors.append(\n            \"links are still inside")], "second-layer"),
    ("worktree: both link layers off (the folder moves with its links)",
     [(SD + "_worktree.py", "    for link in plan.links:\n        r = store.trash([link.path], scopes=scopes)", "    for link in []:\n        r = store.trash([link.path], scopes=scopes)"),
      (SD + "_worktree.py", "    if left:\n        result.errors.append(\n            \"links are still inside", "    if False:\n        result.errors.append(\n            \"links are still inside")], ""),
    ("worktree: a changed link target is not noticed",
     [(SD + "_worktree.py", "                if now != link.target_entries:\n                    result.errors.append(\n                        f\"{after}: the target", "                if False:\n                    result.errors.append(\n                        f\"{after}: the target")], ""),
    ("worktree: a failed prune is ignored",
     [(SD + "_worktree.py", "        if rc not in (0, None):\n", "        if False:\n")], ""),
    ("worktree: the search for links enters links",
     [(SD + "_worktree.py", "            if _is_reparse(st):\n                try:\n                    info = detect_link(entry.path)", "            if False:\n                try:\n                    info = detect_link(entry.path)")], ""),
    ("worktree: links are removed shallowest first",
     [(SD + "_worktree.py", "key=lambda l: l.path.count(os.sep), reverse=True)", "key=lambda l: l.path.count(os.sep), reverse=False)")], ""),
    ("worktree: removed links stay in the registry",
     [(SD + "_worktree.py", "                unregister_link(link.path, registry_path)", "                pass")], ""),
    ("registry: registering a link twice duplicates it",
     [(SD + "_junctions.py", "    records = [r for r in read_registry(registry_path)\n               if _key(r[\"link\"]) != _key(link_abs)]\n    records.append(record)", "    records = list(read_registry(registry_path))\n    records.append(record)")], ""),
    # -- P3: the dz worktree-teardown command line --
    ("wt cli: no --yes and nobody at the keyboard proceeds",
     [(WT, "        if not stdin_is_interactive():\n", "        if False:\n")], ""),
    ("wt cli: a declined prompt proceeds",
     [(WT, '        if _ask("  Proceed? [y/N]: ") != "y":\n', "        if False:\n")], ""),
    ("wt cli: a dry run executes",
     [(WT, "    if args.dry_run:\n", "    if False:\n")], ""),
    ("wt cli: a refused plan is executed",
     [(WT, "    if plan.refused:\n        print(\"\\n  worktree-teardown: REFUSED", "    if False:\n        print(\"\\n  worktree-teardown: REFUSED")], ""),
    ("wt cli: a teardown stopped part-way exits 0",
     [(WT, '        return _finish(EXIT_PARTIAL, "STOPPED",', '        return _finish(EXIT_OK, "STOPPED",')], ""),
    ("wt cli: the verdict line is not printed",
     [(WT, '    print(verdict_line("worktree-teardown", outcome, detail))\n', "")], ""),
    ("wt cli: an older library crashes instead of reporting",
     [(WT, "    if _IMPORT_ERROR is not None:\n        print(\"  worktree-teardown needs", "    if False:\n        print(\"  worktree-teardown needs")], ""),
    ("wt cli: a scope error is not a usage error",
     [(WT, '        return _finish(EXIT_USAGE, "USAGE", str(exc))', '        argv, scopes, yes_given = [a for a in argv if "," not in a and not a.startswith("--yes")], (), True')], ""),
    ("clean: a refusal exits 0",
     [(SD + "_recover.py", "    return EXIT_REFUSED\n", "    return EXIT_OK\n")], ""),
    ("mode: --force overrides a refusal",
     [("lib/dazzlecmd_lib/mode.py", "    if refused:\n        # A refusal is safedel saying", "    if False:\n        # A refusal is safedel saying")], ""),
    # -- added 2026-11-18 after the reversion-to-test matrix showed these
    #    headline claims had tests that no reversion had ever turned red --
    ("plan: planning creates the store folder",
     [(SD + "_store.py", "        self._plan_warnings(plan)\n        return plan",
       "        os.makedirs(plan.store_path, exist_ok=True)\n        self._plan_warnings(plan)\n        return plan")], ""),
    ("execute: the first planned item is silently not performed",
     [(SD + "_store.py", "        for item in plan.items:\n            c = item.classification\n\n            # Collect metadata before any changes",
       "        for item in plan.items[1:]:\n            c = item.classification\n\n            # Collect metadata before any changes")], ""),
    ("trash: a dry run executes the plan",
     [(SD + "_store.py", "        if dry_run:\n            return TrashResult(\n                success=not plan.refused,",
       "        if False:\n            return TrashResult(\n                success=not plan.refused,")], ""),
    ("plan: a link without the scope is deleted THROUGH",
     [(SD + "_store.py", "            if (is_j and want_j) or (is_s and want_s):\n", "            if is_j or is_s:\n")], ""),
    ("plan: either delete-through scope allows any link's destination",
     [(SD + "_store.py", '            allowed = all((k == "junction" and want_j)\n                          or (k == "symlink" and want_s) for k in kinds)',
       "            allowed = want_j or want_s")], "second-layer"),
    ("plan: the wrong scope allows the destination AND the unused-scope check is off (both layers)",
     [(SD + "_store.py", '            allowed = all((k == "junction" and want_j)\n                          or (k == "symlink" and want_s) for k in kinds)',
       "            allowed = want_j or want_s"),
      (SD + "_store.py", "        if want_j and not used_j and not plan.refusals:\n", "        if False:\n"),
      (SD + "_store.py", "        if want_s and not used_s and not plan.refusals:\n", "        if False:\n")], ""),
    ("verdict: the refused exit code is not the published 3",
     [(SD + "_verdict.py", "EXIT_REFUSED = 3\n", "EXIT_REFUSED = 7\n")], ""),
    ("copy-first: '10MB' is read as ten bytes",
     [(SD + "_copyfirst.py", "            return int(float(number) * factor)", "            return int(float(number))")], ""),
    ("scopes: a repeated scope is kept twice",
     [(SD + "_scopes.py", "        if p not in out:\n            out.append(p)", "        if True:\n            out.append(p)")], ""),
    ("scopes: copy-first and no-copy-first together are accepted",
     [(SD + "_scopes.py", "    if COPY_FIRST in out and NO_COPY_FIRST in out:\n", "    if False:\n")], ""),
    ("execute: the manifest is not written before the first item moves",
     [(SD + "_store.py", '        save("staging")\n\n        for item in plan.items:', "        for item in plan.items:")], ""),
    ("worktree: a link given as the worktree is accepted",
     [(SD + "_worktree.py", "    if _is_reparse(st):\n        plan.refusals.append(\n            f\"{worktree} is itself a link", "    if False:\n        plan.refusals.append(\n            f\"{worktree} is itself a link")], "second-layer"),
    ("worktree: a link is accepted AND the worktree-pointer check is off (both layers)",
     [(SD + "_worktree.py", "    if _is_reparse(st):\n        plan.refusals.append(\n            f\"{worktree} is itself a link", "    if False:\n        plan.refusals.append(\n            f\"{worktree} is itself a link"),
      (SD + "_worktree.py", "    if why_not:\n        plan.refusals.append(f\"{worktree}: {why_not}\")\n        return plan", "    if False:\n        plan.refusals.append(f\"{worktree}: {why_not}\")\n        return plan")], ""),
    ("worktree: a folder that is not a linked worktree is accepted",
     [(SD + "_worktree.py", "    if why_not:\n        plan.refusals.append(f\"{worktree}: {why_not}\")\n        return plan", "    if False:\n        plan.refusals.append(f\"{worktree}: {why_not}\")\n        return plan")], ""),
    ("worktree: a refused teardown plan is executed (engine)",
     [(SD + "_worktree.py", "    if plan.refused:\n        result.refused = True", "    if False:\n        result.refused = True")], ""),
    ("registry: an unreadable registry file raises",
     [(SD + "_junctions.py", "    except (OSError, ValueError):\n        return []\n    records = data.get(\"links\", []) if isinstance(data, dict) else data\n    return [r for r in",
       "    except KeyError:\n        return []\n    records = data.get(\"links\", []) if isinstance(data, dict) else data\n    return [r for r in")], ""),
    # KNOWN UNPINNED (2026-11-18), left out of the run on purpose: making the
    # link-destination check raise on an unreadable registry file
    # (_junctions.py, the "found = []" reader: except (OSError, ValueError)
    # -> except KeyError) turns no test red. The failure would be a delete
    # that errors out, not one that deletes the wrong thing, so it was
    # recorded in the test review (R11) and not chased.
    ("list: a single store is not named",
     [(SD + "_recover.py", '        print(f"\\n  Trash store: {stores[0]}")', "        pass")], ""),
    ("status: a single store is not named",
     [(SD + "_recover.py", '        print(f"\\n  Trash store: {only}")', "        pass")], ""),
    ("recover: a dry run recovers for real",
     [(SD + "_recover.py", '    if dry_run:\n        print(f"  Would recover: {entry.original_name}")', '    if False:\n        print(f"  Would recover: {entry.original_name}")')], ""),
    # -- staging never overwrites (tests/test_core_safedel_hotfix.py). Added
    #    2026-11-18: the full matrix showed 12 of that file's 17 tests had no
    #    reversion in this script (they were audited on 2026-11-17 by hand).
    #    Every one of these acts inside pytest's temp folders only.
    #    DELIBERATELY NOT HERE: making classify() expand "~" again. That
    #    reversion aims the code at the real home folder; the test that
    #    covers it stubs the moving functions, but the plan step would still
    #    walk the home folder to survey it. It was audited once, on
    #    2026-11-17, and is left alone.
    ("staging: an existing destination is overwritten",
     [(SD + "_platform.py", "    if os.path.lexists(dest_path):\n        return StagingResult(\n            success=False,\n            source_path=source_path,\n            dest_path=dest_path,\n            method=\"refused\",",
       "    if False:\n        return StagingResult(\n            success=False,\n            source_path=source_path,\n            dest_path=dest_path,\n            method=\"refused\",")], ""),
    ("staging: a destination that is a broken link does not count as taken",
     [(SD + "_platform.py", "    if os.path.lexists(dest_path):\n        return StagingResult(\n            success=False,\n            source_path=source_path,\n            dest_path=dest_path,\n            method=\"refused\",",
       "    if os.path.exists(dest_path):\n        return StagingResult(\n            success=False,\n            source_path=source_path,\n            dest_path=dest_path,\n            method=\"refused\",")], ""),
    ("staging: any rename failure falls back to copying",
     [(SD + "_platform.py", "        if e.errno != errno.EXDEV:\n            return StagingResult(", "        if False:\n            return StagingResult(")], ""),
    ("staging: a cross-drive rename failure is refused instead of copied",
     [(SD + "_platform.py", "        if e.errno != errno.EXDEV:\n            return StagingResult(", "        if True:\n            return StagingResult(")], ""),
    ("staging: a partial cross-drive copy is left in the trash",
     [(SD + "_platform.py", "        leftover = _discard_partial_copy(dest_path)\n", "        leftover = None\n")], ""),
    ("staging: a partial copy that cannot be removed is not reported",
     [(SD + "_platform.py", '        return f"Partial copy left in trash at {dest_path}: {e}"', "        return None")], ""),
    # -- a folder holding a link, across drives --
    ("cross-drive: staging's tree copy follows links (copies the target into the trash)",
     [(SD + "_platform.py", "            copy_tree_preserving_links(source_path, dest_path)", '            copy_tree_preserving_links(source_path, dest_path, links="follow")')], ""),
    ("cross-drive: recovery's tree copy follows links",
     [(SD + '_recover.py', '        copy_tree_preserving_links(content_path, target)\n', '        copy_tree_preserving_links(content_path, target, links="follow")\n')], ""),
    ("cross-drive: staging's tree copy leaves links out",
     [(SD + "_platform.py", "            copy_tree_preserving_links(source_path, dest_path)", '            copy_tree_preserving_links(source_path, dest_path, links="skip")')], ""),
    # -- 0.10.40: recovery moves things back; times are checked and reported --
    ("fidelity: a folder is copied back even on one drive",
     [(SD + "_recover.py", '        os.rename(content_path, target)\n        return "rename"', '        raise OSError(errno.EXDEV, "simulated")')], ""),
    ("fidelity: any rename failure falls back to copying",
     [(SD + "_recover.py", "        if not cross_device:\n            raise\n", "        if False:\n            raise\n")], ""),
    ("fidelity: recorded metadata is re-applied after a rename",
     [(SD + "_recover.py", '            if entry.metadata and how == "copy":', "            if entry.metadata:")], ""),
    ("fidelity: a metadata failure is not shown",
     [(SD + "_recover.py", 'f"not be applied ({exc}).", file=sys.stderr)', 'f"not be applied ({exc}).", file=open(os.devnull, "w"))')], ""),
    ("fidelity: a created parent folder is not mentioned",
     [(SD + "_recover.py", "            if parent_created:\n                print(", "            if False:\n                print(")], ""),
    ("fidelity: every recovery claims it created the parent",
     [(SD + "_recover.py", "    parent_created = None\n", "    parent_created = parent\n")], ""),
    ("fidelity: times that differ are reported as verified",
     [(SD + "_recover.py", '    if off:\n        return ("WARNING: times differ', '    if False:\n        return ("WARNING: times differ')], ""),
    ("fidelity: a copied folder is said to have moved back whole",
     [(SD + "_recover.py", '                  if how == "rename" else', "                  if True else")], ""),
    # -- 0.10.39: the common-base layout, and what recovery owes it --
    ("layout: items keep their bare names (the layout step is skipped)",
     [(SD + "_store.py", "        self._plan_layout(plan)\n", "        pass\n")], ""),
    ("layout: what the planner cannot place is not a refusal",
     [(SD + "_store.py", '            plan.refusals.append(f"the batch cannot be laid out: {message}")', "            pass")], ""),
    ("layout: a missing planner crashes instead of refusing",
     [(SD + "_store.py", "        except ImportError:\n            plan.refusals.append(\n                \"this version of safedel", "        except KeyError:\n            plan.refusals.append(\n                \"this version of safedel")], ""),
    ("layout: an item the planner dropped stays in the plan",
     [(SD + "_store.py", "            if relpath is None:\n                if layout.errors:\n", "            if relpath is None:\n                if True:\n")], ""),
    ("layout: links that take no place still stretch the base",
     [(SD + "_store.py", "        placed_items = [i for i in plan.items if i.staged_name is not None]", "        placed_items = list(plan.items)")], ""),
    ("layout: an item inside a named link is not refused",
     [(SD + "_store.py", "                        and _inside(other.path, link.path):", "                        and False:")], ""),
    ("layout: the multi-root warning is not given",
     [(SD + "_store.py", "        if len(layout.bases) > 1:\n", "        if False:\n")], ""),
    ("layout: the manifest does not say which layout it uses",
     [(SD + "_store.py", '            manifest["content_layout"] = CONTENT_LAYOUT\n', "")], ""),
    ("layout: the manifest does not record the bases",
     [(SD + "_store.py", '            manifest["bases"] = list(plan.bases)\n', "")], ""),
    ("layout: content_path records the bare name, not the place",
     [(SD + "_store.py", '                entry.content_path = "content/" + item.staged_name\n', '                entry.content_path = "content/" + os.path.basename(c.path)\n')], ""),
    ("layout: a staged file's size is not recorded",
     [(SD + "_store.py", "                if not c.is_dir and c.file_type not in _LINK_TYPES:\n                    try:\n                        entry.staged_size", "                if False:\n                    try:\n                        entry.staged_size")], ""),
    ("layout: the item is staged under its bare name, not its place",
     [(SD + "_store.py", "                sr = _stage_item(c.path, under(content_dir, item.staged_name), c)", "                sr = stage_to_trash(c.path, content_dir, c)")], ""),
    ("recover: --to ignores an item's place in the batch",
     [(SD + "_recover.py", "        if relpath:\n            target = os.path.join(to_path, *relpath)", "        if False:\n            target = os.path.join(to_path, *relpath)")], ""),
    ("recover: a dry run with --to creates the folder",
     [(SD + "_recover.py", "        if not dry_run:\n            os.makedirs(to_path, exist_ok=True)", "        if True:\n            os.makedirs(to_path, exist_ok=True)")], ""),
    ("recover: a stored file of the wrong size is recovered",
     [(SD + "_recover.py", "        if mismatch and not force_identity:\n", "        if False:\n")], ""),
    ("recover: force_identity is ignored",
     [(SD + "_recover.py", "        if mismatch and not force_identity:\n", "        if mismatch:\n")], ""),
    ("recover: an older batch's size record is not used",
     [(SD + "_recover.py", "    if expected is None and isinstance(entry.stat, dict):\n", "    if False:\n")], ""),
    ("recover: a changed modification time is not noted",
     [(SD + "_recover.py", "        if note:\n            print(f\"  NOTE: {entry.original_path}: {note}.\"", "        if False:\n            print(f\"  NOTE: {entry.original_path}: {note}.\"")], ""),
    ("recover: every file gets the modification-time note",
     [(SD + "_recover.py", "    if abs(float(recorded) - actual) <= 2.0:\n        return None", "    if False:\n        return None")], ""),
    ("recover: entries that share one stored item are all recovered",
     [(SD + "_recover.py", "        if id(entry) in lost:\n", "        if False:\n")], ""),
    ("recover: the shared item goes to the FIRST entry",
     [(SD + "_recover.py", "        owner = (matching or members)[-1]", "        owner = (matching or members)[0]")], ""),
    ("recover: the shared item's type is not matched to the entry",
     [(SD + "_recover.py", "        matching = [e for e in members if bool(e.is_dir) == on_disk_is_dir]", "        matching = list(members)")], ""),
    ("broken-link: recovery has no branch for a broken symlink",
     [(SD + "_recover.py", '        if entry.file_type in ("symlink_file", "symlink_dir", "broken_link"):', '        if entry.file_type in ("symlink_file", "symlink_dir"):')], ""),
    ("broken-link: a junction is detected through its target",
     [("lib/dazzlecmd_lib/core/links/_detect.py", '    if sys.platform == "win32" and _is_junction_win(path):', '    if sys.platform == "win32" and os.path.isdir(path) and _is_junction_win(path):')], "windows"),
    ("broken-link: a junction to a missing target is recreated with New-Item",
     [(SD + "_recover.py", "    if not os.path.lexists(target_path):\n        # The junction's target is gone", "    if False:\n        # The junction's target is gone")], "windows"),
    ("alt-path: a Windows path is decoded for Windows again, not for WSL",
     [(SD + "_store.py", 'encode_portable_path(path, flavor="windows"), runtime="wsl")', 'encode_portable_path(path, flavor="windows"), runtime="windows")')], ""),
    ("alt-path: a /mnt path is read as a plain POSIX path",
     [(SD + "_store.py", 'encode_portable_path(path, flavor="wsl"), runtime="windows")', 'encode_portable_path(path, flavor="posix"), runtime="windows")')], ""),
    ("alt-path: any Windows-looking string is handed to the key",
     [(SD + "_store.py", '            if re.match(r"^[a-zA-Z]:[\\\\/]", path):\n', "            if True:\n")], ""),
    ("alt-path: the MSYS /c/ form is dropped",
     [(SD + "_store.py", '            m = re.match(r"^/([a-zA-Z])(/.*)?$", path)', "            m = None")], ""),
    ("writer-version: the manifest says 0.1.0 again",
     [(SD + "_store.py", '            "safedel_version": _writer_version(),', '            "safedel_version": "0.1.0",')], ""),
    ("writer-version: an unreadable version stops the delete",
     [(SD + "_store.py", '        return str(get_base_version())\n    except Exception:\n        return "unknown"', '        return str(get_base_version())\n    except ImportError:\n        return "unknown"')], ""),
    ("linkinfo: a junction is not reported",
     [(SD + "_linkinfo.py", "    if kind == LINK_JUNCTION:\n", "    if False:\n")], "windows"),
    ("linkinfo: a link is never marked broken",
     [(SD + "_linkinfo.py", "            broken=target is not None and not os.path.exists(path),\n            inode=inode, size=size,\n            is_dir=(stat.S_ISDIR", "            broken=False,\n            inode=inode, size=size,\n            is_dir=(stat.S_ISDIR")], ""),
    ("linkinfo: a directory symlink is not marked as a directory",
     [(SD + "_linkinfo.py", "            is_dir=(stat.S_ISDIR(lst.st_mode) or os.path.isdir(path)\n                    or _link_node_is_directory(lst)))", "            is_dir=False)")], ""),
    ("linkinfo: descriptor files are not told apart",
     [(SD + "_linkinfo.py", "        if lowered.endswith(extension):", "        if False:")], ""),
    ("linkinfo: a hardlinked file is not reported",
     [(SD + "_linkinfo.py", "    if kind == LINK_HARDLINK and stat.S_ISREG(lst.st_mode) and lst.st_nlink > 1:", "    if False:")], ""),
    ("linkinfo: the classifier imports the host engine again",
     [(SD + "_classifier.py", "from ._linkinfo import (", "from dazzlecmd_lib.core.links import (")], ""),
    ("streams: nothing is ever reported",
     [(SD + "_platform.py", "        return list(filekit_streams(path))", "        return []")], "windows"),
    ("streams: a filekit failure escapes into the delete",
     [(SD + "_platform.py", "        return list(filekit_streams(path))\n    except Exception:\n        return []", "        return list(filekit_streams(path))\n    except ImportError:\n        return []")], "windows"),
    # -- the command guard (core/safedel/_guard.py, 0.10.47+): one reversion per rule and per class.
    ("guard: R0 an unreadable line with a deletion word passes",
     [(SD + "_guard.py", "    if A.doubt and SUSPECT.search(cmd):\n", "    if False:\n")], ""),
    ("guard: R0 a command name from an expansion passes",
     [(SD + "_guard.py", "    if v.decision != DENY and any(x.opaque for x in A.cmds) and SUSPECT.search(cmd):\n", "    if False:\n")], ""),
    ("guard: R1 always-refused forms pass",
     [(SD + "_guard.py", "        if x.step and x.step.cls == DENY_CLS:\n", "        if False:\n")], ""),
    ("guard: R5 self-checking steps count as deletions",
     [(SD + "_guard.py", "    hard = [x for x in A.cmds if x.step and x.step.cls in (UNCOND, STAGING)]", "    hard = [x for x in A.cmds if x.step and x.step.cls in (UNCOND, STAGING, SELF)]")], ""),
    ("guard: R2 several deletions on one line pass",
     [(SD + "_guard.py", "    if len(hard) > 1:\n", "    if False:\n")], ""),
    ("guard: a deletion inside a command substitution passes",
     [(SD + "_guard.py", '    if h.kind == "subst":\n', "    if False:\n")], ""),
    ("guard: D4 a deletion with discarded output passes",
     [(SD + "_guard.py", "    if h.nullout:\n", "    if False:\n")], ""),
    ("guard: D4 a backgrounded deletion passes",
     [(SD + "_guard.py", '    if "&" in h.after:\n', "    if False:\n")], ""),
    ("guard: R3 an unconditional deletion may share the call",
     [(SD + "_guard.py", "            if not cd_ok:\n", "            if False:\n")], ""),
    ("guard: R3 'cd <path> &&' before a deletion is refused",
     [(SD + "_guard.py", "            cd_ok = (not sole and A.cmds[-1] is h", "            cd_ok = (False and A.cmds[-1] is h")], ""),
    ("guard: unconditional deletions are judged as staging",
     [(SD + "_guard.py", '    strict = h.step.cls == UNCOND or h.step.form.get("sole")', "    strict = False")], ""),
    ("guard: a form that asks is allowed without asking",
     [(SD + "_guard.py", '        if h.step.form.get("ask"):\n', "        if False:\n")], ""),
    ("guard: R4 a staging argument from a substitution passes",
     [(SD + "_guard.py", "    if sub is not None:\n        return _deny(v, \"R4\"", "    if False:\n        return _deny(v, \"R4\"")], ""),
    ("guard: R4 a staging step joined by ';' or '|' passes",
     [(SD + "_guard.py", '        if x.join not in (None, "&&"):\n', "        if False:\n")], ""),
    ("guard: D1 a bare dz safedel passes",
     [(SD + "_guard.py", 'dict(id="safedel.stage.noyes", when=("allof", ("ctx", "agent"), ("sub", "safedel"), ("not", ("yes",))),',
       'dict(id="safedel.stage.noyes", when=("allof", ("ctx", "agent"), ("sub", "safedel"), ("yes",), ("not", ("yes",))),')], ""),
    ("guard: D2 interpreter deletes are unconditional, not always refused",
     [(SD + "_guard.py", 'dict(id="interp.delete", when=("always",), **{"class": DENY_CLS},', 'dict(id="interp.delete", when=("always",), **{"class": UNCOND},')], ""),
    ("guard: D5 lease-with-includes is unconditional again",
     [(SD + "_guard.py", '             **{"class": SELF},\n             examples=[("bash", "git push --force-with-lease --force-if-includes"),',
       '             **{"class": UNCOND},\n             examples=[("bash", "git push --force-with-lease --force-if-includes"),')], ""),
    ("guard: D5 plain force-with-lease counts as lease-with-includes",
     [(SD + "_guard.py", '("flag", "--force-with-lease"), ("flag", "--force-if-includes"),', '("flag", "--force-with-lease"),')], ""),
    ("guard: a not-destructive form is refused",
     [(SD + "_guard.py", '**{"class": NOTD}, examples=[("bash", "git clean -n")', '**{"class": DENY_CLS}, examples=[("bash", "git clean -n")')], ""),
    ("guard scope: the safedel scope is ignored (everything judged)",
     [(SD + "_guard.py", '    if c.get("scope", "full") == "safedel" and not _in_safedel_scope(A, cmd):\n', "    if False:\n")], ""),
    ("guard scope: the hook defaults to the whole table",
     [(SD + "_guard.py", 'SCOPE_DEFAULT_HOOK = "safedel"', 'SCOPE_DEFAULT_HOOK = "full"')], ""),
    ("guard scope: the incident forms fall outside the safedel scope",
     [(SD + "_guard.py", "        if s.id in SCOPE_INCIDENT_FORMS:\n", "        if False:\n")], ""),
    ("guard scope: dz safedel list/status brings a line into scope",
     [(SD + "_guard.py", '        if s.id.startswith("safedel.") and s.cls != NOTD:\n', '        if s.id.startswith("safedel."):\n')], ""),
    ("guard scope: a destructive safedel step does not bring a line into scope",
     [(SD + "_guard.py", '        if s.id.startswith("safedel.") and s.cls != NOTD:\n', "        if False:\n")], ""),
    ("guard scope: an unreadable line naming safedel is outside the scope",
     [(SD + "_guard.py", '    return unreadable and "safedel" in cmd.lower()', "    return False")], ""),
    ("guard scope: an unknown scope value means the whole table",
     [(SD + "_guard.py", '    return s if s in ("full", "safedel") else SCOPE_DEFAULT_HOOK', '    return s if s in ("safedel",) else "full"')], ""),
    # -- 0.10.50: the 2026-11-19 live-run findings
    ("removal: read-only files stop the removal again",
     [(SD + '_store.py', '            remove_tree_clearing_readonly(doomed)', "            __import__('shutil').rmtree(doomed)")], ""),
    ("removal: the batch is deleted in place, not renamed first",
     [(SD + "_store.py", "            os.rename(path, doomed)\n", "            doomed = path\n")], ""),
    ("removal: a failed removal leaves nothing to report",
     [(SD + "_store.py", "            self.last_remove_leftover = doomed\n", "            self.last_remove_leftover = None\n")], ""),
    ("contains: the named batch is ignored (every store searched)",
     [(SD + "_recover.py", "        if positional_args:\n            candidates = _resolve_folders(store, positional_args, age_filter=age_filter)\n",
       "        if False:\n            candidates = _resolve_folders(store, positional_args, age_filter=age_filter)\n")], ""),
    ("contains: every item of a matching batch is recovered",
     [(SD + "_recover.py", "        if select is not None and not select(entry):\n            continue\n", "        if False:\n            continue\n")], ""),
    ("contains: a deliberately kept batch counts as a failure",
     [(SD + "_recover.py", "        if select is not None and not all(select(e) for e in folder.entries):\n", "        if False:\n")], ""),
    ("recovered: entries are not marked in the manifest",
     [(SD + "_recover.py", "    _mark_recovered(folder, done)\n", "    pass\n")], ""),
    ("recovered: an already recovered entry is tried again",
     [(SD + "_recover.py", "        if entry.recovered_at:\n            print(f\"  Skipped:", "        if False:\n            print(f\"  Skipped:")], ""),
    ("list: a folder shows its directory entry's size",
     [(SD + "_recover.py", "    if entry.is_dir and entry.file_type not in _LINK_ENTRY_TYPES:\n        cf = entry.copy_first or {}", "    if False:\n        cf = entry.copy_first or {}")], ""),
    ("broken-link: a broken directory symlink is recorded as a file symlink",
     [(SD + "_linkinfo.py", "                    or _link_node_is_directory(lst)))", "                    or False))")], "windows"),
    ("copy-first: a failed copy's cleanup stops at read-only files again",
     [(SD + '_copyfirst.py', '    _discard_partial_copy(dest)\n', '    if os.path.isdir(dest) and not os.path.islink(dest):\n        shutil.rmtree(dest, ignore_errors=True)\n')], ""),
    ("copy-first: a cleanup that fails is swallowed again",
     [(SD + '_copyfirst.py', '    return dest if os.path.lexists(dest) else None\n', '    return None\n')], ""),
    ("copy-first: an unreadable link target (ValueError) aborts the copy again",
     [(SD + "_copyfirst.py", "        except (OSError, NotImplementedError, ValueError):\n            # ValueError is what",
       "        except (OSError, NotImplementedError):\n            # ValueError is what")], ""),
    ("copy-first: a failure no longer names the file",
     [(SD + "_copyfirst.py", '                raise _ItemFailed("%s: %s" % (entry.path, exc))', '                raise _ItemFailed("%s" % (exc,))')], ""),
    ("copy-first: the error prefix is doubled again",
     [(SD + "_copyfirst.py", '        raise OSError("%s%s" % (exc, note))', '        raise OSError("copy-first failed for %s: %s%s" % (path, exc, note))')], ""),
    ("guard: refusals advertise dz guarded again",
     [(SD + "_guard.py", 'OVERRIDE_HINT = ("If the deletion is truly what you need: run it as one call on its own; "\n                 "for a folder that may hold links, use dz safedel --yes <path>, which moves links as links")',
       'OVERRIDE_HINT = "If the unrecoverable form is truly what you need: dz guarded -- <the command>"')], ""),
    ("store: a manifest re-save drops the recovery marks again",
     [(SD + '_store.py', '        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}\n', "        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if f.name not in ('recovered_at', 'recovered_to')}\n")], ""),
    ("defects: settle decides on the manifest listed before the lock",
     [(SD + "_settle.py", "                f.manifest = fresh\n", "")], ""),
    ("manifest: settle carries on with a batch removed since it was listed",
     [(SD + "_settle.py", "                if fresh is None:\n", "                if False:\n")], ""),
    ("manifest: a write recreates a missing batch folder",
     [(SD + "_manifest.py", "    if not os.path.isdir(batch_path):\n", "    if False:\n")], ""),
    ("manifest: one batch's exception stops the whole settle",
     [(SD + "_settle.py", "                except Exception as exc:  # noqa: BLE001 -- one batch never stops the rest\n",
       "                except ZeroDivisionError as exc:  # noqa: BLE001 -- one batch never stops the rest\n")], ""),
    ("manifest: clean unlists a batch without the store's lock",
     [(SD + "_store.py", "            with _manifest.store_lock(parent, timeout=self.lock_timeout):\n                os.rename(path, doomed)\n",
       "            if True:\n                os.rename(path, doomed)\n")], ""),
    ("batch: the CLI names an empty batch when none was kept",
     [("tool/safedel.py", "    elif not result.folder_name:\n", "    elif False:\n")], ""),
    ("batch: a run that moved nothing keeps its empty batch again",
     [(SD + "_store.py", "        if not staged and _holds_nothing(folder_path):\n", "        if False:\n")], ""),
    ("manifest: an entry field is dropped on save",
     [(SD + "_store.py", "        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}\n",
       "        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if f.name != 'staged_size'}\n")], ""),
    ("defects: a lock that cannot be taken is reported as busy",
     [(SD + "_settle.py", "        except LockTimeoutError:\n            for f in group:", "        except (LockTimeoutError, OSError):\n            for f in group:")], ""),
    ("defects: copy-first's folder walk ignores the catalogue",
     [(SD + "_copyfirst.py", "    kind = _linkkinds.classify_stat(st)\n    if not kind.contents_safe:", "    kind = _linkkinds.classify_stat(st)\n    if False:")], ""),
    ("defects: settle's walk hashes an online-only file",
     [(SD + "_settle.py", "                    if not _linkkinds.classify_stat(st).contents_safe:", "                    if False:")], ""),
    ("defects: tree removal stops at read-only files again",
     [(SD + "_platform.py", "            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)\n            func(target)\n",
       "            raise err\n")], ""),
    ("removal: a folder delete swallows what it could not remove again",
     [(SD + "_platform.py", "            remove_tree_clearing_readonly(path)\n            return DeleteResult(",
       "            shutil.rmtree(path, ignore_errors=True)\n            return DeleteResult(")], ""),
    ("removal: recovery's single-file copy-back uses a bare unlink again",
     [(SD + "_recover.py", "        remove_file_clearing_readonly(content_path)\n", "        os.unlink(content_path)\n")], ""),
    ("controls: an acknowledged batch is re-checked",
     [(SD + '_settle.py', '    if st in ("released", "none", "acknowledged"):', '    if st in ("released", "none"):')], ""),
    ("controls: list does not show a flagged batch",
     [(SD + "_recover.py", "        if flagged:\n            print(f\"    COPY KEPT", "        if False:\n            print(f\"    COPY KEPT")], ""),
    ("controls: the CLI runs no automatic pass",
     [("tool/safedel.py", "        _lazy_settle(store)\n", "        pass\n")], ""),
    ("controls: the off switch is ignored",
     [("tool/safedel.py", "        if not settle_enabled():\n            return\n", "")], ""),
    ("space: copies are made even when the drive is short",
     [(SD + "_store.py", '        if state == "short":\n            for item in plan.items:', '        if False:\n            for item in plan.items:')], ""),
    ("space: an unreadable free-space figure skips the copies again",
     [(SD + "_platform.py", '    if str(message).startswith("Cannot check disk space"):\n        return "unknown", message\n', "")], ""),
    ("defects: clean's link warning tests a type no manifest holds again",
     [(SD + "_zones.py", "    if file_type in LINK_FILE_TYPE_NAMES and link_target:", '    if file_type in ("symlink", "junction") and link_target:')], ""),
    ("defects: the ramp start file is written non-atomically again",
     [(SD + "_settle.py", "                fk_ops.atomic_write_text(path, _iso(now))\n",
       '                with open(path, "w", encoding="utf-8") as fh:\n                    fh.write(_iso(now))\n')], ""),
    ("space: a same-drive rename is counted as space needed again",
     [(SD + "_store.py", "        move_bytes = total_size if cross_device else 0", "        move_bytes = total_size")], ""),
    ("index: copy-first records no per-file index",
     [(SD + "_copyfirst.py", '    record["file_index"] = index\n', '')], ""),
    ("index: settle ignores the record and uses the copy",
     [(SD + "_settle.py", "    index = rec.get(\"file_index\")\n    if index is not None:", "    index = None\n    if index is not None:")], ""),
    ("index: an inner file's time is not checked",
     [(SD + "_settle.py", "if v.get(\"mtime_ns\") is not None and abs(", "if False and abs(")], ""),
    ("window: the ramp never steps down",
     [(SD + "_settle.py", 'settings["start_hours"] - settings["step_hours_per_day"] * max(0, int(day))', 'settings["start_hours"]')], ""),
    ("window: no floor",
     [(SD + "_settle.py", '    return max(settings["floor_hours"], settings["start_hours"]', '    return max(-999, settings["start_hours"]')], ""),
    ("window: a pending batch takes only the current setting (can shorten)",
     [(SD + "_settle.py", "    return max(max(recorded), current)      # lengthen, never shorten", "    return current")], ""),
    ("window: a pending batch takes only its record (never lengthens)",
     [(SD + "_settle.py", "    return max(max(recorded), current)      # lengthen, never shorten", "    return max(recorded)")], ""),
    ("window: an implausible future time is not clamped",
     [(SD + "_settle.py", "            recorded.append(min(t, bound))", "            recorded.append(t)")], ""),
    ("window: staging stamps no release time",
     [(SD + "_store.py", "                    stamp_release_after(record, plan.store_path)\n", "")], ""),
    ("settle: verification always passes",
     [(SD + "_settle.py", '    """(ok, reason) for one copy-first entry: may its copy be released?"""\n', '    """(ok, reason) for one copy-first entry: may its copy be released?"""\n    return True, ""\n')], ""),
    ("settle: a missing item releases even when not marked recovered",
     [(SD + "_settle.py", "        if entry.get(\"recovered_at\"):\n            return True, \"\"", "        if True:\n            return True, \"\"")], ""),
    ("settle: the link scan is skipped",
     [(SD + "_settle.py", "    inside = _links_inside(cf)\n", "    inside = []\n")], ""),
    ("settle: the window is ignored",
     [(SD + '_settle.py', '    if now < release_time(f, manifest, window_hours, settings, now):', '    if False:')], ""),
    ("settle: the lazy pass waits on a busy lock",
     [(SD + "_settle.py", "    timeout = (0.0 if lazy else 5.0) if lock_timeout is None else lock_timeout", "    timeout = None")], ""),
    ("settle: the time cap is never applied",
     [(SD + '_settle.py', '    if handled and cap_seconds is not None and clock() - start > cap_seconds:', '    if False:')], ""),
    ("settle: a run may handle nothing (starvation)",
     [(SD + '_settle.py', '    if handled and cap_seconds is not None', '    if cap_seconds is not None')], ""),
    ("settle: an interrupted release is never finished",
     [(SD + '_settle.py', '    if st == "intent":', '    if False:')], ""),
    ("settle: a dry run writes the flag and releases",
     [(SD + '_settle.py', '    if dry_run:\n        report.outcomes.append(SettleOutcome(f.folder_name, "released", "would release", size))\n        return handled\n', '')], ""),
    ("settle: a flagged batch is re-verified every run",
     [(SD + '_settle.py', '    if st == "flagged":', '    if False:')], ""),
    ("copy-first: off by default (agents lose the copy)",
     [(SD + "_zones.py", '        "mode": "auto",', '        "mode": "off",')], ""),
    ("copy-first: the limit is ignored and everything is copied",
     [(SD + "_store.py", "                if plan.copy_first_bytes + size <= plan.copy_first_max:", "                if True:")], ""),
    ("linkkinds: an unknown reparse tag is treated as safe to read",
     [(SD + "_linkkinds.py", '            name, readable, safe = "unknown-reparse", False, False', '            name, readable, safe = "unknown-reparse", False, True')], ""),
    ("linkkinds: not-local attributes are ignored",
     [(SD + "_linkkinds.py", "        if attrs & _NOT_LOCAL:\n            safe = False", "        if False:\n            safe = False")], ""),
    ("linkkinds: copy-first reads an item it must not",
     [(SD + "_copyfirst.py", "        if kind is not None and not kind.contents_safe and not kind.node_is_dir:", "        if False:")], ""),
    ("cli: no --yes and nobody at the keyboard proceeds",
     [(CLI, "        if not interactive or json_output:\n", "        if False:\n")], ""),
    ("cli: --json stands in for --yes at a console",
     [(CLI, "        if not interactive or json_output:\n", "        if not interactive:\n")], ""),
    ("cli: a declined prompt proceeds",
     [(CLI, '        if answer != "y":\n', "        if False:\n")], ""),
    ("cli: a refused plan is executed",
     [(CLI, "    if plan.refused:\n        sys.stdout.flush()    # the list above first, then the reasons", "    if False:\n        sys.stdout.flush()    # the list above first, then the reasons")], ""),
    ("cli: a dry run executes",
     [(CLI, "    if dry_run:\n        if not json_output:\n            print(\"  DRY RUN: nothing was changed.\")", "    if False:\n        if not json_output:\n            print(\"  DRY RUN: nothing was changed.\")")], ""),
    ("cli: the verdict line is not printed",
     [(CLI, "        sys.stderr.flush()\n        print(line)", "        sys.stderr.flush()")], ""),
    ("cli: every exit code is 0",
     [(CLI, "    sys.stdout.flush()\n    return code", "    sys.stdout.flush()\n    return 0")], ""),
    ("cli: copy-first is on at a console in auto mode",
     [(CLI, '                          or (mode == "auto" and not interactive))', '                          or (mode == "auto"))')], ""),
    ("cli: copy-first is never on in auto mode",
     [(CLI, '                          or (mode == "auto" and not interactive))', "                          )")], ""),
    ("cli: --yes copy-first does not force it on",
     [(CLI, '    elif "copy-first" in scopes:\n        use_copy_first = True', '    elif "copy-first" in scopes:\n        use_copy_first = False')], ""),
    ("cli: --yes no-copy-first does not force it off",
     [(CLI, '    if "no-copy-first" in scopes:\n        use_copy_first = False', '    if "no-copy-first" in scopes:\n        use_copy_first = True')], ""),
    ("cli: --copy-first-max is ignored",
     [(CLI, "            max_bytes = parse_size(args.copy_first_max)", "            parse_size(args.copy_first_max)")], ""),
    ("cli: a scope error is not a usage error",
     [(CLI, '            print(verdict_line("safedel", "USAGE", str(exc)))\n            return EXIT_USAGE', '            print(verdict_line("safedel", "USAGE", str(exc)))\n            argv, scopes, yes_given = [a for a in argv if not a.startswith("--yes") and "," not in a], ("noninteractive",), True')], ""),
    ("cli: an unexpected exception exits 0",
     [(CLI, '            return _finish(EXIT_ERROR, "ERROR",', '            return _finish(EXIT_OK, "ERROR",')], ""),
    ("cli: an older engine is not reported (the command goes on)",
     [(CLI, "    too_old = _engine_too_old()\n    if too_old:\n", "    too_old = _engine_too_old()\n    if False:\n")], ""),
    ("cli: a current engine takes the older-engine path",
     [(CLI, "    if _ENGINE_IMPORT_ERROR is None:\n        return None\n", "    if False:\n        return None\n")], ""),
    ("cli: --force-identity is accepted but not passed on",
     [(CLI, '        extra = {"force_identity": True} if args.force_identity else {}', "        extra = {}")], ""),
    ("cli: the report says 'recover last'",
     [(CLI, 'print(f"\\n  To recover:  dz safedel recover {result.folder_name}")', 'print(f"\\n  To recover:  dz safedel recover last")')], ""),
]


def build_copy(root):
    lib = os.path.join(root, "lib")
    tool = os.path.join(root, "tool")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(os.path.join(LIB_REPO, "dazzlecmd_lib"),
                    os.path.join(lib, "dazzlecmd_lib"), ignore=ignore)
    os.makedirs(os.path.join(lib, "tests"))
    for name in ("conftest.py", "test_core_safedel_truth.py",
                 "test_core_safedel_registry.py",
                 "test_core_safedel_layout.py",
                 "test_core_safedel_recovery_fidelity.py",
                 "test_core_safedel_cross_drive_links.py",
                 "test_core_safedel_broken_links.py",
                 "test_core_safedel_alt_path.py",
                 "test_core_safedel_writer_version.py",
                 "test_core_safedel_linkinfo.py",
                 "test_core_safedel_streams.py",
                 "test_core_safedel_guard.py",
                 "test_core_safedel_real_repo_round_trip.py",
                 "test_core_safedel_linkkinds.py",
                 "test_core_safedel_settle.py",
                 "test_core_safedel_defects.py",
                 "test_core_safedel_hotfix.py",
                 "test_core_safedel_recover_fixes.py",
                 "test_core_safedel.py"):
        shutil.copy2(os.path.join(LIB_REPO, "tests", name), os.path.join(lib, "tests", name))
    os.makedirs(os.path.join(tool, "tests"))
    shutil.copy2(os.path.join(TOOL_DIR, "safedel.py"), os.path.join(tool, "safedel.py"))
    shutil.copytree(os.path.join(TOOL_DIR, "_lib"), os.path.join(tool, "_lib"), ignore=ignore)
    for name in ("conftest.py", "test_cli_truth.py", "test_cli_report.py",
                 "test_cli_layout.py"):
        shutil.copy2(os.path.join(TOOL_DIR, "tests", name), os.path.join(tool, "tests", name))
    # The worktree-teardown command and its engine were removed on 2026-11-18
    # (dazzlecmd 0.12.29, dazzlecmd-lib 0.10.41); the "worktree:" and
    # "wt cli:" entries above are kept as a record and are skipped as GONE
    # when their file is not in the copy. If the code is ever restored from
    # private/revisions, they apply again.
    if os.path.isfile(os.path.join(WT_DIR, "worktree_teardown.py")):
        wt = os.path.join(root, "wt")
        os.makedirs(os.path.join(wt, "tests"))
        shutil.copy2(os.path.join(WT_DIR, "worktree_teardown.py"), os.path.join(wt, "worktree_teardown.py"))
        shutil.copy2(os.path.join(WT_DIR, "tests", "test_worktree_teardown.py"),
                     os.path.join(wt, "tests", "test_worktree_teardown.py"))
    return lib, tool


def run_tests(root):
    """Run both test sets against the copy; return (failed test ids, tail)."""
    env = dict(os.environ)
    # The copy goes FIRST; anything already on PYTHONPATH (the sibling
    # source trees a WSL run imports from) stays reachable after it.
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.join(root, "lib")]
        + [p for p in env.get("PYTHONPATH", "").split(os.pathsep)
           if p and os.path.basename(p.rstrip("/\\")) != "dazzlecmd-lib"])
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    failed, tails = [], []
    for cwd, target in ((os.path.join(root, "lib"), "tests"),
                        (os.path.join(root, "tool"), "tests"),
                        (os.path.join(root, "wt"), "tests")):
        if not os.path.isdir(os.path.join(cwd, target)):
            continue        # that part is no longer in the tree
        p = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "-x" if False else "--no-header", "--tb=no", "-rfE", target],
            cwd=cwd, env=env, capture_output=True, text=True, timeout=600)
        for line in p.stdout.splitlines():
            if line.startswith(("FAILED ", "ERROR ")):
                failed.append(line.split(" - ")[0].split(" ", 1)[1].split("::", 1)[-1])
        last = [ln for ln in p.stdout.splitlines() if ln.strip()]
        tails.append(last[-1] if last else "(no output) rc=%d %s" % (p.returncode, p.stderr[-200:]))
    return failed, tails


def main(argv):
    only = argv[1] if len(argv) > 1 else None
    root = tempfile.mkdtemp(prefix="dz-redgreen-p1-")
    lib, tool = build_copy(root)
    print("copy:", root)
    print("real source is not modified; the copy is left in place.\n")

    failed, tails = run_tests(root)
    print("GREEN baseline on the copy:", " | ".join(tails))
    if failed:
        print("baseline is not green -- stopping:", failed)
        return 2

    platform = "windows" if sys.platform == "win32" else "posix"
    unpinned = []
    results = {}        # reversion -> the tests it turned red
    for name, edits, note in MUTATIONS:
        if only and only not in name:
            continue
        if note in ("windows", "posix") and note != platform:
            print("SKIP  %-74s (runs on %s)" % (name, note))
            continue
        gone = [rel for rel, _old, _new in edits
                if not os.path.isfile(os.path.join(root, rel.replace("/", os.sep)))]
        if gone:
            print("GONE  %-74s (%s is no longer in the tree)" % (name, gone[0]))
            continue
        originals = {}
        problem = None
        for rel, old, new in edits:
            path = os.path.join(root, rel.replace("/", os.sep))
            text = originals.get(path)
            if text is None:
                with open(path, "r", encoding="utf-8", newline="") as fh:
                    text = fh.read()
                originals[path] = text
            current = getattr(main, "_cur", {}).get(path, text)
            count = current.count(old)
            if count != 1:
                problem = "anchor found %d times in %s: %r" % (count, rel, old[:60])
                break
            main._cur = getattr(main, "_cur", {})
            main._cur[path] = current.replace(old, new)
        if problem:
            print("BROKEN %-73s %s" % (name, problem))
            unpinned.append(name + " [anchor]")
            main._cur = {}
            continue
        for path, text in main._cur.items():
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        try:
            failed, tails = run_tests(root)
        finally:
            for path, text in originals.items():
                with open(path, "w", encoding="utf-8", newline="") as fh:
                    fh.write(text)
            main._cur = {}
        results[name] = sorted(set(failed))
        if failed:
            print("RED   %-74s %d test(s): %s" % (name, len(failed), ", ".join(sorted(set(failed))[:3])
                                                + (" ..." if len(set(failed)) > 3 else "")))
        elif note == "second-layer":
            print("GREEN %-74s (expected: the first layer still holds; audited by the paired mutation)" % name)
        else:
            print("GREEN %-74s <-- NOT PINNED" % name)
            unpinned.append(name)

    failed, tails = run_tests(root)
    print("\nGREEN again on the restored copy:", " | ".join(tails))
    out = os.environ.get("REDGREEN_JSON")
    if out:
        # Which tests has a reversion ever turned red? A test in `collected`
        # that appears under no reversion has never shown it can fail here.
        import json
        collected = []
        for sub in ("lib", "tool", "wt"):
            if not os.path.isdir(os.path.join(root, sub, "tests")):
                continue
            p = subprocess.run(
                [sys.executable, "-m", "pytest", "--collect-only", "-q",
                 "-p", "no:cacheprovider", "-o", "addopts=", "tests"],
                cwd=os.path.join(root, sub), capture_output=True, text=True,
                env=dict(os.environ, PYTHONPATH=os.path.join(root, "lib")))
            collected += [sub + "/" + ln.strip() for ln in p.stdout.splitlines()
                          if "::" in ln]
        with open(out, "w", encoding="utf-8") as fh:
            json.dump({"reversions": results, "collected": collected}, fh, indent=1)
        print("wrote", out)
    print("unpinned: %d" % len(unpinned))
    for u in unpinned:
        print("  -", u)
    return 1 if unpinned or failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
