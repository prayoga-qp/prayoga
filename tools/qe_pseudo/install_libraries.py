# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Install pseudopotential libraries into the server's library folder (deploy/pseudo by default), for the DFT module's
library choice and protocols (docs/QE_SERVER.md, "Pseudopotential libraries"):

    sssp-efficiency   SSSP PBE efficiency (Materials Cloud; the newest 1.x)       ~60 MB
    sssp-precision    SSSP PBE precision                                           ~63 MB
    dojo-sr           PseudoDojo 0.4 PBE standard, scalar relativistic (norm-conserving)   ~18 MB
    dojo-fr           PseudoDojo 0.4 PBE standard, fully relativistic (for spin-orbit)

Each library's UPF files go into the folder and a table of it into <folder>/sources/ (the files it names per element,
with their recommended cutoffs; for PseudoDojo the low / normal / high hints). PseudoDojo files are renamed so that
the libraries do not clash (O.upf -> O.dojo04-pbe-sr.upf). Files already there are kept: when a file of the same name
has other contents (e.g. a copy from the Quantum ESPRESSO site), the library's file is added under a tagged name
(C.pbe-n-kjpaw_psl.1.0.0.sssp.UPF) and its table names that one. Restart the api and worker-qe containers afterwards.

    # on the server, from the repository folder (needs internet):
    python3 tools/qe_pseudo/install_libraries.py
    python3 tools/qe_pseudo/install_libraries.py sssp-efficiency dojo-fr --dest deploy/pseudo
    # without internet on the server: download the archives elsewhere (--list shows them), copy them over, then
    python3 tools/qe_pseudo/install_libraries.py --from ~/downloads

Needs only Python 3.8+ (no numpy). The SSSP files keep the licences of their origins (see the SSSP record); the
PseudoDojo files are CC BY 4.0. Cite the libraries you use (their tables in sources/ say how).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import socket
import ssl
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SSSP_RECORD = "e67tc-6b197"                          # the SSSP record on the Materials Cloud Archive (all versions)
SSSP_API = "https://archive.materialscloud.org/api/records"
DOJO_BASE = "https://www.pseudo-dojo.org/pseudos/"
USER_AGENT = "PRAYOGA install_libraries"
ISSUER_MAX_BYTES = 64 * 1024
HA_TO_RY = 2.0
UPF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+\-]{0,127}\.(upf|UPF|Upf)$")

LIBRARIES = {
    "sssp-efficiency": {"kind": "sssp", "accuracy": "efficiency"},
    "sssp-precision": {"kind": "sssp", "accuracy": "precision"},
    "dojo-sr": {"kind": "dojo", "rel": "sr"},
    "dojo-fr": {"kind": "dojo", "rel": "fr"},
}
SSSP_META = {"family": "SSSP PBE", "functional": "PBE", "relativistic": "scalar",
             "url": "https://www.materialscloud.org/discover/sssp",
             "licence": "each file keeps the licence of its origin (see the SSSP record on the Materials Cloud Archive)",
             "citation": "G. Prandini, A. Marrazzo, I. E. Castelli, N. Mounet, N. Marzari, npj Comput. Mater. 4, 72 "
                         "(2018); the SSSP record, doi:10.24435/materialscloud:td-91"}
DOJO_META = {"family": "PseudoDojo 0.4 PBE standard", "functional": "PBE", "accuracy": "standard",
             "url": "http://www.pseudo-dojo.org", "licence": "CC BY 4.0",
             "citation": "M. J. van Setten, M. Giantomassi, E. Bousquet, M. J. Verstraete, D. R. Hamann, X. Gonze, "
                         "G.-M. Rignanese, Comput. Phys. Commun. 226, 39 (2018)"}


class InstallError(RuntimeError):
    pass


# ================================================================================================ getting archives
def _cert_problem(exc) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(exc)


def ca_issuers(pem: str) -> list:
    """The "CA Issuers" addresses (Authority Information Access) of a certificate: where its issuer's certificate is."""
    fd, path = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(pem)
        info = ssl._ssl._test_decode_cert(path)          # stdlib's own certificate decoder
    except Exception:  # noqa: BLE001
        return []
    finally:
        os.remove(path)
    return [u for u in (info.get("caIssuers") or ()) if isinstance(u, str) and u.startswith(("http://", "https://"))]


