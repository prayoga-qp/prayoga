# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Course packages (groups G9): a course's assignments, questions and starting projects in one file, to hand from one
class (or site) to another. The format is open (docs/guide/PACKAGES.md); the content of a package is its author's
(the PRAYOGA / IIT Bombay courses are kept outside the repository: .gitignore, tests/test_no_packages.py).

A package is a zip (``<key>-v<version>.prayoga-course``) holding:

- ``prayoga-package.yaml``, the manifest::

    format: prayoga-package
    format_version: 1
    key: nano-2027                  # a-z, 0-9 and "-"; with the version, names the package
    version: 3                      # a whole number; a later version of the same key replaces nothing by itself
    title: Nanoelectronics labs
    author: ...
    licence: All rights reserved    # or CC-BY-4.0, ...
    description: ...                # optional (Markdown)
    assignments:
      - key: a1                     # unique in the package
        title: Band structure of graphene
        description: ...            # Markdown + LaTeX, as on the assignment page
        marking_guides_to_students: never   # optional: never (default), released (after the marks) or always
        start:                      # optional: the starting project the students copy
          example: dft-hbn          #   an illustrative project of the site, or
          project: projects/a1      #   a folder of the zip: project.json (product, name, set-up) and files/<id>/<name>
        questions:
          - text: ...               # Markdown + LaTeX
            kinds: [text, number]   # text, number, figure, table
            marks: 5                # optional
            require_frozen: false   # numbers, figures and tables frozen from a run
            marking_guide: ...      # optional: the expected answer and how to mark it; staff only

