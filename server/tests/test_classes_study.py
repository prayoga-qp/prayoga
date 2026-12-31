# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A7d: the study. An admin gives the Study coordinator permission and assigns coordinators to a class; the
coordinator makes the study (wording, approval, information sheet) and switches it on in the class (off by default);
students see its banner and an unticked choice, tick and withdraw it; the teacher and TAs see nothing
about consent (not in the class page, not in any route) until the coordinator releases it; the coordinator sees the
choices, sets the wording, downloads the pseudonymised data of the consenting students only (no names, e-mail
addresses or roll numbers) and the key separately; all of it audited. The coordinator is never the class's teacher or
one of its TAs (independent of grading)."""
import csv
import io
import json
import zipfile

import base64
import datetime

from test_classes_api import _course, school  # noqa: F401  (fixture)

PDF = b"%PDF-1.4\n% a test document\n%%EOF\n"


def _today():
    """Today as the server counts it (UTC: prayoga_server.api.study.today), not the machine's local date - they
    differ for part of every day away from UTC (00:00-05:30 in India)."""
    from prayoga_server.api.study import today
    return today()


def _doc(kind, name, start=-30, end=300, number="IITB-IEC-2026-117"):
    day = _today()
    out = {"kind": kind, "name": name, "content_b64": base64.b64encode(PDF + name.encode()).decode()}
    if kind != "info_sheet":
        out.update(committee="IIT Bombay Institute Ethics Committee", approval_number=number, pi="B. Muralidharan",
                   institution="IIT Bombay", valid_from=(day + datetime.timedelta(days=start)).isoformat(),
                   valid_until=(day + datetime.timedelta(days=end)).isoformat())
    return out


def _study(client, h, title="Learning with PRAYOGA", text="IEC-approved consent wording."):
    st = client.post("/api/study/studies", headers=h, json={"title": title, "text": text})
    assert st.status_code == 201, st.text
    sid = st.json()["id"]
    for d in (_doc("approval", "approval.pdf"), _doc("info_sheet", "information.pdf")):
        r = client.post(f"/api/study/studies/{sid}/documents", headers=h, json=d)
        assert r.status_code == 201, r.text
    return r.json()


def test_the_study(client, login, school):  # noqa: F811
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    client.patch(f"/api/classes/{k['id']}/members/{ids['sam']}", headers=hs["tina"], json={"roll_number": "23B0001"})
    cora = login("cora@example.org", "Cora")
    cora_id = client.get("/api/me", headers=cora).json()["id"]
    # only an admin gives the permission and assigns; only permitted users can be assigned
    url = f"/api/admin/classes/{k['id']}/coordinators"
    assert client.put(url, headers=hs["tina"], json={"user_ids": [cora_id]}).status_code == 403
    assert client.put(url, headers=hs["admin"], json={"user_ids": [cora_id]}).status_code == 422
    assert client.get(f"/api/study/classes/{k['id']}", headers=cora).status_code == 404
    client.patch(f"/api/admin/users/{cora_id}", headers=hs["admin"], json={"study_coordinator": True})
    assert client.get("/api/me", headers=cora).json()["is_study_coordinator"] is True
    # independent of grading: the teacher or a TA cannot coordinate (admins included), a coordinator cannot become a TA
    for who in ("tina", "tom"):
        client.patch(f"/api/admin/users/{ids[who]}", headers=hs["admin"], json={"study_coordinator": True})
        r = client.put(url, headers=hs["admin"], json={"user_ids": [cora_id, ids[who]]})
        assert r.status_code == 409 and "independent of grading" in r.json()["detail"], r.text
    assert [c["name"] for c in client.put(url, headers=hs["admin"], json={"user_ids": [cora_id]}).json()] == ["Cora"]
    r = client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "cora@example.org"})
    assert r.status_code == 409 and "independent of grading" in r.json()["detail"]
    assert client.get("/api/admin/classes", headers=hs["admin"]).json()[0]["coordinators"][0]["id"] == cora_id
    assert client.get("/api/admin/study-coordinators", headers=hs["admin"]).json()[0]["name"] == "Cora"
    # off by default: nothing about a study for anyone in the class
    assert client.get(f"/api/classes/{k['id']}/consent", headers=hs["sam"]).status_code == 404
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["study"] is None
    # the coordinator makes the study and switches it on (the arm first)
    st = _study(client, cora)
    url_k = f"/api/study/classes/{k['id']}"
    r = client.patch(url_k, headers=cora, json={"study_id": st["id"], "on": True})
    assert r.status_code == 409 and "arm label" in r.json()["detail"]
    on = client.patch(url_k, headers=cora, json={"study_id": st["id"], "arm": "PRAYOGA", "on": True}).json()
    assert (on["on"], on["study_status"], on["arm"], on["missing"]) == (True, "on", "PRAYOGA", [])
    assert client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()["study"] == "on"
    # students: the banner (approval, information sheet, wording), unticked; Sam agrees, Sue agrees then withdraws
    c = client.get(f"/api/classes/{k['id']}/consent", headers=hs["sam"]).json()
    assert c["consented"] is False and c["chosen"] is False and c["text"] == "IEC-approved consent wording."
    assert c["approval"]["approval_number"] == "IITB-IEC-2026-117" and c["info_sheet"]["name"] == "information.pdf"
    pdf = client.get(c["info_sheet"]["url"], headers=hs["sam"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert client.get(f"/api/classes/{k['id']}/consent", headers=hs["tina"]).status_code == 403
    assert client.put(f"/api/classes/{k['id']}/consent", headers=hs["sam"], json={"consented": True}).json()["consented"]
    client.put(f"/api/classes/{k['id']}/consent", headers=hs["sue"], json={"consented": True})
    assert client.put(f"/api/classes/{k['id']}/consent", headers=hs["sue"], json={"consented": False}).json()["chosen"]
    # the teacher and the TA see nothing about it
    for who in ("tina", "tom"):
        page = client.get(f"/api/classes/{k['id']}", headers=hs[who]).json()
        assert page["consent_released"] is False and not any("consented" in m for m in page["members"])
        assert client.get(f"/api/study/classes/{k['id']}", headers=hs[who]).status_code == 404
        assert client.get("/api/study/classes", headers=hs[who]).json() == []
    # the coordinator: the choices, the wording
    view = client.get(f"/api/study/classes/{k['id']}", headers=cora).json()
    by = {s["name"]: s for s in view["students_list"]}
    assert (view["consented"], view["chosen"], by["Sam"]["consented"], by["Sue"]["consented"]) == (1, 2, True, False)
    assert by["Sam"]["pseudonym"].startswith("S-") and by["Sam"]["pseudonym"] != by["Sue"]["pseudonym"]
    client.patch(f"/api/study/studies/{st['id']}", headers=cora, json={"text": "IEC approved wording, v2."})
    assert client.get(f"/api/classes/{k['id']}/consent", headers=hs["sam"]).json()["text"] == "IEC approved wording, v2."
    # work by both students, then the export: Sam only, pseudonymised
    client.post(f"/api/assignments/{a['id']}/questions", headers=hs["tina"], json={"text": "Gap?"})
    for who in ("sam", "sue"):
        client.post(f"/api/assignments/{a['id']}/start", headers=hs[who])
        qid = client.get(f"/api/assignments/{a['id']}/answers", headers=hs[who]).json()[0]["question"]["id"]
        client.put(f"/api/questions/{qid}/answer", headers=hs[who], json={"text": f"answer of {who}"})
        client.post(f"/api/assignments/{a['id']}/submit", headers=hs[who], json={"note": ""})
    z = client.get(f"/api/study/classes/{k['id']}/export.zip", headers=cora)
    assert z.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    data = json.loads(zf.read("data.json"))
    blob = zf.read("data.json").decode()
    assert [d["pseudonym"] for d in data if "submission" in d] == [by["Sam"]["pseudonym"]]
    assert data[0]["answers"][0]["answer"] == "answer of sam"
    assert (data[0]["study"], data[0]["arm"], data[0]["class"]) == ("Learning with PRAYOGA", "PRAYOGA", k["id"])
    for secret in ("Sam", "sam@example.org", "23B0001", "Sue", "answer of sue"):
        assert secret not in blob, secret
    key = list(csv.DictReader(io.StringIO(client.get(f"/api/study/classes/{k['id']}/key.csv", headers=cora).text)))
    assert {(r["pseudonym"], r["name"], r["roll_number"], r["consented"]) for r in key} == {
        (by["Sam"]["pseudonym"], "Sam", "23B0001", "yes"), (by["Sue"]["pseudonym"], "Sue", "", "no")}
    assert client.get(f"/api/study/classes/{k['id']}/export.zip", headers=hs["admin"]).status_code == 404
    # release after final grades: now the teacher sees who consented (and is told)
    assert client.post(f"/api/study/classes/{k['id']}/release", headers=cora).json()["released_at"]
    page = client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()
    assert page["consent_released"] is True
    assert {m["name"]: m["consented"] for m in page["members"] if m["role"] == "student"} == {"Sam": True, "Sue": False}
    assert client.get("/api/me/notifications", headers=hs["tina"]).json()[0]["link"] == f"/classes/{k['id']}?tab=people"
    with session_factory()() as s:
        acts = {x.action for x in s.query(AuditLog).filter(AuditLog.action.like("study.%"))}
    assert acts == {"study.consent", "study.wording", "study.exported", "study.key_downloaded", "study.released",
                    "study.created", "study.document", "study.class"}


def test_study_switch_expiry_and_arms(client, login, school):  # noqa: F811
    """Off by default; on only with the documents, the wording, an arm and an independent coordinator; the teacher
    can only ask; documents are PDFs with the approval's particulars; after "valid until" the study pauses (no new
    consent, no export; withdrawal still possible) until a renewal; the study's export by arm."""
    from test_classes_api import _class, _member
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, ClassMember, StudyDocument
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    k2 = _class(client, hs)                                            # a comparison class: Dave
    _member(client, hs, ids, k2, "dave")
    cora = login("cora@example.org", "Cora")
    cora_id = client.get("/api/me", headers=cora).json()["id"]
    client.patch(f"/api/admin/users/{cora_id}", headers=hs["admin"], json={"study_coordinator": True})
    # the teacher asks; admins and (later) the coordinators are told; the teacher cannot switch it on
    assert client.post(f"/api/classes/{k['id']}/study-request", headers=hs["tom"], json={}).status_code == 403
    r = client.post(f"/api/classes/{k['id']}/study-request", headers=hs["tina"], json={"message": "For the IEC study."})
    assert r.status_code == 200 and client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()["study_requested_at"]
    assert any("Research study requested" in n["title"] for n in client.get("/api/me/notifications", headers=hs["admin"]).json())
    url = f"/api/study/classes/{k['id']}"
    assert client.patch(url, headers=hs["tina"], json={"on": True}).status_code == 404
    assert client.patch(url, headers=cora, json={"on": True}).status_code == 404          # not assigned yet
    # documents: PDFs only; an approval needs its particulars; a renewal needs an approval first
    st = client.post("/api/study/studies", headers=cora, json={"title": "Learning with PRAYOGA"}).json()
    durl = f"/api/study/studies/{st['id']}/documents"
    assert client.post("/api/study/studies", headers=hs["tina"], json={"title": "x"}).status_code == 404
    assert client.post(durl, headers=cora, json={**_doc("info_sheet", "x.pdf"),
                                                  "content_b64": base64.b64encode(b"hello").decode()}).status_code == 422
    r = client.post(durl, headers=cora, json={**_doc("approval", "a.pdf"), "approval_number": ""})
    assert r.status_code == 422 and "approval_number" in r.json()["detail"]
    assert client.post(durl, headers=cora, json=_doc("renewal", "r.pdf")).status_code == 409
    # an admin can switch it on - but not before everything is in place
    r = client.patch(url, headers=hs["admin"], json={"study_id": st["id"], "arm": "PRAYOGA", "on": True})
    assert r.status_code == 409
    for missing in ("ethics approval", "information sheet", "consent wording", "a study coordinator"):
        assert missing in r.json()["detail"], missing
    assert client.patch(url, headers=hs["admin"], json={"study_id": st["id"], "arm": "PRAYOGA"}).json()["on"] is False
    client.post(durl, headers=cora, json=_doc("approval", "approval.pdf"))
    client.post(durl, headers=cora, json=_doc("info_sheet", "information.pdf"))
    client.patch(f"/api/study/studies/{st['id']}", headers=cora, json={"text": "Approved wording."})
    for kk in (k, k2):
        client.put(f"/api/admin/classes/{kk['id']}/coordinators", headers=hs["admin"], json={"user_ids": [cora_id]})
    with session_factory()() as s:                                     # an old row: the coordinator as a TA of k
        s.add(ClassMember(class_id=k["id"], user_id=cora_id, role="ta", status="active"))
        s.commit()
    r = client.patch(url, headers=hs["admin"], json={"on": True})
    assert r.status_code == 409 and "independent of grading" in r.json()["detail"]
    with session_factory()() as s:
        s.query(ClassMember).filter(ClassMember.user_id == cora_id).delete()
        s.commit()
    assert client.patch(url, headers=hs["admin"], json={"on": True}).json()["study_status"] == "on"
    assert client.patch(f"/api/study/classes/{k2['id']}", headers=cora,
                        json={"study_id": st["id"], "arm": "comparison", "on": True}).json()["on"] is True
    r = client.put(f"/api/admin/classes/{k['id']}/coordinators", headers=hs["admin"], json={"user_ids": []})
    assert r.status_code == 409                                         # the last coordinator stays while it is on
    # consents in both arms; the study cannot change any more
    for who, kk in (("sam", k), ("dave", k2)):
        assert client.put(f"/api/classes/{kk['id']}/consent", headers=hs[who], json={"consented": True}).json()["consented"]
    other = client.post("/api/study/studies", headers=cora, json={"title": "Another"}).json()
    r = client.patch(url, headers=cora, json={"study_id": other["id"]})
    assert r.status_code == 409 and "“Learning with PRAYOGA”" in r.json()["detail"] and "new class" in r.json()["detail"]
    # the study's export by arm
    for arm, want in ((None, {"PRAYOGA", "comparison"}), ("comparison", {"comparison"})):
        client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"])
        client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": ""})
        z = client.get(f"/api/study/studies/{st['id']}/export.zip", headers=cora, params={"arm": arm} if arm else {})
        assert z.status_code == 200, z.text
        zf = zipfile.ZipFile(io.BytesIO(z.content))
        readme = zf.read("README.txt").decode()
        assert "IITB-IEC-2026-117" in readme and ("arm comparison" in readme) == (arm == "comparison")
        data = json.loads(zf.read("data.json"))
        assert {d["arm"] for d in data} <= want and all(d["study_id"] == st["id"] for d in data)
        if arm is None:
            assert {d["arm"] for d in data} == {"PRAYOGA"}             # Dave submitted nothing; Sam did
    assert client.get(f"/api/study/studies/{st['id']}/export.zip", headers=cora,
                      params={"arm": "nope"}).status_code == 404
    # after "valid until": paused - no new consent, no export; withdrawing still works; the banner says so
    with session_factory()() as s:
        for d in s.query(StudyDocument).filter(StudyDocument.kind == "approval"):
            d.valid_until = _today() - datetime.timedelta(days=1)
        s.commit()
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["study"] == "paused"
    assert client.get(f"/api/classes/{k['id']}/consent", headers=hs["sue"]).json()["status"] == "paused"
    r = client.put(f"/api/classes/{k['id']}/consent", headers=hs["sue"], json={"consented": True})
    assert r.status_code == 409 and "paused" in r.json()["detail"]
    assert client.put(f"/api/classes/{k['id']}/consent", headers=hs["sam"], json={"consented": False}).json()["consented"] is False
    assert client.get(f"/api/study/classes/{k['id']}/export.zip", headers=cora).status_code == 409
    assert client.get(f"/api/study/studies/{st['id']}/export.zip", headers=cora).status_code == 409
    # a renewal resumes it
    r = client.post(durl, headers=cora, json=_doc("renewal", "renewal.pdf", start=-1, end=365, number="IITB-IEC-2026-117-R1"))
    assert r.json()["status"] == "valid" and r.json()["approval"]["approval_number"] == "IITB-IEC-2026-117-R1"
    assert client.get(f"/api/classes/{k['id']}/consent", headers=hs["sue"]).json()["status"] == "on"
    assert client.get(f"/api/study/classes/{k['id']}/export.zip", headers=cora).status_code == 200
    # off: nothing about the study for the students; documents gone from the class; consents kept as records
    client.patch(url, headers=cora, json={"on": False})
    assert client.get(f"/api/classes/{k['id']}/consent", headers=hs["sam"]).status_code == 404
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["study"] is None
    doc_id = r.json()["documents"][0]["id"]
    assert client.get(f"/api/classes/{k['id']}/study/documents/{doc_id}", headers=hs["sam"]).status_code == 404
    assert client.get(f"/api/study/classes/{k['id']}", headers=cora).json()["chosen"] == 1
    with session_factory()() as s:
        acts = [x.action for x in s.query(AuditLog).filter(AuditLog.action.like("study.%"))]
    for act in ("study.requested", "study.created", "study.document", "study.wording", "study.class", "study.consent",
                "study.exported"):
        assert act in acts, act
    assert acts.count("study.document") == 3


