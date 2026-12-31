# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""WannierBerri memory per FFT batch: the peak memory of one batch of FFT = 13x13x5 k-points for AHC and for SHC (Qiao
spin current), each in its own process, on the first cached w90 system of this worker. "arrays" is the batch's memory
over one complex num_wann x num_wann array per k-point: prayoga_wb/engine.py BATCH_ARRAYS comes from it (EuMn2Bi2,
num_wann 128: AHC 22.4, SHC 78.3). Read-only; minutes, and AHC ~8 GB, SHC ~21 GB for that system - run it where the
memory is (the QE worker when idle):

    docker compose -f deploy/docker-compose.local.yml --profile qe cp wbdriver/tools/memory_probe.py worker-qe:/tmp/memory_probe.py
    docker compose -f deploy/docker-compose.local.yml --profile qe exec -T worker-qe python -u /tmp/memory_probe.py [AHC] [SHC]

FFT must be at least the system's NKFFT_recommended (printed by WannierBerri). Part of prayoga-wb (it imports
WannierBerri; was tools/wannierberri_bench/memory_probe.py before step 6 of wannierberri-separate-process-plan.md).
"""
import glob, multiprocessing as mp, os, resource, sys, tempfile, time
import numpy as np
root = os.environ.get("PRAYOGA_WORK_DIR", "/data/work")
CACHE = sorted(d for d in glob.glob(os.path.join(root, "wb_cache", "*")) if os.path.exists(os.path.join(d, "done")))[0]
FFT = [13, 13, 5]


def rss_gb():
    with open("/proc/self/status") as fh:
        for line in fh:
            if line.startswith("VmRSS"):
                return int(line.split()[1]) / 1e6
    return 0.0


def one(name, q):
    import prayoga_wb.compat as W
    import wannierberri as wb
    s = W.system_from_npz(CACHE)
    base = rss_gb()
    grid = wb.Grid(s, NKFFT=FFT, NKdiv=[1, 1, 1])
    kw = {"Efermi": np.linspace(-1.5, 1.5, 301), "degen_thresh": 0.01}
    if name == "SHC":
        kw["kwargs_formula"] = {"spin_current_type": "qiao"}
    calc = getattr(wb.calculators.static, name)(**kw)
    t = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        W.run(s, grid, {name: calc}, fout_name=os.path.join(tmp, "r"))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    q.put((name, base, peak, time.time() - t))


if __name__ == "__main__" or True:
    import prayoga_wb.compat as W
    s = W.system_from_npz(CACHE)
    nw = s.num_wann
    del s
    unit = int(np.prod(FFT)) * nw * nw * 16 / 1e9
    print(f"system {os.path.basename(CACHE)}, num_wann {nw}, batch {FFT}: one complex (nw x nw) array = {unit:.3f} GB")
    ctx = mp.get_context("fork")
    for name in (sys.argv[1:] or ["AHC", "SHC"]):
        q = ctx.Queue()
        p = ctx.Process(target=one, args=(name, q))
        p.start()
        p.join()
        if p.exitcode != 0:
            print(f"{name}: the process ended with code {p.exitcode}")
            continue
        n, base, peak, dt = q.get()
        print(f"{n}: system loaded {base:.2f} GB, peak {peak:.2f} GB, batch part {peak - base:.2f} GB"
              f" = {(peak - base) / unit:.1f} arrays; {dt:.0f} s")
