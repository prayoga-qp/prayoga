# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Reading any PRAYOGA model file: ``load_model(path)`` returns the right class for the file.

    from prayoga_tb import load_model
    model = load_model("graphene_model.json")       # SKModel (prayog-sk-model), TBModel (prayog-tb-model) or
                                                    # ModifiedModel (prayog-modified-model: base + modifiers)
                                                    # or ContinuumModel (prayog-continuum-model: k·p on a grid)

Files may be gzip-compressed (``.json.gz``), as some illustrative projects keep them.
"""
from __future__ import annotations

import gzip
import hashlib
import json

from .model import TB_FORMAT, TBModel
from prayoga_branding.formats import same_format

SK_FORMAT = "prayoga-sk-model"
MODIFIED_FORMAT = "prayoga-modified-model"
CONTINUUM_FORMAT = "prayoga-continuum-model"
FORMATS = (SK_FORMAT, TB_FORMAT, MODIFIED_FORMAT, CONTINUUM_FORMAT)


def read_json(path: str) -> dict:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def model_from_dict(data: dict):
    """The model a file's contents describe: an SKModel, a TBModel, or a ModifiedModel (a base model with
    modifiers, which are applied again here)."""
    if not isinstance(data, dict):
        raise ValueError("A model file holds one JSON object.")
    fmt = data.get("format")                        # prayoga- (written) or prayog- (older files): issue 38
    if same_format(fmt, TB_FORMAT):
        return TBModel.from_dict(data)
    if same_format(fmt, SK_FORMAT):
        from .sk import SKModel                     # SKModel builds its blocks with SKFitter's code (lazy import)
        return SKModel.from_dict(data)
    if same_format(fmt, MODIFIED_FORMAT):
        from .modifiers import from_dict
        return from_dict(data)
    if same_format(fmt, CONTINUUM_FORMAT):
        from .continuum import ContinuumModel        # a k·p band on a grid (phase SC3)
        return ContinuumModel.from_dict(data)
    raise ValueError(f"Not a PRAYOGA model file (format {data.get('format')!r}; expected one of {', '.join(FORMATS)}).")


def load_model(path: str):
    """Read a model file (``<seed>_model.json``, optionally gzipped)."""
    return model_from_dict(read_json(path))


def model_sha256(data: bytes) -> str:
    """SHA-256 of a model file, the same everywhere a model is identified (a Wannier run's summary model_sha256, a
    Properties recipe's source.model_sha256, a Wannier import's check): a JSON model, gzipped or not, is hashed by its
    content - the parsed JSON written with sorted keys, no spaces and non-ASCII characters unescaped, in UTF-8:
    json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) - so formatting, key order and line ends
    do not change it (ensure_ascii's backslash-u escapes, e.g. of a Gamma label, would). Anything else: its bytes."""
    raw = data
    if data.startswith(b"\x1f\x8b"):
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError):
            return hashlib.sha256(raw).hexdigest()
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return hashlib.sha256(raw).hexdigest()
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def model_bytes(obj) -> bytes:
    """A model as the bytes model_sha256 hashes (JSON, sorted keys, no spaces, UTF-8): a file written with them has
    a plain SHA-256 (sha256sum, Get-FileHash) equal to its model_sha256. The fitted models of SKFitter fits and
    recipes are written so."""
    obj = json.loads(json.dumps(obj))                    # what a reader sees (keys as strings, tuples as lists)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def model_file_sha256(path: str) -> str:
    """model_sha256 of a file."""
    with open(path, "rb") as fh:
        return model_sha256(fh.read())
