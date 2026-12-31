# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Build the spin-texture illustrative projects (examples/dft/dft-spin-*/) from the export of their runs
(tools/dft_pilot/export_spin_examples.py -> build/spin-examples.zip):

    python tools/dft_pilot/make_spin_examples.py build/spin-examples.zip [--out examples/dft]

Three projects: the valleys of a monolayer and the broken mirror of Janus MoSSe; bilayers whose stacking decides
whether the spin is defined state by state; the bulk Rashba splitting of BiTeI. Each folder holds the run it shows at
the top and the others in sub-folders (example.json "runs"); every file over 200 kB gzipped; the projections kept for
the run shown only (weights to 4 places); the spin texture (qe_spin_texture.json, written as format version 2:
sigma = 2 x bands.x's spin) and bands.x's files qe_spin.1-3 with every run; example.json and GUIDE.md from the text
below with the numbers the run script read (spin_examples.json).
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import zipfile

GZIP_ABOVE = 200_000
RUN_FILES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "provenance.json",
             "qe_spin_texture.json", "qe_spin.1", "qe_spin.2", "qe_spin.3")
TITLES = {"wse2_mono": "WSe2 monolayer", "mosse_janus": "Janus MoSSe monolayer",
          "mos2_bi3r": "MoS2 bilayer, 3R stacking", "mos2_bi2h": "MoS2 bilayer, 2H stacking",
          "wse2_bi2h": "WSe2 bilayer, 2H stacking", "bitei": "BiTeI (bulk)",
          "bitei_map": "BiTeI: spin map around A (41 × 41)"}

PROJECTS = {
    "valleys": {
        "id": "dft-spin-valleys", "order": 16, "seeds": ["wse2_mono", "mosse_janus"],
        "name": "Spin texture: locked valleys and a broken mirror",
        "material": "WSe2 monolayer and Janus MoSSe monolayer (3 atoms each), spin-orbit coupling, bands.x spin texture",
        "speciality": ["2D", "Spin texture", "Spin-orbit coupling", "Valleys", "Rashba", "Janus"],
        "summary": "Colour the bands by their spin: in WSe2 the spin of the top valence band points up at K and down "
                   "at K′ and never tilts out of the axis; in Janus MoSSe, with different atoms above and below the "
                   "metal, the spin tilts into the plane.",
        "experiment_text": "spin-valley locking in WSe2 monolayers (valley-selective circular dichroism; A - B exciton "
                           "splitting about 0.43 eV); Janus MoSSe made by replacing the top S layer of MoS2 with Se "
                           "(Lu et al. 2017; Zhang et al. 2017), its Rashba splitting predicted from the built-in "
                           "field",
        "tries": [{"id": "kmesh", "title": "A denser k-mesh (18 × 18 × 1)", "about": "Do σz at K and the in-plane spin "
                   "of Janus MoSSe depend on the SCF mesh? (They should not.)", "change": {"set": {"scf.kmesh": [18, 18, 1]}}},
                  {"id": "strain", "title": "2 % larger (all lengths × 1.02)", "about": "Stretching changes the band "
                   "energies but not the symmetry: the spin at K stays locked to ±z.", "change": {"scale": 1.02}}],
    },
    "bilayers": {
        "id": "dft-spin-bilayers", "order": 17, "seeds": ["mos2_bi3r", "mos2_bi2h", "wse2_bi2h"],
        "name": "Spin texture of bilayers: stacking decides",
        "material": "MoS2 bilayers in 3R and 2H stacking, WSe2 bilayer in 2H stacking (6 atoms each), spin-orbit "
                    "coupling, bands.x spin texture",
        "speciality": ["2D", "Spin texture", "Stacking", "Inversion symmetry", "Hidden spin", "Valleys"],
        "summary": "Two layers stacked without an inversion centre (3R) keep a spin-polarised K valley; stacked with "
                   "one (2H), every band is a degenerate pair and the spin of a single state is not defined - shown "
                   "grey, which is not the same as no spin.",
        "experiment_text": "spin-resolved photoemission: spin-split, spin-polarised valence bands at K in 3R MoS2 "
                           "(Suzuki et al., Nat. Nanotech. 2014); in 2H WSe2 a spin polarisation locked to each layer "
                           "although the bands are degenerate - the hidden spin (Riley et al., Nat. Phys. 2014)",
        "tries": [{"id": "kmesh", "title": "A denser k-mesh (18 × 18 × 1)", "about": "The degeneracy of 2H is exact by "
                   "symmetry and the polarisation of 3R does not depend on the mesh.", "change": {"set": {"scf.kmesh": [18, 18, 1]}}},
                  {"id": "dos", "title": "With the density of states", "about": "Which layer's Mo d and S p states make "
                   "the split bands.", "change": {"dos": True}}],
    },
    "rashba": {
        "id": "dft-spin-rashba", "order": 18, "seeds": ["bitei", "bitei_map"],
        "name": "Spin texture: the giant Rashba splitting of BiTeI",
        "material": "BiTeI, bulk (3 atoms, P3m1, experimental structure), spin-orbit coupling, bands.x spin texture",
        "speciality": ["Bulk", "Spin texture", "Rashba", "Polar crystal", "Spin-orbit coupling"],
        "summary": "A polar layered crystal with heavy atoms: its conduction band splits into two spin-polarised "
                   "branches shifted away from A, with the spin lying in the plane and winding around A - the "
                   "largest bulk Rashba splitting known.",
        "experiment_text": "angle-resolved photoemission (Ishizaka et al., Nat. Mater. 2011): a Rashba parameter "
                           "α_R about 3.8 eV Å, E_R about 0.10 eV, the minimum k_R about 0.052 1/Å from A; the spin "
                           "texture confirmed by spin-resolved photoemission",
        "tries": [{"id": "pressure", "title": "1.5 % smaller (all lengths × 0.985)", "about": "Under pressure the gap of "
                   "BiTeI closes and reopens inverted - a topological transition near 2-3 GPa (Bahramy et al. 2012); "
                   "watch the Rashba branches and the gap at A.", "change": {"scale": 0.985}},
                  {"id": "dos", "title": "With the density of states", "about": "The Bi p character of the Rashba "
                   "branches.", "change": {"dos": True}}],
    },
}


