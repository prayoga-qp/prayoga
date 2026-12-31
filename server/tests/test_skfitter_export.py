# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase C4: the Wannier90 export with its band check (audit bug 8) - skfitter.wannier.export (exact for an orthogonal
model; the Löwdin H(R) of a non-orthogonal one on a given or automatic k-mesh, raised until the bands near E_F agree to
the tolerance), then compare_bands on the written model: _wannier_check.json, _wannier_bands.png and one zip. No
WannierBerri needed."""
import io
import json
import zipfile

import pytest

from prayoga_server.products import skfitter as K

OPTS = {"method": "ls", "n_starts": 1, "refine_max_nfev": 100, "seed": 0}


def submit(client, h, project, kind, params):
    r = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})
    return r.json() if r.status_code < 300 else {"status": "refused", "code": r.status_code, "error": r.json().get("detail")}


@pytest.fixture
def adv(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def fitted(client, h, example, **cfg):
    p = client.post(f"/api/examples/{example}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": "x"})
    assert dft["status"] == "succeeded", dft
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": dict(mem["cfg"], **cfg)}
    fit = submit(client, h, p["id"], "skfitter.fit", dict(ref, opts=OPTS, initial={}, bounds={}, seed="x"))
    assert fit["status"] == "succeeded", fit
    return p["id"], dict(ref, seed="x", param_file=fit["result"]["param_file"]), fit["result"]


def zip_names(client, h, file_id):
    data = client.get(f"/api/files/{file_id}/download", headers=h).content
    return sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())


def test_orthogonal_export_is_exact(client, adv):
    project, ref, fit = fitted(client, adv, "graphene-basic", non_orthogonal=False)
    exp = submit(client, adv, project, "skfitter.export", dict(ref, kmesh=[12, 12, 1]))
    assert exp["status"] == "succeeded", exp
    r = exp["result"]
    assert r["exact"] is True and r["mesh_used"] is None
    c = r["check"]
    assert c["passed"] and c["worst_rms_near_fermi_meV"] < 1e-6 and c["tolerance_meV"] == 1.0
    assert set(c["sets"]) == {"path", "random"} and c["sets"]["random"]["n_k"] == 200
    assert c["vs_dft_path"]["written_rmse_meV"] == pytest.approx(c["vs_dft_path"]["skfitter_rmse_meV"], abs=1e-3)
    assert zip_names(client, adv, r["files"]["zip"]) == sorted(f"x_wannier/x_{n}" for n in (
        "hr.dat", "tb.dat", "centres.xyz", "hr.npz", "wannier_check.json", "wannier_bands.png"))
    rep = json.loads(client.get(f"/api/files/{r['files']['check']}/download", headers=adv).content)
    assert rep["num_wann"] == c["num_wann"] and rep["mesh"] is None and "sets" in rep
    png = client.get(f"/api/files/{r['files']['png']}/download", headers=adv).content
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_non_orthogonal_export_on_an_automatic_mesh(client, adv):
    project, ref, fit = fitted(client, adv, "hbn-valley")
    assert ref["cfg"]["non_orthogonal"]
    exp = submit(client, adv, project, "skfitter.export", dict(ref, kmesh="auto", tolerance_meV=2.0))
    assert exp["status"] == "succeeded", exp
    r = exp["result"]
    assert r["exact"] is False and r["kmesh"] == "auto" and len(r["mesh_used"]) == 3
    assert r["mesh_used"][2] == 1 and r["mesh_used"][0] == r["mesh_used"][1] >= 12      # 2D: n x n x 1 (S9)
    assert all(t["mesh"][2] == 1 for t in r["mesh_scan"])
    assert r["mesh_note"] == "automatic k-mesh, 1 along a3 (no hopping along it)"
    assert r["mesh_scan"] and r["mesh_scan"][-1]["mesh"] == r["mesh_used"] and r["mesh_scan"][-1]["rms_near_fermi_meV"] <= 2.0
    assert r["check"]["tolerance_meV"] == 2.0 and r["check"]["passed"] == (r["check"]["worst_rms_near_fermi_meV"] <= 2.0)
    # a given (coarse) mesh: written as asked, and the check says how far it is off
    coarse = submit(client, adv, project, "skfitter.export", dict(ref, kmesh=[4, 4, 6], tolerance_meV=0.01))
    assert coarse["status"] == "succeeded", coarse
    assert coarse["result"]["mesh_used"] == [4, 4, 1] and coarse["result"]["kmesh"] == [4, 4, 6]
    assert coarse["result"]["mesh_note"] == "k-mesh 4×4×6 reduced to 4×4×1: the model has no hopping along a3."
    assert coarse["result"]["check"]["worst_rms_near_fermi_meV"] > r["check"]["worst_rms_near_fermi_meV"]
    assert coarse["result"]["check"]["passed"] is False


def test_export_requests_are_checked(client, adv):
    project, ref, _ = fitted(client, adv, "graphene-basic")
    for extra, msg in (({"kmesh": [0, 1, 1]}, "Export k-mesh"), ({"tolerance_meV": 0}, "tolerance"),
                       ({"kmesh": "fine"}, "Export k-mesh")):
        r = submit(client, adv, project, "skfitter.export", dict(ref, **extra))
        assert r["status"] == "refused" and msg in str(r["error"]), r
    assert K.AUTO_MESH_MAX ** 3 <= 64_000                  # the automatic mesh fits the Base plan's k-point limit


def test_the_export_mesh_rule_is_skfitters():
    """WORKAROUND S9 is gone (SKFitter 1.1.4): skfitter.wannier.export itself samples 1 along every direction a
    non-orthogonal model does not hop in, for an automatic or a given mesh - the rule PRAYOGA had (3ec1cf8)."""
    import skfitter.wannier as SW
    assert not hasattr(K, "periodic_mesh") and hasattr(SW, "periodic_mesh") and hasattr(SW, "default_mesh")

    class Kernel:
        reach = [0, 3, 0]                                               # a chain along a2
    mesh, note = SW.periodic_mesh(Kernel(), [8, 8, 8])
    assert mesh == [1, 8, 1] and "reduced" in note
