# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Similar answers (1.0.1): the normalisation (Markdown, LaTeX, numbers, the question's own text), the score (word
3-gram shingles, Jaccard; flagged at T or at the containment T_c, listed from a low floor; common phrasing dropped
from 70 % of the answers and reported; short answers skipped), and the staff-only check on an assignment - latest or
all submissions, the class's settings, the note for a shared value, the audit and the CSV."""
import csv
import io

from test_classes_api import _class, school  # noqa: F401  (fixture)

import prayoga_server.similarity as SIM

LONG = ("The band gap of silicon is indirect because the conduction band minimum lies near the X point while the "
        "valence band maximum sits at Gamma, so a phonon must take part in absorption near the edge.")


def test_normalising_markdown_latex_and_numbers():
    w = SIM.normalise("## Result\n**The gap** is $E_g = 1.12\\,\\mathrm{eV}$ and `code` [see](http://x.org/a) "
                      "\\(\\frac{\\hbar^2 k^2}{2m^*}\\) 3.5e-3")
    assert w[:4] == ["result", "the", "gap", "is"]
    assert "1.12" not in w and "3.5e-3" not in w and "e" in w and "g" in w           # numbers out; symbols kept
    assert "\\frac" in w and "\\hbar" in w and "\\mathrm" not in w and "see" in w and "http" not in " ".join(w)
    assert SIM.number_value("1.20") == SIM.number_value("1.2") and SIM.number_value("abc") is None
    # two answers that differ only in their numbers and Markdown are the same text
    a = SIM.shingles(SIM.normalise("The *energy* is 1.2 eV because the band is flat near the zone edge here"))
    b = SIM.shingles(SIM.normalise("The energy is 3.9 eV because the band is flat near the zone edge here"))
    assert a == b and len(a) >= 8


def test_the_score_question_text_common_phrasing_and_short_answers():
    q = "Explain why the band gap of silicon is indirect."
    para = LONG.replace("lies near", "is close to").replace("so a phonon", "hence a phonon")
    other = ("Holes are heavier than electrons in this material; the effective mass follows from the curvature of the "
             "band, which we fitted with a parabola over a small window around the extremum of each band.")
    ans = [{"key": "a", "student": 1, "text": LONG, "values": ["1.12"]},
           {"key": "b", "student": 2, "text": para, "values": ["1.120"]},
           {"key": "c", "student": 3, "text": other, "values": ["1.12"]},
           {"key": "d", "student": 4, "text": "Indirect.", "values": []}]
    res = SIM.compare(q, ans, 0.3)
    assert res["compared"] == 3 and res["skipped_short"] == 1
    assert [(p["a"], p["b"]) for p in res["pairs"] if p["flagged"]] == [("a", "b")]  # c and the short d: not flagged
    p = res["pairs"][0]
    assert 0.3 < p["score"] < 1 and p["containment"] >= p["score"] and p["same_values"] == [SIM.number_value("1.12")]
    assert p["flagged_by"] == ["score", "containment"]
    # T and T_c: above the floor but below T, flagged by the containment alone, or only listed
    hi = SIM.compare(q, ans, threshold=0.99, containment=0.5)
    assert hi["pairs"][0]["flagged_by"] == ["containment"]
    low = SIM.compare(q, ans, threshold=0.99, containment=0.99)
    assert low["pairs"] and not any(p["flagged"] for p in low["pairs"])             # listed from the floor, unmarked
    assert SIM.compare(q, ans, threshold=0.99, containment=0.99, floor=0.99)["pairs"] == []
    same = SIM.compare(q, ans[:1] + [{"key": "e", "student": 5, "text": LONG, "values": []}], 0.5)
    assert same["pairs"][0]["score"] == 1.0
    # the same calculation, the same number, different words: never a pair
    nums = SIM.compare(q, [{"key": "x", "student": 1, "text": other, "values": ["2.5"]},
                           {"key": "y", "student": 2, "text": LONG, "values": ["2.5"]}], 0.01)
    assert nums["pairs"] == []
    # the question's own text left out: an answer that only restates it is too short
    echo = SIM.compare(q, [{"key": "x", "student": 1, "text": q + " " + q, "values": []},
                           {"key": "y", "student": 2, "text": q, "values": []}], 0.01)
    assert echo["pairs"] == [] and echo["compared"] == 0
    # phrasing in half or more of the answers (from 4 on) is common, not copying
    stem = "Using the tight binding model with nearest neighbour hopping we find that "
    common = [{"key": str(i), "student": i, "text": stem + t, "values": []} for i, t in enumerate((
        "the effective mass is small near the conduction band minimum of the material in question",
        "holes are heavy because the valence band is flat over a wide region of the zone",
        "the gap closes under strain when the two bands cross at a point away from gamma",
        "spin orbit coupling splits the top of the valence band into two separate branches"))]
    res = SIM.compare("", common, 0.2)
    assert res["common_dropped"] > 5 and not any(p["flagged"] for p in res["pairs"]) and res["common_heavy"]
    assert 0.2 < res["common_share_of_answer"] < 1


