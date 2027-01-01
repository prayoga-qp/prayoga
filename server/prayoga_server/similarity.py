# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Similar answers (1.0.1, 30 Dec 2026): a flag for the class's teacher and TAs to review - never a verdict or a
penalty; students never see it.

Per question of an assignment, every pair of students' free-text answers (their latest submissions by default) is
compared after:

- **normalising** the text: lower case; Markdown syntax gone (headings, emphasis, code marks, list marks, the link and
  image syntax with the link text kept, URLs); LaTeX math (``$...$``, ``$$...$$``, ``\\(...\\)``, ``\\[...\\]``) cut
  into symbol tokens with ``\\left`` / ``\\right``, spacing commands and braces dropped;
- **dropping numbers**: a number in the text, a typed value and a frozen value never count towards similarity (the
  same calculation gives the same number); a pair that shares a value gets a note;
- **removing the question's own text** from both answers (its phrases are not the students');
- **dropping common phrasing**: a phrase in COMMON_SHARE (70 %; the server setting PRAYOGA_SIMILARITY_COMMON_SHARE)
  or more of the question's answers (from 4 answers on). The number dropped and how much of an average answer they were is reported: when it is a lot,
  a large group may have copied from one source, which this step hides - the card says so.

The score is the **Jaccard similarity of word 3-gram shingles** - the share of short phrases two answers have in
common - with the **containment** (the shared part of the shorter answer) beside it. A pair is **flagged** when the
Jaccard score reaches the threshold T or the containment reaches T_c (class settings; defaults 0.3 and 0.7 until the
pilot calibrates them: lightly paraphrased copying often scores 0.2-0.4 on 3-grams, and a short answer copied into a
longer one shows in the containment). Every pair from the low LIST_FLOOR up is listed, the flagged ones first.

Why shingles and not TF-IDF cosine: a shingle score depends on the two answers only (TF-IDF moves as more students submit), keeps word order (what
copying keeps and a bag of words loses) and reads plainly ("42 % of their phrases are the same"). Answers with fewer
than MIN_SHINGLES phrases left are skipped (counted). Everything runs on the server; each run is audited by the caller.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping, Optional

SHINGLE = 3                  # words per phrase
MIN_SHINGLES = 8             # fewer phrases left: too short to compare (counted as skipped)
COMMON_SHARE = 0.7           # a phrase in this share of a question's answers or more is common phrasing ...
COMMON_MIN_ANSWERS = 4       # ... from this many answers on
COMMON_HEAVY = 0.2           # common phrasing was this share of an average answer or more: say so on the card
DEFAULT_THRESHOLD = 0.3      # T: Jaccard from which a pair is flagged (class setting; the pilot calibrates it)
DEFAULT_CONTAINMENT = 0.7    # T_c: containment from which a pair is flagged (class setting)
LIST_FLOOR = 0.1             # pairs listed (not flagged) from this Jaccard score up

_MATH = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
_LATEX_DROP = re.compile(r"\\(left|right|big|Big|bigg|Bigg|displaystyle|textstyle|mathrm|mathit|mathbf|text|"
                         r"operatorname|quad|qquad)\b|\\[,;:! ]")
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_URL = re.compile(r"https?://\S+|www\.\S+")


def _math_tokens(src: str) -> str:
    """A math span as space-separated tokens: commands (\\frac, \\hbar) and single symbols; numbers dropped."""
    s = _LATEX_DROP.sub(" ", src)
    s = s.replace("{", " ").replace("}", " ")
    toks = re.findall(r"\\[A-Za-z]+|[A-Za-z]+|\d+(?:\.\d+)?|[^\sA-Za-z\d]", s)
    return " ".join(t.lower() for t in toks if not _NUMBER.fullmatch(t))


