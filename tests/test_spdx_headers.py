# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every Python, shell, TypeScript and TSX file of the repository starts with the licence header made from
prayoga_branding (SPDX-License-Identifier and the copyright notice): run python tools/licensing/headers.py to add or
update them."""
import importlib.util
import os

import _paths

spec = importlib.util.spec_from_file_location("headers", os.path.join(_paths.ROOT, "tools", "licensing", "headers.py"))
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)


def test_every_source_file_has_the_header():
    assert H.files(), "no source files found"
    bad = H.check()
    assert not bad, "no licence header (run python tools/licensing/headers.py):\n" + "\n".join(bad)


def test_the_header_goes_after_shebang_and_coding_and_replaces_an_old_one():
    import prayoga_branding as B
    src = "#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n# SPDX-License-Identifier: MIT\n# Copyright (C) 1999 X\n\"\"\"Doc.\"\"\"\n"
    out = H.fixed(src, ".py")
    assert out.splitlines() == ["#!/usr/bin/env python3", "# -*- coding: utf-8 -*-",
                                f"# SPDX-License-Identifier: {B.LICENSE_SPDX}", f"# {B.COPYRIGHT_NOTICE}", '"""Doc."""']
    assert H.has_header(out, ".py") and H.fixed(out, ".py") == out
    ts = H.fixed('/// <reference types="vite/client" />\r\nexport {};\r\n', ".ts")
    assert ts.startswith("// SPDX-License-Identifier: ") and ts.endswith("export {};\r\n") and "\r\n" in ts
    assert not H.has_header("print(1)\n", ".py")


def test_wbdriver_is_gpl():
    """wbdriver/ (the separate WannierBerri program) is GPL-2.0-or-later, everything else prayoga_branding's licence."""
    import prayoga_branding as B
    assert H.license_for("wbdriver/prayoga_wb/server.py") == "GPL-2.0-or-later"
    assert H.license_for("properties/prayoga_properties/engines/wbclient.py") == B.LICENSE_SPDX
    out = H.fixed("x = 1\n", ".py", "wbdriver/prayoga_wb/x.py")
    assert out.startswith("# SPDX-License-Identifier: GPL-2.0-or-later\n# " + B.COPYRIGHT_NOTICE)
    assert H.has_header(out, ".py", "wbdriver/prayoga_wb/x.py") and not H.has_header(out, ".py", "tb/x.py")
