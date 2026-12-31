# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Running phonons by finite displacements (P4 part 2, claude/dft-phonons-plan.md): the displaced supercells' SCFs
(pw.x with forces), in parts like ph.x's q-points (decision D2), and the last part's phonons - phonopy's force
constants (symfc), the dispersion along the recipe's path, the DOS, Gamma with epsilon_inf and the Born charges (the
LO-TO term: from a DFPT run at Gamma, given, or none) - into the same qe_phonons.json as a DFPT run.

    run_part(recipe, workdir, library, part={"start": 1, "last": 3, "final": False, "forces_zip": None}, ...)

``part`` None: every displacement and the end in this call; start n + 1 (with final): no displacements, the end only
(the server's parts count the cell as item n + 1). A part that is not the last returns qe_fd_forces.zip
(the forces so far: its own and the earlier parts' ``forces_zip``); the last part needs every displacement's forces,
then runs the cell itself (pw.x's SCF, bands and projections, as any run - with ph.x at Gamma when the LO-TO term comes
from DFPT) and adds the phonons. The supercells run in workdir/disp_NNN, the cell in workdir/cell.
"""
from __future__ import annotations

import copy
import json
import os
import time
import zipfile
from typing import Callable, Optional

from . import qe as Q
from . import qe_phonons as PH
from . import qe_phonopy as FD

FORCES_ZIP = "qe_fd_forces.zip"           # forces.json + each supercell's SCF output
FORCES_JSON = "forces.json"
FORCES_FORMAT = "prayoga-fd-forces"
PHONOPY_FILE = "qe_phonopy.yaml"          # phonopy's own file: the cell, supercell, displacements, forces, NAC, FC
THZ_CM1 = 33.35640951981521


class FDError(ValueError):
    pass


def _check(recipe, library, limits=None):
    """The recipe's issues; the refusal of finite-displacement runs at Check time (qe_phonopy.RUNS) aside."""
    issues = Q.check_recipe(recipe, pseudos=library, limits=limits)
    errs = [i for i in Q.errors(issues) if i.code != "phonons.fd_runs"]
    if errs:
        raise Q.RecipeError(errs)
    norm, _ = Q.normalize(recipe)
    if (norm.get("phonons") or {}).get("method") != "finite_displacement":
        raise FDError("run_part: a recipe with phonons.method finite_displacement")
    return norm, issues


def read_forces_zip(path: Optional[str]) -> dict:
    """{index: {index, atom, of, vector, forces (eV/Angstrom), energy_eV, seconds}} of a qe_fd_forces.zip (empty
    without one)."""
    if not path:
        return {}
    with zipfile.ZipFile(path) as z:
        data = json.loads(z.read(FORCES_JSON))
    if data.get("format") != FORCES_FORMAT:
        raise FDError(f"{os.path.basename(path)} is not a forces file of a finite-displacement run")
    return {int(d["index"]): d for d in data["displacements"]}


def _write_forces(zpath: str, norm, rows: list, done: dict, earlier_zip: Optional[str], outs: dict) -> None:
    data = {"format": FORCES_FORMAT, "version": 1, "recipe": norm["name"], "supercell": FD.supercell_matrix(norm),
            "displacement": norm["phonons"]["displacement"], "count": len(rows),
            "displacements": [done[i] for i in sorted(done)]}
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(FORCES_JSON, json.dumps(data, indent=1))
        if earlier_zip:                                     # the earlier parts' SCF outputs
            with zipfile.ZipFile(earlier_zip) as old:
                for n in old.namelist():
                    if n != FORCES_JSON and n not in outs:
                        z.writestr(n, old.read(n))
        for n, p in outs.items():
            z.write(p, n)


def run_part(recipe, workdir: str, library, *, part: Optional[dict] = None, nprocs: int = 1,
             launcher: Optional[list] = None, programs: Optional[dict] = None, timeout_s: Optional[float] = None,
             progress: Optional[Callable] = None, log: Optional[Callable] = None,
             cancelled: Optional[Callable] = None, limits: Optional[dict] = None, env: Optional[dict] = None,
             prefix: str = "pwscf", keep_density: bool = False, **run_kw):
    """Run a part of a finite-displacement phonon job (module doc). Returns prayoga_dft.qe_run.RunResult: a part's
    {FORCES_ZIP}, or the last part's run files with qe_phonons.json, qe_phonopy.yaml and qe_fd_forces.zip."""
    from . import qe_run as R
    log = log or (lambda s: None)
    user_progress = progress or (lambda f, m: None)
    t0 = time.monotonic()
    norm, issues = _check(recipe, library, limits)
    rows = FD.supercell_recipes(recipe, norm)
    n = len(rows)
    part = dict(part or {})
    start, last = int(part.get("start") or 1), int(part.get("last") or n)
    final = part.get("final", True)
    last = min(last, n)
    if not (1 <= start <= last <= n or (final and start == n + 1)):  # n + 1: the last part is the cell alone
        raise FDError(f"part {start}-{last}: the displacements are 1 to {n}")
    earlier = read_forces_zip(part.get("forces_zip"))
    workdir = os.path.abspath(workdir)
    os.makedirs(workdir, exist_ok=True)
    nac = FD.nac_plan(norm, library)
    units = (last - start + 1) + (1 if final else 0)
    done_units = [0]

    def sub_progress(frac, msg, what):
        user_progress(min(0.99, (done_units[0] + frac) / units), f"{what}: {msg}")

    def left():
        return None if not timeout_s else max(1.0, timeout_s - (time.monotonic() - t0))
    done = dict(earlier)
    outs = {}
    common = dict(nprocs=nprocs, launcher=launcher, programs=programs, log=log, cancelled=cancelled, limits=limits,
                  env=env, prefix=prefix, **run_kw)
    pools = 1
    if rows[start - 1:last]:                           # k-point pools for the supercells' SCFs (-nk)
        try:
            size = Q.estimate_size(rows[start - 1]["recipe"], library)
            cap = run_kw.get("memory_limit_mb") or R.container_memory_limit_mb()
            pools = FD.supercell_pools(size, nprocs, FD.pseudo_kind(norm, library), cap)
        except Exception:  # noqa: BLE001  (no estimate: one pool)
            pools = 1
        if pools > 1:
            log(f"[fd] the supercells' SCFs in {pools} k-point pools (pw.x -nk {pools}, {nprocs // pools} processes each)")
    for row in rows[start - 1:last]:
        i = row["index"]
        what = f"supercell {i} of {n}"
        log(f"[fd] {what}: atom {row['atom'] + 1} of the supercell moved by "
            f"{', '.join(f'{x:.4f}' for x in row['vector'])} Angstrom")
        sub = os.path.join(workdir, f"disp_{i:03d}")
        res = R.run_recipe(row["recipe"], sub, library, scf_only=True, timeout_s=left(), pools=pools,
                           progress=lambda f, m, w=what: sub_progress(f, m, w), **common)
        try:                                            # pw.x's own memory estimate (the Check's model checked)
            with open(os.path.join(sub, R.STEPS[0][3]), encoding="utf-8", errors="replace") as fh:
                pw_mem = R.qe_memory_report(fh.read()).get("estimate_total_mb")
        except OSError:
            pw_mem = None
        done[i] = {"index": i, "atom": row["atom"], "of": row["of"], "vector": row["vector"],
                   "forces": res.summary["forces_eV_A"], "energy_eV": res.summary.get("energy_eV"),
                   "seconds": res.summary.get("seconds"), "pw_memory_mb": pw_mem, "nprocs": res.summary.get("nprocs"),
                   "pools": pools}
        outs[f"disp_{i:03d}_scf.out"] = os.path.join(sub, R.STEPS[0][3])
        done_units[0] += 1
    zpath = os.path.join(workdir, FORCES_ZIP)
    _write_forces(zpath, norm, rows, done, part.get("forces_zip"), outs)
    this_part_s = round(sum((done[r["index"]].get("seconds") or 0) for r in rows[start - 1:last]), 1)
    summary_fd = {"method": "finite_displacement", "supercell": FD.supercell_matrix(norm), "displacements": n,
                  "supercell_atoms": len(rows[0]["recipe"]["structure"]["atoms"]) if rows else None,
                  "done": sorted(done), "part": {"start": start, "last": last} if part else None,
                  "seconds_per_supercell": [done[i]["seconds"] for i in sorted(done)],
                  "pw_memory_mb": max((done[i].get("pw_memory_mb") or 0 for i in done), default=0) or None,
                  "supercell_nprocs": next((done[i].get("nprocs") for i in sorted(done) if done[i].get("nprocs")), None)}
    if not final:
        summary = {"phonons": summary_fd, "seconds": round(time.monotonic() - t0, 1), "warnings": [],
                   "recipe": norm["name"], "nprocs": nprocs, "steps": {"supercells": {"seconds": this_part_s}}}
        with open(os.path.join(workdir, "qe_run.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=1)
        user_progress(1.0, f"done (supercells {start}-{last} of {n})")
        return R.RunResult(workdir=workdir, files={FORCES_ZIP: zpath}, summary=summary,
                           issues=[i.to_dict() for i in issues])
    missing = [i for i in range(1, n + 1) if i not in done]
    if missing:
        raise FDError(f"the forces of supercell(s) {', '.join(map(str, missing))} are missing: run those parts first")
    # the cell itself: its SCF, bands and projections; ph.x at Gamma for epsilon_inf and the Born charges (NAC auto)
    cell = copy.deepcopy(Q.load_recipe(recipe))
    if nac["mode"] == "dfpt":
        cell["phonons"] = {"method": "dfpt", "qmesh": [1, 1, 1], "dielectric": True, "dos": False,
                           "path": cell["phonons"].get("path", "bands")}
    else:
        cell.pop("phonons", None)
    log(f"[fd] the cell: SCF, bands{' and ph.x at Gamma (the LO-TO term)' if nac['mode'] == 'dfpt' else ''}")
    res = R.run_recipe(cell, os.path.join(workdir, "cell"), library, timeout_s=left(), keep_density=keep_density,
                       progress=lambda f, m: sub_progress(f, m, "the cell"), **common)
    eps = born = None
    if nac["mode"] == "dfpt":
        g = _read_json(res.files.get(PH.RESULT_FILE)).get("gamma") or {}
        eps, born = g.get("epsilon"), g.get("born_raw") or g.get("born")
        if not eps or not born:
            raise FDError("ph.x at Gamma gave no epsilon_inf / Born charges: the LO-TO term is missing")
        born = [b["Z"] for b in sorted(born, key=lambda b: b["atom"])]
    elif nac["mode"] == "given":
        eps, born = norm["phonons"]["nac"]["epsilon"], norm["phonons"]["nac"]["born"]
    user_progress(0.99, "phonopy: force constants, dispersion and DOS")
    result, ph = phonons_from_forces(norm, [done[i] for i in sorted(done)], eps, born, nac["mode"])
    files = {k: v for k, v in res.files.items() if k != PH.RESULT_FILE and k != PH.DYN_ZIP and not k.startswith("matdyn")}
    out = os.path.join(res.workdir, PH.RESULT_FILE)          # in the cell's folder: its run zip has this one
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, separators=(",", ":"))
    files[PH.RESULT_FILE] = out
    yml = os.path.join(workdir, PHONOPY_FILE)
    ph.save(filename=yml, settings={"force_constants": True})
    files[PHONOPY_FILE] = yml
    files[FORCES_ZIP] = zpath
    summary = dict(res.summary)
    summary["phonons"] = dict(PH.summarize(result), **summary_fd, nac=nac["mode"])
    if this_part_s:                                     # the displaced supercells' SCFs run in this part (pw.x)
        summary["steps"] = {"supercells": {"seconds": this_part_s}, **(summary.get("steps") or {})}
    if result["imaginary"]:
        summary.setdefault("warnings", []).append(
            f"phonons: imaginary modes away from Gamma (down to {result['imaginary']['min_cm1']} cm-1): the structure may "
            "not be at its minimum, the supercell may be too small, or the crystal may be unstable")
    summary["seconds"] = round(time.monotonic() - t0, 1)
    with open(os.path.join(res.workdir, "qe_run.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1)
    user_progress(1.0, "done")
    return R.RunResult(workdir=res.workdir, files=files, summary=summary, issues=[i.to_dict() for i in issues])


def _read_json(path) -> dict:
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def path_nodes(norm) -> list:
    """[(label, q)] of the path's nodes in the cell's reciprocal coordinates (tpiba_b converted)."""
    import numpy as np
    pts, crystal = PH.path_points(norm)
    nodes = [np.asarray(p[:3], float) for p in pts]
    if not crystal:
        cell = np.asarray(Q.cell_vectors(norm["structure"]["lattice"]))
        alat = Q.alat_angstrom(norm["structure"]["lattice"]) or float(np.linalg.norm(cell[0]))
        nodes = [cell @ v / alat for v in nodes]
    return [(str(p[4] if len(p) > 4 else ""), v.tolist()) for p, v in zip(pts, nodes)]


def path_qpoints(norm) -> tuple:
    """(q-points in the cell's reciprocal coordinates along the path - matdyn.x's band form: n points from each node
    towards the next, then the last node -, the path's nodes as path_points gives them)."""
    import numpy as np
    pts, _crystal = PH.path_points(norm)
    nodes = [np.asarray(q, float) for _lab, q in path_nodes(norm)]   # tpiba_b: converted to the cell's units
    qs = []
    for k in range(len(nodes) - 1):
        cnt = max(1, int(pts[k][3]))
        for j in range(cnt):
            qs.append(nodes[k] + (nodes[k + 1] - nodes[k]) * j / cnt)
    qs.append(nodes[-1])
    return [q.tolist() for q in qs], pts


def phonons_from_forces(norm, displaced: list, epsilon, born, nac_mode: str) -> tuple:
    """(qe_phonons.json's content, the Phonopy object) from every displaced supercell's forces: the force constants
    (symfc; phonopy's own fit if symfc is missing), the LO-TO term from ``epsilon`` / ``born`` (one 3 x 3 per atom of
    the cell), the dispersion along the path (Gamma approached along the path, as matdyn.x does), the DOS on the
    recipe's mesh, Gamma."""
    import numpy as np
    ph = FD.phonopy_object(norm)
    masses = {s["label"]: s.get("mass") for s in norm.get("species") or []}
    if any(masses.values()):
        cur = list(ph.unitcell.masses)
        ph.masses = [masses.get(a["species"]) or cur[i] for i, a in enumerate(norm["structure"]["atoms"])]
    first = ph.dataset["first_atoms"]
    if len(first) != len(displaced):
        raise FDError(f"{len(displaced)} sets of forces for {len(first)} displacements")
    for d, row in zip(first, displaced):
        if int(d["number"]) != int(row["atom"]):
            raise FDError("the forces are not in phonopy's order of the displacements (another phonopy version?)")
    ph.forces = np.asarray([row["forces"] for row in displaced], float)
    try:
        ph.produce_force_constants(fc_calculator="symfc")
        fc_how = "symfc"
    except Exception:  # noqa: BLE001  (symfc missing: phonopy's own fit with the sum rules)
        ph.produce_force_constants()
        ph.symmetrize_force_constants()
        fc_how = "phonopy"
    if epsilon and born:
        from phonopy.physical_units import get_calculator_physical_units
        ph.nac_params = {"born": np.asarray(born, float), "dielectric": np.asarray(epsilon, float),
                         "factor": get_calculator_physical_units("vasp").nac_factor}   # eV and Angstrom, as here
    qs, pts = path_qpoints(norm)
    rec = np.asarray(Q.reciprocal_vectors(np.asarray(ph.unitcell.cell)))
    freqs = []
    for k, q in enumerate(qs):
        q = np.asarray(q)
        direction = None
        if ph.nac_params is not None and np.allclose(q - np.round(q), 0, atol=1e-9):    # Gamma: along the path
            other = qs[k + 1] if k + 1 < len(qs) and not np.allclose(qs[k + 1], q) else (qs[k - 1] if k else None)
            if other is not None:
                direction = np.asarray(other) - q
        ph.run_qpoints([q.tolist()], nac_q_direction=direction)
        freqs.append([float(f) * THZ_CM1 for f in ph.qpoints.frequencies[0]])
    x, gp = 0.0, []
    for k, q in enumerate(qs):
        if k:
            x += float(np.linalg.norm((np.asarray(q) - np.asarray(qs[k - 1])) @ rec))
        gp.append(f" {x:.8f} " + " ".join(f"{f:.4f}" for f in freqs[k]))
    disp = PH.read_dispersion("\n".join(gp) + "\n", pts)
    dos = None
    if (norm["phonons"].get("dos")):
        mesh = PH.dos_mesh(norm)
        pitch = float(norm["phonons"]["dos"]["deltaE"]) / THZ_CM1
        ph.run_mesh(mesh, with_eigenvectors=True, is_mesh_symmetry=False)
        ph.run_total_dos(freq_pitch=pitch)
        tot = ph.total_dos
        dos = {"frequencies_cm1": [float(f) * THZ_CM1 for f in tot.frequency_points],
               "total": [float(v) / THZ_CM1 for v in tot.dos], "atoms": []}
        try:
            ph.run_projected_dos(freq_pitch=pitch)
            pd = ph.projected_dos.projected_dos
            if len(pd[0]) == len(dos["total"]):
                dos["atoms"] = [[float(v) / THZ_CM1 for v in row] for row in pd]
        except Exception:  # noqa: BLE001  (the total DOS is enough)
            pass
    ph.run_qpoints([[0.0, 0.0, 0.0]])
    raw = sorted(round(float(f) * THZ_CM1, 4) + 0.0 for f in ph.qpoints.frequencies[0])
    gamma = {"frequencies_cm1": raw, "epsilon": [list(map(float, r)) for r in epsilon] if epsilon else None,
             "born": [{"atom": i + 1, "Z": [list(map(float, r)) for r in z]} for i, z in enumerate(born)]
             if born else None}
    gamma = PH.gamma_after_asr(gamma, disp)
    m = FD.supercell_matrix(norm)
    result = {"format": PH.FORMAT_RESULT, "version": 1, "method": "finite_displacement", "supercell": m,
              "supercell_atoms": len(ph.supercell), "displacement": norm["phonons"]["displacement"],
              "displacements": len(displaced), "force_constants": fc_how, "nac": nac_mode,
              "qmesh": None, "q_irreducible": None, "asr": "symmetrised", "dielectric": bool(epsilon and born),
              "dispersion": disp, "dos": dos, "gamma": gamma}
    result["imaginary"] = PH.imaginary_modes(disp)
    return result, ph
