# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Small stand-in UPF files (headers only) for the Quantum ESPRESSO library and runner tests."""
import os

# file name -> (element, type, relativistic, z_valence, wfc_cutoff, rho_cutoff, [(label, l), ...])
UPF = {
    "C.rel-pbe-n-kjpaw_psl.1.0.0.UPF": ("C", "PAW", "full", 4.0, 40.0, 326.0, [("2S", 0), ("2P", 1)]),
    "C.pbe-n-kjpaw_psl.1.0.0.UPF": ("C", "PAW", "scalar", 4.0, 40.0, 326.0, [("2S", 0), ("2P", 1)]),
    "B.pbe-n-kjpaw_psl.1.0.0.UPF": ("B", "PAW", "scalar", 3.0, 35.0, 200.0, [("2S", 0), ("2P", 1)]),
    "N.pbe-n-kjpaw_psl.1.0.0.UPF": ("N", "PAW", "scalar", 5.0, 40.0, 320.0, [("2S", 0), ("2P", 1)]),
    "Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf": ("Ce", "PAW", "scalar", 12.0, 0.0, 0.0,
                                                             [("6S", 0), ("5D", 2), ("4F", 3)]),
    "O.paw.pbe.z_6.ld1.psl.v0.1.upf": ("O", "PAW", "scalar", 6.0, 0.0, 0.0, [("2S", 0), ("2P", 1)]),
    "Ce.pbe-spdn-rrkjus.UPF": ("Ce", "US", "scalar", 12.0, 45.0, 360.0, [("6S", 0), ("5D", 2)]),
    "C.pbe-nc-nowfc.UPF": ("C", "NC", "scalar", 4.0, 60.0, 240.0, []),
}


def upf_text(element, ptype, rel, z, wc, rc, wfc):
    chi = "\n".join(f'<PP_CHI.{i} type="real" size="10" label="{lab}" l="{l}" occupation="1.0">\n0.0\n'
                    f'</PP_CHI.{i}>' for i, (lab, l) in enumerate(wfc, 1))
    return (f'<UPF version="2.0.1">\n<PP_INFO>\n stand-in for tests\n</PP_INFO>\n<PP_HEADER generated="test"\n'
            f' element="{element}" pseudo_type="{ptype}" relativistic="{rel}" has_so="{"T" if rel == "full" else "F"}"\n'
            f' functional="SLA  PW   PBX  PBC" z_valence="{z:.15E}" wfc_cutoff="{wc:.15E}" rho_cutoff="{rc:.15E}"\n'
            f' number_of_wfc="{len(wfc)}"/>\n<PP_PSWFC>\n{chi}\n</PP_PSWFC>\n</UPF>\n')


def make_library(folder, names=None):
    os.makedirs(folder, exist_ok=True)
    for name, spec in UPF.items():
        if names is None or name in names:
            with open(os.path.join(folder, name), "w") as fh:
                fh.write(upf_text(*spec))
    return folder
