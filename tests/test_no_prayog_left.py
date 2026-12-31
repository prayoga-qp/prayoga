# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""After the PRAYOG -> PRAYOGA rename (docs/RENAME_PRAYOGA.md): the old name is left only where it was kept on purpose.

Kept: the file-format markers (prayog-qe-recipe, prayog-sk-model, ... - shared with SKFitter; read in both spellings,
written as prayoga-... since issue 38 step 2, and still in the examples), the vault's key-derivation salt, the local folder name PRAYOG-Code in a few
machine-specific paths (NQM/PRAYOG-Code), the compose
project / volume / database / Keycloak names of installs from before the rename, "made_by" labels in generated
example data, and the compatibility layer (lines marked COMPAT(prayog), compat/). When the compatibility layer goes,
shrink ALLOWED_FILES and the markers below."""
import os
import re

import _paths

ROOT = _paths.ROOT
FORMATS = re.compile(r"prayog-(?:qe-recipe|qe-provenance|qe-defect-states|qe-spin-texture|wannier-recipe|wannier-bands|"
                     r"wannier-summary|sk-model|tb-model|modified-model|continuum-model|property-result)\b")
# kept on purpose: the developer's folder, the vault salt, generated example data, the local compose project, the volume
# names of installs from before the rename (default prefix prayog_), and the old distribution name prayog-core (the
# licence inventory names a stale install of it)
KEPT = re.compile(r'NQM/PRAYOG-Code|"prayog-vault:"|"made_by": ?"PRAYOG[^"]*"|\bprayog-local\b'
                  r'|\bprayog_(?:pgdata|redisdata|valkeydata|files|caddy_data|work)\b|\bprayog[-_]core\b')
LINE_MARKERS = ("COMPAT(prayog)", "before the rename", "before the PRAYOGA rename", "\"compat/", "issue 38")
ALLOWED_FILES = {
    "deploy/docker-compose.yml", "deploy/docker-compose.local.yml",       # kept project, volume, database, realm names
    "deploy/keycloak/prayog-realm.json",                                  # the realm of installs from before the rename
    "docs/RENAME_PRAYOGA.md", "tests/test_no_prayog_left.py", "tests/test_prayog_compat.py",
    "server/tests/test_prayog_compat_server.py", "web/src/lib/legacyStorage.ts", "web/src/lib/legacyStorage.test.ts",
    "tests/test_deploy_domains.py",                                       # the old domain as test data
    "tests/test_deploy_volumes.py",                                       # the old volume names as test data
    "tests/test_deploy_compose.py",                                       # the local stack's kept names as test data
    "branding/prayoga_branding/formats.py", "tests/test_format_markers.py",  # issue 38: both marker spellings
}
ALLOWED_DIRS = ("compat/",)
SKIP_DIRS = {".git", "node_modules", "dist", "build", "__pycache__", ".pytest_cache", "Claude outputs"}
OLD = re.compile(r"prayog(?!a)", re.IGNORECASE)


def files():
    for top, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".") and not d.endswith(".egg-info")]
        for n in names:
            p = os.path.join(top, n)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if rel in ALLOWED_FILES or rel.startswith(ALLOWED_DIRS) or n.endswith((".zip", ".gz", ".npz", ".png", ".pdf")):
                continue
            try:
                with open(p, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if b"\0" in data[:8192] or b"rayog" not in data.lower():
                continue
            yield rel, data.decode("utf-8", errors="replace")


def test_old_name_only_where_kept():
    left = []
    for rel, text in files():
        for i, line in enumerate(text.splitlines(), 1):
            if any(m in line for m in LINE_MARKERS):
                continue
            rest = KEPT.sub("", FORMATS.sub("", line))
            if OLD.search(rest):
                left.append(f"{rel}:{i}: {line.strip()[:120]}")
    assert not left, "the old name PRAYOG is left in:\n" + "\n".join(left[:60])
