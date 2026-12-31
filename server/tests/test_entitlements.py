# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
import pytest

from prayoga_server import entitlements as E
from prayoga_server.products import load_products

load_products()


def test_registry_has_platform_and_product_limits():
    keys = set(E.REGISTRY)
    for k in ("storage.max_projects", "platform.cpu_hours_per_month",
              "skfitter.differential_evolution", "skfitter.max_ls_starts", "skfitter.max_ls_evaluations"):
        assert k in keys
    for s in E.specs():
        assert set(s.plans) == {"base", "advanced"}, s.key


def test_user_requested_base_plan_values():
    base = E.builtin_plan_values("base")
    assert base["skfitter.differential_evolution"] is False
    assert base["skfitter.max_ls_starts"] == 8
    assert base["skfitter.max_ls_evaluations"] == 300
    assert base["properties.geometric.enabled"] is False
    assert E.builtin_plan_values("advanced")["skfitter.differential_evolution"] is True


@pytest.mark.parametrize("key,value,expected", [
    ("skfitter.differential_evolution", "true", True), ("skfitter.differential_evolution", 0, False),
    ("storage.max_projects", "7", 7), ("storage.max_projects", 7.0, 7), ("platform.cpu_hours_per_month", "2.5", 2.5),
    ("platform.queue", "high", "high"),
])
def test_coerce_ok(key, value, expected):
    assert E.spec(key).coerce(value) == expected


@pytest.mark.parametrize("key,value", [
    ("skfitter.differential_evolution", "maybe"), ("storage.max_projects", 2.5), ("storage.max_projects", -1),
    ("storage.max_projects", True), ("platform.queue", "urgent"), ("storage.input_retention_days", 0),
])
def test_coerce_rejects(key, value):
    with pytest.raises(ValueError):
        E.spec(key).coerce(value)


def test_effective_limits_order_and_unknown_keys():
    lim = E.effective_limits({"storage.max_projects": 5, "gone.old_limit": 1}, {"storage.max_projects": 9})
    assert lim["storage.max_projects"] == 9
    assert "gone.old_limit" not in lim
    assert lim["storage.max_files"] == E.spec("storage.max_files").fallback
    with pytest.raises(ValueError):
        E.clean_values({"nope.x": 1})


def test_at_most_and_require():
    lim = E.effective_limits(E.builtin_plan_values("base"))
    E.at_most(lim, "skfitter.max_ls_starts", 8)
    with pytest.raises(E.LimitError) as ei:
        E.at_most(lim, "skfitter.max_ls_starts", 9)
    assert ei.value.key == "skfitter.max_ls_starts" and ei.value.allowed == 8 and ei.value.requested == 9
    with pytest.raises(E.LimitError):
        E.require(lim, "skfitter.differential_evolution")


def test_skfitter_fit_options():
    from prayoga_server.products.skfitter import check_fit_options
    base = E.effective_limits(E.builtin_plan_values("base"))
    adv = E.effective_limits(E.builtin_plan_values("advanced"))
    assert check_fit_options({"method": "ls", "n_starts": 8, "refine_max_nfev": 300}, base)["n_starts"] == 8
    with pytest.raises(E.LimitError) as ei:
        check_fit_options({"method": "de"}, base)
    assert ei.value.key == "skfitter.differential_evolution"
    with pytest.raises(E.LimitError) as ei:
        check_fit_options({"method": "ls", "refine_max_nfev": 301}, base)
    assert ei.value.key == "skfitter.max_ls_evaluations"
    assert check_fit_options({"method": "de", "maxiter": 100, "popsize": 15}, adv)["method"] == "de"
    with pytest.raises(E.LimitError):
        check_fit_options({"method": "de", "maxiter": 101}, adv)
    with pytest.raises(ValueError):
        check_fit_options({"method": "bfgs"}, adv)


def test_seed_plans_is_idempotent_and_keeps_admin_edits(env):
    from prayoga_server import db
    from prayoga_server.models import Plan
    db.create_all()
    with db.session_factory()() as s:
        E.seed_plans(s)
        base = s.query(Plan).filter_by(key="base").one()
        base.limits = {**{k: v for k, v in base.limits.items() if k != "storage.max_files"},
                       "storage.max_projects": 11}
        s.add(Plan(key="lab", name="Lab", limits={}))
        s.commit()
        E.seed_plans(s)
        E.seed_plans(s)
        base = s.query(Plan).filter_by(key="base").one()
        assert base.limits["storage.max_projects"] == 11                 # admin edit kept
        assert base.limits["storage.max_files"] == 50                    # missing key filled in
        assert s.query(Plan).filter_by(key="lab").one().limits == E.builtin_plan_values("base")
        assert s.query(Plan).count() == 3
