# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Write the release's Zenodo DOI into the two places that cite it: CITATION.cff (doi) and the about page's
software citation (web/public/about.html). docs/RELEASING.md, "Release day".

    python tools/release/set_doi.py 10.5281/zenodo.1234567      # or https://doi.org/10.5281/zenodo.1234567
    python tools/release/set_doi.py --check                     # fail while the DOI is not set

Replaces the placeholder (zenodo.XXXXXXX) or an earlier DOI; nothing else is changed (the files' line endings, LF or
CRLF, are kept)."""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOI = re.compile(r"10\.5281/zenodo\.(?:\d+|XXXXXXX)")
PLACES = (("CITATION.cff", re.compile(r"(?m)^(doi: )(\S+)(?=\r?$)")),     # LF or CRLF (a Windows checkout)
          (os.path.join("web", "public", "about.html"), re.compile(r"(https://doi\.org/)(10\.5281/zenodo\.\S+?)(?=</pre>)")))


def _rw(rel, fn=None):
    path = os.path.join(ROOT, rel)
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    if fn is None:
        return text
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(fn(text))


def current():
    """{file: the DOI written there} (the placeholder too)."""
    out = {}
    for rel, pat in PLACES:
        m = pat.findall(_rw(rel))
        if len(m) != 1:
            raise SystemExit(f"{rel}: expected one DOI, found {len(m)}")
        out[rel] = m[0][1]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doi", nargs="?")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check or not a.doi:
        cur = current()
        bad = {f: d for f, d in cur.items() if "XXXXXXX" in d or not DOI.fullmatch(d)}
        for f, d in cur.items():
            print(f"{f}: {d}")
        if len(set(cur.values())) > 1:
            print("the files carry different DOIs")
            return 1
        return 1 if bad else 0
    doi = re.sub(r"^https?://doi\.org/", "", a.doi.strip())
    if not re.fullmatch(r"10\.5281/zenodo\.\d+", doi):
        raise SystemExit(f"{a.doi!r} is not a Zenodo DOI (10.5281/zenodo.<number>)")
    for rel, pat in PLACES:
        _rw(rel, lambda t, pat=pat: pat.sub(lambda m: m.group(1) + doi, t, count=1))
    print("\n".join(f"{f}: {d}" for f, d in current().items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
