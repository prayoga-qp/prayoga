# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Audit bug 9: the size limit of a Slater-Koster model (skfitter.max_basis, states = orbitals x spin). Magnetic defect
supercells of a transition-metal oxide (metal s d_t2g d_eg p, O p, orbitals on vacancy sites X s) have several hundred
states: the Advanced plan allows them (1024 states, raised from 400); the Base plan does not, unless an admin gives the
user more (a per-user override)."""
import pytest

from prayoga_server import db as D
from prayoga_server.entitlements import LimitError, builtin_plan_values, effective_limits, seed_plans
from prayoga_server.products import skfitter as K

# a made-up magnetic oxide supercell with vacancy sites: 32 Ni, 28 O, 4 vacancy sites
NI = ["s", "d_t2g", "d_eg", "p"]                     # 1 + 3 + 2 + 3 = 9 orbitals
META = {"sites": [{"symbol": "Ni"}] * 32 + [{"symbol": "O"}] * 28, "magnetic": True, "formula": "Ni32O28",
        "elements": ["Ni", "O"]}
CFG = {"orbital_config": {"Ni": NI, "O": ["p"], "X": ["s"]}, "magnetic_orbitals": {"Ni": ["d"]}, "n_bands_below": 40,
       "n_bands_above": 20, "n_neighbors": 5, "symprec": 1e-3, "fit_eta": True, "fixed_eta": 2.5, "include_soc": False,
       "non_orthogonal": False, "extra_sites": {"X": [[0.25 * i, 0.0, 0.0] for i in range(4)]}}


def nio_cfg():
    return K.normalize_cfg(CFG, ["Ni", "O"], len(META["sites"]))


def test_vacancy_supercell_model_size():
    cfg = nio_cfg()
    assert K.model_dim(META, cfg) == 2 * (32 * 9 + 28 * 3 + 4 * 1) == 752       # extra sites counted (Phase B)


def test_advanced_allows_it_base_does_not(env):
    adv = effective_limits(builtin_plan_values("advanced"))
    base = effective_limits(builtin_plan_values("base"))
    assert adv["skfitter.max_basis"] == 1024 and base["skfitter.max_basis"] == 48
    K.check_material(META, adv, nio_cfg())                       # 60 atoms <= 200, 5 shells <= 16, 752 <= 1024
    with pytest.raises(LimitError) as e:
        K.check_material(META, dict(base, **{"skfitter.max_cell_atoms": 200, "skfitter.max_shells": 16}), nio_cfg())
    assert e.value.as_dict()["limit"] == "skfitter.max_basis" and e.value.as_dict()["requested"] == 752


def test_admin_override_for_one_user(client, alice, admin):
    """A Base user with an admin's per-user override above the plan gets the model size."""
    uid = client.get("/api/me", headers=alice).json()["id"]
    r = client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {
        "skfitter.max_basis": 800, "skfitter.max_cell_atoms": 64, "skfitter.max_shells": 6}})
    assert r.status_code == 200, r.text
    me = client.get("/api/me", headers=alice).json()
    assert me["limits"]["skfitter.max_basis"] == 800
    K.check_material(META, me["limits"], nio_cfg())
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"skfitter.max_basis": 600}})
    with pytest.raises(LimitError):
        K.check_material(META, client.get("/api/me", headers=alice).json()["limits"], nio_cfg())


def test_existing_advanced_plan_moves_from_400(env):
    """A server whose Advanced plan still has the old default 400 is moved to 1024 by seed_plans; a value the admin
    set (here 600) stays."""
    from prayoga_server.models import Plan
    D.create_all()
    s = D.session_factory()()
    try:
        seed_plans(s)
        adv = s.query(Plan).filter_by(key="advanced").one()
        adv.limits = {**adv.limits, "skfitter.max_basis": 400}
        s.commit()
        seed_plans(s)
        assert s.query(Plan).filter_by(key="advanced").one().limits["skfitter.max_basis"] == 1024
        adv = s.query(Plan).filter_by(key="advanced").one()
        adv.limits = {**adv.limits, "skfitter.max_basis": 600}
        s.commit()
        seed_plans(s)
        assert s.query(Plan).filter_by(key="advanced").one().limits["skfitter.max_basis"] == 600
    finally:
        s.close()