- ``projects/<folder>/project.json`` and ``projects/<folder>/files/<id>/<name>`` for each ``start.project``. The ids
  in the set-up are those of the files beside it; on import they become the new files' ids, and any other id in the
  set-up (a run's results, another project) is taken out, as for a student's copy (copying.py); "@project" stands
  for the project itself.

Limits: the starting files of one assignment at most ``PRAYOGA_PACKAGE_MAX_MB`` (default 10 MB; export refuses
more), 100 assignments, 100 questions each, 2000 entries in the zip. Reading checks every path (no absolute paths,
no "..") and the unpacked size.

Here: read / validate / write, export of a class, import into a class as draft assignments; the libraries (site,
group, a teacher's own: G9b), "Use in my class" and the "vN available" check. Who may do it is the caller's (the
routes, api/packages.py, and the CLI run by the operator: ``python -m prayoga_server.packages``)."""
from __future__ import annotations

import argparse
import io
import json
import posixpath
import re
import sys
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import yaml

from .entitlements import LimitError
from .quotas import AccountError

FORMAT = "prayoga-package"
FORMAT_VERSION = 1
MANIFEST = "prayoga-package.yaml"
SUFFIX = ".prayoga-course"
KINDS = ("text", "number", "figure", "table")
KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_ASSIGNMENTS, MAX_QUESTIONS, MAX_ENTRIES = 100, 100, 2000
MAX_TEXT = 20000
MB = 1024 * 1024
ZIP_TIME = (2026, 1, 1, 0, 0, 0)           # every entry's date: the same package gives the same bytes


class PackageError(ValueError):
    """A package that cannot be read, written or imported; ``problems`` lists each thing wrong."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass
class Package:
    manifest: dict
    files: Dict[str, bytes] = field(default_factory=dict)      # path in the zip -> bytes (the manifest left out)

    @property
    def name(self) -> str:
        return f"{self.manifest['key']}-v{self.manifest['version']}{SUFFIX}"


def max_mb() -> float:
    from .config import get_settings
    return float(get_settings().package_max_mb)


# == the manifest ======================================================================================================
def _text(problems: list, where: str, value, required: bool = False, most: int = MAX_TEXT) -> None:
    if value is None and not required:
        return
    if not isinstance(value, str) or (required and not value.strip()):
        problems.append(f"{where}: {'required, ' if required else ''}text")
    elif len(value) > most:
        problems.append(f"{where}: at most {most} characters")


def validate_manifest(m) -> List[str]:
    """What is wrong with the manifest ``m`` ([] when nothing): each with where it is."""
    p: List[str] = []
    if not isinstance(m, dict):
        return ["the manifest: a mapping (key: value lines)"]
    if m.get("format") != FORMAT:
        p.append(f"format: {FORMAT}")
    if m.get("format_version") != FORMAT_VERSION:
        p.append(f"format_version: {FORMAT_VERSION} (this PRAYOGA reads version {FORMAT_VERSION})")
    if not isinstance(m.get("key"), str) or not KEY.match(m["key"]):
        p.append("key: a-z, 0-9 and '-', at most 64")
    v = m.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        p.append("version: a whole number, 1 or more")
    _text(p, "title", m.get("title"), required=True, most=200)
    _text(p, "author", m.get("author"), required=True, most=200)
    _text(p, "licence", m.get("licence"), required=True, most=200)
    _text(p, "description", m.get("description"))
    known = {"format", "format_version", "key", "version", "title", "author", "licence", "description", "assignments"}
    p += [f"{k}: not part of format {FORMAT_VERSION}" for k in m if k not in known]
    items = m.get("assignments")
    if not isinstance(items, list) or not items:
        p.append("assignments: a list of one or more")
        return p
    if len(items) > MAX_ASSIGNMENTS:
        p.append(f"assignments: at most {MAX_ASSIGNMENTS}")
    keys = set()
    for i, a in enumerate(items):
        w = f"assignments[{i}]"
        if not isinstance(a, dict):
            p.append(f"{w}: a mapping")
            continue
        if not isinstance(a.get("key"), str) or not KEY.match(a["key"]):
            p.append(f"{w}.key: a-z, 0-9 and '-', at most 64")
        elif a["key"] in keys:
            p.append(f"{w}.key: {a['key']} twice")
        else:
            keys.add(a["key"])
        _text(p, f"{w}.title", a.get("title"), required=True, most=200)
        _text(p, f"{w}.description", a.get("description"))
        p += [f"{w}.{k}: not part of format {FORMAT_VERSION}" for k in a
              if k not in ("key", "title", "description", "start", "questions", "marking_guides_to_students")]
        if a.get("marking_guides_to_students", "never") not in ("never", "released", "always"):
            p.append(f"{w}.marking_guides_to_students: never, released or always")
        st = a.get("start")
        if st is not None:
            if not isinstance(st, dict) or len(st) != 1 or not (
                    isinstance(st.get("example"), str) or isinstance(st.get("project"), str)):
                p.append(f"{w}.start: either example: <id> or project: projects/<folder>")
            elif "project" in st and not re.match(r"^projects/[A-Za-z0-9._-]{1,64}$", st["project"]):
                p.append(f"{w}.start.project: projects/<folder> (letters, digits, '.', '_', '-')")
        qs = a.get("questions", [])
        if not isinstance(qs, list):
            p.append(f"{w}.questions: a list")
            continue
        if len(qs) > MAX_QUESTIONS:
            p.append(f"{w}.questions: at most {MAX_QUESTIONS}")
        for j, q in enumerate(qs):
            wq = f"{w}.questions[{j}]"
            if not isinstance(q, dict):
                p.append(f"{wq}: a mapping")
                continue
            _text(p, f"{wq}.text", q.get("text"), required=True)
            kinds = q.get("kinds", ["text"])
            if not isinstance(kinds, list) or not kinds or any(k not in KINDS for k in kinds):
                p.append(f"{wq}.kinds: one or more of {', '.join(KINDS)}")
            marks = q.get("marks")
            if marks is not None and (isinstance(marks, bool) or not isinstance(marks, (int, float))
                                      or not 0 <= marks <= 10000):
                p.append(f"{wq}.marks: a number from 0 to 10000")
            if not isinstance(q.get("require_frozen", False), bool):
                p.append(f"{wq}.require_frozen: true or false")
            _text(p, f"{wq}.marking_guide", q.get("marking_guide"))
            p += [f"{wq}.{k}: not part of format {FORMAT_VERSION}" for k in q
                  if k not in ("text", "kinds", "marks", "require_frozen", "marking_guide")]
    return p


# == reading and writing ===============================================================================================
def _safe(name: str) -> Optional[str]:
    """The entry's path, or None when it is not a plain relative path inside the package."""
    if not name or name.startswith("/") or "\\" in name or re.match(r"^[A-Za-z]:", name):
        return None
    norm = posixpath.normpath(name)
    if norm.startswith("..") or norm == "." or norm != name.rstrip("/"):
        return None
    return norm


def start_files(pkg: Package, folder: str) -> Dict[str, bytes]:
    """The files of a starting project (``projects/<folder>``): {path below files/: bytes}."""
    pre = folder.rstrip("/") + "/files/"
    return {k[len(pre):]: v for k, v in pkg.files.items() if k.startswith(pre)}


def _check_projects(pkg: Package, limit_mb: float) -> List[str]:
    from .products import PRODUCTS
    p = []
    for i, a in enumerate(pkg.manifest["assignments"]):
        folder = (a.get("start") or {}).get("project")
        if not folder:
            continue
        w = f"assignments[{i}].start.project"
        raw = pkg.files.get(f"{folder}/project.json")
        if raw is None:
            p.append(f"{w}: {folder}/project.json is not in the package")
            continue
        try:
            pj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            p.append(f"{folder}/project.json: not JSON")
            continue
        if not isinstance(pj, dict) or pj.get("product") not in PRODUCTS or not isinstance(pj.get("settings", {}), dict):
            p.append(f"{folder}/project.json: product (one of {', '.join(PRODUCTS)}), name and settings")
            continue
        if not isinstance(pj.get("name", ""), str) or len(pj.get("name", "")) > 120:
            p.append(f"{folder}/project.json: name, at most 120 characters")
        files = start_files(pkg, folder)
        for rel in files:
            parts = rel.split("/")
            if len(parts) != 2 or not re.match(r"^[0-9a-f]{32}$", parts[0]) or not parts[1]:
                p.append(f"{folder}/files/{rel}: files/<32-character id>/<name>")
        size = sum(len(b) for b in files.values()) / MB
        if size > limit_mb:
            p.append(f"{w}: its files are {size:.1f} MB, above this site's limit of {limit_mb:g} MB per assignment")
    return p


def read(data: bytes, limit_mb: Optional[float] = None) -> Package:
    """The package in ``data`` (the zip's bytes), checked; PackageError with every problem found."""
    limit_mb = max_mb() if limit_mb is None else limit_mb
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise PackageError("not a package (a zip file)") from None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_ENTRIES:
        raise PackageError(f"more than {MAX_ENTRIES} files in the package")
    most = (limit_mb * MB) * MAX_ASSIGNMENTS + 16 * MB          # the unpacked size can be no more than this
    if sum(i.file_size for i in infos) > most:
        raise PackageError("the package unpacks to more than it may hold")
    files, bad = {}, []
    for i in infos:
        path = _safe(i.filename)
        if path is None or (i.external_attr >> 16) & 0o170000 == 0o120000:      # outside the package, or a link
            bad.append(f"{i.filename}: not a plain path inside the package")
            continue
        with z.open(i) as fh:
            b = fh.read(i.file_size + 1)
        if len(b) != i.file_size:
            bad.append(f"{i.filename}: size does not match")
            continue
        files[path] = b
    if bad:
        raise PackageError(bad)
    raw = files.pop(MANIFEST, None)
    if raw is None:
        raise PackageError(f"{MANIFEST} is missing")
    try:
        manifest = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PackageError(f"{MANIFEST}: not YAML ({str(exc).splitlines()[0]})") from None
    problems = validate_manifest(manifest)
    if problems:
        raise PackageError(problems)
    pkg = Package(manifest, files)
    problems = _check_projects(pkg, limit_mb)
    if problems:
        raise PackageError(problems)
    return pkg


def write(pkg: Package) -> bytes:
    """The zip of ``pkg`` (checked as read() would; entries in order, one date: the same package, the same bytes)."""
    problems = validate_manifest(pkg.manifest)
    if problems:
        raise PackageError(problems)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        entries = [(MANIFEST, yaml.safe_dump(pkg.manifest, sort_keys=False, allow_unicode=True, width=100)
                    .encode("utf-8"))] + sorted(pkg.files.items())
        for name, data in entries:
            if _safe(name) is None:
                raise PackageError(f"{name}: not a plain path inside the package")
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return out.getvalue()


# == export of a class =================================================================================================
def export_class(db, k, *, key: str, version: int, title: str, author: str, licence: str, description: str = "",
                 assignment_ids: Optional[List[str]] = None, storage=None,
                 limit_mb: Optional[float] = None) -> Tuple[bytes, dict]:
    """(the package's bytes, a report) of the class ``k``'s assignments (all, or ``assignment_ids`` in that order):
    titles, descriptions, questions (with marking guides) and each template's set-up and input files. A template
    whose files are above the limit is refused, unless it is a copy of an illustrative project: then the package
    names that one (the report says so)."""
    from . import copying as C
    from .api.answers import questions_of
    from .models import Assignment, Project
    from .storage import get_storage
    storage = storage or get_storage()
    limit_mb = max_mb() if limit_mb is None else limit_mb
    q = db.query(Assignment).filter(Assignment.class_id == k.id)
    items = {a.id: a for a in q.all()}
    if assignment_ids:
        missing = [i for i in assignment_ids if i not in items]
        if missing:
            raise PackageError(f"not assignments of this class: {', '.join(missing)}")
        chosen = [items[i] for i in assignment_ids]
    else:
        chosen = sorted(items.values(), key=lambda a: (a.created_at, a.id))
    if not chosen:
        raise PackageError("the class has no assignments to export")
    files: Dict[str, bytes] = {}
    report = {"assignments": len(chosen), "questions": 0, "projects": 0, "files": 0, "bytes": 0, "examples": [],
              "dropped": []}
    out = []
    for n, a in enumerate(chosen, 1):
        akey = f"a{n}"
        item = {"key": akey, "title": a.title}
        if a.description:
            item["description"] = a.description
        if (a.guides_to_students or "never") != "never":
            item["marking_guides_to_students"] = a.guides_to_students
        tpl = db.get(Project, a.template_project_id) if a.template_project_id else None
        if tpl is not None:
            inputs, _ = C.plan_copy(db, tpl, with_results=False)
            size = C.copy_bytes(db, inputs)
            if size > limit_mb * MB:
                if not tpl.example_id:
                    raise PackageError(f"“{a.title}”: its starting project's files are {size / MB:.1f} MB, above the "
                                       f"limit of {limit_mb:g} MB per assignment")
                item["start"] = {"example": tpl.example_id}
                report["examples"].append({"assignment": a.title, "example": tpl.example_id})
            else:
                folder = f"projects/{akey}"
                found: set = set()
                C._ids_in(tpl.settings or {}, found)
                keep = {f.id for f in inputs}
                gone = {i: kind for i, kind in C._known_ids(db, found - keep).items()}
                gone.pop(tpl.id, None)
                rep = C.CopyReport()
                settings = C.remap(C.without_example_records(tpl.settings), {tpl.id: "@project"}, gone, rep)
                report["dropped"] += [f"{a.title}: {w} ({kind})" for w, kind, _ in rep.dropped]
                files[f"{folder}/project.json"] = json.dumps(
                    {"product": tpl.product, "name": tpl.name, "settings": settings}, indent=1,
                    sort_keys=True).encode("utf-8")
                for f in inputs:
                    files[f"{folder}/files/{f.id}/{f.name}"] = storage.get_bytes(f.key)
                    report["files"] += 1
                    report["bytes"] += int(f.size or 0)
                item["start"] = {"project": folder}
                report["projects"] += 1
        qs = []
        for qq in questions_of(db, a.id):
            one = {"text": qq.text, "kinds": list(qq.kinds or ["text"])}
            if qq.marks is not None:
                one["marks"] = int(qq.marks) if float(qq.marks).is_integer() else float(qq.marks)
            if qq.require_frozen:
                one["require_frozen"] = True
            if qq.marking_guide:
                one["marking_guide"] = qq.marking_guide
            qs.append(one)
        report["questions"] += len(qs)
        item["questions"] = qs
        out.append(item)
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "key": key, "version": version, "title": title,
                "author": author, "licence": licence}
    if description:
        manifest["description"] = description
    manifest["assignments"] = out
    pkg = Package(manifest, files)
    problems = _check_projects(pkg, limit_mb)
    if problems:
        raise PackageError(problems)
    return write(pkg), report


# == import into a class ===============================================================================================
def _starting_project(db, user, pkg: Package, a: dict, storage, keys: list):
    """The teacher's new template project of the package's assignment ``a`` (None without a start)."""
    from . import access as A
    from . import copying as C
    from .models import Project, StoredFile, new_id
    from .quotas import check_new_project, check_upload
    from .storage import object_key
    st = a.get("start") or {}
    if "example" in st:
        from fastapi import HTTPException
        from .api.examples import open_example
        try:
            own = db.get(Project, open_example(st["example"], user, db)["id"])
        except HTTPException as exc:
            raise PackageError(f"“{a['title']}”: the illustrative project {st['example']}: {exc.detail}") from None
        check_new_project(db, user)
        p, rep = C.copy_project(db, own, user, name=a["title"], storage=storage)
        keys += rep.keys
        return p
    if "project" not in st:
        return None
    folder = st["project"]
    pj = json.loads(pkg.files[f"{folder}/project.json"].decode("utf-8"))
    check_new_project(db, user)
    p = A.new_project(db, user, product=pj["product"], name=(pj.get("name") or a["title"])[:120], settings={})
    mapping = {"@project": p.id}
    for rel, data in sorted(start_files(pkg, folder).items()):
        old, name = rel.split("/", 1)
        check_upload(db, user, max(len(data), 1), project=p)
        fid = new_id()
        mapping[old] = fid
        key = object_key(user.id, p.id, fid, name)
        storage.put_bytes(key, data)
        keys.append(key)
        db.add(StoredFile(id=fid, owner_id=user.id, project_id=p.id, kind="input", name=name[:255], key=key,
                          size=len(data), status="ready"))
        db.flush()
    found: set = set()
    C._ids_in(pj.get("settings") or {}, found)
    gone = {i: "id" for i in found if i not in mapping}        # nothing of anyone else's: only the package's files
    p.settings = C.remap(C.without_example_records(pj.get("settings") or {}), mapping, gone, None)
    db.flush()
    return p


def import_into_class(db, user, k, pkg: Package, storage=None, items: Optional[List[str]] = None,
                      package_id: Optional[str] = None) -> List:
    """The package's assignments (all, or the keys ``items``) as drafts of the class ``k``, made by ``user`` (who
    owns the new template projects): flushed and logged, not committed. ``package_id``: the library's package they
    come from (recorded: "vN available" later). Stored objects written are deleted again if it fails."""
    from . import copying as C
    from .models import Assignment, AssignmentQuestion
    from .models import audit
    from .storage import get_storage
    storage = storage or get_storage()
    keys: list = []
    made = []
    chosen = [a for a in pkg.manifest["assignments"] if not items or a["key"] in items]
    if items and len(chosen) != len(set(items)):
        raise PackageError(f"not in the package: {', '.join(sorted(set(items) - {a['key'] for a in chosen}))}")
    try:
        for a in chosen:
            tpl = _starting_project(db, user, pkg, a, storage, keys)
            row = Assignment(class_id=k.id, template_project_id=tpl.id if tpl is not None else None,
                             title=a["title"].strip(), description=a.get("description") or "", status="draft",
                             package_id=package_id, package_key=pkg.manifest["key"], package_item=a["key"],
                             package_version=pkg.manifest["version"],
                             guides_to_students=a.get("marking_guides_to_students") or "never")
            db.add(row)
            db.flush()
            for n, q in enumerate(a.get("questions") or [], 1):
                qq = AssignmentQuestion(assignment_id=row.id, position=n, text=q["text"].strip(),
                                        kinds=[x for x in KINDS if x in (q.get("kinds") or ["text"])],
                                        marks=q.get("marks"), require_frozen=bool(q.get("require_frozen", False)),
                                        marking_guide=(q.get("marking_guide") or "").strip())
                db.add(qq)
            db.flush()
            audit(db, user.id, "assignment.imported", row.id, group_id=k.group_id,
                  **{"class": k.id, "package": pkg.manifest["key"], "version": pkg.manifest["version"],
                     "item": a["key"], "template": tpl.id if tpl is not None else None})
            made.append(row)
    except Exception:
        C.delete_objects(keys, storage)
        raise
    return made


# == libraries (G9b) ===================================================================================================
LIBRARIES = ("site", "group", "user")


def scope_of(library: str, group_id: Optional[str] = None, user_id: Optional[int] = None) -> str:
    return {"site": "site", "group": f"group:{group_id}", "user": f"user:{user_id}"}[library]


def can_add(db, user, library: str, group_id: Optional[str] = None) -> bool:
    """Who adds to (and deletes from) a library: the site's - site admins; a group's - its group admins and site
    admins; one's own - teachers and site admins."""
    from . import groups as G
    if library == "site":
        return bool(user.is_admin)
    if library == "group":
        return bool(group_id) and (user.is_admin or G.is_group_admin_of(db, user, group_id))
    if library == "user":
        return bool(user.is_admin or G.is_teacher(db, user))
    return False


def readable_scopes(db, user) -> List[str]:
    """The libraries ``user`` may read and use: their own; the site's, for teachers, group admins and site admins;
    a group's, for its teachers and group admins (site admins: every group's). Students: none."""
    from . import groups as G
    from .models import Group
    teacher_in = set(G.teacher_groups(db, user))
    admin_of = set(G.admin_groups(db, user))
    out = [scope_of("user", user_id=user.id)]
    if user.is_admin or teacher_in or admin_of:
        out.append("site")
    groups = {g for (g,) in db.query(Group.id).all()} if user.is_admin else teacher_in | admin_of
    out += [scope_of("group", g) for g in sorted(groups)]
    return out


def package_for(db, user, package_id: str, write: bool = False):
    """The library's package, if ``user`` may read it (``write``: delete it); else None."""
    from .models import CoursePackage
    cp = db.get(CoursePackage, package_id) if package_id else None
    if cp is None or cp.scope not in readable_scopes(db, user):
        return None
    if write and not can_add(db, user, cp.library, cp.group_id):
        return None
    return cp


def add_to_library(db, user, data: bytes, library: str, group_id: Optional[str] = None, storage=None):
    """The package in ``data``, checked and stored in a library: flushed and logged, not committed. PackageError when
    it does not read; FileExistsError when the library has that key and version."""
    import hashlib
    from .models import CoursePackage, audit, new_id
    from .storage import get_storage
    storage = storage or get_storage()
    pkg = read(data)
    m = pkg.manifest
    scope = scope_of(library, group_id, user.id)
    if db.query(CoursePackage.id).filter(CoursePackage.scope == scope, CoursePackage.key == m["key"],
                                         CoursePackage.version == m["version"]).first():
        raise FileExistsError(f"{m['key']} v{m['version']} is in this library already: give the new one a higher "
                              f"version")
    pid = new_id()
    key = f"packages/{scope.replace(':', '-')}/{pid}{SUFFIX}"
    storage.put_bytes(key, data, "application/zip")
    cp = CoursePackage(id=pid, scope=scope, library=library, group_id=group_id if library == "group" else None,
                       owner_id=user.id if library == "user" else None, key=m["key"], version=m["version"],
                       title=m["title"], author=m["author"], licence=m["licence"],
                       description=m.get("description") or "", manifest=summary(m), file_key=key, size=len(data),
                       sha256=hashlib.sha256(data).hexdigest(), uploaded_by=user.id)
    db.add(cp)
    db.flush()
    audit(db, user.id, "package.added", cp.id, group_id=cp.group_id, scope=scope, key=cp.key, version=cp.version,
          sha256=cp.sha256)
    return cp


def summary(m: dict) -> dict:
    """The manifest without the questions' text and marking guides (for the lists): assignments with their key,
    title, start and number of questions and marks."""
    return {"assignments": [{"key": a["key"], "title": a["title"],
                             "start": a.get("start"), "questions": len(a.get("questions") or []),
                             "marks": sum(float(q.get("marks") or 0) for q in a.get("questions") or [])}
                            for a in m["assignments"]]}


def package_bytes(cp, storage=None) -> bytes:
    from .storage import get_storage
    return (storage or get_storage()).get_bytes(cp.file_key)


def use_in_class(db, user, k, cp, items: Optional[List[str]] = None, storage=None) -> List:
    """"Use in my class": the library package ``cp``'s assignments (all, or ``items``) as drafts of ``k``."""
    from .models import audit
    pkg = read(package_bytes(cp, storage))
    made = import_into_class(db, user, k, pkg, storage=storage, items=items, package_id=cp.id)
    audit(db, user.id, "package.used", cp.id, group_id=k.group_id, **{"class": k.id, "key": cp.key,
                                                                     "version": cp.version, "assignments": len(made)})
    return made


def library_name(db, package_id: Optional[str]) -> Optional[str]:
    """Where a library package is: "Site library", "<group> library", "a teacher's library" (None: deleted)."""
    from .models import CoursePackage, Group
    cp = db.get(CoursePackage, package_id) if package_id else None
    if cp is None:
        return None
    if cp.library == "group":
        g = db.get(Group, cp.group_id)
        return f"{g.name if g else 'a group'} library"
    return "Site library" if cp.library == "site" else "a teacher's library"


def newer_version(db, user, a) -> Optional[dict]:
    """For an assignment made from a package: the highest later version of that package's key in the libraries
    ``user`` reads ({"id", "version", "title", "scope"}), or None."""
    from .models import CoursePackage
    if not a.package_key or a.package_version is None:
        return None
    best = db.query(CoursePackage).filter(CoursePackage.key == a.package_key, CoursePackage.version > a.package_version,
                                          CoursePackage.scope.in_(readable_scopes(db, user))) \
        .order_by(CoursePackage.version.desc(), CoursePackage.uploaded_at.desc()).first()
    return None if best is None else {"id": best.id, "version": best.version, "title": best.title,
                                      "library": best.library}


# == the command line ==================================================================================================
def _user(db, email: str):
    from .models import User
    u = db.query(User).filter(User.email == email.strip().lower()).one_or_none()
    if u is None:
        raise PackageError(f"no account {email}")
    return u


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m prayoga_server.packages",
                                description="Course packages: check, export a class, import into a class.")
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check a package file")
    v.add_argument("file")
    e = sub.add_parser("export", help="a class's assignments as a package")
    e.add_argument("--class", dest="class_id", required=True)
    e.add_argument("--key", required=True)
    e.add_argument("--version", type=int, default=1)
    e.add_argument("--title", required=True)
    e.add_argument("--author", required=True)
    e.add_argument("--licence", required=True, help='e.g. "All rights reserved" or CC-BY-4.0')
    e.add_argument("--assignment", action="append", default=None, help="only these (repeat; in this order)")
    e.add_argument("-o", "--out", default=None, help=f"the file (default: <key>-v<version>{SUFFIX})")
    i = sub.add_parser("import", help="a package's assignments into a class, as drafts")
    i.add_argument("file")
    i.add_argument("--class", dest="class_id", required=True)
    i.add_argument("--as", dest="email", default=None, help="the teacher who owns the starting projects "
                                                            "(default: the class's teacher)")
    ad = sub.add_parser("add", help="a package into a library")
    ad.add_argument("file")
    ad.add_argument("--library", choices=LIBRARIES, required=True)
    ad.add_argument("--group", default=None, help="the group (library group)")
    ad.add_argument("--as", dest="email", required=True, help="who adds it (and owns it, library user)")
    a = p.parse_args(argv)
    try:
        if a.cmd == "validate":
            with open(a.file, "rb") as fh:
                pkg = read(fh.read())
            m = pkg.manifest
            print(f"OK: {m['key']} v{m['version']} - {m['title']} ({m['licence']}): {len(m['assignments'])} "
                  f"assignment(s), {sum(len(x.get('questions') or []) for x in m['assignments'])} question(s)")
            return 0
        from .db import session_factory
        from .models import SchoolClass, User
        with session_factory()() as db:
            if a.cmd == "add":
                if a.library == "group" and not a.group:
                    raise PackageError("--group: the group's id")
                with open(a.file, "rb") as fh:
                    try:
                        cp = add_to_library(db, _user(db, a.email), fh.read(), a.library, a.group)
                    except FileExistsError as exc:
                        raise PackageError(str(exc)) from None
                db.commit()
                print(f"{cp.key} v{cp.version} in the {cp.scope} library ({cp.id})")
                return 0
            k = db.get(SchoolClass, a.class_id)
            if k is None:
                raise PackageError(f"no class {a.class_id}")
            if a.cmd == "export":
                data, rep = export_class(db, k, key=a.key, version=a.version, title=a.title, author=a.author,
                                         licence=a.licence, assignment_ids=a.assignment)
                out = a.out or f"{a.key}-v{a.version}{SUFFIX}"
                with open(out, "wb") as fh:
                    fh.write(data)
                print(f"{out}: {rep['assignments']} assignment(s), {rep['questions']} question(s), "
                      f"{rep['projects']} starting project(s), {rep['files']} file(s), {rep['bytes'] / MB:.1f} MB")
                for x in rep["examples"]:
                    print(f"  “{x['assignment']}”: too large, the package names the illustrative project {x['example']}")
                for x in rep["dropped"]:
                    print(f"  taken out of a set-up: {x}")
                return 0
            with open(a.file, "rb") as fh:
                pkg = read(fh.read())
            user = _user(db, a.email) if a.email else db.get(User, k.owner_id)
            made = import_into_class(db, user, k, pkg)
            db.commit()
            print(f"{len(made)} draft assignment(s) in “{k.title}”, starting projects owned by {user.email}")
            return 0
    except PackageError as exc:
        print("Not done:", file=sys.stderr)
        for x in exc.problems:
            print(f"  {x}", file=sys.stderr)
        return 2
    except (LimitError, AccountError) as exc:             # the teacher's plan (projects, files, storage)
        print(f"Not done: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