def issuer_context(host: str, port: int = 443, log=print, cafile: Optional[str] = None) -> ssl.SSLContext:
    """A verifying SSL context that also knows the intermediate certificate a server leaves out of its chain (some
    servers, e.g. www.pseudo-dojo.org, send only their own certificate: browsers then fetch the issuer from the
    address the certificate names, Python does not). The chain must still end in a root this computer trusts."""
    probe = ssl.create_default_context()
    probe.check_hostname, probe.verify_mode = False, ssl.CERT_NONE   # only to read the server's certificate
    with socket.create_connection((host, port), timeout=60) as sock:
        with probe.wrap_socket(sock, server_hostname=host) as tls:
            der = tls.getpeercert(binary_form=True)
    urls = ca_issuers(ssl.DER_cert_to_PEM_cert(der))
    if not urls:
        raise InstallError(f"{host}: its certificate chain is incomplete and names no issuer to fetch")
    ctx = ssl.create_default_context(cafile=cafile)
    for url in urls[:2]:
        log(f"  {host}: its certificate chain is incomplete; fetching the issuing certificate from {url}")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(ISSUER_MAX_BYTES + 1)
        if len(data) > ISSUER_MAX_BYTES:
            continue
        pem = data.decode("ascii", "replace") if data.lstrip().startswith(b"-----BEGIN") else ssl.DER_cert_to_PEM_cert(data)
        ctx.load_verify_locations(cadata=pem)
    return ctx


_CONTEXTS: dict = {}


def fetch(url: str, log=print) -> bytes:
    """The bytes at ``url``. A server whose certificate chain lacks its intermediate certificate gets a second try
    with that certificate fetched from the address the server's certificate names (still fully verified)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=120, context=_CONTEXTS.get(host)) as r:
            return r.read()
    except Exception as exc:  # noqa: BLE001
        if not (url.startswith("https://") and _cert_problem(exc) and host not in _CONTEXTS):
            raise InstallError(f"could not download {url}: {exc}") from None
    try:
        _CONTEXTS[host] = issuer_context(host, urllib.parse.urlsplit(url).port or 443, log)
        with urllib.request.urlopen(req, timeout=120, context=_CONTEXTS[host]) as r:
            return r.read()
    except InstallError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise InstallError(f"could not download {url}: {exc}. Download it in a browser into a folder and run this "
                           "with --from <that folder>") from None


class Getter:
    """Archives from the internet, or from a folder of downloaded archives (--from)."""

    def __init__(self, offline: Optional[str] = None, log=print):
        self.offline = os.path.expanduser(offline) if offline else None
        self.log = log
        self._sssp = None

    def get(self, name: str, url: str) -> bytes:
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise InstallError(f"{name} is not in {self.offline} (download it from {url})")
            with open(path, "rb") as fh:
                return fh.read()
        self.log(f"  downloading {url}")
        return fetch(url, self.log)

    def sssp_record(self) -> tuple:
        """(record id, {file name: download URL}) of the newest SSSP record version."""
        if self._sssp is None:
            if self.offline:
                if not os.path.isdir(self.offline):
                    raise InstallError(f"{self.offline}: no such folder")
                names = os.listdir(self.offline)
                self._sssp = ("offline", {n: n for n in names})
            else:
                latest = json.loads(fetch(f"{SSSP_API}/{SSSP_RECORD}/versions/latest"))
                rid = latest["id"]
                entries = (latest.get("files") or {}).get("entries") or {}
                names = list(entries) if isinstance(entries, dict) else [e.get("key") for e in entries]
                self._sssp = (rid, {n: f"{SSSP_API}/{rid}/files/{n}/content" for n in names if n})
        return self._sssp


def sssp_files(getter: Getter, accuracy: str, functional: str = "PBE") -> tuple:
    """(version, json name, archive name) of the newest SSSP 1.x of this accuracy."""
    _, files = getter.sssp_record()
    best = None
    for n in files:
        m = re.fullmatch(rf"SSSP_(\d+(?:\.\d+)+)_{functional}_{accuracy}\.json", n)
        if m and f"SSSP_{m.group(1)}_{functional}_{accuracy}.tar.gz" in files:
            v = tuple(int(x) for x in m.group(1).split("."))
            if best is None or v > best[0]:
                best = (v, m.group(1))
    if best is None:
        raise InstallError(f"no SSSP {functional} {accuracy} files found")
    ver = best[1]
    return ver, f"SSSP_{ver}_{functional}_{accuracy}.json", f"SSSP_{ver}_{functional}_{accuracy}.tar.gz"


def dojo_names(rel: str) -> tuple:
    stem = f"nc-{rel}-04_pbe_standard"
    return f"{stem}_upf.tgz", f"{stem}_djrepo.tgz"


# ================================================================================================ installing
def md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _members(archive: bytes) -> dict:
    """{base name: bytes} of the regular files of a .tar.gz / .tgz."""
    out = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as tf:
        for m in tf.getmembers():
            if m.isfile():
                f = tf.extractfile(m)
                if f is not None:
                    out[os.path.basename(m.name)] = f.read()
    return out


def _same(path: str, data: bytes) -> bool:
    with open(path, "rb") as fh:
        return md5(fh.read()) == md5(data)


def tagged(name: str, tag: str) -> str:
    """C.pbe-n-kjpaw_psl.1.0.0.UPF -> C.pbe-n-kjpaw_psl.1.0.0.sssp.UPF"""
    stem, ext = os.path.splitext(name)
    return f"{stem}.{tag}{ext}"


def _put(dest: str, name: str, data: bytes, report: dict, tag: str) -> Optional[str]:
    """Write a library's UPF file; the name it has in the folder (a file of the same name with other contents is
    kept, and the library's goes in under a tagged name), or None if that is taken too."""
    for i, fn in enumerate((name, tagged(name, tag))):
        path = os.path.join(dest, fn)
        if not os.path.exists(path):
            with open(path, "wb") as fh:
                fh.write(data)
            report["added"].append(fn)
            if i:
                report["renamed"].append(f"{name} -> {fn}")
            return fn
        if _same(path, data):
            report["kept"].append(fn)
            return fn
    report["clash"].append(name)
    return None


