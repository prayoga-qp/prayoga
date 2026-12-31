# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Pseudopotential libraries and protocols (G-2): installing SSSP and PseudoDojo from their archives (stand-ins with
the real layouts: SSSP's table and tar.gz; PseudoDojo's .tgz with El.upf at the top (SR) or in a folder (FR) and the
djrepo hints in Hartree), the libraries a user can choose, a protocol applied to a recipe (files, cutoff levels,
k-mesh, smearing, SCF accuracy; spin-orbit takes the fully relativistic companion; an element a library lacks comes
from another), and a user's own UPF files added to a copy of the library."""
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, "dft"), os.path.join(ROOT, "tools", "qe_pseudo"), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import install_libraries as IL  # noqa: E402
import prayoga_dft.qe as Q  # noqa: E402
import prayoga_dft.qe_library as L  # noqa: E402
from _qe_fixtures import upf_text  # noqa: E402

WFC = {"Bi": [("6S", 0), ("6P", 1)], "Se": [("4S", 0), ("4P", 1)], "O": [("2S", 0), ("2P", 1)],
       "Ce": [("6S", 0), ("5D", 2), ("4F", 3)]}
Z = {"Bi": 15.0, "Se": 6.0, "O": 6.0, "Ce": 12.0}


def tgz(members: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members.items():
            data = data.encode() if isinstance(data, str) else data
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def make_archives(folder: str) -> None:
    """Stand-ins of the downloads: SSSP 1.3.0 PBE efficiency / precision, PseudoDojo 0.4 PBE SR / FR standard."""
    for acc, ew in {"efficiency": 40.0, "precision": 50.0}.items():
        table, files = {}, {}
        for el in ("Bi", "Se", "O", "Ce"):
            fn = f"{el}.pbe-{acc[:3]}-test.UPF"
            text = upf_text(el, "PAW" if el != "Bi" else "US", "scalar", Z[el], 0.0, 0.0, WFC[el])
            files[f"SSSP_1.3.0_PBE_{acc}/{fn}"] = text
            w = ew + {"Bi": 5, "Se": 0, "O": 10, "Ce": 15}[el]
            table[el] = {"filename": fn, "md5": hashlib.md5(text.encode()).hexdigest(), "pseudopotential": "test",
                         "cutoff_wfc": w, "cutoff_rho": 8 * w}
        with open(os.path.join(folder, f"SSSP_1.3.0_PBE_{acc}.json"), "w") as fh:
            json.dump(table, fh)
        with open(os.path.join(folder, f"SSSP_1.3.0_PBE_{acc}.tar.gz"), "wb") as fh:
            fh.write(tgz(files))
    with open(os.path.join(folder, "SSSP_1.2.1_PBE_efficiency.json"), "w") as fh:      # an older version: not used
        json.dump({}, fh)
    for rel in ("sr", "fr"):
        upfs, djs = {}, {}
        for el, normal in (("Bi", 33.0), ("Se", 39.0), ("O", 42.0)):            # no Ce in PseudoDojo 0.4
            text = upf_text(el, "NC", "scalar" if rel == "sr" else "full", Z[el], 0.0, 9.35, WFC[el])
            upfs[f"{el}.upf" if rel == "sr" else f"nc-fr-04_pbe_standard/{el}.upf"] = text
            djs[f"{el}.djrepo"] = json.dumps({"basename": f"{el}.psp8", "md5_upf": hashlib.md5(text.encode()).hexdigest(),
                                              "hints": {"low": {"ecut": normal - 4}, "normal": {"ecut": normal},
                                                        "high": {"ecut": normal + 4}}})
        upf_name, dj_name = IL.dojo_names(rel)
        with open(os.path.join(folder, upf_name), "wb") as fh:
            fh.write(tgz(upfs))
        with open(os.path.join(folder, dj_name), "wb") as fh:
            fh.write(tgz(djs))


def recipe(spin="none", elements=("Bi", "Se")):
    a = 5.0
    return {"format": Q.FORMAT, "version": Q.VERSION, "name": "test",
            "structure": {"lattice": {"ibrav": 0, "vectors": [[a, 0, 0], [0, a, 0], [0, 0, a]]}, "positions": "crystal",
                          "atoms": [[elements[0], 0, 0, 0], [elements[1], 0.5, 0.5, 0.5]]},
            "species": {el: {"pseudo": "placeholder.UPF"} for el in elements}, "spin": spin,
            "cutoffs": {"ecutwfc": 30, "ecutrho": 240}, "scf": {"kmesh": [2, 2, 2]},
            "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": [[0, 0, 0, 20, "G"], [0.5, 0, 0, 1, "X"]]}}}


