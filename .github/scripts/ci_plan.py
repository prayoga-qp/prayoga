#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""What the checks of tests.yml (fast) and slow.yml run for this push or pull request: prints tree=, root=, server=, web= lines for $GITHUB_OUTPUT and
says why in the run's summary.

- a run started by hand or on schedule: everything;
- main: everything, unless its git tree already passed all three jobs (an artifact "tests-passed-<tree>"): nothing;
- another branch: by the paths changed since the push's previous head (a new branch: since it left main):
  web/ only -> the front end (plus the root tests when web/public or the branding constants changed: the root tests
  read them); documentation only (docs/, *.md) -> the root tests (they check the guides and public pages); anything
  else -> the root and server tests, and the front end too when web/ or .github/ changed. Nothing known about the
  changes (a first push of an empty branch, a rewritten history): everything.
"""
import json
import os
import subprocess
import sys

ZERO = "0" * 40


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def changed_files(before: str, ref: str):
    """The paths changed by this push, or None when they cannot be known."""
    try:
        if before and before != ZERO:
            git("cat-file", "-e", before + "^{commit}")
            return git("diff", "--name-only", before, "HEAD").splitlines()
        base = git("merge-base", "origin/main", "HEAD")
        return git("diff", "--name-only", base, "HEAD").splitlines()
    except subprocess.CalledProcessError:
        return None


def is_doc(p: str) -> bool:
    return p.startswith("docs/") or (p.endswith(".md") and not p.startswith(("web/src/", ".github/")))


def plan(files) -> dict:
    if not files:
        return {"root": True, "server": True, "web": True, "why": "no list of changed paths: everything"}
    web_files = [p for p in files if p.startswith("web/")]
    other = [p for p in files if not p.startswith("web/")]
    ci = any(p.startswith(".github/") for p in files)
    docs_only = bool(other) and all(is_doc(p) for p in other)
    root_reads_web = any(p.startswith("web/public/") or p.startswith("web/src/lib/branding") for p in web_files)
    out = {"web": bool(web_files) or ci,
           "root": bool(other) or root_reads_web,
           "server": bool(other) and not docs_only}
    kinds = []
    if web_files:
        kinds.append(f"{len(web_files)} under web/")
    if other:
        kinds.append(f"{len(other)} elsewhere" + (" (documentation only)" if docs_only else ""))
    out["why"] = f"{len(files)} path(s) changed: " + ", ".join(kinds)
    return out


def main() -> int:
    event, ref, before = os.environ.get("EVENT", ""), os.environ.get("REF", ""), os.environ.get("BEFORE", "")
    tree = git("rev-parse", "HEAD^{tree}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if event in ("workflow_dispatch", "schedule"):
        p = {"root": True, "server": True, "web": True, "why": "started by hand or on schedule: everything"}
    elif ref == "refs/heads/main":
        p = {"root": True, "server": True, "web": True, "why": "main: everything"}
        try:
            found = subprocess.run(["gh", "api", f"repos/{os.environ['REPO']}/actions/artifacts?name=tests-passed-{tree}&per_page=20",
                                    "--jq", "[.artifacts[] | select(.expired | not)] | length"],
                                   capture_output=True, text=True, check=True).stdout.strip()
        except (subprocess.CalledProcessError, KeyError, FileNotFoundError):
            found = "0"
        if found not in ("", "0"):
            p = {"root": False, "server": False, "web": False,
                 "why": f"main: this code (tree `{tree}`) already passed all three jobs on a branch - skipped"}
    else:
        p = plan(changed_files(before, ref))
    print(f"tree={tree}")
    for k in ("root", "server", "web"):
        print(f"{k}={'true' if p[k] else 'false'}")
    line = (f"**{p['why']}** - root tests: {'yes' if p['root'] else 'skipped'}, web platform: "
            f"{'yes' if p['server'] else 'skipped'}, front end: {'yes' if p['web'] else 'skipped'}")
    print(line, file=sys.stderr)
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
