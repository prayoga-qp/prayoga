// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The Relaxation tab (P1): relax / vc-relax from the form, the cell block, tstress / tprnfor, the presets, and taking a
// run's relaxed structure into the next run.
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { vi } from "vitest";
import { controlFlag, fromRelaxed, relaxCellOf, relaxModeOf, relaxOf, withControlFlag, withRelaxFields, withRelaxMode, withRelaxPreset,
  withScfPreset, type Recipe } from "../../lib/qe";
import { RelaxResult } from "./DefectTools";
import { positive, RelaxationPanel, sci } from "./RelaxTools";

const SI: Recipe = {
  name: "Si", spin: "none",
  structure: { lattice: { ibrav: 2, celldm: { 1: 10.26 } }, positions: "crystal", atoms: [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]] },
  species: { Si: { pseudo: "Si.upf" } }, electrons: { conv_thr: 1e-9 },
  bands: { nbnd: "auto", path: { units: "crystal_b", points: [[0, 0, 0, 20, "G"], [0.5, 0, 0.5, 1, "X"]] } },
};

/** The panel with its recipe kept in state; `seen` gets every recipe the panel makes. */
function Harness({ start, seen }: { start: Recipe; seen: (r: Recipe) => void }) {
  const [r, setR] = useState<Recipe>(start);
  return <RelaxationPanel recipe={r} onChange={(x) => { seen(x); setR(x); }} />;
}
/** A Blob's text (jsdom's Blob has no .text()). */
const blobText = (b: Blob) => new Promise<string>((ok) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.readAsText(b); });
const wrap = (ui: React.ReactNode) => render(<MantineProvider>{ui}</MantineProvider>);

describe("lib: the relaxation of the form", () => {
  it("modes: off, relax, vc-relax - the other settings kept", () => {
    expect(relaxModeOf(SI)).toBe("off");
    const a = withRelaxMode(SI, "relax");
    expect(a.relax).toBe(true);
    expect(relaxModeOf(a)).toBe("relax");
    const b = withRelaxMode(withRelaxFields(a, { forc_conv_thr: 1e-4 }), "vc-relax");
    expect(b.relax).toEqual({ forc_conv_thr: 1e-4, cell: true });
    expect(relaxModeOf(b)).toBe("vc-relax");
    expect(withRelaxMode(b, "relax").relax).toEqual({ forc_conv_thr: 1e-4 });        // the cell dropped, the rest kept
    expect("relax" in withRelaxMode(b, "off")).toBe(false);
    expect(SI.relax).toBeUndefined();                                                // the input is not changed
  });

  it("fields and the cell block: undefined removes a field, an empty cell is true", () => {
    const r = withRelaxMode(SI, "vc-relax");
    const c = withRelaxFields(r, {}, { cell_dofree: "ibrav", press: 10 });
    expect(c.relax).toEqual({ cell: { cell_dofree: "ibrav", press: 10 } });
    expect(relaxCellOf(c)).toEqual({ cell_dofree: "ibrav", press: 10 });
    expect(withRelaxFields(c, {}, { cell_dofree: undefined, press: undefined }).relax).toEqual({ cell: true });
    expect(withRelaxFields(c, { nstep: 80 }).relax).toEqual({ nstep: 80, cell: { cell_dofree: "ibrav", press: 10 } });
    expect(withRelaxFields(withRelaxFields(c, { nstep: 80 }), { nstep: undefined }).relax).toEqual({ cell: { cell_dofree: "ibrav", press: 10 } });
    expect(relaxCellOf(withRelaxMode(SI, "relax"))).toBeNull();
  });

  it("tstress / tprnfor live in extra.control and leave no empty blocks behind", () => {
    const a = withControlFlag(SI, "tprnfor", true);
    expect(a.extra).toEqual({ control: { tprnfor: true } });
    expect(controlFlag(a, "tprnfor")).toBe(true);
    expect(controlFlag(a, "tstress")).toBe(false);
    expect("extra" in withControlFlag(a, "tprnfor", false)).toBe(false);
    const b = withControlFlag({ ...SI, extra: { control: { disk_io: "low" } } }, "tstress", true);
    expect(withControlFlag(b, "tstress", false).extra).toEqual({ control: { disk_io: "low" } });
  });

  it("presets: phonon-grade thresholds; conv_thr only tightened", () => {
    const p = withRelaxPreset(withRelaxMode(SI, "vc-relax"), "phonon");
    expect(p.relax).toEqual({ forc_conv_thr: 1e-5, etot_conv_thr: 1e-6, cell: { press_conv_thr: 0.1 } });
    expect(p.electrons.conv_thr).toBe(1e-12);
    const s = withRelaxPreset(p, "standard");                                    // standard keeps the tighter SCF
    expect(s.relax).toEqual({ forc_conv_thr: 1e-3, etot_conv_thr: 1e-4, cell: { press_conv_thr: 0.5 } });
    expect(s.electrons.conv_thr).toBe(1e-12);
    const loose = withRelaxPreset({ ...SI, electrons: { conv_thr: 1e-6 } }, "standard");   // no relax yet: it turns relax on
    expect(relaxModeOf(loose)).toBe("relax");
    expect(loose.electrons.conv_thr).toBe(2e-8);                                 // 1e-8 per atom, 2 atoms
  });

  it("the relaxed recipe for the next run: without relax, or with the run's settings", () => {
    const relaxed = { ...SI, structure: { ...SI.structure, atoms: [["Si", 0, 0, 0], ["Si", 0.251, 0.25, 0.25]] } };
    expect("relax" in fromRelaxed({ ...relaxed, relax: true })).toBe(false);
    const again = fromRelaxed(relaxed, { forc_conv_thr: 1e-5, cell: { cell_dofree: "ibrav" } });
    expect(again.relax).toEqual({ forc_conv_thr: 1e-5, cell: { cell_dofree: "ibrav" } });
    expect(again.structure.atoms[1][1]).toBe(0.251);
  });

  it("scientific numbers typed as text", () => {
    expect(positive("1e-5")).toBe(1e-5);
    expect(positive("1d-4")).toBe(1e-4);
    expect(positive("0.001")).toBe(0.001);
    expect(positive("")).toBeUndefined();
    expect(positive("-1")).toBeUndefined();
    expect(positive("abc")).toBeUndefined();
    expect(sci(1e-5)).toBe("1e-5");
    expect(sci(0.001)).toBe("0.001");
    expect(sci(0.5)).toBe("0.5");
  });
});