def normalise(text: str) -> list:
    """The answer's words for comparing (see the module)."""
    if not text:
        return []
    t = text
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r" \1 ", t)                 # images: their alt text
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r" \1 ", t)                  # links: their text
    t = _URL.sub(" ", t)
    t = _MATH.sub(lambda m: " " + _math_tokens(next(g for g in m.groups() if g is not None)) + " ", t)
    t = re.sub(r"(?m)^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+", " ", t)    # headings, quotes, list marks
    t = re.sub(r"`{1,3}|\*{1,3}|_{2,3}|~~", " ", t)                     # code marks, emphasis, strike
    t = re.sub(r"(?<![A-Za-z\\])_(?![A-Za-z])", " ", t)
    t = t.lower()
    words = re.findall(r"\\[a-z]+|[a-z]+(?:'[a-z]+)?|[\d.]+|[^\s\w]", t)
    return [w for w in words if not _NUMBER.fullmatch(w) and w not in {".", ",", ";", ":", "!", "?", "(", ")",
                                                                        "\"", "'", "-", "|"}]


def shingles(words: list, k: int = SHINGLE) -> set:
    if len(words) < k:
        return set()
    return {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}


def number_value(v) -> Optional[str]:
    """A value as compared for the note: 1.20 and 1.2 alike; None when it is not a number."""
    if v is None:
        return None
    s = str(v).strip().replace("\u2212", "-")
    m = _NUMBER.fullmatch(s)
    if not m:
        return None
    try:
        return repr(float(s))
    except ValueError:
        return None


def compare(question_text: str, answers: Iterable[Mapping], threshold: float = DEFAULT_THRESHOLD,
            containment: float = DEFAULT_CONTAINMENT, common_share: float = COMMON_SHARE,
            floor: float = LIST_FLOOR) -> dict:
    """``answers``: [{"key": a unique id, "student": the student's id, "text": the answer, "values": [numbers]}] of
    one question. {"pairs": [{"a", "b" (the keys), "score", "containment", "shared", "same_values", "flagged",
    "flagged_by": ["score"] / ["containment"] / both}] - every pair with a score from ``floor`` or flagged, the
    flagged first, then by score (one pair per two students: their most similar answers) - "compared",
    "skipped_short", "common_dropped" (phrases), "common_share_of_answer" (the mean share of an answer's phrases they
    were), "common_heavy"}."""
    answers = list(answers)
    q = shingles(normalise(question_text))
    sets = {}
    for x in answers:
        sets[x["key"]] = shingles(normalise(x.get("text") or "")) - q
    n = len({x["student"] for x in answers if sets[x["key"]]})
    common: set = set()
    if n >= COMMON_MIN_ANSWERS:
        df: dict = {}
        for x in answers:
            for s in sets[x["key"]]:
                df[s] = df.get(s, 0) + 1
        common = {s for s, c in df.items() if c >= common_share * len(answers)}
    lost = [len(v & common) / len(v) for v in sets.values() if v]
    for k_ in sets:
        sets[k_] = sets[k_] - common
    usable = [x for x in answers if len(sets[x["key"]]) >= MIN_SHINGLES]
    skipped = len([x for x in answers if (x.get("text") or "").strip()]) - len(usable)
    best: dict = {}
    for i, a in enumerate(usable):
        for b in usable[i + 1:]:
            if a["student"] == b["student"]:
                continue
            sa, sb = sets[a["key"]], sets[b["key"]]
            inter = len(sa & sb)
            if not inter:
                continue
            score = inter / len(sa | sb)
            cont = inter / min(len(sa), len(sb))
            by = [w for w, ok in (("score", score >= threshold), ("containment", cont >= containment)) if ok]
            if score < floor and not by:
                continue
            pair = tuple(sorted((a["student"], b["student"])))
            rank = (bool(by), score)
            if pair in best and rank <= (best[pair]["flagged"], best[pair]["score"]):
                continue
            va = {number_value(v) for v in a.get("values") or []} - {None}
            vb = {number_value(v) for v in b.get("values") or []} - {None}
            best[pair] = {"a": a["key"], "b": b["key"], "score": round(score, 4), "containment": round(cont, 4),
                          "shared": inter, "same_values": sorted(va & vb), "flagged": bool(by), "flagged_by": by}
    pairs = sorted(best.values(), key=lambda p: (not p["flagged"], -p["score"], -p["containment"]))
    mean_lost = sum(lost) / len(lost) if lost else 0.0
    return {"pairs": pairs, "compared": len(usable), "skipped_short": max(0, skipped), "common_dropped": len(common),
            "common_share_of_answer": round(mean_lost, 4), "common_heavy": bool(common) and mean_lost >= COMMON_HEAVY}