def test_a_group_copying_one_source_is_not_hidden_at_70_percent():
    """Three of five students copy one source: at the old 50 % cut its phrases were common phrasing and the copying
    vanished; at 70 % (the default) the three pairs are flagged."""
    other = ["Holes are heavier than electrons in this material because the valence band is flat near its top edge.",
             "We fitted a parabola to the conduction band over a narrow window and read the mass from its curve."]
    ans = [{"key": f"c{i}", "student": i, "text": LONG, "values": []} for i in range(3)] + \
          [{"key": f"o{i}", "student": 10 + i, "text": t, "values": []} for i, t in enumerate(other)]
    old = SIM.compare("", ans, common_share=0.5)
    assert not any(p["flagged"] for p in old["pairs"]) and old["common_heavy"]       # hidden - and the card says so
    new = SIM.compare("", ans)
    assert SIM.COMMON_SHARE == 0.7 and new["common_dropped"] < old["common_dropped"] and not new["common_heavy"]
    assert sorted((p["a"], p["b"]) for p in new["pairs"] if p["flagged"]) == [("c0", "c1"), ("c0", "c2"), ("c1", "c2")]


def _student(client, hs, ids, k, who):
    assert client.post("/api/classes/join", headers=hs[who], json={"code": k["join_code"]}).status_code == 201
    assert client.post(f"/api/classes/{k['id']}/requests/{ids[who]}/approve", headers=hs["tina"]).status_code == 200


