# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""prayoga_wb.compat: the WannierBerri calls in the form each release expects (1.5-1.6, 1.7 - reports "1.8.0" - and 26.x).

The interface is chosen from what the installed package provides. Here fake ``wannierberri`` modules of each form
check that the right constructor / keyword is used; the driver's real runs are PRAYOGA's tests/test_wb_regression.py.
(Was PRAYOGA's tests/test_properties_wb_compat.py, for its copy engines/wb_compat.py, removed in step 6 of
wannierberri-separate-process-plan.md.)
"""
import sys
import types
import unittest

import prayoga_wb.compat as wbc


def fake_wb(flavour):
    calls = []
    wb = types.ModuleType("wannierberri")
    wb.__version__ = {"1.5": "1.5.0", "1.7": "1.8.0", "26": "0+unknown"}[flavour]

    class Path:
        def __init__(self, system=None, **kw):
            calls.append(("Path", kw))
    if flavour != "1.5":
        Path.from_nodes = classmethod(lambda cls, system=None, **kw: calls.append(("Path.from_nodes", kw)) or "path")
    wb.Path = Path
    wb.Grid = lambda system, NK: calls.append(("Grid", NK)) or "grid"
    data = types.SimpleNamespace(data=[[1.0, 2.0]])
    wb.run = lambda system, grid, calculators, parallel, fout_name: calls.append(("run", parallel, sorted(calculators))) or \
        types.SimpleNamespace(results={"Energy": data, "tabulate": types.SimpleNamespace(results={"Energy": data})})
    class Tab:
        def __init__(self, ibands=None):
            self.ibands = ibands

    class TabulatorAll:
        def __init__(self, tabulators, mode, ibands):
            calls.append(("TabulatorAll", sorted(tabulators), mode, ibands))
    calc = types.SimpleNamespace(Energy=type("Energy", (Tab,), {}), BerryCurvature=type("BC", (Tab,), {}),
                                 TabulatorAll=TabulatorAll)
    wb.calculators = types.SimpleNamespace(tabulate=calc, static=types.SimpleNamespace(AHC=object))
    system_mod = types.ModuleType("wannierberri.system")
    if flavour in ("1.5", "1.7"):
        wb.System_tb = lambda **kw: calls.append(("System_tb", kw)) or "system"
    else:
        system_mod.System_R = type("System_R", (), {"from_tb_dat": classmethod(
            lambda cls, **kw: calls.append(("System_R.from_tb_dat", kw)) or "system")})
    if flavour == "1.5":
        wb.Parallel = lambda **kw: ("Parallel", kw)
        wb.Serial = lambda: ("Serial",)
    return wb, system_mod, calls


class Releases(unittest.TestCase):
    def use(self, flavour):
        wb, system_mod, calls = fake_wb(flavour)
        saved = {k: sys.modules.get(k) for k in ("wannierberri", "wannierberri.system")}
        sys.modules["wannierberri"], sys.modules["wannierberri.system"] = wb, system_mod
        self.addCleanup(lambda: [sys.modules.pop(k, None) if v is None else sys.modules.__setitem__(k, v)
                                 for k, v in saved.items()])
        return calls

    def test_each_release_gets_its_own_calls(self):
        expect = {"1.5": ("System_tb", "Path", "Serial"), "1.7": ("System_tb", "Path.from_nodes", False),
                  "26": ("System_R.from_tb_dat", "Path.from_nodes", False)}
        for flavour, (system_call, path_call, parallel) in expect.items():
            with self.subTest(flavour=flavour):
                calls = self.use(flavour)
                st = wbc.status()
                self.assertTrue(st["ok"], st)
                self.assertEqual(st["flavour"], flavour)
                s = wbc.system_tb("x_tb.dat", None, berry=True)
                p = wbc.path(s, [[0, 0, 0], [0.5, 0, 0]], ["G", "X"], 10.0)
                r = wbc.run(s, p, {"Energy": object()})
                self.assertEqual(calls[0][0], system_call)
                self.assertTrue(calls[0][1]["berry"])
                self.assertEqual(calls[1][0], path_call)
                self.assertEqual(calls[1][1]["nodes"], [[0, 0, 0], [0.5, 0, 0]])
                run_parallel = calls[2][1]
                self.assertEqual(run_parallel[0] if isinstance(run_parallel, tuple) else run_parallel, parallel)
                self.assertEqual(calls[2][2], ["Energy"])
                self.assertEqual(wbc.result_array(r, "Energy").tolist(), [[1.0, 2.0]])

    def test_path_tabulation(self):
        """1.5-1.6: the tabulate calculator itself; 1.7 and 26.x: wrapped in TabulatorAll(mode="path")."""
        for flavour in ("1.5", "1.7", "26"):
            with self.subTest(flavour=flavour):
                calls = self.use(flavour)
                out = wbc.tabulate_path("system", "path", "Energy", ibands=[0, 1])
                self.assertEqual(out.tolist(), [[1.0, 2.0]])
                run = [c for c in calls if c[0] == "run"][0]
                if flavour == "1.5":
                    self.assertEqual(run[2], ["Energy"])
                    self.assertFalse([c for c in calls if c[0] == "TabulatorAll"])
                else:
                    self.assertEqual(run[2], ["tabulate"])
                    self.assertIn(("TabulatorAll", ["Energy"], "path", [0, 1]), calls)

    def test_path_through_given_points(self):
        """Properties' WannierBerri engine: Path(system, k_list=...) in every release (no interpolation)."""
        for flavour in ("1.5", "1.7", "26"):
            with self.subTest(flavour=flavour):
                calls = self.use(flavour)
                wbc.path_k_list("system", [(0, 0, 0), (0.25, 0.5, 0)])
                self.assertEqual(calls[-1], ("Path", {"k_list": [[0.0, 0.0, 0.0], [0.25, 0.5, 0.0]]}))

    def test_1_7_reports_1_8_0_and_still_works(self):
        self.use("1.7")
        st = wbc.status()
        self.assertEqual((st["ok"], st["version"], st["flavour"]), (True, "1.8.0", "1.7"))

    def test_something_missing_switches_the_routes_off(self):
        self.use("26")
        del sys.modules["wannierberri"].calculators.static.AHC
        st = wbc.status()
        self.assertFalse(st["ok"])
        self.assertIn("calculators.static.AHC", st["message"])


if __name__ == "__main__":
    unittest.main()
