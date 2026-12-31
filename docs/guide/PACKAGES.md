# Course packages

A **course package** carries a course's assignments from one class to another, or from one PRAYOGA site to another:
titles and descriptions, the questions with their marks and marking guides, and each assignment's starting project.
The format is open and documented here. The courses themselves belong to their authors: the PRAYOGA / IIT Bombay
courses are "All rights reserved" and are kept outside the repository (`.gitignore` covers `courses/` and
`*.prayoga-course`, and a test fails if one is committed).

## The file

A package is a zip named `<key>-v<version>.prayoga-course`. It holds:

- `prayoga-package.yaml`, the manifest (below);
- for each assignment that starts from a project of its own: `projects/<folder>/project.json` (the product, the
  name and the set-up) and the project's input files as `projects/<folder>/files/<id>/<name>`.

```yaml
format: prayoga-package
format_version: 1
key: nano-2027                  # a-z, 0-9 and "-"
version: 3                      # a whole number
title: Nanoelectronics labs
author: A. Teacher
licence: All rights reserved    # or CC-BY-4.0, ...
description: Optional, Markdown.
assignments:
  - key: a1                     # unique in the package
    title: Band structure of graphene
    description: Markdown and LaTeX, as on the assignment page.
    marking_guides_to_students: never   # optional: never, released (after the marks) or always
    start:                      # optional: what the students copy
      project: projects/a1      #   a project in the package, or
      # example: dft-hbn        #   an illustrative project of the site
    questions:
      - text: What is the gap at K? Explain.
        kinds: [number, text]   # text, number, figure, table
        marks: 5                # optional
        require_frozen: true    # numbers, figures and tables frozen from a run (optional)
        marking_guide: About 0 eV (Dirac point); ...   # optional; staff only
```

Ids in a starting project's set-up are the ids of the files beside it (`files/<id>/`); `@project` stands for the
project itself. On import they become the new files' ids. Any other id is taken out of the set-up, as for a student's
copy: a package can never point at someone else's files, runs or projects.

**Limits:** the starting files of one assignment at most 10 MB (the site setting `PRAYOGA_PACKAGE_MAX_MB`); 100
assignments, 100 questions each, 2000 files in the zip. A package is refused, with every problem listed, when a path
is absolute or leaves the package, when the manifest is missing or wrong, or when a starting project is too large.

## Libraries

Packages are kept in libraries, one package per key and version in each:

| Library | Who adds and deletes | Who reads and uses |
| --- | --- | --- |
| **My library** | the teacher | the teacher |
| **The group's library** | the group's admins (and site admins) | the group's teachers and admins |
| **The site library** | site admins | every teacher and group admin |

The **Course packages** page (in the menu for teachers and admins) shows each library you read, with **Add a
package…** where you may add, **Download** and **Delete**. Students read no library. The lists show each package's title, author, licence and its assignments (titles,
number of questions, total marks); the questions themselves and the marking guides are only in the file, which those
who read the library may download (logged).

- **Use in my class** (class page → Assignments → **From a course package…**; all the package's assignments, or
  the ones ticked): they arrive in the class as **drafts**, with their
  questions, marking guides and a starting project of the teacher's own, within the teacher's plan. Each assignment
  remembers the package and version it came from.
- **Import and use in class:** in the same dialog, upload a package file straight from the class: it goes into your library (the same
  file there already is used again) and then into the class.
- **vN available:** when a library you read has a later version of the package, the assignment says so on the
  class page and the assignment page (for the teacher and TAs). Nothing changes by itself: the assignment is a copy, and stays as it is; use the new version to
  get new drafts. Deleting a package from a library keeps the assignments made from it.

**Export from a class:** class page → Assignments → **Export as course package…** (the teacher): tick the
assignments, set the key, version, title, author and licence, then **Download the file** and / or **Add to** your
library (and the group's or the site's, where you may add). The file is the same as the command line's export.

**Marking guides:** each question can have a marking guide (the expected answer and how to mark it), written in the
question's **Edit** dialog. The teacher and TAs see it under the question on the assignment page, and, folded, under
each question of a submission and beside each question in the marking panel. Changing a guide makes no new version of
the question and sends no notice.

Students see the guides only as the assignment's setting **Show marking guides to students** says (assignment page,
set by the teacher; logged): **Never** (the default), **After the marks are released**, or **Always** - and then only
on their own submission's page and its print, never in the assignment, the questions or any export. A package carries
the setting (`marking_guides_to_students` per assignment).

## Export and import (command line)

On the server (in the api container), as the operator:

```
python -m prayoga_server.packages validate nano-v3.prayoga-course
python -m prayoga_server.packages export --class <class id> --key nano --version 3 \
    --title "Nanoelectronics labs" --author "A. Teacher" --licence "All rights reserved" [-o file]
python -m prayoga_server.packages import nano-v3.prayoga-course --class <class id> [--as teacher@example.org]
python -m prayoga_server.packages add nano-v3.prayoga-course --library site|group|user [--group <id>] \
    --as someone@example.org
```

- **Export** takes every assignment of the class (or `--assignment <id>` for some, in that order), with each
  template's set-up and input files; results and runs stay out. A template above the limit is refused, unless it is
  the teacher's copy of an illustrative project: then the package names the illustrative project and says so.
  The same class gives the same bytes.
- **Import** adds the assignments to the class as **drafts**; the teacher (or `--as`) owns the new starting projects,
  within their plan. Nothing reaches students until the teacher opens an assignment. Each import is in the audit log
  (`assignment.imported`, with the package's key and version).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
