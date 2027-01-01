# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's public pages (web/index.html and web/public/): the home / about page of v1.0.

* no word of what v1.0 does not have: the modules that left PRAYOGA on 23 Nov 2026 (QTetris, the quantum-dot
  simulator, qubit read-out), VASP, the TRL-4 pictures of the old page;
* every picture of the about page is there and used, and the screenshots are the ones tools/screenshots/home_screens.cjs
  takes, from illustrative projects that exist;
* the name, the expansion, the tagline, the credit line (support, not ownership) and the copyright holder, word for
  word from prayoga_branding; the sections of the v1.0 design; the recipe excerpts as the examples' files have them."""
import json
import os
import re
import sys

import pytest

import _paths
import prayoga_branding as B

R = _paths.ROOT
PUBLIC = os.path.join(R, "web", "public")
ABOUT = os.path.join(PUBLIC, "about.html")
GONE = re.compile(r"tetris|quantum[- ]dots?\b|qubits?\b|read-?out|elzerman|spin-valley|\bT1\b|\bVASP\b|\bTRL\b|QForge|"
                  r"master equations?", re.IGNORECASE)
SCREENS = {"dft": ("dft", "dft-mos2"), "skfitter": ("skfitter", "graphene-on-hbn"),
           "wannier": ("wannier", "wannier-bilayer-graphene"), "properties": ("properties", "props-hbn-valley"),
           "negf": ("negf", "negf-zigzag-ribbon")}


