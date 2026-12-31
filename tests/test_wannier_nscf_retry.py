# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The route-A nscf: its k-point progress, and one retry with diagonalization = 'cg' when Davidson fails."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in ("wannier", "tb", "skfitter", "negf"):
    sys.path.insert(0, os.path.join(ROOT, p))

from prayoga_wannier import runner as RN  # noqa: E402

posix = pytest.mark.skipif(os.name != "posix", reason="stand-in programs need a POSIX shell")

NSCF_IN = """&CONTROL
  calculation = 'nscf'
/
&SYSTEM
  nbnd = 20
/
&ELECTRONS
  conv_thr = 1e-10
/
"""

# a stand-in pw.x: Davidson "fails" unless the input asks for cg; prints k-point lines as pw.x does
FAKE_PW = """#!/bin/sh
inp="$2"
echo "     number of k points=     4"
for k in 1 2 3 4; do echo "     Computing kpt #:     $k  of     4"; done
if grep -q "diagonalization = 'cg'" "$inp"; then echo "JOB DONE."; exit 0; fi
echo " %%%%%%%%%%%%%%%%%%%%%%%%%%%%%%"
echo "     Error in routine c_bands (1):"
echo "     too many bands are not converged"
echo " %%%%%%%%%%%%%%%%%%%%%%%%%%%%%%"
exit 1
"""


def _runner(tmp_path, script):
    pw = tmp_path / "pw.x"
    pw.write_text(script)
    pw.chmod(0o755)
    msgs = []
    R, _, _ = RN._setup(str(tmp_path), 1, [], {"pw.x": [str(pw)]}, None, lambda f, m: msgs.append((f, m)), None,
                        None, None, 0.01)
    R.workdir = str(tmp_path)
    return R, msgs


@posix
def test_nscf_retries_with_cg(tmp_path):
    (tmp_path / "wannier_nscf.in").write_text(NSCF_IN)
    R, msgs = _runner(tmp_path, FAKE_PW)
    notes = RN._run_nscf(R, str(tmp_path))
    assert len(notes) == 1 and "diagonalization = 'cg'" in notes[0] and "too many bands" in notes[0]
    assert "diagonalization = 'cg'" in (tmp_path / "wannier_nscf.in").read_text()
    assert any("uniform k-mesh (pw.x nscf): k-point" in m for _, m in msgs)


@posix
def test_nscf_other_errors_are_not_retried(tmp_path):
    (tmp_path / "wannier_nscf.in").write_text(NSCF_IN)
    R, _ = _runner(tmp_path, "#!/bin/sh\necho '     Error in routine readpp (1):'\nexit 1\n")
    with pytest.raises(RN.WannierRunError):
        RN._run_nscf(R, str(tmp_path))
    assert "cg" not in (tmp_path / "wannier_nscf.in").read_text()


@posix
def test_nscf_with_cg_already_is_not_retried(tmp_path):
    (tmp_path / "wannier_nscf.in").write_text(NSCF_IN.replace("&ELECTRONS\n",
                                                              "&ELECTRONS\n  diagonalization = 'ppcg'\n"))
    R, _ = _runner(tmp_path, FAKE_PW)
    with pytest.raises(RN.WannierRunError):
        RN._run_nscf(R, str(tmp_path))


# == wannier90.x under MPI when it is an MPI build ====================================================================
def test_wannier90_parallel_detection(monkeypatch, tmp_path):
    import shutil as _sh
    RN._links_mpi.cache_clear()
    monkeypatch.setenv("WANNIER90_MPI", "1")
    assert RN.wannier90_parallel(["wannier90.x"])
    monkeypatch.setenv("WANNIER90_MPI", "0")
    assert not RN.wannier90_parallel(["wannier90.x"])
    monkeypatch.delenv("WANNIER90_MPI")
    script = tmp_path / "wannier90.x"                     # a script: no libmpi -> serial
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    assert not RN.wannier90_parallel([str(script)])
    assert not RN.wannier90_parallel([str(tmp_path / "missing.x")])
    mpi_prog = next((p for p in (_sh.which("pw.x"), _sh.which("mpirun")) if p and RN._links_mpi(os.path.realpath(p))),
                    None)
    if mpi_prog:                                          # an MPI-linked program is detected as one
        assert RN.wannier90_parallel([mpi_prog])


