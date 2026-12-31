# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Figures of a job's results for "Download figures" (prayoga_core.figures draws them): the project's name and the
run for the footer, and the zip of the figures saved in the project (``result["figures_file"]``; the web shows
"Download figures" when a result has one, next to "Download data")."""
from __future__ import annotations

import io
import os
import zipfile
from typing import Iterable, Optional


def project_name(ctx) -> Optional[str]:
    """The name of the job's project (None when it has none)."""
    try:
        from .db import session_factory
        from .models import Project
        with session_factory()() as s:
            p = s.get(Project, ctx.project_id) if ctx.project_id else None
            return p.name if p is not None else None
    except Exception:  # noqa: BLE001 - the footer is a convenience
        return None


def save_zip(ctx, paths: Iterable[str], name: str, folder: str = "figures") -> Optional[str]:
    """Save the figures as one zip in the project (``<folder>/<file>`` inside); its file id, or None without
    figures."""
    paths = [p for p in paths if os.path.isfile(p)]
    if not paths:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(paths):
            zf.write(p, f"{folder}/{os.path.basename(p)}")
    return ctx.save_file(name, buf.getvalue(), "application/zip")


def render_views(ctx, views: list, out_dir: str, stems: list, footer: str) -> tuple:
    """Draw each view (prayoga_core.figures.render_view) to ``<out_dir>/<stem>.png / .svg``; drawing problems do not
    fail the job: (paths, notes)."""
    from prayoga_core.figures import plotted, render_view
    paths, notes = [], []
    for v, stem in zip(views, stems):
        if not plotted(v):
            continue
        try:
            paths += render_view(v, os.path.join(out_dir, stem), footer=footer)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"figure {stem} could not be drawn: {type(exc).__name__}: {exc}")
            ctx.log(notes[-1])
    return paths, notes


# == figures made later, for runs from before the figures (11 Dec 2026) ================================================
# A product registers, per job kind, a maker: maker(ctx, job) -> the figures zip's file id, or None when the stored
# results do not hold what the figures need. ``possible(job)`` says beforehand whether it can (the web shows "Make
# figures" then). The figures are drawn as the run would have drawn them: the same views, footer and file names.
MAKERS: dict = {}


def register_maker(kinds, maker, possible) -> None:
    for k in kinds:
        MAKERS[k] = (maker, possible)


def can_make(job) -> bool:
    """A finished run without figures whose stored results allow them."""
    res = job.result if isinstance(job.result, dict) else None
    entry = MAKERS.get(job.kind)
    if job.status != "succeeded" or not res or res.get("figures_file") or entry is None:
        return False
    try:
        return bool(entry[1](job))
    except Exception:  # noqa: BLE001 - an old result of an unexpected shape: no button
        return False


def make_for_job(job_id: str, factory=None, storage=None) -> Optional[str]:
    """Draw the figures of a finished run from its stored results, save the zip in its project (as a file of the run)
    and record it in the run's result (``figures_file``); the zip's file id. ValueError when the run has figures
    already or its results do not allow them."""
    import shutil
    import tempfile
    from .db import session_factory
    from .jobs import JobContext
    from .models import Job
    from .products import load_products
    from .storage import get_storage
    load_products()
    factory = factory or session_factory()
    storage = storage or get_storage()
    with factory() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("No such run.")
        if (job.result or {}).get("figures_file"):
            raise ValueError("This run has its figures already.")
        if not can_make(job):
            raise ValueError("The stored results of this run do not hold what its figures need: only its data can "
                             "be downloaded.")
        s.expunge(job)
    work = tempfile.mkdtemp(prefix="prayoga-figures-")
    try:
        ctx = JobContext(job.id, job.owner_id, job.project_id, 600, storage, factory, work)
        fid = MAKERS[job.kind][0](ctx, job)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not fid:
        raise ValueError("No figure could be drawn from this run's stored results.")
    with factory() as s:
        j = s.get(Job, job_id)
        res = dict(j.result or {})
        res["figures_file"] = fid
        if isinstance(res.get("files"), dict) and j.kind.startswith("properties."):
            res["files"] = {**res["files"], "figures_zip": fid}
        j.result = res                                       # a new dict: the JSON column sees the change
        s.commit()
    return fid