def _read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def _text(html):
    """The visible text: no comments, scripts, styles or tags, spaces collapsed."""
    html = re.sub(r"<!--.*?-->|<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace(" ,", ",").strip()


def _pages():
    yield os.path.join(R, "web", "index.html")
    yield os.path.join(R, "CITATION.cff")                 # the DOI (and its date) come with the release
    for d, _, files in os.walk(PUBLIC):
        for f in files:
            if f.endswith((".html", ".json", ".txt", ".css", ".js", ".svg")):
                yield os.path.join(d, f)


def test_no_retired_modules_in_public_pages():
    found = []
    for p in _pages():
        for n, line in enumerate(_read(p).splitlines(), 1):
            if GONE.search(line):
                found.append(f"{os.path.relpath(p, R)}:{n}: {line.strip()}")
    found += [os.path.relpath(os.path.join(d, f), R) for d, _, fs in os.walk(PUBLIC) for f in fs if GONE.search(f)]
    assert not found, "\n".join(found)


def test_about_pictures_present_and_used():
    html = _read(ABOUT)
    used = set(re.findall(r"about/([\w.-]+\.(?:jpg|jpeg|png|svg|webp|gif))", html))
    have = set(os.listdir(os.path.join(PUBLIC, "about")))
    assert used <= have, f"missing: {sorted(used - have)}"
    assert have <= used, f"not used by about.html: {sorted(have - used)}"
    assert have == {f"screen-{n}.jpg" for n in SCREENS} | {"logo-nqm.png"}
    for src in re.findall(r'<img[^>]*\ssrc="([^"]+)"', html):           # every <img> loads from web/public
        assert os.path.isfile(os.path.join(PUBLIC, src)), src
    for tag in re.findall(r"<img[^>]*>", html):                          # and says what it shows
        assert re.search(r'\salt="', tag), tag


def test_the_screenshot_tool_takes_these_pictures():
    tool = _read(os.path.join(R, "tools", "screenshots", "home_screens.cjs"))
    assert set(re.findall(r"^  async (\w+)\(page, open\)", tool, re.M)) == set(SCREENS)
    for name, (folder, example) in SCREENS.items():
        assert f'open("{example}")' in tool, example
        if folder != "dft":                    # examples/dft/ is not in every checkout (cloud copies)
            assert os.path.isfile(os.path.join(R, "examples", folder, example, "example.json")), example


def test_name_expansion_tagline_and_credit():
    html = _read(ABOUT)
    text = _text(html)
    assert f'id="expansion">{B.EXPANSION}</p>' in html                   # plain; the script marks it from the json
    assert 'fetch("/branding.json")' in html
    assert f'<span id="tagline">{B.TAGLINE}</span>' in html
    credits = [_text(m) for m in re.findall(r'<p class="credit-line">(.*?)</p>', html, re.S)]
    assert len(credits) == 2 and all(c == B.CREDIT_LINE for c in credits), credits   # under the hero and in the footer
    assert html.count('src="about/logo-nqm.png"') == 2
    footer = html[html.index('<footer id="contact">'):]
    assert 'class="credit-line"' in footer and f'href="{B.HUB_URL}"' in footer and f'href="{B.NQM_URL}"' in footer
    assert B.COPYRIGHT_NOTICE in text
    assert not re.search(r"developed (at|by)|a product of|owned by", text, re.I)   # support, not ownership


def test_credit_constants_agree_with_the_app():
    layout = _read(os.path.join(R, "web", "src", "components", "Layout.tsx"))
    assert f'export const HUB_URL = "{B.HUB_URL}";' in layout and f'export const NQM_URL = "{B.NQM_URL}";' in layout
    assert 'data-testid="credit-line"' in layout


def test_v1_sections():
    html = _read(ABOUT)
    for anchor in ("top", "workflow", "step-dft", "step-models", "step-properties", "step-negf", "reproducible",
                   "research-teaching", "run", "open-source", "license", "cite", "contact"):
        assert f'id="{anchor}"' in html, anchor
    assert re.search(r'<span class="badge" id="version">v1\.0</span>', html)
    assert ">Start free</a>" in html and ">Sign in</a>" in html
    # the three recipe files, without their format markers (the old-name markers stay until issue 38)
    assert "Quantum ESPRESSO recipe" in html and "Wannier recipe" in html and "Properties recipe" in html
    assert not re.search(r"-(qe|wannier|properties)-recipe", html)
    assert "pip install prayoga-core" in html
    footer = html[html.index('<footer id="contact">'):]
    for link in ("support@prayoga-qp.in", ">About</a>", ">Source code</a>", ">Licences</a>"):
        assert link in footer, link


def test_recipe_excerpts_come_from_the_examples():
    """The values the page shows are the examples' own."""
    qe_file = os.path.join(R, "examples", "dft", "dft-mos2", "recipe.json")
    if os.path.isfile(qe_file):
        qe = json.loads(_read(qe_file))
        assert qe["cutoffs"] == {"ecutwfc": 35, "ecutrho": 280} and qe["scf"]["kmesh"] == [12, 12, 1]
        assert qe["protocol"]["library"] == "SSSP 1.3.0 PBE efficiency" and qe["name"] == "MoS2 monolayer"
    w = json.loads(_read(os.path.join(R, "examples", "wannier", "wannier-bilayer-graphene", "recipe.json")))
    assert (w["seed"], w["mesh"], w["projections"]) == ("bilayer", [18, 18, 1], {"C": ["pz"]})
    assert w["windows"] == {"outer": [-25.0, 15.0], "frozen": [-2.5, 2.5]}
    p = _read(os.path.join(R, "examples", "properties", "props-hbn-valley", "properties_recipe.yaml"))
    assert "model_sha256: 95a1e399" in p and "calculator: geometric.berry_curvature" in p and "nk: 120" in p
    assert "name: 'hBN: valley Berry curvature'" in p


def _collapse(text):
    return re.sub(r"\s+", " ", text)


def test_docker_commands_are_the_docs_own():
    """The Docker card's commands are word for word the ones docs/LOCAL_TESTING.md and docs/PILOT_GUIDE.md give."""
    html = _read(ABOUT)
    local = re.search(r'<pre class="code docker-local">([^<]+)</pre>', html).group(1)
    server = re.search(r'<pre class="code docker-server">([^<]+)</pre>', html).group(1)
    assert local in _collapse(_read(os.path.join(R, "docs", "LOCAL_TESTING.md")))
    assert server in _collapse(_read(os.path.join(R, "docs", "PILOT_GUIDE.md")))
    assert "docs/LOCAL_TESTING.md" in html and "docs/PILOT_GUIDE.md" in html


def test_one_wording_for_the_free_plan():
    """Hero and Base card say the same, and it matches sign-up: approval on a server (deploy/.env.example)."""
    notes = {_text(n) for n in re.findall(r'<span class="[^"]*plan-note[^"]*">(.*?)</span>', _read(ABOUT), re.S)}
    assert len(notes) == 1 and "approved" in notes.pop()
    assert "PRAYOGA_REQUIRE_APPROVAL=true" in _read(os.path.join(R, "deploy", ".env.example"))


def test_placeholders_are_marked():
    """Before the first release (a .dev or rc version with no DOI yet), what changes at the release (repository links,
    the DOI) sits next to a PLACEHOLDER comment; at a release (X.Y.Z) no PLACEHOLDER is left, and the DOI is the one
    thing written at the last moment, by tools/release/set_doi.py - PRAYOGA_RELEASE=1 (test_no_placeholders_for_a_release)
    fails until it is. Between releases (X.Y.Z.devN after a release) both keep citing the last release: its version
    and its real DOI, no placeholder."""
    sys.path.insert(0, os.path.join(R, "core"))
    from prayoga_core import __version__
    html = _read(ABOUT)
    cff = _read(os.path.join(R, "CITATION.cff")).splitlines()
    i = next(n for n, line in enumerate(cff) if line.startswith("doi:"))
    if re.fullmatch(r"\d+\.\d+\.\d+", __version__):
        assert "PLACEHOLDER" not in html and not any("PLACEHOLDER" in line for line in cff)
        assert re.fullmatch(r"doi: 10\.5281/zenodo\.(\d+|XXXXXXX)", cff[i])
        assert any(line == f"date-released: {line.split(': ', 1)[-1]}" and re.fullmatch(
            r"date-released: \d{4}-\d{2}-\d{2}", line) for line in cff)
        return
    if re.fullmatch(r"doi: 10\.5281/zenodo\.\d+", cff[i]):          # after a release: the last one is cited
        assert "PLACEHOLDER" not in html and not any("PLACEHOLDER" in line for line in cff)
        assert cff[i].split("doi: ", 1)[1] in html and "zenodo.XXXXXXX" not in html
        return
    assert "zenodo.XXXXXXX" in html and html.count("PLACEHOLDER") >= 3
    assert "PLACEHOLDER" in cff[i - 1] or "XXXXXXX" not in cff[i]


@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["LF", "CRLF"])
def test_set_doi_writes_both_places(tmp_path, eol):
    """tools/release/set_doi.py writes one Zenodo DOI into CITATION.cff and the about page's citation (and only
    there), with LF or CRLF line endings (a Windows checkout) kept as they are; --check fails while the placeholder is
    left."""
    import importlib.util
    for rel in ("CITATION.cff", os.path.join("web", "public", "about.html")):
        os.makedirs(tmp_path / os.path.dirname(rel), exist_ok=True)
        with open(os.path.join(R, rel), encoding="utf-8", newline="") as fh:
            text = fh.read().replace("\r\n", "\n").replace("\n", eol)
        with open(tmp_path / rel, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    spec = importlib.util.spec_from_file_location("set_doi", os.path.join(R, "tools", "release", "set_doi.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = str(tmp_path)
    before = {}
    for rel, _ in mod.PLACES:
        with open(tmp_path / rel, encoding="utf-8", newline="") as fh:
            before[rel] = fh.read()
    if all("XXXXXXX" in t for t in before.values()):
        assert mod.main(["--check"]) == 1
    assert mod.main(["https://doi.org/10.5281/zenodo.1234567"]) == 0 and mod.main(["--check"]) == 0
    for rel, old in before.items():
        with open(tmp_path / rel, encoding="utf-8", newline="") as fh:
            new = fh.read()
        assert new.count("\r\n") == old.count("\r\n") and new.count("\n") == old.count("\n")
        assert "10.5281/zenodo.1234567" in new and new.count("zenodo.") == old.count("zenodo.")
        assert re.sub(r"zenodo\.\w+", "", new) == re.sub(r"zenodo\.\w+", "", old)
    with pytest.raises(SystemExit):
        mod.main(["10.1234/not-zenodo"])


def test_citation_cff():
    """CITATION.cff: the software at the release version (between releases: the last release, with its DOI), its two
    authors at IIT Bombay, the licence, the repository; no e-mail (the public contact is support@prayoga-qp.in)."""
    import yaml
    sys.path.insert(0, os.path.join(R, "core"))
    from prayoga_core import __version__
    c = yaml.safe_load(_read(os.path.join(R, "CITATION.cff")))
    assert c["cff-version"] == "1.2.0" and c["type"] == "software" and c["title"].startswith("PRAYOGA")
    target = re.sub(r"(\.dev\d+|rc\d+)$", "", __version__)
    key = lambda v: tuple(int(x) for x in v.split("."))
    assert re.fullmatch(r"\d+\.\d+\.\d+", str(c["version"])) and key(str(c["version"])) <= key(target)
    if str(c["version"]) != target:                     # between releases: the last release, with its real DOI
        assert __version__ != target and re.fullmatch(r"10\.5281/zenodo\.\d+", str(c["doi"]))
    assert c["license"] == "AGPL-3.0-or-later" and c["repository-code"] == "https://github.com/prayoga-qp/prayoga"
    assert [(a["given-names"], a["family-names"]) for a in c["authors"]] == [("Sundeep", "Kapila"),
                                                                           ("Bhaskaran", "Muralidharan")]
    assert all(a["affiliation"] == "Indian Institute of Technology Bombay" and "email" not in a for a in c["authors"])
    assert str(c["doi"]).startswith("10.5281/zenodo.")


def test_contributing_security_and_acknowledgements():
    """CONTRIBUTING.md has the Contributor Licence Agreement (IIT Bombay may relicense), SECURITY.md sends reports
    privately to the support address, and the README credits the QMD Hub (NQM) as the funder."""
    contrib = _read(os.path.join(R, "CONTRIBUTING.md"))
    assert "Contributor Licence Agreement" in contrib and "Indian Institute of Technology Bombay" in contrib
    assert "relicense" in contrib and "AGPL-3.0-or-later" in contrib
    sec = _read(os.path.join(R, "SECURITY.md"))
    assert "privately" in sec and "support@prayoga-qp.in" in sec and "not in a public GitHub issue" in sec
    readme = _read(os.path.join(R, "README.md"))
    ack = readme.split("## Acknowledgements", 1)[1].split("\n## ", 1)[0]
    assert "funded by the Quantum Materials and Devices Hub" in ack and "National Quantum Mission" in ack
    for f in ("CONTRIBUTING.md", "SECURITY.md", "CITATION.cff"):
        assert f"]({f})" in readme, f


PRE_NOTE = "PRAYOGA v1.0 - public release coming soon (source under AGPL-3.0 after institutional approval)"


def _as_shown(html, public):
    """The about page as visitors see it: before the public release (PRAYOGA_PUBLIC_RELEASE=false) without the
    <template data-release="public"> parts; after it with them, and without the data-release="pre" elements."""
    tpl = re.compile(r'<template data-release="public">(.*?)</template>', re.S)
    if not public:
        return tpl.sub(" ", html)
    html = tpl.sub(lambda m: m.group(1), html)
    return re.sub(r'<(\w+)[^>]*\sdata-release="pre"[^>]*>.*?</\1>', " ", html, flags=re.S)


RELEASE_ONLY = re.compile(r"github\.com|pypi|zenodo|doi\.org|ghcr\.io|docker hub|pip install|docker compose", re.I)


def test_before_the_public_release():
    """PRAYOGA_PUBLIC_RELEASE=false (the closed service before the release): the "coming soon" line in the hero and
    the licence section, the contact address, and no link or command of the public release (repository, PyPI, the
    images, the DOI) anywhere on the page - also not in its markup outside the templates."""
    html = _read(ABOUT)
    shown = _as_shown(html, public=False)
    script = re.findall(r"<script>.*?</script>", shown, re.S)
    body = re.sub(r"<script>.*?</script>|<!--.*?-->", " ", shown, flags=re.S)
    assert not RELEASE_ONLY.search(body), RELEASE_ONLY.search(body).group(0)
    text = _text(shown)
    assert PRE_NOTE in _collapse(text) and "support@prayoga-qp.in" in text
    assert "https://prayoga-qp.in" in text and "XXXXXXX" not in body
    # the wording of a closed service (stack test, 14 Dec 2026): nothing says the software is open source or free yet
    flat = _collapse(text)
    assert ("PRAYOGA will be released as free software under AGPL-3.0-or-later after institutional approval; until "
            "then it runs here as a closed service.") in flat
    assert "one platform in your browser" in flat and not re.search(r"open[- ]source|is free software", flat, re.I)
    assert ("Third-party components keep their own licences (listed on the References page).") in flat.replace(" )", ")")
    assert "THIRD_PARTY_NOTICES" not in flat and flat.count("AGPL") == 2       # the hero line and the licence section
    refs = _read(os.path.join(R, "web", "src", "pages", "References.tsx"))
    assert 'data-testid="software-licences"' in refs and "Quantum ESPRESSO 7.5" in refs
    assert script and 'fetch("/site/public-release")' in "".join(script)
    for anchor in ("top", "run", "open-source", "license", "cite", "contact"):
        assert f'id="{anchor}"' in shown, anchor


def test_after_the_public_release():
    """PRAYOGA_PUBLIC_RELEASE=true (release day): the repository, PyPI, the Docker commands and the citation's DOI
    come in; the "coming soon" text goes."""
    shown = _as_shown(_read(ABOUT), public=True)
    text = _collapse(_text(shown))
    assert "coming soon" not in text and "after institutional approval" not in text
    assert "PRAYOGA is free software: you can redistribute it" in text and "one open-source platform" in text
    assert "THIRD_PARTY_NOTICES in the source code and in each container image" in text
    assert "closed service" not in text and "listed on the References page" not in text
    assert 'id="source-link" href="https://github.com/prayoga-qp/prayoga"' in shown
    assert "pip install prayoga-core" in shown and "doi.org/10.5281/zenodo." in shown
    footer = shown[shown.index('<footer id="contact">'):]
    assert ">Source code</a>" in footer and ">Licences</a>" in footer


def test_the_web_server_says_whether_the_release_is_out():
    """Both Caddyfiles answer /site/public-release from PRAYOGA_PUBLIC_RELEASE, false unless set; both compose files
    pass it to the web container; deploy/.env.example documents it."""
    for name in ("Caddyfile", "Caddyfile.local"):
        caddy = _read(os.path.join(R, "deploy", name))
        block = caddy[caddy.index("handle /site/public-release {"):]
        block = block[:block.index("}\n")]
        assert 'respond "{$PRAYOGA_PUBLIC_RELEASE:false}" 200' in block and "no-store" in block, name
        assert caddy.index("handle /site/public-release") < caddy.index("try_files"), name
        # the app's pages are checked each time (no browser keeps an older app after an update; stack test of 0020)
        assert 'header @assets Cache-Control "public, max-age=31536000, immutable"' in caddy, name
        assert '@pages not path /assets/*' in caddy and 'header @pages Cache-Control "no-cache"' in caddy, name
    for name in ("docker-compose.yml", "docker-compose.local.yml"):
        assert "PRAYOGA_PUBLIC_RELEASE: ${PRAYOGA_PUBLIC_RELEASE:-false}" in _read(os.path.join(R, "deploy", name)), name
    assert "# PRAYOGA_PUBLIC_RELEASE=false" in _read(os.path.join(R, "deploy", ".env.example"))
    assert "PRAYOGA_PUBLIC_RELEASE=true" in _read(os.path.join(R, "docs", "RELEASING.md"))
    app = _read(os.path.join(R, "web", "src", "lib", "branding.ts"))
    assert f'PRE_RELEASE_NOTE = "{PRE_NOTE}"' in app and 'fetch("/site/public-release")' in app


@pytest.mark.skipif(not os.environ.get("PRAYOGA_RELEASE"), reason="release check: set PRAYOGA_RELEASE=1")
def test_no_placeholders_for_a_release():
    """PRAYOGA_RELEASE=1 (the release checklist): no PLACEHOLDER and no unset DOI left in the public pages, and no
    PLACEHOLDER in the user guides (docs/guide/INSTALL.md: the published images and PyPI)."""
    guides = os.path.join(R, "docs", "guide")                # the user guides: install commands for the release
    pages = list(_pages()) + [os.path.join(guides, f) for f in sorted(os.listdir(guides)) if f.endswith(".md")]
    found = [f"{os.path.relpath(p, R)}:{n}" for p in pages for n, line in enumerate(_read(p).splitlines(), 1)
             if "PLACEHOLDER" in line or "XXXXXXX" in line]
    assert not found, "replace the GitHub links, the DOI and the guides' release placeholders: " + ", ".join(found)


DOCS = os.path.join(R, "docs")
DOCS_WITHOUT_FOOTER = {"RENAME_PRAYOGA.md"}                  # the record of the rename, kept as it was


def test_credit_line_in_readme_and_docs_footer():
    """README and every page of docs/ carry the credit line (support, not ownership), with the NQM logo except the
    package's PyPI page (docs/CORE_PACKAGE.md: PyPI shows no relative images)."""
    readme = _read(os.path.join(R, "README.md"))
    assert f"*{B.CREDIT_LINE}*" in readme and 'src="web/public/about/logo-nqm.png"' in readme
    assert not re.search(r"developed (at|by) the Quantum Materials", readme)
    missing = []
    for name in sorted(os.listdir(DOCS)):
        if not name.endswith(".md") or name in DOCS_WITHOUT_FOOTER:
            continue
        tail = _read(os.path.join(DOCS, name)).rstrip().splitlines()[-1]
        logo = '<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> '
        want = f"*{B.CREDIT_LINE}*" if name == "CORE_PACKAGE.md" else f"{logo}*{B.CREDIT_LINE}*"
        if tail != want:
            missing.append(name)
    guide = os.path.join(DOCS, "guide")                       # the user guides (docs/guide/, 30 Nov 2026)
    for name in sorted(os.listdir(guide)) if os.path.isdir(guide) else []:
        if name.endswith(".md"):
            tail = _read(os.path.join(guide, name)).rstrip().splitlines()[-1]
            if tail != ('<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> '
                        f"*{B.CREDIT_LINE}*"):
                missing.append(f"guide/{name}")
    assert not missing, "docs without the credit footer: " + ", ".join(missing)


def test_skfitter_web_guide_pictures():
    """docs/SKFITTER_WEB.md shows every picture tools/screenshots/skfitter_docs.cjs takes, and they are there."""
    guide = _read(os.path.join(DOCS, "SKFITTER_WEB.md"))
    tool = _read(os.path.join(R, "tools", "screenshots", "skfitter_docs.cjs"))
    taken = set(re.findall(r'save\(page, "([\w-]+)"', tool))
    shown = set(re.findall(r"\]\(images/skfitter-web/([\w-]+)\.jpg\)", guide))
    have = {f[:-4] for f in os.listdir(os.path.join(DOCS, "images", "skfitter-web"))}
    assert taken == shown == have and len(taken) == 7, (taken, shown, have)
    assert 'name: "Demo user"' in tool and 'name: "Demo user"' in _read(os.path.join(R, "tools", "screenshots", "home_screens.cjs"))


def test_screenshot_scripts_hold_no_secrets():
    """The screenshot scripts log in with the development login only: no passwords, keys or tokens, and only
    example.org addresses."""
    for name in ("home_screens.cjs", "skfitter_docs.cjs"):
        text = _read(os.path.join(R, "tools", "screenshots", name))
        assert not re.search(r"password\s*[:=]|api[_-]?key\s*[:=]|secret\s*[:=]|Bearer [A-Za-z0-9._-]{20,}|eyJ[A-Za-z0-9_-]{10,}",
                             text, re.I), name
        assert all(a.endswith("@example.org") for a in re.findall(r"[\w.${}()-]+@[\w.-]+", text)), name
        assert "/auth/dev-login" in text


def test_acknowledgements_and_references_link():
    """polish-0021: the public References page (/references, open without signing in, the same content as the page in
    the app) is linked from the about page's top bar ("References", short enough for it) and footer, before and after the release, and the "References
    page" mentions link to it."""
    html = _read(ABOUT)
    for public in (False, True):
        shown = _as_shown(html, public=public)
        nav = shown[shown.index('<nav class="links">'):]
        nav = nav[:nav.index("</nav>")]
        footer = shown[shown.index('<footer id="contact">'):]
        assert '<a href="/references" title="Acknowledgements &amp; references">References</a>' in nav, public
        assert '<a href="/references">Acknowledgements &amp; references</a>' in footer, public
        assert "References page in the app" not in shown
        assert shown.count('<a href="/references">References page</a>') == (1 if public else 2)
    app = _read(os.path.join(R, "web", "src", "components", "PublicLayout.tsx"))
    assert 'PUBLIC_PATHS = ["/references", "/manual"]' in app


def test_manual_link():
    """G10: the user guides in the app (/manual, open without signing in), linked from the public pages."""
    html = _read(ABOUT)
    for public in (False, True):
        shown = _as_shown(html, public=public)
        nav = shown[shown.index('<nav class="links">'):]
        nav = nav[:nav.index("</nav>")]
        footer = shown[shown.index('<footer id="contact">'):]
        assert '<a href="/manual" title="The user guides">Manual</a>' in nav
        assert '<a href="/manual">Manual</a>' in footer
