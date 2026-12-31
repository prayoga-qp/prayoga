# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri across its releases: the few calls prayoga-wb makes, whichever version is installed.

(Copied from PRAYOGA's engines/wb_compat.py - written for SKFitter / PRAYOGA by IIT Bombay, its only author - and
published here under GPL-2.0-or-later. PRAYOGA's copy was removed with its in-process engine: step 6 of
wannierberri-separate-process-plan.md, 28 Nov 2026.)

SKFitter uses WannierBerri for three things, all on a model exported to ``<seed>_tb.dat`` (+ ``_centres.xyz``):
the Wannier bands along the DFT k-path (band comparison), the Berry curvature along a path or on a plane, and the
anomalous Hall conductivity on a k-grid. The calls changed between releases:

    ============  ==============================  ===================================  =====================================
    release       system from _tb.dat             path through nodes                   parallelism in run()
    ============  ==============================  ===================================  =====================================
    1.5 - 1.6     System_tb(tb_file=...)          Path(system, nodes=..., length=...)  parallel=Serial() (or a Parallel)
    1.7           System_tb(tb_file=...)          Path.from_nodes(system, nodes=...)   parallel=False (a bool; ray optional)
                  (reports __version__ "1.8.0")
    26.x          System_R.from_tb_dat(...)       Path.from_nodes(system, nodes=...)   parallel=False
    ============  ==============================  ===================================  =====================================