describe("RelaxationPanel", () => {
  it("off: only the mode and the forces / stress switches", () => {
    wrap(<Harness start={SI} seen={() => {}} />);
    expect(screen.getByTestId("relax-mode")).toBeTruthy();
    expect(screen.queryByTestId("relax-forc")).toBeNull();
    expect(screen.queryByTestId("relax-cell-block")).toBeNull();
    expect(screen.getByTestId("relax-tprnfor")).toBeTruthy();
  });

  it("vc-relax from the form: thresholds, the cell, the phonon-grade preset, tstress", () => {
    const seen = vi.fn();
    wrap(<Harness start={SI} seen={seen} />);
    fireEvent.click(screen.getByText("Atoms and cell (vc-relax)"));
    expect(seen).toHaveBeenLastCalledWith(expect.objectContaining({ relax: { cell: true } }));
    expect(screen.getByTestId("relax-cell-block")).toBeTruthy();
    const forc = screen.getByTestId("relax-forc");
    fireEvent.change(forc, { target: { value: "5e-4" } });
    fireEvent.blur(forc);
    expect(relaxOf(seen.mock.lastCall![0])).toEqual({ forc_conv_thr: 5e-4, cell: true });
    const press = screen.getByTestId("relax-press");
    fireEvent.change(press, { target: { value: "20" } });
    expect(relaxCellOf(seen.mock.lastCall![0])).toEqual({ press: 20 });
    fireEvent.click(screen.getByTestId("relax-preset-phonon"));
    const r = seen.mock.lastCall![0] as Recipe;
    expect(r.relax).toEqual({ forc_conv_thr: 1e-5, etot_conv_thr: 1e-6, cell: { press: 20, press_conv_thr: 0.1 } });
    expect(r.electrons.conv_thr).toBe(1e-12);
    expect((screen.getByTestId("relax-forc") as HTMLInputElement).value).toBe("1e-5");
    fireEvent.click(screen.getByTestId("relax-tstress"));
    expect((seen.mock.lastCall![0] as Recipe).extra).toEqual({ control: { tstress: true } });
    fireEvent.click(screen.getByText("Atoms (relax)"));
    expect(relaxOf(seen.mock.lastCall![0])).toEqual({ forc_conv_thr: 1e-5, etot_conv_thr: 1e-6 });
    expect(screen.queryByTestId("relax-cell-block")).toBeNull();
  });

  it("a bad number is shown, not written; held atoms are checked against the structure", () => {
    const seen = vi.fn();
    wrap(<Harness start={withRelaxMode(SI, "relax")} seen={seen} />);
    const forc = screen.getByTestId("relax-forc");
    fireEvent.change(forc, { target: { value: "fast" } });
    fireEvent.blur(forc);
    expect(seen).not.toHaveBeenCalled();
    expect(screen.getByText(/not a number/)).toBeTruthy();
    const fixed = screen.getByTestId("relax-fixed");
    fireEvent.change(fixed, { target: { value: "3" } });
    fireEvent.blur(fixed);
    expect(seen).not.toHaveBeenCalled();
    expect(screen.getByText("atom numbers 1 … 2")).toBeTruthy();
    fireEvent.change(fixed, { target: { value: "1" } });
    fireEvent.blur(fixed);
    expect(relaxOf(seen.mock.lastCall![0])).toEqual({ fixed: [1] });
  });

  it("a loose SCF threshold is pointed out", () => {
    wrap(<Harness start={withRelaxMode({ ...SI, electrons: { conv_thr: 1e-6 } }, "relax")} seen={() => {}} />);
    expect(screen.getByTestId("relax-conv-hint").textContent).toContain("1e-6");
  });
});

