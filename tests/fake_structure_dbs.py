# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Stand-in structure databases for the browser test of the DFT module (web/e2e/dft-databases.cjs): a COD, an OPTIMADE
provider and a Materials Project on one local port, with a few entries each (CeO2, Si, MoS2 monolayer).

    python tests/fake_structure_dbs.py 8765
    PRAYOGA_COD_URL=http://127.0.0.1:8765/cod PRAYOGA_MP_API_URL=http://127.0.0.1:8765/mp \\
    PRAYOGA_OPTIMADE_PROVIDERS='{"Stand-in OPTIMADE": "http://127.0.0.1:8765/opt"}'   (the API's environment)

The Materials Project accepts the key ``e2e-good-key-0123456789``.
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

GOOD_KEY = "e2e-good-key-0123456789"


def structures():
    from pymatgen.core import Lattice, Structure
    ceo2 = Structure.from_spacegroup("Fm-3m", Lattice.cubic(5.411), ["Ce", "O"], [[0, 0, 0], [0.25, 0.25, 0.25]])
    si = Structure.from_spacegroup("Fd-3m", Lattice.cubic(5.431), ["Si"], [[0, 0, 0]]).get_primitive_structure()
    a = 3.16
    mos2 = Structure(Lattice.hexagonal(a, 20.0), ["Mo", "S", "S"],
                     [[1 / 3, 2 / 3, 0.5], [2 / 3, 1 / 3, 0.5 + 1.56 / 20], [2 / 3, 1 / 3, 0.5 - 1.56 / 20]])
    return {"CeO2": ceo2, "Si": si, "MoS2": mos2}


ST = structures()


def optimade_entry(st, eid):
    return {"id": eid, "type": "structures", "attributes": {
        "chemical_formula_reduced": "".join(sorted(f"{el.symbol}{int(n) if n != 1 else ''}"
                                                   for el, n in st.composition.reduced_composition.items())),
        "nsites": len(st), "nelements": len(st.composition), "lattice_vectors": st.lattice.matrix.tolist(),
        "cartesian_site_positions": st.cart_coords.tolist(), "species_at_sites": [s.specie.symbol for s in st],
        "species": [{"name": el.symbol, "chemical_symbols": [el.symbol], "concentration": [1.0]} for el in st.composition],
        "dimension_types": [1, 1, 0] if eid == "opt-mos2" else [1, 1, 1], "structure_features": []}}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/cod/result":
            rows = [{"file": 9009008, "formula": "- Ce O2 -", "sg": "F m -3 m", "sgNumber": 225, "a": "5.411", "b": "5.411",
                     "c": "5.411", "alpha": "90", "beta": "90", "gamma": "90", "year": "2004", "mineral": "Cerianite-(Ce)",
                     "authors": "Wyckoff, R. W. G.", "journal": "Crystal Structures"}]
            return self._send(200, rows if q.get("el1") == "Ce" or q.get("id") == "9009008" else [])
        if url.path == "/cod/9009008.cif":
            from pymatgen.io.cif import CifWriter
            return self._send(200, str(CifWriter(ST["CeO2"], symprec=0.01)), "chemical/x-cif")
        if url.path == "/opt/v1/structures":
            entries = [optimade_entry(ST["Si"], "opt-si"), optimade_entry(ST["MoS2"], "opt-mos2")]
            flt = q.get("filter", "")
            if flt.startswith("id="):
                entries = [e for e in entries if f'"{e["id"]}"' in flt]
            else:
                def wanted(e):
                    a = e["attributes"]
                    return f'"{a["chemical_formula_reduced"]}"' in flt or all(f'"{s}"' in flt for s in a["species_at_sites"])
                entries = [e for e in entries if wanted(e)]
            return self._send(200, {"data": entries, "meta": {"data_returned": len(entries), "more_data_available": False}})
        if url.path == "/mp/materials/summary/":
            if self.headers.get("X-API-KEY") != GOOD_KEY:
                return self._send(401, {"detail": "invalid key"})
            if "structure" in q.get("_fields", ""):
                return self._send(200, {"data": [{"material_id": q.get("material_ids"), "formula_pretty": "CeO2",
                                                  "structure": ST["CeO2"].get_primitive_structure().as_dict()}]})
            rows = [{"material_id": "mp-20194", "formula_pretty": "CeO2", "symmetry": {"symbol": "Fm-3m", "number": 225},
                     "nsites": 3, "energy_above_hull": 0.0, "band_gap": 1.9, "is_stable": True, "theoretical": False}]
            return self._send(200, {"data": rows, "meta": {"total_doc": 1}})
        return self._send(404, {"detail": "not found"})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
