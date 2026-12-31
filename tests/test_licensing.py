# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's licence (AGPL-3.0-or-later) and copyright notice, from one place (prayoga_branding):

* LICENSE is the GNU AGPL version 3 text, unchanged (also beside the `prayoga` meta package);
* the package metadata, web/package.json, the Docker images' labels, the web constants and branding.json say the
  same SPDX identifier, notice and source URL as prayoga_branding."""
import hashlib
import json
import os
import re

import _paths
import prayoga_branding as B

ROOT = _paths.ROOT
AGPL3_MD5 = "eb1e647870add0502f8f010b19de32af"       # https://www.gnu.org/licenses/agpl-3.0.txt


def read(rel):
    with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def test_license_is_the_agpl3_text():
    for rel in ("LICENSE", "packaging/meta-prayoga/LICENSE"):
        with open(os.path.join(ROOT, *rel.split("/")), "rb") as fh:
            data = fh.read().replace(b"\r\n", b"\n")
        assert hashlib.md5(data).hexdigest() == AGPL3_MD5, rel
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in read("LICENSE")


def test_the_constants():
    assert B.LICENSE_SPDX == "AGPL-3.0-or-later"
    assert B.COPYRIGHT_NOTICE == f"Copyright (C) {B.COPYRIGHT_YEAR} {B.COPYRIGHT_HOLDER}"
    from prayoga_tb import branding
    assert (branding.LICENSE_SPDX, branding.COPYRIGHT_NOTICE, branding.SOURCE_URL) == \
        (B.LICENSE_SPDX, B.COPYRIGHT_NOTICE, B.SOURCE_URL)


def test_package_metadata():
    for rel in ("pyproject.toml", "packaging/meta-prayoga/pyproject.toml"):
        m = re.search(r'^license = "([^"]+)"', read(rel), re.M)
        assert m and m.group(1) == B.LICENSE_SPDX, rel
        assert re.search(r'^license-files = \["LICENSE"\]', read(rel), re.M), rel
    assert json.loads(read("web/package.json"))["license"] == B.LICENSE_SPDX


def test_image_labels():
    for rel, n in (("server/Dockerfile", 2), ("web/Dockerfile", 1)):
        assert re.findall(r'org\.opencontainers\.image\.licenses="([^"]*)"', read(rel)) == [B.LICENSE_SPDX] * n, rel


def test_web_constants():
    ts = read("web/src/lib/branding.ts")
    for name, value in (("LICENSE_SPDX", B.LICENSE_SPDX), ("COPYRIGHT_NOTICE", B.COPYRIGHT_NOTICE),
                        ("SOURCE_URL", B.SOURCE_URL)):
        m = re.search(rf'export const {name} = "([^"]+)";', ts)
        assert m and m.group(1) == value, name
    j = json.loads(read("web/public/branding.json"))
    assert (j["license"], j["copyright"], j["source"]) == (B.LICENSE_SPDX, B.COPYRIGHT_NOTICE, B.SOURCE_URL)


def test_license_sections_and_source_links():
    """README, the core package's PyPI page and the about page say the licence with the network-use clause and link
    the source; the about page's footer links it too."""
    readme = read("README.md")
    assert "## License" in readme and B.COPYRIGHT_NOTICE in readme and B.LICENSE_SPDX in readme
    assert "section 13" in readme and B.SOURCE_URL in readme
    core = read("docs/CORE_PACKAGE.md")
    assert "## License" in core and B.COPYRIGHT_NOTICE in core and B.SOURCE_URL in core
    about = read("web/public/about.html")
    assert 'id="license"' in about and "section 13 of the AGPL" in about
    assert f'id="source-link" href="{B.SOURCE_URL}"' in about and B.COPYRIGHT_NOTICE in about
    footer = about[about.index('<footer id="contact">'):]
    assert f'href="{B.SOURCE_URL}"' in footer and ">Source code</a>" in footer


LICENSE_TEXTS = {"GPL-2.0.txt": "b234ee4d69f5fce4486a80fdaf4a4263", "GPL-3.0.txt": "1ebbd3e34237af26da5dc08a4e440464",
                 "MPL-2.0.txt": "815ca599c9df247a0c7f619bab123dad",
                 "CC-BY-4.0.txt": "9b33bbd06fb58995fb0e299cd38d1838"}       # the data (DATA_LICENSE.md)


def test_notices_per_image():
    """Each image carries PRAYOGA's LICENSE and its own third-party notices under /usr/share/doc/prayoga/ and builds
    its package lists; the QE worker adds Quantum ESPRESSO's and Wannier90's licences and the written source offer."""
    server, web = read("server/Dockerfile"), read("web/Dockerfile")
    for df in (server, web):
        assert "COPY LICENSE /usr/share/doc/prayoga/LICENSE" in df
    assert "COPY deploy/notices/server.md /usr/share/doc/prayoga/THIRD_PARTY_NOTICES.md" in server
    assert "inventory.py > /usr/share/doc/prayoga/python-packages.md" in server
    assert "--conda /opt/qe > /opt/qe/share/doc/prayoga/conda-packages.md" in server
    assert "COPY deploy/notices/qe-worker.md /usr/share/doc/prayoga/QE_NOTICES.md" in server
    assert "COPY deploy/notices/licenses/ /usr/share/doc/prayoga/licenses/" in server
    assert "COPY deploy/notices/web.md /usr/share/doc/prayoga/THIRD_PARTY_NOTICES.md" in web
    assert "npm_inventory.mjs package-lock.json --texts > /web/npm-licenses.md" in web
    for name in ("server.md", "qe-worker.md", "web.md"):
        text = read(f"deploy/notices/{name}")
        assert B.COPYRIGHT_NOTICE in text and B.SOURCE_URL in text and "or (at your option) any later version" in text
    qe = read("deploy/notices/qe-worker.md")
    assert "Written offer" in qe and "section 3(b)" in qe and "support@prayoga-qp.in" in qe
    assert "qe-7.5" in qe and "v3.1.0" in qe and "wannier90-3.1.0-mpi.patch" in qe and "libxc-6.2.2" in qe
    assert "Cinzel" in read("deploy/notices/server.md") and "SIL Open Font License" in read("THIRD_PARTY_NOTICES.md")
    notices = read("deploy/notices/server.md")              # WannierBerri: only in prayoga-wb, a separate program
    assert "prayoga-wb (PRAYOGA's WannierBerri program, the same version as PRAYOGA)" in notices and "GPL-2.0-or-later" in notices and "/src/wbdriver" in notices
    assert "WannierBerri 26.11" in notices and "without irrep" in notices and "open point" not in notices
    for name, md5 in LICENSE_TEXTS.items():
        with open(os.path.join(ROOT, "deploy", "notices", "licenses", name), "rb") as fh:
            assert hashlib.md5(fh.read().replace(b"\r\n", b"\n")).hexdigest() == md5, name


def test_queue_is_valkey():
    """The queue service runs Valkey (BSD-3-Clause), not Redis 7.4+ (RSALv2 / SSPLv1 / AGPL-3.0)."""
    import yaml
    for rel in ("deploy/docker-compose.yml", "deploy/docker-compose.local.yml"):
        svc = yaml.safe_load(read(rel))["services"]["redis"]
        assert svc["image"].startswith("valkey/valkey:8"), rel
        assert "valkey-cli" in svc["healthcheck"]["test"], rel
