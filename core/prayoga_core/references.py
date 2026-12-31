# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's bibtex reader: the papers behind each module's methods, read from .bib files.

Each module keeps its references as ``*.bib`` files in its own folder, numbered from [1] per module:

* Slater-Koster (SKFitter): ``skfitter/skfitter_references/*.bib`` (``skfitter_references.get_references()``)
* Wannier functions:       ``wannier/prayoga_wannier/references/*.bib``

The server's References page (``GET /api/references``) lists them, one section per module. Every ``*.bib`` file of a
folder is loaded (:func:`load_references`) in file-name order, and each file's own entries in the order they appear -
that order numbers the list, so it stays the same across runs.

The ``keywords`` field of an entry lists tags from :data:`TAG_LABELS` (e.g. ``skfitter-berry``, ``wannier-method``);
the web pages put the paper's number next to the part it is the source for, and the References list says what each
paper is used for (:func:`used_for`).

Only the bibtex fields shown are parsed: author, title, journal, volume, number, pages, year, doi, url, note, keywords.
An entry without a journal (a patent, software, a web page) is cited by its title followed by its note, e.g.
``note = {Indian Patent Application No. ...}``. Anything else in an entry (abstract, issn, eprint, ...) is read but
ignored. A file that fails to parse is skipped.

(Moved here from ``qdtransport.references`` when Quantum Transport and QTetris left PRAYOGA, 23 Nov 2026.)
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Tuple

# APS abbreviates journal names in its reference lists; extend this as new journals are cited.
# A journal not listed here is shown in full rather than guessed at.
_JOURNAL_ABBREV = {
    "acs applied nano materials": "ACS Appl. Nano Mater.",
    "physical review": "Phys. Rev.",
    "physical review b": "Phys. Rev. B",
    "physical review letters": "Phys. Rev. Lett.",
    "physical review applied": "Phys. Rev. Appl.",
    "reviews of modern physics": "Rev. Mod. Phys.",
    "proceedings of the royal society of london. a. mathematical and physical sciences": "Proc. R. Soc. Lond. A",
    "proceedings of the royal society a": "Proc. R. Soc. A",
    "physical review x": "Phys. Rev. X",
    "physical review research": "Phys. Rev. Res.",
    "physical review materials": "Phys. Rev. Mater.",
    "npj quantum materials": "npj Quantum Mater.",
    "npj quantum information": "npj Quantum Inf.",
    "journal of physics: condensed matter": "J. Phys.: Condens. Matter",
    "computer physics communications": "Comput. Phys. Commun.",
    "science": "Science",
    "nature": "Nature",
    "nature physics": "Nat. Phys.",
    "nature nanotechnology": "Nat. Nanotechnol.",
    "nature communications": "Nat. Commun.",
    "applied physics letters": "Appl. Phys. Lett.",
}


@dataclass(frozen=True)
class Reference:
    """One bibtex entry, with just the fields shown."""
    key: str
    authors: Tuple[str, ...]        # "First Middle Last", in citation order
    title: str = ""
    journal: str = ""
    volume: str = ""
    number: str = ""
    pages: str = ""
    year: str = ""
    doi: str = ""
    url: str = ""
    note: str = ""                  # where an entry without a journal was published (patent number, ...)
    tags: FrozenSet[str] = field(default_factory=frozenset)

    @property
    def doi_url(self) -> str:
        """The link to open for this paper: its own URL, or one built from its DOI."""
        if self.url:
            return self.url
        if self.doi:
            return f"https://doi.org/{self.doi}"
        return ""


def _split_top_level(text: str, sep: str = ",") -> List[str]:
    """Split ``text`` on ``sep`` outside of any ``{...}`` nesting (a bibtex field list)."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _strip_braces_or_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == "{" and value[-1] == "}":
        value = value[1:-1]
    elif len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        value = value[1:-1]
    return " ".join(value.split())          # collapse the line breaks bibtex allows mid-value


def _format_author(raw: str) -> str:
    """"Last, First Middle" (bibtex's usual order) or a plain "First Last" -> "First Middle Last"."""
    raw = raw.strip()
    if "," in raw:
        last, _, first = raw.partition(",")
        # a surname of several words ("van Setten", "Lopez Sancho", "Campo Jr.") stays one word: joined by no-break
        # spaces, which _initials does not split at
        last = "\u00a0".join(last.strip().strip("{}").split())
        return f"{first.strip()} {last}".strip()
    return raw


def parse_bibtex(text: str) -> List[Reference]:
    """Parse every ``@type{key, field = {value}, ...}`` entry in ``text``."""
    refs = []
    i, n = 0, len(text)
    while True:
        at = text.find("@", i)
        if at < 0:
            break
        open_brace = text.find("{", at)
        if open_brace < 0:
            break
        depth, j = 1, open_brace + 1
        while j < n and depth:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        if depth:
            break                          # unbalanced braces - stop rather than misparse
        body = text[open_brace + 1:j - 1]
        i = j

        raw_key, _, rest = body.partition(",")
        fields = {}
        for chunk in _split_top_level(rest):
            if "=" not in chunk:
                continue
            name, _, value = chunk.partition("=")
            fields[name.strip().lower()] = _strip_braces_or_quotes(value)

        authors = tuple(_format_author(a) for a in fields.get("author", "").split(" and ") if a.strip())
        tags = frozenset(
            t.strip().lower() for t in fields.get("keywords", "").replace(";", ",").split(",")
            if t.strip())
        refs.append(Reference(
            key=raw_key.strip(), authors=authors, title=fields.get("title", ""),
            journal=fields.get("journal", ""), volume=fields.get("volume", ""),
            number=fields.get("number", ""), pages=fields.get("pages", ""),
            year=fields.get("year", ""), doi=fields.get("doi", ""), url=fields.get("url", ""),
            note=fields.get("note", ""), tags=tags))
    return refs


def load_references(directory: Path) -> List[Reference]:
    """Every reference from every ``*.bib`` file in ``directory``, in file-name then in-file order - the stable order
    used for numbering ([] when the folder is missing)."""
    directory = Path(directory)
    refs: List[Reference] = []
    if directory.is_dir():
        for path in sorted(directory.glob("*.bib")):
            try:
                refs.extend(parse_bibtex(path.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001 - a malformed file is skipped, not an error
                continue
    return refs


def numbering(refs: List[Reference]) -> Dict[str, int]:
    """``key -> 1-based position`` in ``refs``'s own order (the References list and the markers on the pages share
    it, so the numbers always match)."""
    return {r.key: i + 1 for i, r in enumerate(refs)}


# The tags -> what the tagged paper is the source for (in this order in "used for").
TAG_LABELS: Dict[str, str] = {
    "wannier-method": "maximally localised Wannier functions",
    "wannier-disentanglement": "disentanglement (outer and frozen windows)",
    "wannier-program": "Wannier90",
    "wannier-dft": "Wannier functions from a DFT run (Quantum ESPRESSO)",
    "wannier-scdm": "projections without a choice of orbitals (SCDM)",
    "skfitter-fit": "Slater-Koster tight-binding fit",
    "skfitter-soc": "spin-orbit coupling",
    "skfitter-wannier": "Wannier90 / WannierBerri export",
    "skfitter-berry": "Berry curvature",
    "skfitter-ahc": "anomalous Hall conductivity",
    "skfitter-shc": "spin Hall conductivity",
    "dft-method": "density functional theory, k-point meshes",
    "dft-program": "Quantum ESPRESSO",
    "dft-functional": "exchange-correlation functionals (PBE, libxc)",
    "dft-pseudopotentials": "pseudopotential libraries (SSSP, PseudoDojo)",
    "dft-hubbard": "DFT+U and DFT+U+V",
    "dft-defects": "defect formation energies and levels",
    "dft-structures": "crystal structures and their symmetry",
    "properties-berry": "Berry curvature",
    "properties-chern": "Chern numbers on a discretised Brillouin zone",
    "properties-ahc": "anomalous Hall conductivity",
    "properties-shc": "spin Hall conductivity",
    "properties-transport": "Boltzmann transport",
    "properties-program": "WannierBerri, postw90 (Wannier90)",
    "negf-landauer": "Landauer-Büttiker transmission and current",
    "negf-method": "non-equilibrium Green's functions",
    "negf-leads": "lead self-energies (surface Green's functions)",
    "negf-program": "Kwant, MUMPS",
    "negf-hubbard": "mean-field Hubbard magnetism",
}


def tagged(refs: List[Reference], tag: str) -> List[Reference]:
    """The references carrying ``tag`` (library order)."""
    tag = tag.lower()
    return [r for r in refs if tag in r.tags]


def used_for(ref: Reference) -> List[str]:
    """What ``ref`` is the source for, from its tags in :data:`TAG_LABELS` (their order); [] for other tags."""
    return [label for tag, label in TAG_LABELS.items() if tag in ref.tags]


def _initials(name: str) -> str:
    parts = [p for p in name.split(" ") if p]      # ordinary spaces only: a no-break space joins a surname
    if not parts:
        return name
    *first, last = parts
    # hyphenated first names keep the hyphen: "Ming-Che" -> "M.-C.", "Ding-sheng" -> "D.-s."
    return "".join("-".join(f"{q[0]}." for q in p.split("-") if q) + " " for p in first) + last


def format_authors_aps(authors) -> str:
    """"F. M. Last" per author, comma-separated with "and" before the last one (APS style)."""
    initials = [_initials(a) for a in authors]
    if not initials:
        return ""
    if len(initials) == 1:
        return initials[0]
    if len(initials) == 2:
        return f"{initials[0]} and {initials[1]}"
    return ", ".join(initials[:-1]) + f", and {initials[-1]}"


def abbreviate_journal(name: str) -> str:
    return _JOURNAL_ABBREV.get(name.strip().lower(), name)


def aps_citation(ref: Reference, number: Optional[int] = None, html: bool = False) -> str:
    """One APS-style reference-list line: authors, abbreviated journal, volume, page (year),
    followed by a DOI link (title is omitted, per APS's own reference-list convention).
    ``html``: wrap the link in ``<a href=...>`` instead of showing it as plain text.
    """
    prefix = f"[{number}] " if number is not None else ""
    authors = format_authors_aps(ref.authors)
    if ref.journal:
        parts = (" ".join(p for p in (abbreviate_journal(ref.journal), ref.volume) if p), ref.pages)
    else:                                   # a patent, software, a web page: its title and where it was published
        parts = (ref.title, ref.note)
    cite = ", ".join(p for p in parts if p)
    if ref.year:
        cite = f"{cite} ({ref.year})".strip()
    body = ", ".join(part for part in (authors, cite) if part) + "."
    link = ref.doi_url
    if not link:
        return prefix + body
    return f'{prefix}{body} <a href="{link}">{link}</a>' if html else f"{prefix}{body} {link}"
