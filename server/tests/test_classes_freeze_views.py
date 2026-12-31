# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes, the A7 stack-test findings of 13 Dec: Freeze & Attach offers a run's figures (drawn on the server when the
run has none, PNG + SVG, with a preview), its named quantities with units (bookkeeping apart), its tables to pick one
value from (with the place: row, k-point label, column), and a plot as the reader sees it (redrawn on the server from
the stored result with the requested axis ranges and series - never an image from the browser); requests for another
student's run or a run outside the copy are refused. Typed numbers (value + unit) count; a question can require a
frozen output."""
import csv
import io

from test_classes_api import _course, school  # noqa: F401  (fixture)

RESULT = {"results": [{
    "calculator": {"id": "electronic.bands", "title": "Band structure", "version": "1.2", "family": "electronic"},
    "inputs": {"dk": 0.02}, "seconds": 1.25, "version": 3, "model": {"hash": "abc123", "orbitals": 2},
    "summary": [["Band gap", "1.83 eV"], ["Effective mass", "0.45 mₑ"]],
    "views": [
        {"type": "bands", "title": "Bands", "x": [0.0, 0.5, 1.0], "energies": [[-1.0, 1.0], [-0.8, 1.2], [-0.9, 1.5]],
         "ticks": [[0.0, "Γ"], [1.0, "K"]], "y_label": "E (eV)"},
        {"type": "curve", "title": "Density of states", "x": {"label": "E (eV)", "values": [0.0, 1.0, 2.0]},
         "series": [{"name": "total", "values": [1.0, 2.0, 3.0]}, {"name": "spin up", "values": [0.5, 1.0, 1.5]}],
         "y_label": "DOS"},
        {"type": "table", "title": "Masses", "headers": ["band", "m"], "rows": [[0, 0.45], [1, 0.6]]}],
    "data": {"gap_eV": 1.83}}]}


def _setup(client, hs, ids, tpl):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job
    k, a = _course(client, hs, ids, tpl)
    aid = a["id"]
    qn = client.post(f"/api/assignments/{aid}/questions", headers=hs["tina"],
                     json={"text": "Gap?", "kinds": ["number", "figure"]}).json()
    copies = {}
    for who in ("sam", "sue"):
        client.post(f"/api/assignments/{aid}/start", headers=hs[who])
        copies[who] = client.get(f"/api/assignments/{aid}", headers=hs[who]).json()["my_copy"]["id"]
    with session_factory()() as s:
        for who, jid in (("sam", "runS"), ("sue", "runU")):
            s.add(Job(id=jid, owner_id=ids[who], project_id=copies[who], product="properties",
                      kind="properties.electronic", params={"nk": 40}, status="succeeded", result=RESULT))
        s.add(Job(id="runT", owner_id=ids["tina"], project_id=tpl, product="properties", kind="properties.electronic",
                  params={}, status="succeeded", result=RESULT))
        s.commit()
    return aid, qn, copies


def test_figures_quantities_tables_and_views(client, school):  # noqa: F811
    hs, ids, tpl = school
    aid, qn, copies = _setup(client, hs, ids, tpl)
    got = client.get(f"/api/assignments/{aid}/freezable?job_id=runS", headers=hs["sam"]).json()
    # figures: drawn on the server (the run had none), PNG + SVG, a preview
    assert got["figures"] and all(f["svg"] for f in got["figures"]), got["figures"]
    fig = got["figures"][0]
    prev = client.get(f"/api/assignments/{aid}/freezable/figure", headers=hs["sam"],
                      params={"job_id": "runS", "figure": fig["figure"]})
    assert prev.status_code == 200 and prev.content[:4] == b"\x89PNG"
    # named quantities first, with units; bookkeeping apart
    q = got["quantities"]
    assert [(x["label"], x["value"], x["unit"]) for x in q[:2]] == [("Band gap", 1.83, "eV"), ("Effective mass", 0.45, "mₑ")]
    assert ("Gap", 1.83, "eV") in [(x["label"], x["value"], x["unit"]) for x in q]
    adv = {x["path"] for x in got["advanced"]}
    assert {"results[0].seconds", "results[0].version", "results[0].inputs.dk", "results[0].model.orbitals"} <= adv
    assert not any(x["path"] in adv for x in q)
    # tables: the band structure by k-point (with its labels)
    tables = {t["title"]: t for t in got["tables"]}
    assert {"Bands", "Density of states", "Masses"} <= set(tables) and tables["Bands"]["rows"] == 3
    tb = client.get(f"/api/assignments/{aid}/freezable/table", headers=hs["sam"],
                    params={"job_id": "runS", "table_id": tables["Bands"]["table_id"]}).json()
    assert tb["headers"] == ["k (1/Å)", "band 0", "band 1"] and tb["row_labels"] == ["Γ", None, "K"]
    url = f"/api/questions/{qn['id']}/attachments"
    cell = client.post(url, headers=hs["sam"], json={"job_id": "runS", "table_id": tables["Bands"]["table_id"],
                                                     "row": 2, "column": 2}).json()
    assert cell["value"] == "1.5" and (cell["provenance"]["row_label"], cell["provenance"]["column"]) == ("K", "band 1")
    # a named quantity: the stored value, with its name and unit
    gap = client.post(url, headers=hs["sam"], json={"job_id": "runS", "path": "results[0].summary[0]"}).json()
    assert (gap["value"], gap["provenance"]["unit"], gap["provenance"]["quantity"]) == ("1.83", "eV", "Band gap")
    # a drawn figure: PNG + SVG kept
    f = client.post(url, headers=hs["sam"], json={"job_id": "runS", "figure": fig["figure"]}).json()
    assert f["kind"] == "figure" and f["provenance"]["svg"].endswith(".svg")
    assert client.get(f"/api/attachments/{f['id']}/download", headers=hs["tina"]).content[:4] == b"\x89PNG"
    assert b"<svg" in client.get(f"/api/attachments/{f['id']}/download?format=svg", headers=hs["tina"]).content
    # the plot as Sam sees it: only "spin up", zoomed - redrawn from the stored result
    dos = tables["Density of states"]["table_id"]
    v = client.post(url, headers=hs["sam"], json={"job_id": "runS", "view_id": dos,
                                                  "view_state": {"series": ["spin up"], "x_range": [0, 1]}})
    assert v.status_code == 201, v.text
    v = v.json()
    assert v["provenance"]["view_state"] == {"series": ["spin up"], "x_range": [0.0, 1.0]}
    svg = client.get(f"/api/attachments/{v['id']}/download?format=svg", headers=hs["sam"]).text
    assert "Density of states" in svg and ">total<" not in svg and "runS" in svg       # one series: no legend
    # refused: another student's run, a run outside the copy, a view state that does not fit
    for job in ("runU", "runT"):
        assert client.post(url, headers=hs["sam"], json={"job_id": job, "view_id": dos}).status_code == 404
        assert client.get(f"/api/assignments/{aid}/freezable?job_id={job}", headers=hs["sam"]).status_code == 404
    for state in ({"series": ["nope"]}, {"x_range": [2, 1]}, {"bands": [5]}):
        assert client.post(url, headers=hs["sam"], json={"job_id": "runS", "view_id": dos,
                                                         "view_state": state}).status_code == 422
    b = client.post(url, headers=hs["sam"], json={"job_id": "runS", "view_id": tables["Bands"]["table_id"],
                                                  "view_state": {"bands": [1], "y_range": [0.5, 2]}})
    assert b.status_code == 201 and b.json()["provenance"]["view_state"]["bands"] == [1]


def test_typed_numbers_and_required_freezes(client, school):  # noqa: F811
    hs, ids, tpl = school
    aid, qn, copies = _setup(client, hs, ids, tpl)
    must = client.post(f"/api/assignments/{aid}/questions", headers=hs["tina"],
                       json={"text": "Freeze it", "kinds": ["number"], "require_frozen": True}).json()
    assert must["require_frozen"] is True
    url = f"/api/questions/{qn['id']}/answer"
    assert client.put(url, headers=hs["sam"], json={"value": "abc"}).status_code == 422
    r = client.put(url, headers=hs["sam"], json={"value": " 32.3 ", "unit": "µeV"}).json()
    assert (r["value"], r["unit"], r["text"]) == ("32.3", "µeV", "")
    client.put(url, headers=hs["sam"], json={"text": "From the band edges at $K$."})     # the value stays
    client.put(f"/api/questions/{must['id']}/answer", headers=hs["sam"], json={"value": "1.8", "unit": "eV"})
    t = client.post("/api/assignments/" + aid + "/questions", headers=hs["tina"], json={"text": "Words"}).json()
    assert client.put(f"/api/questions/{t['id']}/answer", headers=hs["sam"], json={"value": "1"}).status_code == 422
    mine = {e["question"]["id"]: e for e in client.get(f"/api/assignments/{aid}/answers", headers=hs["sam"]).json()}
    assert (mine[qn["id"]]["value"], mine[qn["id"]]["unit"], mine[qn["id"]]["text"]) == ("32.3", "µeV", "From the band edges at $K$.")
    sub = client.post(f"/api/assignments/{aid}/submit", headers=hs["sam"], json={"note": ""}).json()
    kept = {x["question_id"]: x for x in client.get(f"/api/projects/{sub['project_id']}", headers=hs["tina"]).json()
            ["submission"]["answers"]}
    assert (kept[qn["id"]]["value"], kept[qn["id"]]["unit"]) == ("32.3", "µeV") and kept[must["id"]]["require_frozen"]
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/classes/{_class_id(client, hs, aid)}/submissions.csv",
                                                     headers=hs["tina"]).text)))
    assert rows[0]["answered"] == "1"           # the typed number counts; the must-freeze one without a freeze does not
    ans = list(csv.DictReader(io.StringIO(client.get(f"/api/assignments/{aid}/answers.csv", headers=hs["tina"]).text)))
    first = next(x for x in ans if x["question"] == "1")
    assert (first["typed_value"], first["typed_unit"]) == ("32.3", "µeV")


def _class_id(client, hs, aid):
    return client.get(f"/api/assignments/{aid}", headers=hs["tina"]).json()["class_id"]


def test_other_products_views_and_bands_colouring(client, school):  # noqa: F811
    """SKFitter fits, NEGF Transport and DFT runs: their plots (the same views as their figures) can be frozen as shown;
    a Properties band structure carries its Weights / <σz> colouring and the bands chosen."""
    import json
    from conftest import upload
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, StoredFile
    hs, ids, tpl = school
    aid, qn, copies = _setup(client, hs, ids, tpl)
    copy = copies["sam"]
    dos = upload(client, hs["sam"], copy, name="qe_dos.json", data=json.dumps({
        "energies": [-1.0, 0.0, 1.0, 2.0], "fermi_eV": 0.0, "total": {"dos": [0.1, 0.5, 0.2, 0.3]},
        "projected": [{"element": "Mo", "dos": [0.05, 0.3, 0.1, 0.2]}]}).encode()).json()
    bands = {**RESULT["results"][0]["views"][0], "weights": {"Mo d": [[0.9, 0.1], [0.8, 0.2], [0.7, 0.3]]},
             "spin_z": [[1, -1], [0.5, -0.5], [0, 0]]}
    with session_factory()() as s:
        s.add(Job(id="fit1", owner_id=ids["sam"], project_id=copy, product="skfitter", kind="skfitter.fit", params={},
                  status="succeeded", result={"seed": "MoS2", "x": [0, 0.5, 1], "ticks": [0, 1], "tick_labels": ["Γ", "K"],
                                              "e_dft": [[-1, -0.8, -0.9], [1, 1.2, 1.5]],
                                              "e_tb": [[-1.1, -0.7, -0.9], [1.1, 1.1, 1.4]], "rmse_meV": 42.0,
                                              "spin_bands": {"kind": "collinear", "dft_up": [[-1, -0.8, -0.9]],
                                                             "tb_up": [[-1.1, -0.7, -0.9]], "dft_down": [[1, 1.2, 1.5]],
                                                             "tb_down": [[1.1, 1.1, 1.4]]}}))
        s.add(Job(id="negf1", owner_id=ids["sam"], project_id=copy, product="negf", kind="negf.transport", params={},
                  status="succeeded", result={"calculation": "transmission", "name": "Ribbon", "E": [0, 0.1, 0.2],
                                              "T": [1, 2, 2], "channels": [1, 2, 2]}))
        s.add(Job(id="dft1", owner_id=ids["sam"], project_id=copy, product="dft", kind="dft.qe", params={},
                  status="succeeded", result={"seed": "mos2", "qe": {"fermi_energy_eV": 0.0},
                                              "qe_files": {"qe_dos.json": dos["id"]}}))
        s.add(Job(id="runC", owner_id=ids["sam"], project_id=copy, product="properties", kind="properties.electronic",
                  params={}, status="succeeded", result={"results": [{**RESULT["results"][0], "views": [bands]}]}))
        s.commit()
        assert s.get(StoredFile, dos["id"]).project_id == copy
    url = f"/api/questions/{qn['id']}/attachments"
    for job, view, state, title in (("fit1", "fig:MoS2_1_fit_vs_dft", {"x_range": [0, 0.5]}, "Tight-binding vs DFT"),
                                    ("negf1", "fig:transmission", {"y_range": [0, 3]}, "Ribbon"),
                                    ("dft1", "fig:mos2_2_density_of_states", {"series": ["Mo"]}, "Density of states")):
        tables = client.get(f"/api/assignments/{aid}/freezable?job_id={job}", headers=hs["sam"]).json()["tables"]
        assert view in {t["table_id"] for t in tables}, (job, tables)
        r = client.post(url, headers=hs["sam"], json={"job_id": job, "view_id": view, "view_state": state})
        assert r.status_code == 201, (job, r.text)
        f = r.json()
        assert f["provenance"]["view_state"] == {k: ([float(x) for x in v] if k.endswith("range") else v) for k, v in state.items()}
        svg = client.get(f"/api/attachments/{f['id']}/download?format=svg", headers=hs["sam"]).text
        assert title in svg and job in svg
    # SKFitter's spin-resolved bands, one spin only (the Spin card's side), and the fit's RMSE as a number
    up = ["DFT spin up", "model, <σz> > 0"]
    r = client.post(url, headers=hs["sam"], json={"job_id": "fit1", "view_id": "fig:MoS2_3_spin_resolved_bands",
                                                  "view_state": {"sets": up}})
    assert r.status_code == 201 and r.json()["provenance"]["view_state"] == {"sets": up}
    assert client.post(url, headers=hs["sam"], json={"job_id": "fit1", "view_id": "fig:MoS2_3_spin_resolved_bands",
                                                     "view_state": {"sets": ["spin left"]}}).status_code == 422
    rm = client.post(url, headers=hs["sam"], json={"job_id": "fit1", "path": "rmse_meV"})
    assert rm.status_code == 201, rm.text
    # Properties bands: the <σz> colouring, then the weights of one group for band 1 only
    vid = "view:results[0]:0"
    s1 = client.post(url, headers=hs["sam"], json={"job_id": "runC", "view_id": vid, "view_state": {"mode": "spin"}}).json()
    assert s1["provenance"]["view_state"] == {"mode": "spin"}
    assert "σz" in client.get(f"/api/attachments/{s1['id']}/download?format=svg", headers=hs["sam"]).text
    w = client.post(url, headers=hs["sam"], json={"job_id": "runC", "view_id": vid,
                                                  "view_state": {"mode": "weights", "group": "Mo d", "bands": [1]}}).json()
    assert w["provenance"]["view_state"] == {"bands": [1], "group": "Mo d", "mode": "weights"}
    assert "weight: Mo d" in client.get(f"/api/attachments/{w['id']}/download?format=svg", headers=hs["sam"]).text
    for bad in ({"mode": "weights", "group": "nope"}, {"mode": "rainbow"}):
        assert client.post(url, headers=hs["sam"], json={"job_id": "runC", "view_id": vid, "view_state": bad}).status_code == 422
    # a value from the DFT density of states table, at its place
    tb = client.get(f"/api/assignments/{aid}/freezable/table", headers=hs["sam"],
                    params={"job_id": "dft1", "table_id": "fig:mos2_2_density_of_states"}).json()
    assert tb["headers"] == ["E − E_F (eV)", "Total", "Mo"] and tb["rows"][1] == [0.0, 0.5, 0.3]


def test_a_submission_looks_the_same_to_everyone(client, school):  # noqa: F811
    """Stack test of 0020: a frozen value showed "1.5898 eV" to the teacher and "1.5898" to a TA. A submitted snapshot
    is the same data for the student, the teacher and every TA - units (a table cell takes its column's unit) and the
    figure's SVG included."""
    hs, ids, tpl = school
    aid, qn, copies = _setup(client, hs, ids, tpl)
    url = f"/api/questions/{qn['id']}/attachments"
    v = client.post(url, headers=hs["sam"], json={"job_id": "runS", "path": "results[0].summary[0]", "label": "band gap"})
    assert v.status_code == 201 and v.json()["provenance"]["unit"] == "eV", v.text
    c = client.post(url, headers=hs["sam"], json={"job_id": "runS", "table_id": "view:results[0]:1", "row": 1, "column": 0})
    assert c.status_code == 201 and c.json()["provenance"]["unit"] == "eV", c.text
    f = client.post(url, headers=hs["sam"], json={"job_id": "runS", "view_id": "view:results[0]:0", "view_state": {}})
    assert f.status_code == 201 and f.json()["provenance"]["svg"].endswith(".svg")
    client.post(f"/api/assignments/{aid}/submit", headers=hs["sam"], json={"note": ""})
    snap = next(s for s in client.get(f"/api/assignments/{aid}", headers=hs["sam"]).json()["my_submissions"])
    seen = {who: client.get(f"/api/projects/{snap['project_id']}", headers=hs[who]).json()["submission"]
            for who in ("sam", "tina", "tom")}
    assert seen["tina"]["answers"] == seen["tom"]["answers"] == seen["sam"]["answers"]
    atts = seen["tom"]["answers"][0]["attachments"]
    assert [a["provenance"].get("unit") for a in atts if a["kind"] == "value"] == ["eV", "eV"]
    assert any(a["kind"] == "figure" and a["provenance"].get("svg") for a in atts)
    for who in ("tina", "tom"):                                   # the SVG downloads for each of them
        fig = next(a for a in atts if a["kind"] == "figure")
        assert client.get(f"/api/attachments/{fig['id']}/download?format=svg", headers=hs[who]).status_code == 200