def test_the_check_on_an_assignment(client, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, tpl = school
    k = _class(client, hs)
    client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "tom@example.org"})
    for who in ("sam", "sue", "dave"):
        _student(client, hs, ids, k, who)
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands", "template_project_id": tpl}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    q = client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"],
                    json={"text": "Why is the gap of silicon indirect? Give the gap.", "kinds": ["text", "number"]}).json()
    other = ("Holes are heavier than electrons in this material; the effective mass follows from the curvature of the "
             "band, which we fitted with a parabola over a small window around the extremum.")
    texts = {"sam": LONG, "sue": LONG.replace("lies near", "is close to"), "dave": other}
    for who, text in texts.items():
        client.post(f"/api/assignments/{a['id']}/start", headers=hs[who])
        r = client.put(f"/api/questions/{q['id']}/answer", headers=hs[who], json={"text": text, "value": "1.12"})
        assert r.status_code == 200, r.text
        assert client.post(f"/api/assignments/{a['id']}/submit", headers=hs[who], json={"note": ""}).status_code in (200, 201)
    # Sam rewrites his answer and submits again: his latest no longer matches Sue's
    client.put(f"/api/questions/{q['id']}/answer", headers=hs["sam"], json={"text": other.replace("Holes", "Electrons")
                                                                            .replace("heavier", "lighter") + " Done."})
    client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""})
    url = f"/api/assignments/{a['id']}/similarity"
    for who in ("sam", "dave"):                                   # students: nothing, not even that it exists
        assert client.get(url, headers=hs[who]).status_code == 403
        assert client.get(url + ".csv", headers=hs[who]).status_code == 403
    assert "similarity_threshold" not in client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()
    res = client.get(url, headers=hs["tom"]).json()                 # the TA; latest submissions, the defaults
    assert (res["threshold"], res["containment"], res["common_share"]) == (0.3, 0.7, 0.7) and res["defaults"]
    assert res["submissions"] == "latest" and "common_heavy" in res["questions"][0]
    pairs = res["questions"][0]["pairs"]
    assert {frozenset((p["a"]["student"], p["b"]["student"])) for p in pairs if p["flagged"]} <= {frozenset(("Dave", "Sam"))}
    assert not [p for p in pairs if {p["a"]["student"], p["b"]["student"]} == {"Sam", "Sue"} and p["flagged"]]
    res = client.get(url + "?submissions=all", headers=hs["tina"]).json()
    p = next(p for p in res["questions"][0]["pairs"] if {p["a"]["student"], p["b"]["student"]} == {"Sam", "Sue"})
    sam = p["a"] if p["a"]["student"] == "Sam" else p["b"]
    assert p["flagged"] and p["score"] > 0.5 and sam["submission"] == 1 and sam["latest"] is False and sam["project_id"]
    assert p["same_values"] and sam["answer"] == LONG                # the shared 1.12: a note, not the reason
    # the class's settings (the teacher; logged) - stricter ones flag nothing
    assert client.patch(f"/api/classes/{k['id']}", headers=hs["tom"], json={"similarity_threshold": 0.95}).status_code == 403
    kv = client.patch(f"/api/classes/{k['id']}", headers=hs["tina"],
                      json={"similarity_threshold": 0.95, "similarity_containment": 0.99}).json()
    assert kv["similarity_threshold"] == 0.95 and kv["similarity_containment"] == 0.99
    assert kv["similarity_defaults"] == {"threshold": 0.3, "containment": 0.7}
    res = client.get(url + "?submissions=all", headers=hs["tina"]).json()
    assert res["threshold"] == 0.95 and not res["defaults"] and res["flagged"] == 0 and res["pairs"] >= 1
    assert client.get(url + "?containment=0", headers=hs["tina"]).status_code == 422
    assert client.get(url + "?common_share=0.5", headers=hs["tina"]).json()["common_share"] == 0.5
    assert client.get(url + "?submissions=some", headers=hs["tina"]).status_code == 422
    assert client.get(url + "?question=nope", headers=hs["tina"]).status_code == 404
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"clear_similarity": True})
    assert client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()["similarity_threshold"] is None
    # the CSV
    r = client.get(url + ".csv?submissions=all", headers=hs["tina"])
    assert r.status_code == 200 and "Bands_similar_answers.csv" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and tuple(rows[0]) == tuple(__import__("prayoga_server.api.similarity", fromlist=["x"]).CSV_COLUMNS)
    assert any({x["student_a"], x["student_b"]} == {"Sam", "Sue"} and x["flagged"] == "yes" for x in rows)
    # every run is audited, with who and what
    with session_factory()() as s:
        runs = s.query(AuditLog).filter(AuditLog.action.in_(("similarity.run", "similarity.export"))).all()
        assert len(runs) == 5 and {e.actor_id for e in runs} == {ids["tom"], ids["tina"]}
        assert any(e.action == "similarity.export" and e.detail["submissions"] == "all" for e in runs)
        assert all({"threshold", "containment", "common_share", "floor", "flagged"} <= set(e.detail) for e in runs)
        assert s.query(AuditLog).filter(AuditLog.action == "class.updated").count() >= 1