def mock_no_proxy():
    """No proxy for the local test servers (a proxy in the environment would intercept 127.0.0.1)."""
    from unittest import mock
    return mock.patch.dict(os.environ, {"NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1"})


class LibrariesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.archives = os.path.join(cls.tmp, "archives")
        os.makedirs(cls.archives)
        make_archives(cls.archives)
        cls.dest = os.path.join(cls.tmp, "pseudo")
        cls.log = []
        cls.reports = IL.install(list(IL.LIBRARIES), cls.dest, IL.Getter(cls.archives, log=cls.log.append),
                                 log=cls.log.append)
        cls.lib = L.PseudoLibrary([cls.dest])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_install(self):
        names = [r["name"] for r in self.reports]
        self.assertEqual(names, ["SSSP 1.3.0 PBE efficiency", "SSSP 1.3.0 PBE precision",
                                 "PseudoDojo 0.4 PBE SR standard", "PseudoDojo 0.4 PBE FR standard"])
        files = sorted(os.listdir(self.dest))
        self.assertIn("Bi.dojo04-pbe-sr.upf", files)
        self.assertIn("Bi.dojo04-pbe-fr.upf", files)                       # renamed: no clash between SR and FR
        self.assertIn("Ce.pbe-eff-test.UPF", files)
        with open(os.path.join(self.dest, "sources", "PseudoDojo-0.4-PBE-FR-standard.json")) as fh:
            fr = json.load(fh)
        self.assertEqual(fr["library"]["relativistic"], "full")
        self.assertEqual(fr["elements"]["Bi"]["hints"], {"low": [58.0, 232.0], "normal": [66.0, 264.0],
                                                         "high": [74.0, 296.0]})      # Ha -> Ry, rho = 4 x
        self.assertEqual(fr["elements"]["Bi"]["cutoff_wfc"], 66.0)
        # again: everything is there already. A file of the same name with other contents (a copy from elsewhere, as
        # C.pbe-n-kjpaw_psl.1.0.0.UPF from the Quantum ESPRESSO site next to SSSP's) is kept, and the library's file
        # goes in under a tagged name that its table names
        quiet = dict(log=lambda m: None)
        sssp_bi = os.path.join(self.dest, "Bi.pbe-eff-test.UPF")
        with open(sssp_bi, "a") as fh:
            fh.write("<!-- someone else's copy -->\n")
        rep = IL.install(["sssp-efficiency"], self.dest, IL.Getter(self.archives, **quiet), **quiet)[0]
        self.assertEqual(rep["added"], ["Bi.pbe-eff-test.sssp.UPF"])
        self.assertEqual(rep["renamed"], ["Bi.pbe-eff-test.UPF -> Bi.pbe-eff-test.sssp.UPF"])
        self.assertEqual(rep["clash"], [])
        with open(os.path.join(self.dest, "sources", "SSSP-1.3.0-PBE-efficiency.json")) as fh:
            self.assertEqual(json.load(fh)["elements"]["Bi"]["filename"], "Bi.pbe-eff-test.sssp.UPF")
        again = IL.install(["sssp-efficiency"], self.dest, IL.Getter(self.archives, **quiet), **quiet)[0]
        self.assertEqual((again["added"], again["renamed"]), ([], []))         # the tagged file is there now
        self.assertIn("Bi.pbe-eff-test.sssp.UPF", again["kept"])
        with open(os.path.join(self.dest, "Bi.pbe-eff-test.sssp.UPF"), "a") as fh:     # both names taken: left out
            fh.write("<!-- changed too -->\n")
        rep = IL.install(["sssp-efficiency"], self.dest, IL.Getter(self.archives, **quiet), **quiet)[0]
        self.assertEqual(rep["clash"], ["Bi.pbe-eff-test.UPF"])
        with open(os.path.join(self.dest, "sources", "SSSP-1.3.0-PBE-efficiency.json")) as fh:
            self.assertNotIn("Bi", json.load(fh)["elements"])
        for fn in ("Bi.pbe-eff-test.UPF", "Bi.pbe-eff-test.sssp.UPF"):                  # restore for the other tests
            os.remove(os.path.join(self.dest, fn))
        IL.install(["sssp-efficiency"], self.dest, IL.Getter(self.archives, **quiet), **quiet)
        type(self).lib = L.PseudoLibrary([self.dest])

    def test_download_completes_an_incomplete_certificate_chain(self):
        """www.pseudo-dojo.org sends no intermediate certificate (Python: CERTIFICATE_VERIFY_FAILED; browsers fetch the
        issuer themselves): the second try uses a verifying context that also has the issuer the certificate names;
        other errors are not retried."""
        import ssl
        import urllib.error
        from unittest import mock
        seen, contexts = [], []
        good = object()

        def urlopen(req, timeout=0, context=None):
            seen.append(req.full_url)
            contexts.append(context)
            if context is not good:
                raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate"))
            return io.BytesIO(b"archive")
        IL._CONTEXTS.clear()
        with mock.patch.object(IL.urllib.request, "urlopen", urlopen), \
                mock.patch.object(IL, "issuer_context", lambda host, port, log: good) as _:
            url = IL.DOJO_BASE + "nc-sr-04_pbe_standard_upf.tgz"
            self.assertEqual(IL.fetch(url, lambda m: None), b"archive")
            self.assertEqual((seen, contexts), ([url, url], [None, good]))
            self.assertEqual(IL.fetch(IL.DOJO_BASE + "x.tgz", lambda m: None), b"archive")     # the context is kept
            self.assertEqual(contexts[-1], good)
        IL._CONTEXTS.clear()

        def refused(req, timeout=0, context=None):
            raise urllib.error.URLError(ConnectionRefusedError("refused"))
        with mock.patch.object(IL.urllib.request, "urlopen", refused):
            with self.assertRaises(IL.InstallError):
                IL.fetch("https://archive.materialscloud.org/api/records/x/files/a.json/content", lambda m: None)

    def test_the_issuer_a_certificate_names(self):
        try:
            import datetime
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID
        except ImportError:
            self.skipTest("cryptography is not installed")
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "www.pseudo-dojo.org")])
        now = datetime.datetime(2026, 1, 1)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(7).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=90))
                .add_extension(x509.AuthorityInformationAccess([x509.AccessDescription(
                    AuthorityInformationAccessOID.CA_ISSUERS, x509.UniformResourceIdentifier("http://r11.i.lencr.org/"))]),
                    critical=False)
                .sign(key, hashes.SHA256()))
        pem = cert.public_bytes(serialization.Encoding.PEM).decode()
        self.assertEqual(IL.ca_issuers(pem), ["http://r11.i.lencr.org/"])
        self.assertEqual(IL.ca_issuers("not a certificate"), [])

    def test_issuer_context_against_a_server_without_its_intermediate(self):
        """A local https server that sends only its own certificate (signed by an intermediate, whose certificate is at
        the address the leaf names): plain verification fails, the issuer context verifies it to the root."""
        try:
            import datetime
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID
        except ImportError:
            self.skipTest("cryptography is not installed")
        import http.server
        import socket
        import ssl
        import threading
        import urllib.request
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

        def make(cn, issuer=None, ca=False, aia=None, san=None):
            key = ec.generate_private_key(ec.SECP256R1())
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
            b = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer[0].subject if issuer else name)
                 .public_key(key.public_key()).serial_number(x509.random_serial_number())
                 .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
                 .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
            if aia:
                b = b.add_extension(x509.AuthorityInformationAccess([x509.AccessDescription(
                    AuthorityInformationAccessOID.CA_ISSUERS, x509.UniformResourceIdentifier(aia))]), critical=False)
            if san:
                b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
            return b.sign(issuer[1] if issuer else key, hashes.SHA256()), key
        root = make("Test Root", ca=True)
        inter = make("Test Intermediate", issuer=root, ca=True)
        tmp = tempfile.mkdtemp(dir=self.tmp)
        der_inter = inter[0].public_bytes(serialization.Encoding.DER)

        class Issuer(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Length", str(len(der_inter)))
                self.end_headers()
                self.wfile.write(der_inter)

            def log_message(self, *a):
                pass
        plain = http.server.HTTPServer(("127.0.0.1", 0), Issuer)
        threading.Thread(target=plain.serve_forever, daemon=True).start()
        leaf = make("localhost", issuer=inter, aia=f"http://127.0.0.1:{plain.server_port}/inter.der", san="localhost")
        cert_pem, key_pem, root_pem = (os.path.join(tmp, n) for n in ("leaf.pem", "leaf.key", "root.pem"))
        with open(cert_pem, "wb") as fh:                                     # only the leaf: no intermediate
            fh.write(leaf[0].public_bytes(serialization.Encoding.PEM))
        with open(key_pem, "wb") as fh:
            fh.write(leaf[1].private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        with open(root_pem, "wb") as fh:
            fh.write(root[0].public_bytes(serialization.Encoding.PEM))

        class Archive(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Length", "7")
                self.end_headers()
                self.wfile.write(b"archive")

            def log_message(self, *a):
                pass
        tls = http.server.HTTPServer(("127.0.0.1", 0), Archive)
        sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        sctx.load_cert_chain(cert_pem, key_pem)
        tls.socket = sctx.wrap_socket(tls.socket, server_side=True)
        threading.Thread(target=tls.serve_forever, daemon=True).start()
        url = f"https://localhost:{tls.server_port}/a.tgz"
        try:
            with mock_no_proxy():
                with self.assertRaises(Exception):                            # the root alone: chain incomplete
                    urllib.request.urlopen(url, context=ssl.create_default_context(cafile=root_pem), timeout=10)
                log = []
                ctx = IL.issuer_context("localhost", tls.server_port, log.append, cafile=root_pem)
                with urllib.request.urlopen(url, context=ctx, timeout=10) as r:
                    self.assertEqual(r.read(), b"archive")
                self.assertIn("fetching the issuing certificate", log[0])
        finally:
            tls.shutdown()
            plain.shutdown()

    def test_paths_on_another_drive_are_shown_whole(self):
        """Windows: os.path.relpath fails between drives (the CI's temp folder on C:, the checkout on D:)."""
        from unittest import mock
        with mock.patch.object(IL.os.path, "relpath", side_effect=ValueError("path is on mount 'C:', start on mount 'D:'")):
            self.assertEqual(IL.shown_path("C:/Temp/pseudo/sources/x.json"), "C:/Temp/pseudo/sources/x.json")
        self.assertEqual(IL.shown_path(os.path.join(os.getcwd(), "deploy", "pseudo", "sources", "x.json")),
                         os.path.join("deploy", "pseudo", "sources", "x.json"))

    def test_offline_needs_the_archives(self):
        with self.assertRaises(IL.InstallError):
            IL.install(["sssp-efficiency"], os.path.join(self.tmp, "x"), IL.Getter(os.path.join(self.tmp, "none")),
                       log=lambda m: None)

    def test_libraries(self):
        libs = {d["name"]: d for d in self.lib.libraries()}
        self.assertEqual(list(libs)[:2], ["SSSP 1.3.0 PBE efficiency", "SSSP 1.3.0 PBE precision"])
        self.assertEqual(libs["PseudoDojo 0.4 PBE FR standard"]["relativistic"], "full")
        self.assertEqual(libs["SSSP 1.3.0 PBE precision"]["accuracy"], "precision")
        self.assertEqual(libs["PseudoDojo 0.4 PBE SR standard"]["levels"], ["high", "low", "normal"])
        self.assertNotIn("Ce", libs["PseudoDojo 0.4 PBE SR standard"]["elements"])
        self.assertEqual(self.lib.default_library("efficiency"), "SSSP 1.3.0 PBE efficiency")
        self.assertEqual(self.lib.default_library("precision"), "SSSP 1.3.0 PBE precision")
        self.assertEqual(self.lib.options("Bi", library="PseudoDojo 0.4 PBE SR standard")[0].file, "Bi.dojo04-pbe-sr.upf")
        self.assertEqual(self.lib.options("Bi", "soc", library="SSSP 1.3.0 PBE efficiency")[0].file,
                         "Bi.dojo04-pbe-fr.upf")

    def test_protocols(self):
        r, notes = L.apply_protocol(recipe(), self.lib, "balanced")
        self.assertEqual({k: v["pseudo"] for k, v in r["species"].items()},
                         {"Bi": "Bi.pbe-eff-test.UPF", "Se": "Se.pbe-eff-test.UPF"})
        self.assertEqual(r["cutoffs"], {"ecutwfc": 45, "ecutrho": 360})                   # the larger of Bi 45 / Se 40
        self.assertEqual(r["protocol"], {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"})
        self.assertEqual(r["scf"]["kmesh"], Q.auto_kmesh(Q.cell_vectors({"ibrav": 0, "vectors": [[5, 0, 0], [0, 5, 0], [0, 0, 5]]}), 0.2))
        self.assertEqual((r["occupations"]["degauss"], r["electrons"]["conv_thr"]), (0.01, 1e-9))
        self.assertEqual(notes, [])
        norm, issues = Q.normalize(r)
        self.assertFalse([i for i in issues if i.level == "error"], issues)
        self.assertEqual(norm["protocol"]["library"], "SSSP 1.3.0 PBE efficiency")
        p, _ = L.apply_protocol(recipe(), self.lib, "precise")
        self.assertEqual(p["species"]["Bi"]["pseudo"], "Bi.pbe-pre-test.UPF")
        self.assertEqual(p["cutoffs"]["ecutwfc"], 66)                                    # 55 x 1.2 (no "high" level)
        self.assertEqual(p["electrons"]["conv_thr"], 1e-10)
        self.assertGreater(p["scf"]["kmesh"][0], r["scf"]["kmesh"][0])
        f, _ = L.apply_protocol(recipe(), self.lib, "fast", "PseudoDojo 0.4 PBE SR standard")
        self.assertEqual(f["species"]["Se"]["pseudo"], "Se.dojo04-pbe-sr.upf")
        self.assertEqual(f["cutoffs"], {"ecutwfc": 70, "ecutrho": 280})                  # low hints: Se 35 Ha
        self.assertEqual(f["occupations"]["degauss"], 0.02)
        h, _ = L.apply_protocol(recipe(), self.lib, "precise", "PseudoDojo 0.4 PBE SR standard")
        self.assertEqual(h["cutoffs"]["ecutwfc"], 86)                                    # high hint 43 Ha, no x 1.2
        with self.assertRaises(ValueError):
            L.apply_protocol(recipe(), self.lib, "extreme")
        with self.assertRaises(ValueError):
            L.apply_protocol(recipe(), self.lib, "fast", "GBRV")

    def test_spin_orbit_and_missing_elements(self):
        r, notes = L.apply_protocol(recipe("soc"), self.lib, "balanced")
        self.assertEqual(r["species"]["Bi"]["pseudo"], "Bi.dojo04-pbe-fr.upf")
        self.assertTrue(any("spin-orbit needs a fully relativistic file" in n for n in notes), notes)
        issues = Q.check_recipe(r, pseudos=self.lib)
        self.assertFalse([i for i in issues if i.code.startswith("pseudo.") and i.level == "error"], issues)
        c, notes = L.apply_protocol(recipe(elements=("Ce", "O")), self.lib, "balanced", "PseudoDojo 0.4 PBE SR standard")
        self.assertEqual(c["species"]["O"]["pseudo"], "O.dojo04-pbe-sr.upf")
        self.assertEqual(c["species"]["Ce"]["pseudo"], "Ce.pbe-eff-test.UPF")
        self.assertIn("Ce: not in PseudoDojo 0.4 PBE SR standard; Ce.pbe-eff-test.UPF (SSSP 1.3.0 PBE efficiency) "
                      "is used", notes)

    def test_fully_relativistic_files_without_spin_orbit(self):
        # pw.x 7.x stops on a fully relativistic file with no or collinear spin ("need spin-orbit calc.")
        fr = "PseudoDojo 0.4 PBE FR standard"
        for spin in ("none", "collinear"):
            self.assertEqual(self.lib.options("Bi", spin, library=fr)[0].file, "Bi.dojo04-pbe-sr.upf")
            r, _ = L.apply_protocol(recipe(spin), self.lib, "balanced", fr)
            self.assertEqual(r["species"]["Bi"]["pseudo"], "Bi.dojo04-pbe-sr.upf")
            r["species"]["Bi"]["pseudo"] = "Bi.dojo04-pbe-fr.upf"
            bad = [i for i in Q.check_recipe(r, pseudos=self.lib) if i.code == "pseudo.relativistic_without_soc"]
            self.assertEqual([i.level for i in bad], ["error"])
            self.assertEqual(bad[0].message, "pw.x needs spin-orbit coupling for this fully relativistic file "
                             "(Bi.dojo04-pbe-fr.upf); use the scalar-relativistic one: Bi.dojo04-pbe-sr.upf")
        note = [o.notes for o in self.lib.options("Bi", "collinear") if o.file == "Bi.dojo04-pbe-fr.upf"][0]
        self.assertTrue(any("only for spin-orbit" in n for n in note), note)
        self.assertEqual(self.lib.options("Bi", "soc", library=fr)[0].file, "Bi.dojo04-pbe-fr.upf")
        r = recipe("noncollinear")
        r["species"]["Bi"]["pseudo"] = "Bi.dojo04-pbe-fr.upf"                  # non-collinear: pw.x averages it
        self.assertEqual([i.level for i in Q.check_recipe(r, pseudos=self.lib)
                          if i.code == "pseudo.relativistic_without_soc"], ["note"])

    def test_users_own_files(self):
        own = os.path.join(self.tmp, "own")
        os.makedirs(own, exist_ok=True)
        good = os.path.join(own, "Bi.mine.upf")
        with open(good, "w") as fh:
            fh.write(upf_text("Bi", "NC", "full", 15.0, 50.0, 200.0, WFC["Bi"]))
        clash = os.path.join(own, "Bi.dojo04-pbe-sr.upf")
        shutil.copy(good, clash)
        bad = os.path.join(own, "Junk.upf")
        with open(bad, "w") as fh:
            fh.write("not a pseudopotential\n")
        big = os.path.join(own, "Big.upf")
        with open(big, "wb") as fh:
            fh.write(b"0" * (L.USER_FILE_MAX_BYTES + 1))
        ext = self.lib.extended([good, clash, bad, big])
        self.assertIn("Bi.mine.upf", ext)
        self.assertNotIn("Bi.mine.upf", self.lib)                                       # the library itself is unchanged
        self.assertEqual(set(ext.user_problems), {"Bi.dojo04-pbe-sr.upf", "Junk.upf", "Big.upf"})
        self.assertIn("rename yours", ext.user_problems["Bi.dojo04-pbe-sr.upf"])
        self.assertIn("at most 10 MB", ext.user_problems["Big.upf"])
        mine = [o for o in ext.options("Bi", "soc") if o.file == "Bi.mine.upf"][0]
        self.assertEqual((mine.source, mine.ecutwfc), ("your file", 50.0))
        r = recipe("soc")
        r["species"]["Bi"]["pseudo"] = "Bi.mine.upf"
        r["species"]["Se"]["pseudo"] = "Se.dojo04-pbe-fr.upf"
        self.assertFalse([i for i in Q.check_recipe(r, pseudos=ext) if i.level == "error" and i.code.startswith("pseudo")])
        self.assertTrue([i for i in Q.check_recipe(r, pseudos=self.lib) if i.code == "pseudo.unknown"])


if __name__ == "__main__":
    unittest.main()