describe("RelaxResult: into the next run", () => {
  const SUMMARY = { converged: true, bfgs_steps: 4, scf_cycles: 6, energy_start_eV: -10, energy_final_eV: -10.1, energy_change_eV: -0.1,
    total_force_Ry_bohr: 0, forc_conv_thr: 0.001, atoms: 2, fixed_atoms: 0, max_displacement_A: 0.01, displacements: [] };
  it("continue, relax again and download", async () => {
    const go = vi.fn(), again = vi.fn();
    const created: Blob[] = [];
    vi.stubGlobal("URL", { ...URL, createObjectURL: (b: Blob) => { created.push(b); return "blob:x"; }, revokeObjectURL: () => {} });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    wrap(<RelaxResult relax={SUMMARY} onContinue={go} onRelaxAgain={again} relaxed={SI} seed="si-relax" />);
    fireEvent.click(screen.getByTestId("continue-relaxed"));
    fireEvent.click(screen.getByTestId("relax-again"));
    expect(go).toHaveBeenCalled();
    expect(again).toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("download-relaxed"));
    expect(created).toHaveLength(1);
    expect(JSON.parse(await blobText(created[0]))).toEqual(SI);                       // the relaxed recipe, no relax field
    expect(click).toHaveBeenCalled();
    click.mockRestore();
    vi.unstubAllGlobals();
  });
  it("the download keeps the run's relaxation: it reloads as vc-relax with its thresholds and cell block", async () => {
    // the server's relaxed recipe: the final structure, extra kept, no relax field; the run's own relax block beside it
    const relaxed: Recipe = { ...SI, electrons: { conv_thr: 1e-12 }, extra: { control: { tstress: true, tprnfor: true } },
      structure: { lattice: { ibrav: 0, vectors: [[0, 2.74, 2.74], [2.74, 0, 2.74], [2.74, 2.74, 0]] }, positions: "crystal",
        atoms: [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]] } };
    const ran = { forc_conv_thr: 1e-5, etot_conv_thr: 1e-6, nstep: 80, fixed: [1],
      cell: { cell_dofree: "ibrav", press: 5, press_conv_thr: 0.1 } };
    const created: Blob[] = [];
    vi.stubGlobal("URL", { ...URL, createObjectURL: (b: Blob) => { created.push(b); return "blob:x"; }, revokeObjectURL: () => {} });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const again = vi.fn();
    const { unmount } = wrap(<RelaxResult relax={SUMMARY} onRelaxAgain={again} relaxed={relaxed} relaxSettings={ran} seed="si-vc" />);
    fireEvent.click(screen.getByTestId("download-relaxed"));
    click.mockRestore();
    vi.unstubAllGlobals();
    const file = JSON.parse(await blobText(created[0])) as Recipe;
    expect(file).toEqual(fromRelaxed(relaxed, ran));                 // the recipe "Relax again from here" loads
    expect(file.relax).toEqual(ran);
    expect(file.structure).toEqual(relaxed.structure);
    expect(file.extra).toEqual({ control: { tstress: true, tprnfor: true } });
    expect(file.electrons.conv_thr).toBe(1e-12);
    unmount();
    // read back into the form (From a recipe file): the Relaxation tab shows it all
    wrap(<Harness start={file} seen={() => {}} />);
    expect(relaxModeOf(file)).toBe("vc-relax");
    expect((screen.getByLabelText("Atoms and cell (vc-relax)") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByTestId("relax-forc") as HTMLInputElement).value).toBe("1e-5");
    expect((screen.getByTestId("relax-etot") as HTMLInputElement).value).toBe("1e-6");
    expect((screen.getByTestId("relax-nstep") as HTMLInputElement).value).toBe("80");
    expect((screen.getByTestId("relax-fixed") as HTMLInputElement).value).toBe("1");
    expect(screen.getByTestId("relax-cell-block")).toBeTruthy();
    expect((screen.getByTestId("relax-cell-dofree") as HTMLInputElement).value).toContain("ibrav");
    expect((screen.getByTestId("relax-press") as HTMLInputElement).value).toBe("5");
    expect((screen.getByTestId("relax-press-conv") as HTMLInputElement).value).toBe("0.1");
    expect((screen.getByTestId("relax-tstress") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByTestId("relax-tprnfor") as HTMLInputElement).checked).toBe(true);
  });

  it("a plain relax (atoms only) keeps relax mode, not vc-relax", () => {
    const file = fromRelaxed({ ...SI, relax: undefined }, { forc_conv_thr: 1e-4 });
    expect(relaxModeOf(file)).toBe("relax");
    expect(file.relax).toEqual({ forc_conv_thr: 1e-4 });
    expect(relaxModeOf(fromRelaxed(SI, true))).toBe("relax");
  });

  it("without a relaxed recipe: no download, no relax again", () => {
    wrap(<RelaxResult relax={SUMMARY} />);
    expect(screen.queryByTestId("relax-again")).toBeNull();
    expect(screen.queryByTestId("download-relaxed")).toBeNull();
  });
});