Tabulating along a path: 1.5-1.6 run the tabulate calculator itself (``Energy()``, ``BerryCurvature(ibands=...)``);
from 1.7 on it must be wrapped in ``calculators.tabulate.TabulatorAll({...}, mode="path", ibands=...)`` (run() on a
Path otherwise fails with NotImplementedError), and the numbers come back as
``results["tabulate"].results[name].data``. The AHC (``calculators.static.AHC`` on ``Grid(system, NK=...)``) is
the same in all of them. Which form to use is decided from what the installed WannierBerri provides (not from its
version number, which 1.7.0 reports as "1.8.0").
"""
from __future__ import annotations

import os
import threading

import numpy as np

_IMPORT_LOCK = threading.Lock()


def _wb():
    """WannierBerri, imported once. 26.x opens wannierberri.log and wannierberri.out in the current folder when it is
    imported: the import runs in a private temporary folder, its logging then goes to standard error (warnings and
    errors: the driver's log) with no files, and the folder is removed - nothing lands where the process runs."""
    import sys
    if "wannierberri" not in sys.modules:
        import os
        import shutil
        import tempfile
        with _IMPORT_LOCK:
            if "wannierberri" not in sys.modules:
                here, tmp = os.getcwd(), tempfile.mkdtemp(prefix="prayoga-wb-import-")
                os.chdir(tmp)
                try:
                    import wannierberri  # noqa: F401
                finally:
                    os.chdir(here)
                    _quiet_logging()
                    shutil.rmtree(tmp, ignore_errors=True)
    from . import einsum                             # 26.x's rotations back on numpy's path (prayoga_wb.einsum),
    if einsum.state()["mode"] == "not applied":      # once, also when WannierBerri was imported before
        einsum.apply()
    import wannierberri as wb
    return wb


def _quiet_logging():
    import logging
    import sys
    for h in list(logging.getLogger("wannierberri").handlers):     # close the log files the import opened
        logging.getLogger("wannierberri").removeHandler(h)
        try:
            h.close()
        except Exception:  # noqa: BLE001
            pass
    try:
        from wannierberri.logging import configure_logging     # 26.x
    except Exception:  # noqa: BLE001  (1.x: no log files)
        return
    configure_logging(logfile=sys.stderr, loglevel=logging.WARNING, outfile=None, console_level=None)


def version() -> str:
    """The installed version as reported by the package ("?" if it does not say; None if not installed)."""
    try:
        wb = _wb()
    except Exception:  # noqa: BLE001
        return None
    v = getattr(wb, "__version__", None)
    if v in (None, "", "0+unknown"):
        try:
            from importlib.metadata import version as dist_version
            v = dist_version("wannierberri")
        except Exception:  # noqa: BLE001
            v = v or "?"
    return str(v)


def flavour(wb=None) -> str:
    """Which form of the interface the installed WannierBerri has: "1.5" (System_tb + Path(nodes) + Parallel),
    "1.7" (System_tb + Path.from_nodes, run(parallel=bool)) or "26" (System_R.from_tb_dat + Path.from_nodes)."""
    wb = wb or _wb()
    if hasattr(wb, "Parallel") and hasattr(wb, "System_tb"):
        return "1.5"
    if hasattr(wb, "System_tb"):
        return "1.7"
    return "26"


def status() -> dict:
    """{ok, version, flavour, message}: whether SKFitter can use the installed WannierBerri."""
    try:
        wb = _wb()
    except Exception as exc:  # noqa: BLE001
        if "prayoga-wb does not load" in str(exc):           # WannierBerri 1.x: it imports irrep whenever imported
            try:
                from importlib.metadata import version as dist_version
                v = dist_version("wannierberri")
            except Exception:  # noqa: BLE001
                v = "?"
            return {"ok": False, "version": v, "flavour": None,
                    "message": f"WannierBerri {v} imports irrep (GPL-3.0) whenever it is imported, which prayoga-wb "
                               "does not load: it needs WannierBerri 26.x (pip install ./wbdriver installs it)."}
        return {"ok": False, "version": None, "flavour": None,
                "message": f"WannierBerri is not installed ({exc})."}
    v = version()
    missing = [name for name, ok in (
        ("a system from _tb.dat", hasattr(wb, "System_tb") or _system_r(wb) is not None),
        ("Path", hasattr(wb, "Path")), ("Grid", hasattr(wb, "Grid")), ("run", hasattr(wb, "run")),
        ("calculators.tabulate.Energy", _has(wb, "calculators.tabulate.Energy")),
        ("calculators.tabulate.BerryCurvature", _has(wb, "calculators.tabulate.BerryCurvature")),
        ("calculators.static.AHC", _has(wb, "calculators.static.AHC"))) if not ok]
    if missing:
        return {"ok": False, "version": v, "flavour": None,
                "message": f"WannierBerri {v} does not provide what SKFitter needs ({', '.join(missing)})."}
    from . import einsum
    return {"ok": True, "version": v, "flavour": flavour(wb), "message": "", "einsum": einsum.state(),
            "threads": threads()}


def threads() -> int:
    """The BLAS / OpenMP threads this driver runs with (PRAYOGA starts it with PRAYOGA_WB_THREADS, default 1)."""
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        try:
            return int(os.environ[k])
        except (KeyError, ValueError):
            continue
    return 0                                                   # not set: the libraries' default (all cores)


def _has(obj, dotted: str) -> bool:
    for part in dotted.split("."):
        try:
            obj = getattr(obj, part)
        except Exception:  # noqa: BLE001
            return False
    return True


def _system_r(wb):
    try:
        from wannierberri.system import System_R
    except Exception:  # noqa: BLE001
        return None
    return System_R if hasattr(System_R, "from_tb_dat") else None


def read_centres(xyz_file: str):
    """Wannier centres (Cartesian, Angstrom) from a ``_centres.xyz`` file, or None if it is missing / empty."""
    import os
    if not xyz_file or not os.path.isfile(xyz_file):
        return None
    centres = []
    with open(xyz_file, "r") as f:
        for line in f.readlines()[2:]:
            parts = line.split()
            if len(parts) >= 4:
                try:
                    centres.append([float(p) for p in parts[1:4]])
                except ValueError:
                    continue
    return np.array(centres) if centres else None


def system_tb(tb_file: str, centres=None, berry: bool = False):
    """The model in ``tb_file`` (a Wannier90 ``_tb.dat``) as a WannierBerri system; ``berry=True`` keeps the
    position matrix elements needed for the Berry curvature and the AHC."""
    wb = _wb()
    kw = {"tb_file": tb_file, "wannier_centers_cart": centres}
    if berry:
        kw["berry"] = True
    if hasattr(wb, "System_tb"):
        return wb.System_tb(**kw)
    System_R = _system_r(wb)
    if System_R is None:
        raise RuntimeError(f"WannierBerri {version()} cannot read a _tb.dat file (no System_tb / System_R.from_tb_dat).")
    return System_R.from_tb_dat(**kw)


def system_w90(directory: str, seed: str, files, berry: bool = True, spin: bool = False, shc_qiao: bool = False,
               shc_ryoo: bool = False, formatted=()):
    """A Wannier90 run's files (``directory/seed.chk``, .eig, .mmn, .spn, .sHu, .sIu) as a WannierBerri system with the
    full position matrices (berry), the spin (spin) and the spin-current matrices of Qiao (shc_qiao: SR, SHR from the
    .mmn and .spn) and Ryoo (shc_ryoo: SA, SHA from the .sHu / .sIu). 1.8 builds it from a Wannier90data object; older
    releases take the seedname; 26.x builds it with get_system_w90(wandata)."""
    import os
    wb = _wb()
    seedname = os.path.join(directory, seed)
    kw = {"berry": bool(berry), "spin": bool(spin), "SHCqiao": bool(shc_qiao), "SHCryoo": bool(shc_ryoo)}
    try:
        import pyfftw  # noqa: F401
        kw["fftlib"] = "fftw"
    except Exception:  # noqa: BLE001
        kw["fftlib"] = "numpy"
    try:
        from wannierberri.w90files import Wannier90data
    except Exception:  # noqa: BLE001  (1.5-1.7: System_w90(seedname))
        Wannier90data = None
    if Wannier90data is not None and hasattr(Wannier90data, "from_w90_files"):
        kw_files = {}
        import inspect
        if "readnnkp" in inspect.signature(Wannier90data.from_w90_files).parameters:
            # 26.x reads the b-vectors from <seed>.nnkp by default and fails without it; without the file they come
            # from the .chk (the same system: R matrices equal to 1e-15 on bcc Fe). PRAYOGA's bundles carry the .nnkp;
            # a folder or bundle made elsewhere may not. 1.8 never reads it.
            kw_files["readnnkp"] = os.path.exists(seedname + ".nnkp")
        data = Wannier90data.from_w90_files(seedname=seedname, files=[f.lower() for f in files],
                                            formatted=[f.lower() for f in formatted], **kw_files)
        try:                                         # 26.x: get_system_w90(wandata, ...) (System_w90 is a
            from wannierberri.system.system_w90 import get_system_w90   # deprecated wrapper of it)
        except ImportError:                          # 1.8: the class System_w90(w90data=...)
            return wb.system.System_w90(w90data=data, **kw)
        # 26.x symmetrises by default when the data carry a symmetrizer (ours never do); PRAYOGA symmetrises only on request
        return get_system_w90(data, symmetrize=False, **kw)
    return wb.System_w90(seedname=seedname, **kw)


def system_from_npz(path: str, matrices=None):
    """A system saved with ``save_npz`` (a folder of .npz files); ``matrices`` (e.g. ["Ham", "AA"]): only these R
    matrices are read (None: all)."""
    from wannierberri.system import System_R
    if matrices is None:
        return System_R.from_npz(path)
    return System_R.from_npz(path, matrices=list(matrices))


def path(system, nodes, labels, length: float):
    """A k-path through ``nodes`` (reduced coordinates) with ``labels``; points spaced by 2*pi/length (1/Angstrom)."""
    wb = _wb()
    if hasattr(wb.Path, "from_nodes"):
        return wb.Path.from_nodes(system, nodes=nodes, labels=labels, length=length)
    return wb.Path(system, nodes=nodes, labels=labels, length=length)


def path_k_list(system, k_list):
    """A "path" through exactly these k-points (reduced coordinates; any list, e.g. a plane): the same constructor
    keyword in every release."""
    return _wb().Path(system, k_list=[[float(x) for x in k] for k in k_list])


def grid(system, nk):
    """A uniform k-grid of nk = [n1, n2, n3] points (for the AHC)."""
    return _wb().Grid(system, NK=list(nk))


def allow_path(*calculator_classes):
    """Let the tabulate calculators run on a Path (older releases needed this flag; harmless where it is unused)."""
    for cls in calculator_classes:
        try:
            cls.allow_path = True
        except Exception:  # noqa: BLE001
            pass


def run(system, grid, calculators: dict, fout_name: str = "result", adpt_num_iter: int = 0,
        symmetrize: bool = False):
    """``wannierberri.run`` on one process, in the form the installed release expects; ``adpt_num_iter``: adaptive
    refinement iterations, ``symmetrize``: symmetrise the results with the system's point group (set by a
    symmetrisation; trivial otherwise)."""
    wb = _wb()
    if flavour(wb) == "1.5":
        # Serial: in this process, no ray. (A ray Parallel(num_cpus=1) per call fails with KeyError 'CPU' when the
        # previous call still holds the one CPU - e.g. Berry curvature and then bands in one job.)
        parallel = wb.Serial() if hasattr(wb, "Serial") else wb.Parallel(num_cpus=1, ray_init={"ignore_reinit_error": True})
    else:
        parallel = False                                     # 1.7 / 26.x: a bool; False = serial, no ray needed
    kw = {}                                                  # only when asked: the defaults of every release
    if adpt_num_iter:
        kw["adpt_num_iter"] = int(adpt_num_iter)
    if symmetrize:
        kw["symmetrize"] = True
    return wb.run(system, grid=grid, calculators=calculators, parallel=parallel, fout_name=fout_name, **kw)


def tabulate_path(system, path, name: str, ibands=None, fout_name: str = "path", kwargs_formula=None,
                  degen_thresh=None) -> np.ndarray:
    """One tabulated quantity along ``path``: name "Energy" -> (n_k, n_bands), "BerryCurvature" -> (n_k, n_bands, 3),
    "SpinBerry" -> (n_k, n_bands, 3, 3, 3) [current, field, spin]; ``ibands`` restricts the bands (None: all bands of
    the model); ``kwargs_formula`` goes to the formula (e.g. {"spin_current_type": "qiao"}); ``degen_thresh``: states
    closer than this (eV) count as degenerate (None: WannierBerri's default, 1e-4)."""
    wb = _wb()
    cls = getattr(wb.calculators.tabulate, name)
    allow_path(cls)
    if flavour(wb) == "1.5":
        _patch_kbandresult()
        kw = _tab_kw(kwargs_formula, degen_thresh)
        calc = cls(**kw) if ibands is None else cls(ibands=list(ibands), **kw)
        return result_array(run(system, path, {name: calc}, fout_name=fout_name), name)
    kw = _tab_kw(kwargs_formula, degen_thresh)
    tab = wb.calculators.tabulate.TabulatorAll(tabulators={name: cls(**kw)}, mode="path",
                                               ibands=None if ibands is None else list(ibands))
    result = run(system, path, {"tabulate": tab}, fout_name=fout_name)
    return np.asarray(result.results["tabulate"].results[name].data)


def _tab_kw(kwargs_formula, degen_thresh) -> dict:
    kw = {}
    if kwargs_formula is not None:
        kw["kwargs_formula"] = dict(kwargs_formula)
    if degen_thresh is not None:
        kw["degen_thresh"] = float(degen_thresh)
    return kw


def _patch_kbandresult():
    """1.5-1.6: run() on a Path calls KBandResult.savedata, which these releases do not define; the numbers are
    taken from the result object instead, so a no-op is enough (skfitter.py used to do this when imported)."""
    try:
        import wannierberri.result as wb_result
    except Exception:  # noqa: BLE001
        return
    if hasattr(wb_result, "KBandResult") and not hasattr(wb_result.KBandResult, "savedata"):
        wb_result.KBandResult.savedata = lambda self, *args, **kwargs: None


def result_array(result, key: str) -> np.ndarray:
    """The numbers of one calculator's result (``.data`` / ``.val`` depending on the release)."""
    res = result.results[key]
    for attr in ("data", "val"):
        if hasattr(res, attr):
            return np.asarray(getattr(res, attr))
    return np.asarray(res)