def test_study_coordinators_pause_documents_and_admin_view(client, login, school):  # noqa: F811
    """From the stack test of 0019: coordinators added on the study by an admin (permission granted, independent of
    grading), who then coordinate all its classes; pause and resume; a wrong document withdrawn or replaced (kept for
    the record, gone for students); the admin's view of every study (state, approval, coordinators, consents, classes)
    and its export; the class's settings for the switch."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    cora = login("cora@example.org", "Cora")
    cora_id = client.get("/api/me", headers=cora).json()["id"]
    st = _study(client, hs["admin"])
    sid = st["id"]
    url = f"/api/study/classes/{k['id']}"
    assert client.patch(url, headers=hs["admin"], json={"study_id": sid, "arm": "PRAYOGA"}).status_code == 200
    s1 = client.get(f"{url}/settings", headers=hs["admin"]).json()
    assert s1["on"] is False and any("study coordinator" in m for m in s1["missing"])
    assert client.get(f"{url}/settings", headers=hs["tina"]).status_code == 404
    # coordinators from the study: only admins add; a teacher or TA of a class in the study is refused
    curl = f"/api/study/studies/{sid}/coordinators"
    assert client.post(curl, headers=cora, json={"who": "cora@example.org"}).status_code == 403
    r = client.post(curl, headers=hs["admin"], json={"who": "tom@example.org"})
    assert r.status_code == 409 and "independent of grading" in r.json()["detail"] and "Nanoelectronics" in r.json()["detail"]
    r = client.post(curl, headers=hs["admin"], json={"who": "cora@example.org"})
    assert r.status_code == 201 and [c["name"] for c in r.json()["coordinators"]] == ["Cora"]
    assert client.get("/api/me", headers=cora).json()["is_study_coordinator"] is True       # the permission came with it
    assert [c["id"] for c in client.get("/api/study/classes", headers=cora).json()] == [k["id"]]
    assert client.get(f"/api/study/studies/{sid}", headers=cora).json()["title"] == "Learning with PRAYOGA"
    assert client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "cora@example.org"}).status_code == 409
    on = client.patch(url, headers=cora, json={"on": True}).json()
    assert on["on"] is True and [c["name"] for c in on["coordinators"]] == ["Cora"]
    r = client.request("DELETE", f"{curl}/{cora_id}", headers=hs["admin"])
    assert r.status_code == 409 and "only coordinator" in r.json()["detail"]
    client.put(f"/api/classes/{k['id']}/consent", headers=hs["sam"], json={"consented": True})
    client.put(f"/api/classes/{k['id']}/consent", headers=hs["sue"], json={"consented": True})
    client.put(f"/api/classes/{k['id']}/consent", headers=hs["sue"], json={"consented": False})
    # the admin's view: state, approval, coordinators, consents, classes, documents
    row = next(x for x in client.get("/api/study/studies", headers=hs["admin"]).json() if x["id"] == sid)
    assert row["status"] == "valid" and row["approval"]["approval_number"] == "IITB-IEC-2026-117"
    assert row["consents"] == {"given": 1, "withdrawn": 1} and row["classes"][0]["arm"] == "PRAYOGA"
    assert {d["kind"] for d in row["documents"]} == {"approval", "info_sheet"}
    assert client.get(f"/api/study/studies/{sid}/export.zip", headers=hs["admin"]).status_code == 200
    # pause by hand: no new consent, no export; withdrawing works; resume
    p = client.post(f"/api/study/studies/{sid}/pause", headers=cora, json={"paused": True, "reason": "IEC query"}).json()
    assert p["status"] == "paused" and client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["study"] == "paused"
    assert client.put(f"/api/classes/{k['id']}/consent", headers=hs["sue"], json={"consented": True}).status_code == 409
    assert client.get(f"/api/study/studies/{sid}/export.zip", headers=hs["admin"]).status_code == 409
    assert "study is paused" in client.get(f"{url}/settings", headers=cora).json()["missing"][0]
    assert client.post(f"/api/study/studies/{sid}/pause", headers=cora, json={"paused": False}).json()["status"] == "valid"
    # a wrong information sheet replaced, then the approval withdrawn: kept for the record, gone for students
    sheet = next(d for d in row["documents"] if d["kind"] == "info_sheet")
    r = client.post(f"/api/study/studies/{sid}/documents", headers=cora,
                    json={**_doc("info_sheet", "information-v2.pdf"), "replaces": sheet["id"]}).json()
    old = next(d for d in r["documents"] if d["id"] == sheet["id"])
    assert old["withdrawn_reason"] == "replaced by information-v2.pdf" and old["withdrawn_at"]
    c = client.get(f"/api/classes/{k['id']}/consent", headers=hs["sam"]).json()
    assert c["info_sheet"]["name"] == "information-v2.pdf"
    assert client.get(f"/api/classes/{k['id']}/study/documents/{sheet['id']}", headers=hs["sam"]).status_code == 404
    appr = next(d for d in r["documents"] if d["kind"] == "approval")
    w = client.post(f"/api/study/studies/{sid}/documents/{appr['id']}/withdraw", headers=cora,
                    json={"reason": "wrong committee"}).json()
    assert w["status"] == "no approval" and client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["study"] == "paused"
    assert client.get(f"/api/study/studies/{sid}/documents/{appr['id']}", headers=cora).status_code == 200   # the record
    with session_factory()() as s:
        acts = [x.action for x in s.query(AuditLog).filter(AuditLog.action.like("study.%"))]
    for act in ("study.coordinator_added", "study.paused", "study.resumed", "study.document_withdrawn"):
        assert act in acts, act
    assert acts.count("study.document_withdrawn") == 2


def test_a_study_coordinator_is_told_listed_and_sees_it(client, login, school):  # noqa: F811
    """Stack test of 0020: Tima had the notice "You coordinate the study ..." while the study page said "none". Add ->
    the notice (its link opens the study) -> listed on the study for her and for the admin, and the Study menu (the
    permission); a second study of the same name is refused; removing tells her."""
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    tima = login("tima@example.org", "Tima")
    assert client.get("/api/me", headers=tima).json()["is_study_coordinator"] is False       # the account is made
    st = client.post("/api/study/studies", headers=hs["admin"], json={"title": "Test Study for Test Class"}).json()
    r = client.post("/api/study/studies", headers=hs["admin"], json={"title": " test study for test class "})
    assert r.status_code == 409 and "exists already" in r.json()["detail"]
    assert client.post(f"/api/study/studies/{st['id']}/coordinators", headers=hs["admin"],
                       json={"who": "Tima"}).status_code == 201
    note = client.get("/api/me/notifications", headers=tima).json()[0]
    assert note["title"] == "You coordinate the study “Test Study for Test Class”" and note["link"] == f"/study/s/{st['id']}"
    assert client.get("/api/me", headers=tima).json()["is_study_coordinator"] is True          # the Study menu
    for h in (tima, hs["admin"]):
        mine = client.get("/api/study/studies", headers=h).json()
        assert [(x["title"], [c["name"] for c in x["coordinators"]]) for x in mine] == [("Test Study for Test Class", ["Tima"])]
        one = client.get(note["link"].replace("/study/s/", "/api/study/studies/"), headers=h).json()
        assert [c["name"] for c in one["coordinators"]] == ["Tima"]
    tima_id = client.get("/api/me", headers=tima).json()["id"]
    assert client.request("DELETE", f"/api/study/studies/{st['id']}/coordinators/{tima_id}", headers=hs["admin"]).status_code == 200
    assert client.get("/api/me/notifications", headers=tima).json()[0]["title"].startswith("You no longer coordinate")
    assert client.get("/api/study/studies", headers=tima).json() == []


def test_pickers_for_coordinators_and_tas(client, login, school):  # noqa: F811
    """Add coordinator / Add a TA by name or e-mail: suggestions show name and e-mail, leave out who cannot be chosen
    (the study's teachers and TAs; the class's members and its coordinators), and need two characters."""
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    for who, name in (("tima", "Tima"), ("timo", "Timo")):
        client.get("/api/me", headers=login(f"{who}@example.org", name))
    st = client.post("/api/study/studies", headers=hs["admin"], json={"title": "S"}).json()
    client.patch(f"/api/study/classes/{k['id']}", headers=hs["admin"], json={"study_id": st["id"], "arm": "A"})
    url = f"/api/study/studies/{st['id']}/coordinator-candidates"
    assert client.get(url, headers=hs["tina"], params={"q": "ti"}).status_code == 403
    names = [c["name"] for c in client.get(url, headers=hs["admin"], params={"q": "ti"}).json()]
    assert names == ["Tima", "Timo"]                                     # Tina teaches in the study: left out
    assert client.get(url, headers=hs["admin"], params={"q": "t"}).json() == []
    assert client.get(url, headers=hs["admin"], params={"q": "tima@ex"}).json()[0]["email"] == "tima@example.org"
    client.post(f"/api/study/studies/{st['id']}/coordinators", headers=hs["admin"], json={"who": "tima@example.org"})
    tas = client.get(f"/api/classes/{k['id']}/ta-candidates", headers=hs["tina"], params={"q": "t"}).json()
    assert tas == []
    tas = [c["name"] for c in client.get(f"/api/classes/{k['id']}/ta-candidates", headers=hs["tina"], params={"q": "ti"}).json()]
    assert tas == ["Timo"]                                               # Tina, Tom inside; Tima coordinates
    assert client.get(f"/api/classes/{k['id']}/ta-candidates", headers=hs["tom"], params={"q": "ti"}).status_code == 403
