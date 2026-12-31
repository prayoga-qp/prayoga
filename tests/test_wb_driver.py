# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The separate WannierBerri program prayoga-wb (wbdriver/) and PRAYOGA's client (engines/wbclient.py): start and
handshake, reuse, progress, cancel (the driver stops the request; one that does not stop is killed with its process
group), a crash fails one request and the next one starts a new driver, library prints never reach the protocol, a
driver of another protocol version is refused, idle exit, the test operations exist only when asked for. Runs on
Windows too (process groups via CREATE_NEW_PROCESS_GROUP and taskkill /T)."""
import os
import sys
import time

import pytest

import _paths  # noqa: F401  (puts the repository's packages on sys.path)
from prayoga_properties.engines import wbclient as W

TEST_ENV = {"PRAYOGA_WB_TEST_OPS": "1"}


@pytest.fixture
def drv(tmp_path):
    d = W.Driver(log_path=str(tmp_path / "wb.log"), env=TEST_ENV, grace_s=2.0)
    yield d
    d.kill()


def test_start_status_and_reuse(drv):
    st = drv.request("status")
    assert st["protocol"] == W.PROTOCOL and st["version"] and st["pid"] != os.getpid()
    assert st["symmetrisation"] is False and "irrep" in st["symmetrisation_reason"]
    assert set(st["wannierberri"]) == {"ok", "version", "message"}
    pid = drv.proc.pid
    assert drv.request("echo", value=[1, "two"]) == {"echo": [1, "two"]}
    assert drv.proc.pid == pid                                      # the same driver, reused


def test_progress_lines(drv):
    seen = []
    out = drv.request("sleep", seconds=0.3, steps=3, progress=lambda f, t: seen.append((round(f, 3), t)))
    assert out == {"slept": 0.3} and seen == [(0.333, "step 1 of 3"), (0.667, "step 2 of 3"), (1.0, "step 3 of 3")]


class Stop(Exception):
    pass


def _stop_after(seconds):
    t0 = time.monotonic()

    def check():
        if time.monotonic() - t0 > seconds:
            raise Stop("job cancelled")
    return check


def test_cancel_stops_the_request_and_keeps_the_driver(drv):
    drv.start()
    pid = drv.proc.pid
    t0 = time.monotonic()
    with pytest.raises(Stop):
        drv.request("sleep", seconds=60, steps=600, check=_stop_after(0.5))
    assert time.monotonic() - t0 < 5                                  # stopped between steps, not after 60 s
    assert drv.alive() and drv.proc.pid == pid                        # a cooperative stop keeps the driver
    assert drv.request("echo", value=1) == {"echo": 1}


def test_a_request_that_does_not_stop_is_killed(drv):
    drv.start()
    pid = drv.proc.pid
    t0 = time.monotonic()
    with pytest.raises(Stop):
        drv.request("hang", seconds=600, check=_stop_after(0.3))
    assert time.monotonic() - t0 < 30 and not drv.alive()             # killed after the grace time
    assert drv.request("echo", value=2) == {"echo": 2} and drv.proc.pid != pid    # a new driver


@pytest.mark.parametrize("code,words", [(3, "exit code 3"), (137, "out of memory")])
def test_a_crash_fails_one_request(drv, code, words):
    with pytest.raises(W.DriverStopped, match=words):
        drv.request("crash", code=code)
    assert drv.request("echo", value=3) == {"echo": 3}                # the next request starts a new driver


def test_prints_go_to_the_log_not_the_protocol(drv, tmp_path):
    assert drv.request("print", text="WannierBerri says hello") == {"printed": "WannierBerri says hello"}
    assert drv.request("echo", value="after") == {"echo": "after"}
    drv.close()
    log = (tmp_path / "wb.log").read_text(encoding="utf-8", errors="replace")
    assert log.count("WannierBerri says hello") == 2 and "serving" in log


def test_errors_and_test_ops_only_on_request(tmp_path):
    d = W.Driver(log_path=str(tmp_path / "x.log"))                    # no PRAYOGA_WB_TEST_OPS
    try:
        with pytest.raises(W.DriverError) as e:
            d.request("echo", value=1)
        assert e.value.kind == "BadRequest" and "unknown op 'echo'" in str(e.value)
        assert d.request("status")["protocol"] == W.PROTOCOL
    finally:
        d.close()
    assert not d.alive()


def test_another_protocol_is_refused(drv, monkeypatch):
    monkeypatch.setattr(W, "PROTOCOL", W.PROTOCOL + 1)
    with pytest.raises(W.DriverUnavailable, match="speaks protocol"):
        drv.start()
    assert not drv.alive()


def test_idle_driver_exits_and_comes_back(tmp_path):
    d = W.Driver(env={**TEST_ENV, "PRAYOGA_WB_IDLE_S": "1"})
    try:
        pid = d.start()["pid"]
        for _ in range(100):
            if not d.alive():
                break
            time.sleep(0.1)
        assert not d.alive()
        assert d.request("echo", value=4) == {"echo": 4} and d.proc.pid != pid
    finally:
        d.kill()


def _python_without_site_packages(folder):
    """An interpreter that sees none of this environment's packages (a venv without system site-packages): prayoga-wb
    is "not installed" there whether or not it is installed here (pip install -e ./wbdriver included)."""
    import venv
    venv.create(str(folder), with_pip=False, system_site_packages=False, clear=True)
    exe = folder / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    assert exe.exists(), exe
    return str(exe)


def test_not_installed_says_how_to_install(tmp_path, monkeypatch):
    """Runs whether or not prayoga-wb is installed here: the driver is started with an interpreter that cannot see it
    (no site-packages, PRAYOGA_WB_PATH an empty folder)."""
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PRAYOGA_WB_PATH", str(empty))
    monkeypatch.delenv("PYTHONPATH", raising=False)
    d = W.Driver(python=_python_without_site_packages(tmp_path / "bare"))
    try:
        with pytest.raises(W.DriverUnavailable, match="pip install ./wbdriver"):
            d.start()
    finally:
        d.kill()


def test_the_child_runs_the_repositorys_driver_even_when_one_is_installed():
    """A source checkout runs its own wbdriver/ (put first on the child's PYTHONPATH), so an installed prayoga-wb -
    editable, or an older copy in site-packages - never decides which driver the tests start."""
    import subprocess
    if os.environ.get("PRAYOGA_WB_PATH"):
        pytest.skip("PRAYOGA_WB_PATH set")
    out = subprocess.run([sys.executable, "-c", "import prayoga_wb; print(prayoga_wb.__file__)"], env=W._child_env(),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    found = os.path.normcase(os.path.realpath(out.stdout.strip()))
    assert found.startswith(os.path.normcase(os.path.realpath(W._REPO_WBDRIVER)) + os.sep), found


def test_one_driver_per_process():
    a, b = W.driver(env=TEST_ENV), W.driver()
    assert a is b
    try:
        assert W.status()["ok"] and W.status()["protocol"] == W.PROTOCOL
    finally:
        W.shutdown()
    assert W._DRIVER is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_stop_messages():
    assert W.stop_message(-9).endswith("(SIGKILL): most likely out of memory (WORKER_MEMORY)")
    assert W.stop_message(2) == "The WannierBerri driver stopped (exit code 2)"
    assert "out of memory" in W.stop_message(137)


def test_the_child_finds_the_repository_driver():
    env = W._child_env()
    if os.environ.get("PRAYOGA_WB_PATH"):
        pytest.skip("PRAYOGA_WB_PATH set")
    assert env["PYTHONPATH"].split(os.pathsep)[0].endswith("wbdriver") and env["PYTHONUNBUFFERED"] == "1"
    assert sys.executable


def test_a_pool_of_workers_can_be_started(drv):
    """WannierBerri reads the .mmn with a multiprocessing pool. Forked workers close sys.stdin first; while the
    driver's reader thread waited on the same stdin object they hung for ever (found with real Wannier90 files).
    The protocol now reads a private duplicate of descriptor 0."""
    assert drv.request("pool", timeout=60) == {"squares": [0, 1, 4, 9]}
    assert drv.request("echo", value=1) == {"echo": 1}


def _engine(st):
    return st.get("engine") or {}


def test_threads_and_einsum_are_reported(tmp_path, monkeypatch):
    """The driver runs with PRAYOGA_WB_THREADS BLAS / OpenMP threads (default 1: one core per WannierBerri job) and
    reports whether WannierBerri 26.x's rotations run on numpy's einsum path (prayoga_wb.einsum)."""
    monkeypatch.delenv("PRAYOGA_WB_THREADS", raising=False)
    monkeypatch.delenv("PRAYOGA_WB_EINSUM", raising=False)
    assert W.driver_threads() == 1 and W._child_env()["OMP_NUM_THREADS"] == "1"
    d = W.Driver(log_path=str(tmp_path / "a.log"), grace_s=2.0)
    try:
        st = d.request("status")
        assert st["threads"]["OMP_NUM_THREADS"] == "1" and st["threads"]["OPENBLAS_NUM_THREADS"] == "1"
        eng = _engine(st)
        if not eng.get("ok"):
            pytest.skip(f"no WannierBerri for the driver: {eng.get('message')}")
        assert eng["threads"] == 1
        if str(eng["version"]).startswith("26."):
            assert eng["einsum"]["mode"] == "numpy path" and eng["einsum"]["patched_modules"] > 0
    finally:
        d.kill()
    monkeypatch.setenv("PRAYOGA_WB_THREADS", "3")
    d = W.Driver(log_path=str(tmp_path / "b.log"), env={"PRAYOGA_WB_EINSUM": "wannierberri"}, grace_s=2.0)
    try:
        st = d.request("status")
        assert st["threads"]["MKL_NUM_THREADS"] == "3" and _engine(st)["threads"] == 3
        assert _engine(st)["einsum"]["mode"] == "WannierBerri default"
        assert "PRAYOGA_WB_EINSUM" in _engine(st)["einsum"]["reason"]
    finally:
        d.kill()
    monkeypatch.setenv("PRAYOGA_WB_THREADS", "zero")
    assert W.driver_threads() == 1
    monkeypatch.setenv("PRAYOGA_WB_THREADS", "0")                       # inherit: this process's settings unchanged
    monkeypatch.setenv("OMP_NUM_THREADS", "5")
    monkeypatch.delenv("MKL_NUM_THREADS", raising=False)
    env = W._child_env()
    assert W.driver_threads() == 0 and env["OMP_NUM_THREADS"] == "5" and "MKL_NUM_THREADS" not in env
    assert W._child_env({"PRAYOGA_WB_THREADS": "2"})["MKL_NUM_THREADS"] == "2"   # a driver's own env decides


def test_a_late_kill_leaves_a_new_drivers_folder_alone(drv):
    """A kill from another thread (a watchdog) that ends while the job's thread is already starting a new driver - its
    folder made, its process not yet: only the killed driver's folder and log are cleaned up. It used to remove the new
    driver's folder (its working directory): WannierBerri's import then failed there with Errno 2 and the engine said
    "not installed" (seen 28 Nov 2026)."""
    import tempfile
    drv.start()
    old, old_cwd = drv.proc, drv.cwd
    real_wait = old.wait
    new = {}

    def wait_then_begin_a_restart(*a, **k):             # the job thread's _start, up to its new folder
        out = real_wait(*a, **k)
        new["cwd"] = drv.cwd = tempfile.mkdtemp(prefix="prayoga-wb-run-")
        return out
    old.wait = wait_then_begin_a_restart
    drv.kill()
    assert os.path.isdir(new["cwd"]) and drv.cwd == new["cwd"]                # the new driver's folder stays
    assert not os.path.exists(old_cwd)                                          # the killed one's goes
    drv.cwd = None
    os.rmdir(new["cwd"])
    assert drv.request("echo", value=1) == {"echo": 1}                          # and a driver starts again
