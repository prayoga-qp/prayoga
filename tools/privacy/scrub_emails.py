# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Remove e-mail addresses from the run records kept in the repository (before a public release): the "email" of
the "user" in every provenance.json - also the copies inside zips (a DFT run's qe_run.zip, project zips) - so a
record names its user by name only. The rest of each file is left byte for byte (a text edit, not a rewrite of the
JSON); zips keep their member order, dates and compression.

    python tools/privacy/scrub_emails.py examples tests/data tests/fixtures tools [--check]

--check changes nothing and exits 1 when a file would change. tests/test_no_personal_emails.py fails on any e-mail
address left in tracked example / test data.
"""
import argparse
import gzip
import io
import json
import os
import re
import sys
import zipfile

EMAIL_KEY = re.compile(rb'(,\s*)?"email"\s*:\s*"[^"]*@[^"]*"(\s*,)?')


def scrub_json(data: bytes) -> bytes:
    """A provenance record without the user's e-mail ("email": "...@..." removed with one of its commas)."""
    def drop(m):
        return (m.group(2) or b"") if m.group(1) else b""
    out = EMAIL_KEY.sub(drop, data)
    if out != data:
        json.loads(out.decode("utf-8"))                                # still a valid record
    return out


def scrub_zip(data: bytes) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    changed, members = False, []
    for info in src.infolist():
        body = src.read(info.filename)
        new = scrub_member(info.filename, body)
        changed |= new != body
        members.append((info, new))
    if not changed:
        return data
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as dst:
        for info, body in members:
            dst.writestr(info, body, compress_type=info.compress_type)
    return buf.getvalue()


def scrub_member(name: str, data: bytes) -> bytes:
    base = os.path.basename(name)
    if base.endswith(".zip"):
        return scrub_zip(data)
    if base.endswith(".json.gz") or base == "provenance.json.gz":
        inner = gzip.decompress(data)
        new = scrub_member(base[:-3], inner)
        return data if new == inner else gzip.compress(new, mtime=0)
    if base.endswith(".json"):
        return scrub_json(data)
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    changed = []
    for root in a.roots:
        for dp, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__")]
            for f in sorted(files):
                if not f.endswith((".json", ".zip", ".json.gz")):
                    continue
                p = os.path.join(dp, f)
                with open(p, "rb") as fh:
                    data = fh.read()
                try:
                    new = scrub_member(f, data)
                except (ValueError, zipfile.BadZipFile, OSError) as exc:
                    print(f"skipped {p}: {exc}", file=sys.stderr)
                    continue
                if new != data:
                    changed.append(p)
                    if not a.check:
                        with open(p, "wb") as fh:
                            fh.write(new)
    for p in changed:
        print(("would change " if a.check else "scrubbed ") + p)
    print(f"{len(changed)} file(s)", file=sys.stderr)
    return 1 if (a.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