def _write_source(dest: str, filename: str, table: dict) -> str:
    os.makedirs(os.path.join(dest, "sources"), exist_ok=True)
    path = os.path.join(dest, "sources", filename)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(table, fh, indent=1, sort_keys=False)
    return path


def install_sssp(getter: Getter, dest: str, accuracy: str, log=print) -> dict:
    ver, json_name, tar_name = sssp_files(getter, accuracy)
    _, urls = getter.sssp_record()
    table = json.loads(getter.get(json_name, urls[json_name]))
    files = _members(getter.get(tar_name, urls[tar_name]))
    report = {"added": [], "kept": [], "renamed": [], "clash": [], "bad_md5": [], "missing": []}
    elements = {}
    for el, entry in table.items():
        fn = entry.get("filename")
        if not fn or not UPF_RE.match(fn):
            continue
        data = files.get(fn)
        if data is None:
            report["missing"].append(fn)
            continue
        if entry.get("md5") and md5(data) != entry["md5"]:
            report["bad_md5"].append(fn)
            continue
        used = _put(dest, fn, data, report, "sssp")
        if used:
            elements[el] = dict(entry, filename=used)
    name = f"SSSP {ver} PBE {accuracy}"
    meta = dict(SSSP_META, accuracy=accuracy, version=ver)
    src = _write_source(dest, f"SSSP-{ver}-PBE-{accuracy}.json", {
        "name": name, "description": f"Standard solid-state pseudopotentials, PBE, {accuracy} (version {ver}): "
                                     "verified for the equation of state, phonons, cohesive energies and bands.",
        "library": meta, "elements": elements})
    report.update(name=name, source=src, elements=len(elements))
    return report


def _dojo_hints(djrepo: dict) -> dict:
    """{level: [ecutwfc, ecutrho] in Ry} from a djrepo's hints (Hartree; norm-conserving: ecutrho = 4 x ecutwfc)."""
    hints = djrepo.get("hints") or djrepo.get("ppgen_hints") or {}
    out = {}
    for level in ("low", "normal", "high"):
        e = (hints.get(level) or {}).get("ecut")
        if isinstance(e, (int, float)) and e > 0:
            w = round(float(e) * HA_TO_RY, 2)
            out[level] = [w, round(4 * w, 2)]
    return out