def test_runner_uses_the_launcher_for_mpi_wannier90(tmp_path, monkeypatch):
    logs = []
    R, _, _ = RN._setup(str(tmp_path), 4, ["mpirun", "-np", "4"], {"wannier90.x": ["wannier90.x"]}, None, None,
                        logs.append, None, None, 0.01)
    monkeypatch.setenv("WANNIER90_MPI", "1")
    assert R.w90_mpi and any("with mpirun -np 4" in m for m in logs)
    R2, _, _ = RN._setup(str(tmp_path), 1, [], {"wannier90.x": ["wannier90.x"]}, None, None, logs.append, None, None,
                         0.01)
    assert not R2.w90_mpi                                  # one process: no launcher, whatever the build


@posix
def test_crashed_mpi_wannier90_runs_again_on_one_process(tmp_path):
    """A parallel wannier90.x that dies (a segfault: exit 139) is run once more without the launcher, and the run's
    notes say so; an error Wannier90 itself reports (.werr) is not retried."""
    launcher = tmp_path / "fake_mpirun"
    launcher.write_text('#!/bin/sh\nshift 2\necho "rank 1 exited on signal 11" >&2\nexit 139\n')   # drops -np N
    launcher.chmod(0o755)
    w90 = tmp_path / "wannier90.x"
    w90.write_text('#!/bin/sh\necho "All done: wannier90 exiting" > "$1.wout"\nexit 0\n')
    w90.chmod(0o755)
    R, _, _ = RN._setup(str(tmp_path), 2, [str(launcher), "-np", "2"], {"wannier90.x": [str(w90)]}, None, None, None,
                        None, None, 0.01)
    R.run("w90", "wannier90.x", ["si"], "si_w90.log", frac0=0.0, frac1=1.0, mpi=True, label="si")
    assert "All done" in (tmp_path / "si.wout").read_text()
    assert len(R.notes) == 1 and "ran it again on one process" in R.notes[0] and "139" in R.notes[0]
    bad = tmp_path / "bad_w90.x"                           # serial and failing: no second try, the error stands
    bad.write_text('#!/bin/sh\nexit 3\n')
    bad.chmod(0o755)
    R2, _, _ = RN._setup(str(tmp_path), 1, [], {"wannier90.x": [str(bad)]}, None, None, None, None, None, 0.01)
    with pytest.raises(RN.WannierRunError):
        R2.run("w90", "wannier90.x", ["si"], "si_w90.log", frac0=0.0, frac1=1.0, mpi=False, label="si")
    assert R2.notes == []


@posix
def test_a_failed_pp_shows_wannier90s_own_message(tmp_path):
    """wannier90.x -pp that stops (MPI_ABORT, exit 1) with its message in the .werr ("Exiting......." and the message,
    no "Error:" word): the job's error names the message and the log shows the .werr and the end of the .wout."""
    w90 = tmp_path / "wannier90.x"
    w90.write_text('#!/bin/sh\nseed="$2"\necho " Wannier90 starting" > "$seed.wout"\necho " Reading the .win" >> "$seed.wout"\n'
                   'printf " Exiting.......\\n param_get_projection: Atom site not recognised\\n" > "$seed.werr"\n'
                   'echo "MPI_ABORT was invoked on rank 0" >&2\nexit 1\n')
    w90.chmod(0o755)
    R, _, _ = RN._setup(str(tmp_path), 1, [], {"wannier90.x": [str(w90)]}, None, None, None, None, None, 0.01)
    with pytest.raises(RN.WannierRunError) as e:
        R.run("pp", "wannier90.x", ["-pp", "nio_up"], "nio_up_pp.log", frac0=0.0, frac1=1.0, mpi=False,
              label="nio_up")
    assert "param_get_projection: Atom site not recognised" in str(e.value)
    tail = e.value.tail
    assert tail.index("--- nio_up.werr ---") < tail.index("--- nio_up.wout ---") < tail.index("MPI_ABORT")
    assert "Reading the .win" in tail
