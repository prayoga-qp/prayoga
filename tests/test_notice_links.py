# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every link the server puts in a notice (Notification(link=...), the _notify / notify helpers) is one of the patterns
in web/src/noticeLinks.json, whose examples web/src/noticeLinks.test.tsx routes to their pages (stack test of 0020: a
link the app had no page for opened the home page)."""
import ast
import glob
import json
import os

import _paths

R = _paths.ROOT
LINK_ARG = {"Notification": None, "notify": 4, "class_notify": 4}          # positional index of the link, if any
CALLS = {"K.example_link(body.example_id)": "/m/{x}/examples/{x}"}             # helpers that make a link
PASSED_ON = {"link"}                                                           # a wrapper passing its own argument on


def _patterns(node):
    if isinstance(node, ast.Constant):
        return [] if node.value is None else [node.value]
    if isinstance(node, ast.JoinedStr):
        return ["".join(v.value if isinstance(v, ast.Constant) else "{x}" for v in node.values)]
    if isinstance(node, ast.IfExp):
        return _patterns(node.body) + _patterns(node.orelse)
    src = ast.unparse(node)
    if src in PASSED_ON:
        return []
    assert src in CALLS, f"a notice link the test does not know how to read: {src}"
    return [CALLS[src]]


def server_links():
    found = set()
    for path in glob.glob(os.path.join(R, "server", "prayoga_server", "**", "*.py"), recursive=True):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if name == "_notify":
                idx = 5 if path.endswith("members.py") else 4                 # members.py's has a kind first
            elif name in LINK_ARG:
                idx = LINK_ARG[name]
            else:
                continue
            node = next((k.value for k in n.keywords if k.arg == "link"), None)
            if node is None and idx is not None and len(n.args) > idx:
                node = n.args[idx]
            if node is not None:
                found.update(_patterns(node))
    return found


def test_every_notice_link_has_a_page():
    known = {x["pattern"] for x in json.load(open(os.path.join(R, "web", "src", "noticeLinks.json"),
                                                  encoding="utf-8"))["links"]}
    links = server_links()
    assert "/study/s/{x}" in links and "/assignments/{x}" in links           # the reader finds them
    assert links <= known, f"add these to web/src/noticeLinks.json (and a page if there is none): {sorted(links - known)}"