def upgraded(data: bytes) -> bytes:
    """A version-1 texture (bands.x's s = sigma / 2 under the names sx, sy, sz) as version 2 (sigma)."""
    t = json.loads(data)
    if int(t.get("version") or 1) == 1:
        for c in ("sx", "sy", "sz"):
            t[c] = [[round(2 * v, 3) for v in row] for row in t[c]]
        t.update(version=2, sigma_precision=0.002, sigma_from="2 x bands.x's spin s (units of hbar)")
    t["job_id"] = None
    return json.dumps(t, separators=(",", ":")).encode()


def round_projections(data: bytes, decimals: int = 4) -> bytes:
    out = []
    for ln in data.decode("utf-8", "replace").split("\n"):
        p = ln.split()
        if len(p) == 3 and p[0].isdigit() and p[1].isdigit():
            try:
                out.append(f"{int(p[0]):8d}{int(p[1]):8d}{float(p[2]):20.{decimals}f}")
                continue
            except ValueError:
                pass
        out.append(ln)
    return "\n".join(out).encode()


def check_line(key, n):
    """'OK: ...' or 'CHECK: ...' from the run script's numbers (n: seed -> numbers)."""
    if key == "valleys":
        w, j = n.get("wse2_mono") or {}, n.get("mosse_janus") or {}
        if not w or not j:
            return "-"
        good = abs(w["sz_vbm_K"]) >= 0.9 and w["sz_vbm_K"] * w["sz_vbm_Kp"] < 0 and w["inplane_max_edges"] <= 0.02 \
            and j["inplane_max_edges"] >= 0.05
        return (f"{'OK' if good else 'CHECK'}: WSe2's top valence state has σz {w['sz_vbm_K']:+.3f} at K and "
                f"{w['sz_vbm_Kp']:+.3f} at K′, no in-plane spin ({w['inplane_max_edges']:.3f}), the valence pair at K "
                f"split by {w['vb_split_K_eV']:.3f} eV (A - B excitons 0.43 eV); Janus MoSSe's band-edge spin tilts "
                f"into the plane (up to {j['inplane_max_edges']:.2f})")
    if key == "bilayers":
        r, m, w = (n.get(s) or {} for s in ("mos2_bi3r", "mos2_bi2h", "wse2_bi2h"))
        if not (r and m and w):
            return "-"
        good = r["rule"] != "PT" and abs(r["sz_vbm_K"]) >= 0.8 and m["rule"] == "PT" and w["rule"] == "PT"
        return (f"{'OK' if good else 'CHECK'}: 3R MoS2 keeps a spin-polarised K valley (the two highest valence "
                f"states σz {r['sz_vbm_K']:+.3f} and {r['sz_vb2_K']:+.3f}, opposite at K′); in 2H MoS2 and 2H WSe2 "
                f"every state is in a degenerate pair (inversion × time reversal)")
    b = (n.get("bitei") or {}).get("rashba") or {}
    if not b:
        return "-"
    good = [s for s in b.values() if s.get("alpha_eVA") and 2.5 <= s["alpha_eVA"] <= 5.5 and s["inplane"] >= 0.3]
    w = list(((n.get("bitei_map") or {}).get("winding") or {}).values())
    if w:
        good = good if None not in w and len(w) == 2 and w[0] * w[1] < 0 and min(abs(v) for v in w) >= 0.7 else []
    ah, al = b.get("A-H") or {}, b.get("A-L") or {}
    return (f"{'OK' if good else 'CHECK'}: α_R = 2 E_R / k_R of the conduction band {ah.get('alpha_eVA')} eV Å towards "
            f"H and {al.get('alpha_eVA')} eV Å towards L (E_R {1000 * (ah.get('E_R_eV') or 0):.0f} meV, k_R "
            f"{ah.get('k_R_inv_A')} 1/Å); experiment 3.8 eV Å, 0.10 eV, 0.052 1/Å; the spin there in the plane"
            + (f"; the spin map: the two branches wind opposite ways ({w[0]:+.2f}, {w[1]:+.2f})" if w else ""))