describe("RelaxationPanel for a run from an earlier SCF (P2)", () => {
  it("continue: no relaxation; the presets tighten only conv_thr; forces / stress", () => {
    const seen = vi.fn();
    render(<MantineProvider><RelaxationPanel recipe={{ ...SI, electrons: { conv_thr: 1e-9 } }} onChange={seen} scfFrom="continue" /></MantineProvider>);
    expect(screen.getByTestId("relax-from-scf")).toHaveTextContent("no relaxation here");
    expect(screen.queryByTestId("relax-mode")).toBeNull();
    expect(screen.queryByTestId("relax-remove")).toBeNull();
    fireEvent.click(screen.getByTestId("scf-preset-phonon"));
    const r = seen.mock.lastCall![0] as Recipe;
    expect(r.electrons.conv_thr).toBe(1e-12);
    expect("relax" in r).toBe(false);                                                 // not turned on (the stack's bug)
    fireEvent.click(screen.getByTestId("relax-tprnfor"));
    expect((seen.mock.lastCall![0] as Recipe).extra).toEqual({ control: { tprnfor: true } });
  });
  it("reuse: only the note; a relaxation left in the recipe can be removed", () => {
    const seen = vi.fn();
    render(<MantineProvider><RelaxationPanel recipe={withRelaxMode(SI, "vc-relax")} onChange={seen} scfFrom="reuse" /></MantineProvider>);
    expect(screen.queryByTestId("scf-preset-phonon")).toBeNull();
    expect(screen.queryByTestId("relax-tprnfor")).toBeNull();
    fireEvent.click(screen.getByTestId("relax-remove"));
    expect("relax" in seen.mock.lastCall![0]).toBe(false);
  });
  it("withScfPreset never loosens and never relaxes", () => {
    expect(withScfPreset({ ...SI, electrons: { conv_thr: 1e-14 } }, "phonon").electrons.conv_thr).toBe(1e-14);
    expect(withScfPreset({ ...SI, electrons: { conv_thr: 1e-6 } }, "standard").electrons.conv_thr).toBe(2e-8);
    expect("relax" in withScfPreset(SI, "phonon")).toBe(false);
  });
});
