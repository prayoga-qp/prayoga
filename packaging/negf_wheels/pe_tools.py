# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Read the import table and the forwarded exports of a Windows DLL / .pyd (PE file), without extra packages.

Why forwarded exports matter: conda-forge's libblas.dll / liblapack.dll on Windows are small "forwarder" DLLs
whose functions point into the real BLAS (e.g. OpenBLAS). A wheel repair tool such as delvewheel follows the
import tables only, so it copies libblas.dll but not the DLL it forwards to; Windows then refuses to load
anything that calls into libblas ("The specified module could not be found").
"""
from __future__ import annotations

import struct


class PE:
    def __init__(self, path):
        self.data = data = open(path, "rb").read()
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError(f"{path} is not a PE file")
        nsec = struct.unpack_from("<H", data, pe + 6)[0]
        opt_size = struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        self.dirs = opt + (112 if magic == 0x20B else 96)          # data directories (PE32+ / PE32)
        self.sections = [struct.unpack_from("<8sIIII", data, opt + opt_size + 40 * i) for i in range(nsec)]

    def directory(self, index):
        return struct.unpack_from("<II", self.data, self.dirs + 8 * index)       # (rva, size)

    def off(self, rva):
        for _, vsize, va, rsize, raw in self.sections:
            if va <= rva < va + max(vsize, rsize):
                return rva - va + raw
        raise ValueError(f"RVA {rva:#x} outside the sections")

    def cstr(self, rva):
        o = self.off(rva)
        return self.data[o:self.data.index(b"\0", o)].decode("ascii", "replace")


def imports(path) -> list:
    """Names of the DLLs in the import table (normal and delay-load) of ``path``."""
    pe = PE(path)
    out = []
    rva, _ = pe.directory(1)                                     # import directory: 20-byte descriptors
    if rva:
        d = pe.off(rva)
        while True:
            name_rva = struct.unpack_from("<I", pe.data, d + 12)[0]
            if not name_rva:
                break
            out.append(pe.cstr(name_rva))
            d += 20
    rva, _ = pe.directory(13)                                    # delay-load imports: 32-byte descriptors
    if rva:
        d = pe.off(rva)
        while True:
            name_rva = struct.unpack_from("<I", pe.data, d + 4)[0]
            if not name_rva:
                break
            out.append(pe.cstr(name_rva))
            d += 32
    return out


def forwarded_dlls(path) -> set:
    """DLL names that exports of ``path`` forward to ("OTHER.Function" -> "OTHER.dll")."""
    pe = PE(path)
    rva, size = pe.directory(0)
    if not rva:
        return set()
    e = pe.off(rva)
    n_funcs = struct.unpack_from("<I", pe.data, e + 20)[0]
    funcs = pe.off(struct.unpack_from("<I", pe.data, e + 28)[0])
    out = set()
    for i in range(n_funcs):
        f = struct.unpack_from("<I", pe.data, funcs + 4 * i)[0]
        if rva <= f < rva + size:                                # the "address" is a forwarder string
            target = pe.cstr(f)
            if "." in target:
                # "OTHER.Function" or "OTHER.dll.Function" (conda-forge's libblas: "openblas.dll.dgemm_")
                mod = target.rsplit(".", 1)[0]
                out.add(mod if mod.lower().endswith(".dll") else mod + ".dll")
    return out