def install_dojo(getter: Getter, dest: str, rel: str, log=print) -> dict:
    upf_name, dj_name = dojo_names(rel)
    upfs = _members(getter.get(upf_name, DOJO_BASE + upf_name))
    djs = _members(getter.get(dj_name, DOJO_BASE + dj_name))
    report = {"added": [], "kept": [], "renamed": [], "clash": [], "bad_md5": [], "missing": []}
    elements = {}
    for base, data in sorted(upfs.items()):
        m = re.fullmatch(r"([A-Z][a-z]?)\.upf", base, re.IGNORECASE)
        if not m:
            continue
        el = m.group(1).capitalize()
        dj = djs.get(f"{el}.djrepo")
        info = json.loads(dj) if dj else {}
        if info.get("md5_upf") and md5(data) != info["md5_upf"]:
            report["bad_md5"].append(base)
        fn = _put(dest, f"{el}.dojo04-pbe-{rel}.upf", data, report, "dojo")
        if not fn:
            continue
        hints = _dojo_hints(info)
        normal = hints.get("normal") or [0, 0]
        elements[el] = {"filename": fn, "md5": md5(data), "cutoff_wfc": normal[0], "cutoff_rho": normal[1],
                        "hints": hints}
    label = "SR" if rel == "sr" else "FR"
    name = f"PseudoDojo 0.4 PBE {label} standard"
    meta = dict(DOJO_META, relativistic="scalar" if rel == "sr" else "full")
    src = _write_source(dest, f"PseudoDojo-0.4-PBE-{label}-standard.json", {
        "name": name, "description": "Optimised norm-conserving pseudopotentials (ONCVPSP), PBE, "
                                     + ("scalar relativistic" if rel == "sr" else "fully relativistic: for spin-orbit")
                                     + "; cutoffs from the PseudoDojo hints (low / normal / high).",
        "library": meta, "elements": elements})
    report.update(name=name, source=src, elements=len(elements))
    return report


def shown_path(path: str) -> str:
    """The path relative to the current folder when it can be (on Windows not across drives: C: vs D:)."""
    try:
        rel = os.path.relpath(path)
    except ValueError:
        return path
    return path if rel.startswith(".." + os.sep + "..") else rel


def install(names, dest: str, getter: Getter, log=print) -> list:
    os.makedirs(dest, exist_ok=True)
    reports = []
    for key in names:
        spec = LIBRARIES[key]
        log(f"{key}:")
        rep = (install_sssp(getter, dest, spec["accuracy"], log) if spec["kind"] == "sssp"
               else install_dojo(getter, dest, spec["rel"], log))
        log(f"  {rep['name']}: {rep['elements']} elements; {len(rep['added'])} files added, {len(rep['kept'])} "
            f"already there"
            + (f"; added under another name (a different file of that name is there): {', '.join(rep['renamed'])}"
               if rep["renamed"] else "")
            + (f"; NOT added (both names taken by other files): {', '.join(rep['clash'])}" if rep["clash"] else "")
            + (f"; md5 differs from the table: {', '.join(rep['bad_md5'])}" if rep["bad_md5"] else "")
            + (f"; not in the archive: {', '.join(rep['missing'])}" if rep["missing"] else ""))
        log(f"  table: {shown_path(rep['source'])}")
        reports.append(rep)
    return reports


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="install_libraries.py", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("libraries", nargs="*", help=f"which ({', '.join(LIBRARIES)}; default: all)")
    ap.add_argument("--dest", default=os.path.join(ROOT, "deploy", "pseudo"), help="the library folder")
    ap.add_argument("--from", dest="offline", help="a folder with the downloaded archives (no internet needed)")
    ap.add_argument("--list", action="store_true", help="show the archives (names and addresses) and stop")
    a = ap.parse_args(argv)
    names = a.libraries or list(LIBRARIES)
    unknown = [n for n in names if n not in LIBRARIES]
    if unknown:
        ap.error(f"unknown library {', '.join(unknown)} (choose from {', '.join(LIBRARIES)})")
    getter = Getter(a.offline)
    try:
        if a.list:
            for n in names:
                spec = LIBRARIES[n]
                if spec["kind"] == "sssp":
                    ver, j, t = sssp_files(getter, spec["accuracy"])
                    _, urls = getter.sssp_record()
                    print(f"{n}: {j}  {urls[j]}\n{' ' * len(n)}  {t}  {urls[t]}")
                else:
                    u, d = dojo_names(spec["rel"])
                    print(f"{n}: {u}  {DOJO_BASE + u}\n{' ' * len(n)}  {d}  {DOJO_BASE + d}")
            return 0
        install(names, a.dest, getter)
    except InstallError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("\nDone. Restart the api and worker-qe containers (docker compose ... restart api worker-qe) so they read "
          "the new files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