def guide(key, meta, n, gaps, runs):
    L = [f"# {meta['name']}", "", meta["summary"], "", "## What was run", ""]
    for r in runs:
        L.append(f"- **{r['title']}** ({r['atoms']} atoms){': gap ' + format(r['gap'], '.3f') + ' eV' if r.get('gap') is not None else ''}")
    L += ["", "All with spin-orbit coupling (PseudoDojo's fully relativistic files) and the spin texture switched on: "
          "after the bands run, bands.x writes ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ of every state along the path. The structures are "
          "experimental (or, for Janus MoSSe, between MoS2 and MoSe2), not relaxed.", "",
          "## Against experiment", "", f"Experiment: {meta['experiment_text']}.", "",
          f"This project: {check_line(key, n)}.", "", "## What it shows", ""]
    if key == "valleys":
        w, j = n.get("wse2_mono") or {}, n.get("mosse_janus") or {}
        L += ["- **Spin-valley locking.** The top valence state of WSe2 has σz = "
              f"{w.get('sz_vbm_K', 0):+.3f} at K and {w.get('sz_vbm_Kp', 0):+.3f} at K′: fully polarised, and opposite "
              "in the two valleys, as time reversal demands (E(k, ↑) = E(−k, ↓)). The state just below it at K has "
              f"σz {w.get('sz_vb2_K', 0):+.3f}: the pair at K is split by spin, by {w.get('vb_split_K_eV', 0):.3f} eV. "
              "Circularly polarised light of one handedness excites one valley only.",
              f"- **No in-plane spin in WSe2** (at most {w.get('inplane_max_edges', 0):.3f} at the band edges). The "
              "metal plane is a mirror plane of the monolayer; a spin, being an axial vector, survives that mirror only "
              "when it points along z. The grey points on the path are degenerate pairs - at Γ and M (time reversal) "
              f"and along Γ-M - {100 * w.get('marked_fraction', 0):.0f} % of the states, whose spin is not defined "
              "state by state.",
              f"- **Janus MoSSe breaks the mirror**: S below, Se above. The spin now tilts into the plane - up to "
              f"{j.get('inplane_max_edges', 0):.2f} in a band-edge state, most where two nearly degenerate conduction "
              "bands near K and K′ mix. The built-in field along z adds a Rashba term (spin perpendicular to k) to "
              f"the valley splitting, which stays ({j.get('vb_split_K_eV', 0):.3f} eV at K, between MoS2's and MoSe2's).",
              "", "## Lessons", "",
              "- ⟨σ⟩ of a state is a number between −1 and 1 along each axis; |⟨σ⟩| close to 1 means a pure spin state. "
              "bands.x itself writes the spin in units of ħ (half of σ); PRAYOGA stores σ.",
              "- Grey is not zero: a degenerate pair can be mixed freely, so its states have no spin of their own, but "
              "the pair as a whole still carries spin information (its hidden spin)."]
    elif key == "bilayers":
        r, m, w = (n.get(s) or {} for s in ("mos2_bi3r", "mos2_bi2h", "wse2_bi2h"))
        L += ["- **3R: the K valley stays spin-polarised.** The two highest valence states at K have σz "
              f"{r.get('sz_vbm_K', 0):+.3f} and {r.get('sz_vb2_K', 0):+.3f} - both the same spin, one from each layer, "
              f"{r.get('vb_split_K_eV', 0) * 1000:.0f} meV apart (the two layers are not equivalent in the polar group "
              "P3m1). At K′ the signs reverse. This is what spin-resolved photoemission sees on 3R MoS2.",
              f"- **2H: every state grey.** With an inversion centre (P-3m1) and time reversal, each band is a "
              f"degenerate pair at every k ({100 * m.get('marked_fraction', 0):.0f} % of the states in MoS2, "
              f"{100 * w.get('marked_fraction', 0):.0f} % in WSe2, each pair within a fraction of a meV). The page "
              "says so above the plot. The spin of "
              "one state is then not defined: any mixture of the two is an equally good state, and their spins add "
              "to zero.",
              "- **Hidden spin.** Yet each layer of 2H WSe2 on its own is a WSe2 monolayer with locked valleys, and "
              "photoemission, which looks mostly at the top layer, sees its spin polarisation (Riley et al. 2014). "
              "Making it visible needs the 2 × 2 spin matrix of each pair, including the cross terms between the two "
              "states, projected on the layers - which bands.x does not write; the Wannier route (.spn) will.",
              "", "## Lessons", "",
              "- The same layers, stacked two ways: inversion symmetry, not the chemistry, decides whether the spin "
              "of a single band is defined.",
              "- The layers sit at each polytype's bulk spacing (6.15 Å in 2H, 6.12 Å in 3R): PBE alone hardly binds "
              "them, and relaxing would need a van der Waals correction."]
    else:
        b = (n.get("bitei") or {}).get("rashba") or {}
        ah, al = b.get("A-H") or {}, b.get("A-L") or {}
        mp = n.get("bitei_map") or {}
        L += ["| Towards | k_R (1/Å) | E_R (meV) | α_R (eV Å) | in-plane ⟨σ⟩ | ⟨σz⟩ |", "| --- | --- | --- | --- | --- | --- |"]
        for name, s in (("H", ah), ("L", al)):
            if s:
                L.append(f"| {name} | {s.get('k_R_inv_A')} | {1000 * (s.get('E_R_eV') or 0):.0f} | {s.get('alpha_eVA')} | "
                         f"{s.get('inplane')} | {s.get('sz')} |")
        L += ["| Experiment | 0.052 | 100 | 3.8 | | |", "",
              "- **The Rashba picture.** BiTeI is polar: Bi, Te and I stack along c without an inversion centre, so "
              "a strong field acts along z, and the heavy Bi gives a strong spin-orbit coupling. The conduction band "
              "near A splits into two branches E±(k) = ħ²k²/2m ± α_R k: their minima move away from A by k_R, "
              "E_R below the crossing at A, with α_R = 2 E_R / k_R.",
              f"- **This run:** α_R {ah.get('alpha_eVA')} - {al.get('alpha_eVA')} eV Å, against 3.8 from photoemission. "
              "PBE at the experimental structure overestimates E_R and k_R a little (the gap is too small, so the "
              "bands repel less) but gets the size of the effect, the largest bulk Rashba splitting known.",
              f"- **The spin lies in the plane** (⟨σz⟩ about {ah.get('sz', 0)}) and turns with k: opposite on the two "
              f"branches, perpendicular to k. |⟨σ⟩| is only about {ah.get('inplane')}: with spin-orbit coupling this "
              "strong, a state is a mixture of spin up and spin down on different orbitals, and its net spin is well "
              "below 1.",
              "- At A itself the branches cross (A is a time-reversal invariant point): those states are a Kramers "
              "pair, grey on the plot.",
              "", "## Lessons", "",
              "- The Rashba parameter needs a fine path near A: here 60 points on each side of A, about 0.008 1/Å "
              "apart.",
              "- **The spin map** (the second run, *BiTeI: spin map around A*): a 41 × 41 grid of k-points, 0.4 1/Å "
              "on a side in the k_z = π/c plane, computed from the first run's kept SCF. In its Spin texture tab, choose "
              "an energy a little above the crossing at A"
              + (f" (the conduction bands cross there at E − E_F = {mp.get('crossing_at_A_eV', 0):+.2f} eV)" if mp else "")
              + ": two concentric circles appear, the arrows tangential and winding opposite ways on the two"
              + (f" (winding {list(mp['winding'].values())[0]:+.2f} and {list(mp['winding'].values())[1]:+.2f}: "
                 "+1 is anticlockwise, −1 clockwise)" if mp.get("winding") else "")
              + " - the picture spin-resolved photoemission draws for BiTeI. Below the crossing only the outer branch "
              "is there: a single circle."]
    L += ["", "## Where to look", "",
          "- **Spin texture** tab: the bands coloured by σz, σx, σy or the in-plane size; hover a point for its band, "
          "energy and all three components. Grey open circles are states in degenerate pairs.",
          "- **Bands** and **Projections**: the energies and the orbital character (the run shown).",
          "- **Compare**: tick these runs in the run history to overlay their bands.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "examples", "dft"))
    args = ap.parse_args(argv)
    z = zipfile.ZipFile(args.zip)
    names = set(z.namelist())
    res = json.loads(z.read("results.json"))
    numbers = {r["seed"]: r.get("numbers") or {} for r in res.get("runs", [])}
    for key, meta in PROJECTS.items():
        out = os.path.join(args.out, meta["id"])
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        main_seed = meta["seeds"][0]
        runs_meta, example_runs, main_files, gaps = [], [], [], {}
        for seed in meta["seeds"]:
            sub = "" if seed == main_seed else seed
            d = os.path.join(out, sub)
            os.makedirs(d, exist_ok=True)
            blobs = {n: z.read(f"{seed}/{n}") for n in RUN_FILES if f"{seed}/{n}" in names}
            if "qe_spin_texture.json" not in blobs:
                raise SystemExit(f"{seed}: no spin texture in the export")
            blobs["qe_spin_texture.json"] = upgraded(blobs["qe_spin_texture.json"])
            summary = json.loads(z.read(f"{seed}/summary.json"))
            recipe = json.loads(z.read(f"{seed}/recipe.json"))
            if seed != main_seed:
                blobs.pop("qe_projwfc_up", None)
                blobs.pop("qe_projwfc_down", None)
            for nm in ("qe_projwfc_up", "qe_projwfc_down"):
                if nm in blobs:
                    blobs[nm] = round_projections(blobs[nm])
            files = []
            for nm, data in blobs.items():
                if len(data) > GZIP_ABOVE:
                    with gzip.open(os.path.join(d, nm + ".gz"), "wb", compresslevel=9) as fh:
                        fh.write(data)
                    files.append(os.path.join(sub, nm + ".gz").replace("\\", "/"))
                else:
                    with open(os.path.join(d, nm), "wb") as fh:
                        fh.write(data)
                    files.append(os.path.join(sub, nm).replace("\\", "/"))
            with open(os.path.join(d, "recipe.json"), "w", encoding="utf-8") as fh:
                json.dump(recipe, fh, indent=1)
            with open(os.path.join(d, "summary.json"), "w", encoding="utf-8") as fh:
                json.dump(summary, fh, indent=1)
            gap = (summary.get("qe") or {}).get("gap_eV")
            runs_meta.append({"title": TITLES[seed], "atoms": len(recipe["structure"]["atoms"]), "gap": gap})
            if seed == main_seed:
                main_files = files
            else:
                example_runs.append({"seed": seed, "title": TITLES[seed], "recipe": f"{sub}/recipe.json",
                                     "run": f"{sub}/summary.json", "files": files})
        check = check_line(key, numbers)
        ex = {"id": meta["id"], "order": meta["order"], "name": meta["name"], "material": meta["material"],
              "speciality": meta["speciality"], "summary": meta["summary"], "seed": main_seed,
              "recipe": "recipe.json", "run": "summary.json", "files": main_files,
              "reference": f"Experiment: {meta['experiment_text']}", "check": check, "tries": meta["tries"],
              "runs": example_runs}
        with open(os.path.join(out, "example.json"), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write(guide(key, meta, numbers, gaps, runs_meta))
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
        print(f"{meta['id']}: {len(meta['seeds'])} runs, {size / 1e6:.1f} MB - {check}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
